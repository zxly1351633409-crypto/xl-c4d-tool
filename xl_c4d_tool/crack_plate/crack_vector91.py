"""Shared-boundary vectorization for raster fracture labels."""

import time
import numpy as np


def boundary_graph(labels):
    started = time.perf_counter()
    height, width = labels.shape
    padded = np.pad(labels, 1, constant_values=-1)
    horizontal = padded[:-1, 1:-1] != padded[1:, 1:-1]
    vertical = padded[1:-1, :-1] != padded[1:-1, 1:]
    vertices = set()
    edges = []
    for row, col in zip(*np.nonzero(horizontal)):
        start, end = (int(col), int(row)), (int(col + 1), int(row))
        vertices.update((start, end))
        edges.append((start, end))
    for row, col in zip(*np.nonzero(vertical)):
        start, end = (int(col), int(row)), (int(col), int(row + 1))
        vertices.update((start, end))
        edges.append((start, end))
    adjacent = {vertex: [] for vertex in vertices}
    for start, end in edges:
        adjacent[start].append(end)
        adjacent[end].append(start)
    retained = set()
    for vertex, neighbors in adjacent.items():
        if len(neighbors) != 2:
            retained.add(vertex)
            continue
        first, second = neighbors
        if (first[0] - vertex[0]) * (second[1] - vertex[1]) != (first[1] - vertex[1]) * (second[0] - vertex[0]):
            retained.add(vertex)
    output = []
    visited = set()
    for start in sorted(retained):
        for neighbor in adjacent[start]:
            key = frozenset((start, neighbor))
            if key in visited:
                continue
            previous, current = start, neighbor
            visited.add(key)
            while current not in retained:
                following = adjacent[current][0] if adjacent[current][1] == previous else adjacent[current][1]
                visited.add(frozenset((current, following)))
                previous, current = current, following
            output.append((start, current))
    if len(visited) != len(edges):
        raise ValueError('Boundary graph has an untraced cycle')
    coords = sorted(retained)
    indices = {point: index for index, point in enumerate(coords)}
    return coords, [(indices[start], indices[end]) for start, end in output], {
        'unit_edges': len(edges), 'boundary_vertices': len(coords),
        'boundary_edges': len(output), 'graph_seconds': time.perf_counter() - started,
        'width': width, 'height': height,
    }


def triangulate_labels(labels):
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt

    points, constraints, report = boundary_graph(labels)
    started = time.perf_counter()
    vertices, _, triangles, _, _, _ = delaunay_2d_cdt(
        [Vector(point) for point in points], constraints, [], 0, 1e-6
    )
    report['triangulation_seconds'] = time.perf_counter() - started
    height, width = labels.shape
    regions = {}
    areas = {}
    for triangle in triangles:
        if len(triangle) != 3:
            raise ValueError('CDT did not return triangular faces')
        first, second, third = (vertices[index] for index in triangle)
        centroid_x = (first.x + second.x + third.x) / 3
        centroid_y = (first.y + second.y + third.y) / 3
        if not (0 <= centroid_x < width and 0 <= centroid_y < height):
            raise ValueError('Unexpected triangle outside plate')
        region = int(labels[int(centroid_y), int(centroid_x)])
        area = abs((second.x - first.x) * (third.y - first.y) -
                   (second.y - first.y) * (third.x - first.x)) / 2
        if area <= 0:
            raise ValueError('Degenerate triangle')
        regions.setdefault(region, []).append(tuple(triangle))
        areas[region] = areas.get(region, 0) + area
    values, counts = np.unique(labels, return_counts=True)
    if set(regions) != set(map(int, values)):
        raise ValueError('Triangulated region set differs from labels')
    if any(abs(areas[int(value)] - int(count)) > 1e-5 for value, count in zip(values, counts)):
        raise ValueError('Triangulated areas differ from raster regions')
    report.update({'triangles': len(triangles), 'regions': len(regions),
                   'area_pixels': sum(areas.values()), 'area_expected': width * height})
    return vertices, regions, report


def region_mesh_data(vertices, triangles, bounds, dimensions, depth):
    x0, x1, y0, y1, z = bounds
    width, height = dimensions
    by_vertex = {}
    for face_index, triangle in enumerate(triangles):
        for vertex in triangle:
            by_vertex.setdefault(vertex, []).append(face_index)
    local_for_face_vertex = {}
    local_coordinates = []
    for vertex, incident in by_vertex.items():
        remaining = set(incident)
        neighbors = {}
        for face_index in incident:
            for other in triangles[face_index]:
                if other != vertex:
                    neighbors.setdefault(other, []).append(face_index)
        while remaining:
            pending = [remaining.pop()]
            component = []
            while pending:
                face_index = pending.pop()
                component.append(face_index)
                for other in triangles[face_index]:
                    if other != vertex:
                        for neighbor in neighbors[other]:
                            if neighbor in remaining:
                                remaining.remove(neighbor)
                                pending.append(neighbor)
            local_index = len(local_coordinates)
            point = vertices[vertex]
            local_coordinates.append((x0 + (x1 - x0) * point.x / width,
                                      y1 - (y1 - y0) * point.y / height))
            for face_index in component:
                local_for_face_vertex[(face_index, vertex)] = local_index
    count = len(local_coordinates)
    mesh_vertices = [(x, y, z + depth / 2) for x, y in local_coordinates]
    mesh_vertices.extend((x, y, z - depth / 2) for x, y in local_coordinates)
    faces = []
    boundary = {}
    for face_index, triangle in enumerate(triangles):
        face = tuple(local_for_face_vertex[(face_index, vertex)] for vertex in reversed(triangle))
        faces.append(face)
        faces.append(tuple(index + count for index in reversed(face)))
        for index in range(3):
            start, end = face[index], face[(index + 1) % 3]
            key = tuple(sorted((start, end)))
            if key in boundary:
                del boundary[key]
            else:
                boundary[key] = (start, end)
    for start, end in boundary.values():
        faces.append((end, start, start + count, end + count))
    return mesh_vertices, faces

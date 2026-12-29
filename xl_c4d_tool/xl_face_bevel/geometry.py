"""Create a separate polygon mesh. The caller owns the result."""

from .overlap import validate as validate_uv_overlap
import bpy
import bmesh
import math
import numpy as np
from mathutils import Vector


def _area_tolerance(vertices):
    points = [v.co for v in vertices]
    if not points:
        return 1e-30
    diagonal2 = sum((max(p[i] for p in points) - min(p[i] for p in points)) ** 2 for i in range(3))
    return max(1e-30, diagonal2 * 1e-12)


def _coord_context(vertices):
    points = [v.co.copy() for v in vertices]
    if not points:
        return (Vector((0, 0, 0)), 1e-30, 0.0)
    span = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
    steps = [(points[(i + 1) % len(points)] - points[i]).length for i in range(len(points))]
    positive = [step for step in steps if step > 0]
    feature = min(positive) if positive else span
    return (points[0], max(min(span * 1e-7, feature * 1e-5), 1e-30), span)


def _coord_key(vec, context):
    origin, grid, _ = context
    return tuple(round((float(vec[i]) - float(origin[i])) / grid) for i in range(3))


def _uv_span(values):
    points = list(values)
    return (
        max((max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1)), default=0.0)
        if points
        else 0.0
    )


def _uv_close(a, b, scale):
    return (a - b).length <= max(scale * 1e-7, 1e-30)


def _uv_is_concave(face, layer):
    points = [loop[layer].uv.copy() for loop in face.loops]
    if len(points) < 4:
        return False
    scale = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(2))
    tol = scale * scale * 1e-10
    crosses = []
    for i in range(len(points)):
        a, b, c = points[i], points[(i + 1) % len(points)], points[(i + 2) % len(points)]
        crosses.append((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x))
    return any(v > tol for v in crosses) and any(v < -tol for v in crosses)


def _uv_kernel(face, layer):
    points = [tuple(loop[layer].uv) for loop in face.loops]
    area = (
        sum(
            points[i][0] * points[(i + 1) % len(points)][1]
            - points[(i + 1) % len(points)][0] * points[i][1]
            for i in range(len(points))
        )
        * 0.5
    )
    span = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(2))
    if span < 1e-15 or abs(area) < span * span * 1e-12:
        raise ValueError("concave UV has zero signed area")
    orientation = 1 if area > 0 else -1
    poly = [
        (min(p[0] for p in points) - span, min(p[1] for p in points) - span),
        (max(p[0] for p in points) + span, min(p[1] for p in points) - span),
        (max(p[0] for p in points) + span, max(p[1] for p in points) + span),
        (min(p[0] for p in points) - span, max(p[1] for p in points) + span),
    ]
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]

        def signed(p):
            return orientation * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))

        result = []
        if not poly:
            break
        previous = poly[-1]
        dp = signed(previous)
        for current in poly:
            dc = signed(current)
            if (dp >= 0) != (dc >= 0):
                t = dp / (dp - dc)
                result.append(
                    (
                        previous[0] + t * (current[0] - previous[0]),
                        previous[1] + t * (current[1] - previous[1]),
                    )
                )
            if dc >= 0:
                result.append(current)
            previous = current
            dp = dc
        poly = result
    if len(poly) < 3:
        raise ValueError("concave UV has no safe interior kernel")
    kernel = Vector((sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)))
    return kernel, orientation, span


def _source_uv_orientation_ok(mesh, face_index, layer_name, orientation, span):
    uv = mesh.uv_layers[layer_name]
    mesh.calc_loop_triangles()
    tol = span * span * 1e-12
    found = 0
    for tri in mesh.loop_triangles:
        if tri.polygon_index != face_index:
            continue
        a, b, c = [uv.data[i].uv for i in tri.loops]
        signed = orientation * ((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x))
        if signed <= tol:
            return False
        found += 1
    return found > 0


def _limit_convex_face(face, requested):
    """Largest feasible even inset for a planar convex face, per-face only."""
    if requested == 0:
        return 0.0
    points = [v.co.copy() for v in face.verts]
    face_scale = max((points[(i + 1) % len(points)] - points[i]).length for i in range(len(points)))
    if face_scale < 1e-30:
        raise ValueError("degenerate face")
    normal = face.normal.normalized()
    axis = (points[1] - points[0]).normalized()
    across = normal.cross(axis)
    points2 = [((p - points[0]).dot(axis), (p - points[0]).dot(across)) for p in points]
    if any(abs((p - points[0]).dot(normal)) > face_scale * 1e-6 for p in points):
        raise ValueError("limit currently requires planar convex faces")

    def cross(a, b):
        return a[0] * b[1] - a[1] * b[0]

    edges = [(points2[i], points2[(i + 1) % len(points2)]) for i in range(len(points2))]
    if any(
        cross(
            (b[0] - a[0], b[1] - a[1]),
            (points2[(i + 2) % len(points2)][0] - b[0], points2[(i + 2) % len(points2)][1] - b[1]),
        )
        < -(face_scale**2) * 1e-8
        for i, (a, b) in enumerate(edges)
    ):
        raise ValueError("limit currently requires planar convex faces")

    def feasible(offset):
        poly = points2[:]
        for a, b in edges:
            e = (b[0] - a[0], b[1] - a[1])
            length = (e[0] * e[0] + e[1] * e[1]) ** 0.5
            if length < face_scale * 1e-12:
                raise ValueError("degenerate edge")

            def signed(p):
                return cross(e, (p[0] - a[0], p[1] - a[1])) - offset * length

            output = []
            if not poly:
                return False
            previous = poly[-1]
            dp = signed(previous)
            for current in poly:
                dc = signed(current)
                if (dp >= 0) != (dc >= 0):
                    t = dp / (dp - dc)
                    output.append(
                        (
                            previous[0] + t * (current[0] - previous[0]),
                            previous[1] + t * (current[1] - previous[1]),
                        )
                    )
                if dc >= 0:
                    output.append(current)
                previous = current
                dp = dc
            poly = output
        return bool(poly)

    if feasible(requested):
        return requested
    lo = 0.0
    hi = requested
    for _ in range(45):
        mid = (lo + hi) * 0.5
        if feasible(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _limit_region(bm, group, requested):
    """Experimental cap inversion check; not a proven C4D overlap algorithm."""
    bm.faces.index_update()
    ids = [f.index for f in group]
    normals = [f.normal.copy() for f in group]
    tolerances = [_area_tolerance(f.verts) for f in group]

    def valid(width):
        tmp = bm.copy()
        try:
            tmp.faces.ensure_lookup_table()
            faces = [tmp.faces[i] for i in ids]
            bmesh.ops.inset_region(
                tmp,
                faces=faces,
                thickness=width,
                depth=0,
                use_even_offset=True,
                use_interpolate=True,
                use_boundary=True,
            )
            tmp.normal_update()
            return all(
                face.is_valid and face.calc_area() > tol and face.normal.dot(normal) > 1e-5
                for face, normal, tol in zip(faces, normals, tolerances)
            )
        finally:
            tmp.free()

    if valid(requested):
        return requested
    lo, hi = 0.0, requested
    for _ in range(35):
        mid = (lo + hi) * 0.5
        if valid(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _sample_native_uvs(bm, group, width, depth, subdivisions, context):
    if not subdivisions or not len(bm.loops.layers.uv):
        return {}
    bm.faces.index_update()
    indices = [face.index for face in group]
    result = {}
    for k in range(1, subdivisions + 1):
        temporary = bm.copy()
        try:
            temporary.faces.ensure_lookup_table()
            sample_faces = [temporary.faces[i] for i in indices]
            if len(sample_faces) == 1:
                old = set(sample_faces[0].verts)
                op = bmesh.ops.inset_individual(
                    temporary,
                    faces=sample_faces,
                    thickness=width * k / (subdivisions + 1),
                    depth=depth,
                    use_even_offset=True,
                    use_interpolate=True,
                )
            else:
                op = bmesh.ops.inset_region(
                    temporary,
                    faces=sample_faces,
                    thickness=width * k / (subdivisions + 1),
                    depth=depth,
                    use_even_offset=True,
                    use_interpolate=True,
                    use_boundary=True,
                )
                caps = {v for face in sample_faces for v in face.verts}
                old = {v for side in op["faces"] for v in side.verts if v not in caps}
            edges = {edge for side in op["faces"] for edge in side.edges}
            spokes = [edge for edge in edges if (edge.verts[0] in old) != (edge.verts[1] in old)]
            cap_to_origin = {
                next(v for v in edge.verts if v not in old): next(v for v in edge.verts if v in old)
                for edge in spokes
            }
            for original, face in zip(group, sample_faces):
                for loop in face.loops:
                    origin = cap_to_origin.get(loop.vert)
                    if origin is None:
                        continue
                    key = _coord_key(origin.co, context)
                    for layer in temporary.loops.layers.uv.values():
                        result[(original, key, layer.name, k)] = loop[layer].uv.copy()
        finally:
            temporary.free()
    return result


def _project_source_uv(mesh, face_index, layer_name, point, triangles):
    face = mesh.polygons[face_index]
    normal = face.normal.normalized()
    origin = mesh.vertices[face.vertices[0]].co
    axis = (mesh.vertices[face.vertices[1]].co - origin).normalized()
    across = normal.cross(axis)
    face_scale = max((mesh.vertices[v].co - origin).length for v in face.vertices)
    if face_scale < 1e-30 or any(
        abs((mesh.vertices[v].co - origin).dot(normal)) > face_scale * 1e-6 for v in face.vertices
    ):
        raise ValueError("UV seam projection requires a planar source face")

    def project(q):
        d = q - origin
        return (d.dot(axis), d.dot(across))

    x, y = project(point)
    layer = mesh.uv_layers[layer_name]
    for tri in triangles:
        pts = [project(mesh.vertices[mesh.loops[i].vertex_index].co) for i in tri.loops]
        (ax, ay), (bx, by), (cx, cy) = pts
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-30:
            continue
        u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / den
        v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / den
        w = 1 - u - v
        if min(u, v, w) >= -1e-6 and max(u, v, w) <= 1 + 1e-6:
            return sum(
                (layer.data[i].uv.copy() * weight for i, weight in zip(tri.loops, (u, v, w))),
                Vector((0, 0)),
            )
    raise ValueError("UV seam projection outside source face")


def _ends_on_uv_cap(vertex, edge, selected, layers):
    """Continue a marked side cut only at a detached n-gon or fan end."""
    count = len(vertex.link_faces)
    if count not in (3, 4) or len(vertex.link_edges) != count:
        return False
    if any(len(e.link_faces) != 2 for e in vertex.link_edges):
        return False
    sides = set(edge.link_faces)
    caps = set(vertex.link_faces) - sides
    if len(sides) != 2 or not sides <= selected or caps & selected:
        return False
    if len(caps) == 1:
        if len(next(iter(caps)).verts) < 5:
            return False
    else:
        if not all(len(f.verts) == 3 for f in caps):
            return False
        a, b = caps
        common = set(a.verts) & set(b.verts)
        if len(common) != 2:
            return False
        hub = next(v for v in common if v != vertex)
        if len(hub.link_faces) < 5 or any(
                f in selected or len(f.verts) != 3 for f in hub.link_faces):
            return False
    loops = list(vertex.link_loops)
    if len(loops) != count or {loop.face for loop in loops} != sides | caps:
        return False
    for layer in layers:
        side_uv = {tuple(loop[layer].uv) for loop in loops if loop.face in sides}
        cap_uv = {tuple(loop[layer].uv) for loop in loops if loop.face in caps}
        if len(side_uv) == 2 and len(cap_uv) == 1 and side_uv.isdisjoint(cap_uv):
            return True
    return False


def _patch_uv_error(mesh, group, owner_layer, name):
    """Read only the original selection on an already failed UV lookup."""
    count = len(group)
    prefix = f"连续选区 {count} 面，无法对应 UV 层「{name}」的接缝。"
    fallback = prefix + "请缩小为完整四边面矩形或等距环带，使用面属性时请排除倒角侧面"
    if count > 64:
        return prefix + "带接缝的连续多排环带最多验证到 64 面，请减少整排选面"
    if owner_layer is None:
        return fallback
    ids = {f[owner_layer] - 1 for f in group}
    if len(ids) != count or min(ids) < 0 or max(ids) >= len(mesh.polygons):
        return fallback
    owners = {}
    neighbours = {}
    for i in ids:
        poly = mesh.polygons[i]
        if len(poly.vertices) != 4:
            return fallback
        for a, b in poly.edge_keys:
            owners[a, b] = owners.get((a, b), 0) + 1
            neighbours.setdefault(a, set()).add(b)
            neighbours.setdefault(b, set()).add(a)
    rim = {}
    for (a, b), uses in owners.items():
        if uses == 1:
            rim.setdefault(a, set()).add(b)
            rim.setdefault(b, set()).add(a)
    if not rim or any(len(v) != 2 for v in rim.values()):
        return fallback
    loops = []
    unseen = set(rim)
    while unseen:
        todo = [unseen.pop()]
        loop = set(todo)
        for a in todo:
            for b in rim[a] & unseen:
                unseen.remove(b)
                todo.append(b)
                loop.add(b)
        loops.append(loop)
    if len(loops) > 2:
        return prefix + f"检测到 {len(loops)} 条边界环，请检查漏选或孔洞，保留完整环带"
    if len(loops) != 2 or len(loops[0]) != len(loops[1]):
        return fallback
    row = min(loops, key=min)
    seen = set(row)
    step = None
    for _ in range(3):
        following = set()
        for a in sorted(row):
            hits = neighbours[a] - seen
            if len(hits) != 1:
                return fallback
            b = next(iter(hits))
            delta = mesh.vertices[b].co - mesh.vertices[a].co
            if step is None:
                step = delta
            elif (delta-step).length > step.length * 1e-6:
                return prefix + f"跨排边顶点 {a}–{b} 与首条边的长度或方向不同，请改选等距平行的完整行"
            following.add(b)
        if following in loops:
            break
        seen.update(following)
        row = following
    return fallback


def _missing_cap_message(sources):
    """Diagnose only an already failed cap lookup, using original rim edges."""
    fallback = "concave UV repair would split a continuous UV edge"
    if not 5 <= len(sources) <= 12:
        return fallback
    owners = {}
    for index, (_, edges, _, _) in enumerate(sources):
        for edge in edges:
            owners.setdefault(edge, []).append(index)
    rim = {}
    degree = [0] * len(sources)
    for (a, b), attached in owners.items():
        if len(attached) == 1:
            rim.setdefault(a, set()).add(b)
            rim.setdefault(b, set()).add(a)
        elif len(attached) == 2:
            for i in attached:
                degree[i] += 1
        else:
            return fallback
    if not rim or any(len(neighbours) != 2 for neighbours in rim.values()):
        return fallback
    unseen = set(rim)
    loops = 0
    while unseen:
        loops += 1
        stack = [unseen.pop()]
        while stack:
            for neighbour in rim[stack.pop()]:
                if neighbour in unseen:
                    unseen.remove(neighbour)
                    stack.append(neighbour)
    if loops > 1:
        return f"选区有 {loops} 条边界环，无法保持连续 UV。请断开环形选区，改选一段连续面带"
    if max(degree) > 2:
        return "选区含分叉，无法保持连续 UV。请取消侧支选面，保留一条连续面带"
    return fallback


def _patch_size(n, vertices):
    for height in (2, 3, 4):
        width, remainder = divmod(n, height)
        if not remainder and height <= width <= (16 if height == 2 else 4):
            if vertices == (height + 1) * (width + 1):
                return width, height
    return None


def _open_quad_grid(sources, keys):
    """Prove the original patch is a complete rectangular quad grid."""
    n = len(sources)
    size = _patch_size(n, len(keys))
    if size is None:
        return False
    width, height = size
    graph = {k: set() for k in keys.values()}
    if len(graph) != len(keys):
        return False
    for face, edges, _, _ in sources:
        if len(face.verts) != 4 or len(edges) != 4:
            return False
        for a, b in edges:
            graph[a].add(b)
            graph[b].add(a)
    corners = [k for k, adjacent in graph.items() if len(adjacent) == 2]
    if len(corners) != 4:
        return False

    def distances(start):
        result = {start: 0}
        queue = [start]
        for a in queue:
            for b in graph[a]:
                if b not in result:
                    result[b] = result[a] + 1
                    queue.append(b)
        return result

    left = distances(corners[0])
    if len(left) != len(graph) or sorted(left[k] for k in corners) != [0, height, width, width + height]:
        return False
    right = distances(next(k for k in corners if left[k] == width))
    coords = {}
    for k in graph:
        twice = width + left[k] - right[k]
        if twice % 2:
            return False
        coords[k] = (twice // 2, left[k] - twice // 2)
    if set(coords.values()) != {(x, y) for x in range(width + 1) for y in range(height + 1)}:
        return False
    cells = set()
    for _, edges, _, _ in sources:
        points = {coords[k] for e in edges for k in e}
        if any(sum(abs(i-j) for i, j in zip(coords[a], coords[b])) != 1 for a, b in edges):
            return False
        x, y = min(points)
        if points != {(x, y), (x+1, y), (x, y+1), (x+1, y+1)}:
            return False
        cells.add((x, y))
    return len(cells) == n


def _two_ring_grid(sources, keys):
    """Require three disjoint cycles and equal parallel longitudinal steps."""
    n = len(sources) // 2
    if not 7 <= n <= 32 or len(sources) != 2*n or len(keys) != 3*n:
        return False
    points = {k: v.co for v, k in keys.items()}
    if len(points) != len(keys):
        return False
    graph = {k: set() for k in points}
    for face, edges, _, _ in sources:
        if len(face.verts) != 4 or len(edges) != 4:
            return False
        for a, b in edges:
            graph[a].add(b)
            graph[b].add(a)
    mid = {k for k in graph if len(graph[k]) == 4}
    if len(mid) != n or any(len(graph[k]) != 3 for k in graph.keys() - mid):
        return False
    start = next(iter(mid))
    order = [start]
    for _ in range(n-1):
        fresh = (graph[order[-1]] & mid) - set(order)
        if not fresh:
            return False
        order.append(next(iter(fresh)))
    if start not in graph[order[-1]]:
        return False
    outer = graph[start] - mid
    if len(outer) != 2:
        return False
    step = points[next(iter(outer))] - points[start]
    if not step.length:
        return False
    expected = set()
    for i, k in enumerate(order):
        if graph[k] & mid != {order[i-1], order[(i+1)%n]}:
            return False
        for sign in (-1, 1):
            hits = [a for a in graph[k] - mid
                    if (points[a]-points[k]-sign*step).length <= step.length*1e-6]
            if len(hits) != 1:
                return False
            a = hits[0]
            prev = order[i-1]
            other = (graph[a] & graph[prev]) - mid
            if len(other) != 1:
                return False
            b = next(iter(other))
            if (points[b]-points[prev]-sign*step).length > step.length*1e-6:
                return False
            expected.add(frozenset((k, prev, a, b)))
    return len(expected) == 2*n and expected == {
        frozenset(k for e in edges for k in e) for _, edges, _, _ in sources
    }


def _three_ring_grid(sources, keys):
    """Prove an equal-step extrusion of a simple open boundary through three rows."""
    n, extra = divmod(len(sources), 3)
    if extra or not 7 <= n <= 21 or len(keys) != 4*n:
        return False
    points = {k: v.co for v, k in keys.items()}
    if len(points) != len(keys):
        return False
    graph = {k: set() for k in points}
    cells = set()
    for face, edges, _, _ in sources:
        if len(face.verts) != 4 or len(edges) != 4:
            return False
        cells.add(frozenset(edges))
        for a, b in edges:
            graph[a].add(b)
            graph[b].add(a)
    boundary = {k for k in graph if len(graph[k]) == 3}
    if len(boundary) != 2*n or any(len(graph[k]) != 4 for k in graph.keys()-boundary):
        return False
    first = next(iter(boundary))
    row = [first]
    for _ in range(n-1):
        fresh = (graph[row[-1]] & boundary) - set(row)
        if not fresh:
            return False
        row.append(next(iter(fresh)))
    cross = graph[first] - boundary
    if first not in graph[row[-1]] or len(cross) != 1:
        return False
    step = points[next(iter(cross))] - points[first]
    if not step.length:
        return False
    seen = set(row)
    expected = set()
    for depth in range(3):
        following = []
        for a in row:
            hits = [b for b in graph[a] - seen
                    if (points[b]-points[a]-step).length <= step.length*1e-6]
            if len(hits) != 1 or (hits[0] in boundary) != (depth == 2):
                return False
            following.append(hits[0])
        if len(set(following)) != n:
            return False
        for i in range(n):
            quad = (row[i-1], row[i], following[i], following[i-1])
            expected.add(frozenset(tuple(sorted((q, quad[j-1]))) for j, q in enumerate(quad)))
        seen.update(following)
        row = following
    return len(expected) == len(sources) and expected == cells


def _grid_rim(sources, old, sides, keys, coord_key):
    """Recover only by exact edge and vertex identity."""
    n = len(sources)
    ring = n in range(14, 65, 2) and len(old) == n and len(keys) == 3*(n//2)
    triple = n in range(21, 64, 3) and len(old) == 2*(n//3) and len(keys) == 4*(n//3)
    if not ring and not triple:
        size = _patch_size(n, len(keys))
        if size is None or len(old) != 2 * sum(size):
            return {}
        if (n == 4 or size[1] > 2) and not _open_quad_grid(sources, keys):
            return {}
    if len(set(keys.values())) != len(keys):
        return {}
    owners, degree = {}, {}
    for face, edges, _, _ in sources:
        if len(face.verts) != 4 or len(edges) != 4:
            return {}
        for e in edges:
            owners[e] = owners.get(e, 0) + 1
    rim = set()
    for (a, b), count in owners.items():
        if count not in (1, 2):
            return {}
        if count == 1:
            rim.update((a, b))
        for k in (a, b):
            degree[k] = degree.get(k, 0) + 1
    required = [3]*n + [4]*(n//2) if ring else [2]*4 + [3]*(len(old)-4) + [4]*(len(keys)-len(old))
    if triple:
        required = [3]*len(old) + [4]*len(old)
    if sorted(degree.values()) != required:
        return {}
    if any((k in rim) != (d < 4) for k, d in degree.items()):
        return {}
    rim_keys = {v: coord_key(v.co) for v in old}
    if len(rim) != len(old) or set(rim_keys.values()) != rim:
        return {}
    cap_keys = {v: k for v, k in keys.items() if k not in rim}
    for edge in {e for side in sides for e in side.edges}:
        a, b = edge.verts
        if (a in old) == (b in old):
            continue
        outer, inner = (a, b) if a in old else (b, a)
        if inner in cap_keys:
            return {}
        cap_keys[inner] = rim_keys[outer]
    if len(cap_keys) != len(keys) or set(cap_keys.values()) != set(keys.values()):
        return {}
    for face, edges, _, _ in sources:
        if any(v not in cap_keys for v in face.verts):
            return {}
        if {tuple(sorted(cap_keys[v] for v in e.verts)) for e in face.edges} != edges:
            return {}
    return rim_keys


def _disjoint_rim_marks(group, keys, contacts, interior_marks):
    """Interior junctions stay on the cap. Only unique rim contacts get spokes."""
    if not 2 <= len(group) <= 64 or len(set(keys.values())) != len(keys):
        return set()
    selected = set(group)
    result, degree, internal, marked = set(), {}, {}, set()
    for edge in {e for face in group for e in face.edges}:
        if len(edge.link_faces) not in (1, 2):
            return set()
        boundary = sum(f in selected for f in edge.link_faces) == 1
        if not boundary and edge.seam:
            for v in edge.verts:
                internal[v] = internal.get(v, 0) + 1
        if boundary:
            if edge.seam:
                marked.update(edge.verts)
                result.add(tuple(sorted(keys[v] for v in edge.verts)))
            for v in edge.verts:
                degree[v] = degree.get(v, 0) + 1
    for vertex, count in internal.items():
        if vertex in degree:
            # A seam that turns on the cap, with no stationary contact,
            # must remain there. Do not invent a spoke to an unmarked rim.
            if vertex not in marked and (count != 2 or sum(e.seam for e in vertex.link_edges) != 2):
                return set()
            if count not in (1, 2):
                return set()
            if count == 2:
                neighbours = [e.other_vert(vertex) for e in vertex.link_edges
                              if e.seam and len(e.link_faces) == 2
                              and all(f in selected for f in e.link_faces)]
                if len(neighbours) != 2:
                    return set()
                contacts[keys[vertex]] = [
                    (keys[v], None if v in degree else v) for v in neighbours
                ]
        elif count not in (2, 3):
            # A dangling mark or four-way crossing wholly inside the cap
            # must survive on exactly its original incident edges.
            if count not in (1, 4) or any(f not in selected for f in vertex.link_faces):
                return set()
            neighbours = [e.other_vert(vertex) for e in vertex.link_edges if e.seam]
            if len(neighbours) != count:
                return set()
            interior_marks[vertex] = [(keys[v], None if v in degree else v) for v in neighbours]
    return result if all(d == 2 for d in degree.values()) else set()


def _retain_marked_rim(bm, sides, old, marked, coord_key, paths, contacts, interior_marks):
    """Blender copies rim flags onto the cap. Keep one stationary seam."""
    spokes = {}
    for edge in {e for side in sides for e in side.edges}:
        a, b = edge.verts
        if (a in old) == (b in old):
            continue
        rim, cap = (a, b) if a in old else (b, a)
        if rim in spokes:
            return
        spokes[rim] = cap
    if set(spokes) != old or len(set(spokes.values())) != len(old):
        return
    lookup = {coord_key(v.co): v for v in old}
    if len(lookup) != len(old):
        return
    duplicates = []
    for start, end in marked:
        a, b = lookup.get(start), lookup.get(end)
        if a is None or b is None:
            return
        outer = bm.edges.get((a, b))
        inner = bm.edges.get((spokes[a], spokes[b]))
        if not outer or not outer.seam or not inner or len(inner.link_faces) != 2:
            return
        duplicates.append(inner)
    # Two seam branches may reach the same rim corner. Both original
    # neighbours must still connect to its unique cap before changing flags.
    for key, neighbours in contacts.items():
        if key not in lookup:
            return
        cap = spokes[lookup[key]]
        expected = set()
        for target, interior in neighbours:
            if interior is None and target not in lookup:
                return
            expected.add(interior if interior is not None else spokes[lookup[target]])
        actual = {e.other_vert(cap) for e in cap.link_edges if e.seam and e not in duplicates}
        if len(expected) != 2 or actual != expected:
            return
    for vertex, neighbours in interior_marks.items():
        if not vertex.is_valid or vertex in old:
            return
        expected = set()
        for key, interior in neighbours:
            if interior is None and key not in lookup:
                return
            expected.add(interior if interior is not None else spokes[lookup[key]])
        if {e.other_vert(vertex) for e in vertex.link_edges if e.seam} != expected:
            return
    paths.update(key for key in contacts if any(key in pair for pair in marked))
    for edge in duplicates:
        edge.seam = False
    # One spoke per original vertex. Reconnect only the marked internal
    # edge to its original boundary junction, without inferring UV seams.
    for key in lookup:
        if key in paths:
            continue
        if any(key in pair for pair in marked):
            cap = spokes[lookup[key]]
            if sum(e.seam for e in cap.link_edges) == 1:
                paths.add(key)


def _closed_uniform_strip(sources, rim, coord_key):
    """A single quad cycle with two disjoint rims and parallel cross edges."""
    n = len(sources)
    if not 5 <= n <= 32 or len(rim) != 2 * n:
        return False
    points = {coord_key(v.co): v.co for v in rim}
    if len(points) != len(rim):
        return False
    owners = {}
    for i, (face, edges, _, _) in enumerate(sources):
        if len(face.verts) != 4 or len(edges) != 4:
            return False
        for edge in edges:
            owners.setdefault(edge, []).append(i)
    boundary = {key: set() for key in points}
    graph = [set() for _ in sources]
    cross = {}
    for (a, b), attached in owners.items():
        if a == b or a not in points or b not in points:
            return False
        if len(attached) == 1:
            boundary[a].add(b)
            boundary[b].add(a)
        elif len(attached) == 2 and a not in cross and b not in cross:
            cross[a], cross[b] = b, a
            i, j = attached
            graph[i].add(j)
            graph[j].add(i)
        else:
            return False
    if len(cross) != 2*n or any(len(x) != 2 for x in graph + list(boundary.values())):
        return False

    def component(edges, start):
        seen, stack = set(), [start]
        while stack:
            vertex = stack.pop()
            if vertex not in seen:
                seen.add(vertex)
                stack.extend(edges[vertex] - seen)
        return seen

    if len(component(graph, 0)) != n:
        return False
    start = next(iter(points))
    first = component(boundary, start)
    second = component(boundary, cross[start])
    if len(first) != n or len(second) != n or first & second:
        return False
    delta = points[cross[start]] - points[start]
    if not delta.length:
        return False
    return all(cross[k] in second and
               (points[cross[k]] - points[k] - delta).length <= delta.length * 1e-6
               for k in first)


def _long_uniform_path(sources, keys):
    """Require disjoint parallel cross sections, including both terminal edges."""
    n = len(sources)
    if not (13 <= n <= 32 and len(keys) == 2*n+2
            and _open_quad_strip(sources, maximum=32)):
        return False
    points = {k: v.co for v, k in keys.items()}
    if len(points) != len(keys):
        return False
    counts = {}
    for _, edges, _, _ in sources:
        for e in edges:
            counts[e] = counts.get(e, 0) + 1
    sections = {e for e, count in counts.items() if count == 2}
    for _, edges, _, _ in sources:
        shared = [e for e in edges if counts[e] == 2]
        if len(shared) == 1:
            sections.update(e for e in edges if set(e).isdisjoint(shared[0]))
    if len(sections) != n+1 or {k for e in sections for k in e} != set(points):
        return False
    a, b = next(iter(sections))
    delta = points[b] - points[a]
    if not delta.length:
        return False
    for a, b in sections:
        d = points[b] - points[a]
        if min((d-delta).length, (d+delta).length) > delta.length * 1e-6:
            return False
    return True


def _open_quad_strip(sources, minimum=5, *, maximum=12):
    """Require a single path, disjoint cross edges and no repeated rim keys."""
    count = len(sources)
    if not minimum <= count <= maximum:
        return False
    owners = {}
    for i, (face, edges, _, _) in enumerate(sources):
        if len(edges) != 4 or len(face.verts) != 4:
            return False
        for edge in edges:
            owners.setdefault(edge, []).append(i)
    graph = [set() for _ in sources]
    shared = set()
    for edge, faces in owners.items():
        if len(faces) == 1:
            continue
        if len(faces) != 2 or shared.intersection(edge):
            return False
        shared.update(edge)
        a, b = faces
        graph[a].add(b)
        graph[b].add(a)
    if sorted(map(len, graph)) != [1, 1] + [2] * (count - 2):
        return False
    seen = set()
    todo = [0]
    while todo:
        i = todo.pop()
        if i not in seen:
            seen.add(i)
            todo.extend(graph[i] - seen)
    return len(seen) == count and len(shared) == 2 * (count - 1)


def _make_polygon_mesh_once(
    source_mesh,
    offset=0.2,
    depth=10.0,
    mask_name=None,
    limit=True,
    subdivisions=0,
    reject_degenerate=False,
    reject_concave_uv=True,
    native_uv=False,
    uv_repair_factor=1.0,
    uv_repair_factors=None,
    sync_blend=1.0,
    allow_joint=False,
):
    if native_uv:
        reject_concave_uv = False
    if subdivisions not in (0, 1, 2, 3, 4):
        raise ValueError("only subdivisions 0 through 4 are supported")
    if not math.isfinite(offset) or not math.isfinite(depth):
        raise ValueError("bevel parameters contain nonfinite values")
    if any(not math.isfinite(component) for vertex in source_mesh.vertices for component in vertex.co):
        raise ValueError("source geometry contains nonfinite coordinates")
    if offset < 0:
        raise ValueError("offset must be nonnegative")
    selected = None
    if mask_name is not None:
        mask = source_mesh.attributes.get(mask_name)
        if mask is None or mask.domain != "FACE" or mask.data_type != "BOOLEAN":
            raise ValueError("expected FACE BOOLEAN selection attribute")
        selected = [v.value for v in mask.data]
    if any(
        not math.isfinite(component)
        for layer in source_mesh.uv_layers
        for loop in layer.data
        for component in loop.uv
    ):
        raise ValueError("source UV contains nonfinite coordinates")
    if source_mesh.shape_keys is not None:
        raise ValueError("shape keys are not supported")
    mesh = source_mesh.copy()
    if offset == 0 and depth == 0:
        if reject_degenerate and any(
            face.area <= _area_tolerance([mesh.vertices[i] for i in face.vertices])
            for face in mesh.polygons
        ):
            bpy.data.meshes.remove(mesh)
            raise ValueError("output contains degenerate faces")
        return mesh
    try:
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            # Existing guide wires belong to the source. Track edges by identity, not coordinates.
            source_edges = set(bm.edges) if subdivisions else set()
            replaced_side_edges = set()
            owner_layer = None
            owner_name = None
            orientation_by_owner = {}
            if reject_concave_uv and len(bm.loops.layers.uv):
                # BMesh names are scoped by layer type and domain, but
                # Mesh.attributes resolves across all domains. Never reuse
                # a user name when reading back or removing this scratch layer.
                occupied = {attr.name for attr in mesh.attributes}
                base = "__xl_uv_owner_internal"
                scratch = base
                suffix = 0
                while scratch in occupied:
                    suffix += 1
                    scratch = f"{base}_{suffix}"
                owner_layer = bm.faces.layers.int.new(scratch)
                owner_name = owner_layer.name
            bm.faces.ensure_lookup_table()
            if owner_layer is not None:
                for face in bm.faces:
                    face[owner_layer] = face.index + 1
            faces = [f for f in bm.faces if selected is None or selected[f.index]]
            concave_specs = {}
            for face in faces:
                context = _coord_context(face.verts)
                positions = [_coord_key(v.co, context) for v in face.verts]
                if len(set(positions)) != len(positions):
                    raise ValueError(
                        "selected face contains coincident vertices at the current tolerance"
                    )
                if reject_concave_uv:
                    for layer in bm.loops.layers.uv.values():
                        if _uv_is_concave(face, layer):
                            kernel, orientation, uvspan = _uv_kernel(face, layer)
                            if not _source_uv_orientation_ok(
                                source_mesh, face.index, layer.name, orientation, uvspan
                            ):
                                raise ValueError("source concave UV triangulation is already folded")
                            concave_specs.setdefault(face, {})[layer.name] = (
                                kernel,
                                orientation,
                                uvspan,
                            )
            if owner_layer is not None:
                orientation_by_owner = {face[owner_layer]: spec for face, spec in concave_specs.items()}
            uv_restore = []
            uv_overlap_tasks = []
            uv_global_graphs = {}
            if reject_concave_uv and owner_layer is not None:
                for layer in bm.loops.layers.uv.values():
                    graph = {face[owner_layer]: set() for face in bm.faces}
                    for edge in bm.edges:
                        if len(edge.link_faces) != 2:
                            continue
                        fa, fb = edge.link_faces
                        av = {loop.vert: loop[layer].uv.copy() for loop in fa.loops}
                        bv = {loop.vert: loop[layer].uv.copy() for loop in fb.loops}
                        uv_scale = min(_uv_span(av.values()), _uv_span(bv.values()))
                        if all(
                            vertex in av and vertex in bv and av[vertex] == bv[vertex]
                            for vertex in edge.verts
                        ):
                            ia, ib = fa[owner_layer], fb[owner_layer]
                            graph[ia].add(ib)
                            graph[ib].add(ia)
                    remaining = set(graph)
                    components = {}
                    while remaining:
                        root = remaining.pop()
                        component = {root}
                        stack = [root]
                        while stack:
                            for other in graph[stack.pop()]:
                                if other in remaining:
                                    remaining.remove(other)
                                    component.add(other)
                                    stack.append(other)
                        frozen = frozenset(component)
                        for face_id in component:
                            components[face_id] = frozen
                    uv_global_graphs[layer.name] = components
            if faces:
                selected_set = set(faces)
                if any(
                    len(edge.link_faces) > 2 and any(face in selected_set for face in edge.link_faces)
                    for edge in bm.edges
                ):
                    raise ValueError("selected region touches a non-manifold edge")
                adjacency = {f: set() for f in faces}
                for edge in bm.edges:
                    linked = [f for f in edge.link_faces if f in selected_set]
                    if (
                        len(linked) == 2
                        and linked[0].normal.dot(linked[1].normal) > math.sin(math.radians(1)) + 1e-6
                    ):
                        a, b = linked
                        adjacency[a].add(b)
                        adjacency[b].add(a)
                groups = []
                remaining = set(faces)
                while remaining:
                    first = remaining.pop()
                    group = [first]
                    stack = [first]
                    while stack:
                        for other in adjacency[stack.pop()]:
                            if other in remaining:
                                remaining.remove(other)
                                group.append(other)
                                stack.append(other)
                    groups.append(group)
                groups.sort(key=lambda group: min(f.index for f in group))
                # A boundary elsewhere in the mesh must not hide a closed,
                # smooth group that would only inflate without adding a bevel.
                if len(groups) > 1:
                    for region in groups:
                        if len(region) < 2:
                            continue
                        members = set(region)
                        if all(
                            len(edge.link_faces) == 2
                            and all(neighbor in members for neighbor in edge.link_faces)
                            for face in region for edge in face.edges
                        ):
                            raise ValueError("部分选区没有可倒角的边界，请在封闭曲面上改选局部面")
                # Sampling copies the full mesh once per group and ring. Fail before
                # expensive work when this measured proxy exceeds the tested budget.
                if (
                    native_uv
                    and subdivisions
                    and len(bm.loops.layers.uv)
                    and len(groups) * len(bm.faces) * subdivisions > 2500000
                ):
                    raise ValueError("native UV sampling work budget exceeded")
                plans = []
                for group in groups:
                    context = _coord_context([v for face in group for v in face.verts])

                    def coord_key(vec):
                        return _coord_key(vec, context)

                    if not limit:
                        width = offset
                    elif len(group) == 1:
                        width = _limit_convex_face(group[0], offset)
                    else:
                        for f in group:
                            _limit_convex_face(f, 0.000001)
                        width = _limit_region(bm, group, offset)
                        if offset - width > max(context[1] * 0.1, 1e-30):
                            raise ValueError("continuous-region inset exceeds safe boundary")
                    normals = {}
                    for face in group:
                        for v in face.verts:
                            key = coord_key(v.co)
                            normals.setdefault(key, []).append(tuple(face.normal.normalized()))
                    original_vertex_keys = {v: coord_key(v.co) for face in group for v in face.verts}
                    sources = []
                    for face in group:
                        original = [coord_key(loop.vert.co) for loop in face.loops]
                        edgekeys = {
                            tuple(sorted((original[i], original[(i + 1) % len(original)])))
                            for i in range(len(original))
                        }
                        uvsource = {
                            layer.name: {
                                coord_key(loop.vert.co): loop[layer].uv.copy() for loop in face.loops
                            }
                            for layer in bm.loops.layers.uv.values()
                        }
                        uv_by_vertex = {
                            layer.name: {loop.vert: loop[layer].uv.copy() for loop in face.loops}
                            for layer in bm.loops.layers.uv.values()
                        }
                        sources.append((face, edgekeys, uvsource, uv_by_vertex))
                    continuous_edges = []
                    seam_edges = []
                    long_rows = (
                        reject_concave_uv and 12 < len(group) <= 64
                        and not any(face in concave_specs for face in group)
                        and (_open_quad_grid(sources, original_vertex_keys)
                             or _two_ring_grid(sources, original_vertex_keys)
                             or _three_ring_grid(sources, original_vertex_keys))
                    )
                    large_strip = long_rows or (
                        reject_concave_uv and 12 < len(group) <= 32
                        and not any(face in concave_specs for face in group)
                        and (_closed_uniform_strip(sources, original_vertex_keys, coord_key)
                             or _long_uniform_path(sources, original_vertex_keys))
                    )
                    if reject_concave_uv:
                        edge_owners = {}
                        for fa, edges, uvs, _ in sources:
                            for edge in edges:
                                edge_owners.setdefault(edge, []).append((fa, uvs))
                        for edge, owners in edge_owners.items():
                            for i, (fa, ua) in enumerate(owners):
                                for fb, ub in owners[i + 1 :]:
                                    for layer_name in ua.keys() & ub.keys():
                                        uv_scale = min(
                                            _uv_span(ua[layer_name].values()),
                                            _uv_span(ub[layer_name].values()),
                                        )
                                        if not all(
                                            key in ua[layer_name] and key in ub[layer_name]
                                            for key in edge
                                        ):
                                            raise ValueError("UV seam correspondence unavailable")
                                        original_gaps = {
                                            key: math.dist(ua[layer_name][key], ub[layer_name][key])
                                            for key in edge
                                        }
                                        if all(
                                            ua[layer_name][key] == ub[layer_name][key] for key in edge
                                        ):
                                            if large_strip or len(group) <= 12 or any(
                                                face in concave_specs for face in group
                                            ):
                                                continuous_edges.append(
                                                    (fa, fb, edge, layer_name, uv_scale)
                                                )
                                        else:
                                            seam_edges.append(
                                                (fa, fb, edge, layer_name, uv_scale, original_gaps)
                                            )
                    if reject_concave_uv and owner_layer is not None:
                        for layer in bm.loops.layers.uv.values():
                            components = uv_global_graphs[layer.name]
                            for face in group:
                                task = (layer.name, components[face[owner_layer]])
                                if task not in uv_overlap_tasks:
                                    uv_overlap_tasks.append(task)
                    # Only repair the proven simple case; retain fail-closed handling elsewhere.
                    seam_projectable = bool(seam_edges) and 2 <= len(group) <= 12
                    if seam_projectable or (large_strip and seam_edges):
                        for fa, fb, edge, layer_name, uv_scale, original_gaps in seam_edges:
                            for face in group:
                                spec = orientation_by_owner.setdefault(face[owner_layer], {})
                                if layer_name not in spec:
                                    layer = bm.loops.layers.uv[layer_name]
                                    kernel, orientation, uvspan = _uv_kernel(face, layer)
                                    if not _source_uv_orientation_ok(
                                        source_mesh, face.index, layer_name, orientation, uvspan
                                    ):
                                        raise ValueError(
                                            "source concave UV triangulation is already folded"
                                        )
                                    spec[layer_name] = (kernel, orientation, uvspan)
                    if len(group) > 12 and continuous_edges and not large_strip:
                        raise ValueError(
                            "concave UV repair for more than twelve connected faces is unsupported"
                        )
                    # The limited synchronization experiment validates every affected
                    # source face, including a formerly convex neighbour.
                    if continuous_edges and (large_strip or 2 <= len(group) <= 12):
                        for fa, fb, edge, layer_name, uv_scale in continuous_edges:
                            for face in (fa, fb):
                                owner = face[owner_layer]
                                spec = orientation_by_owner.setdefault(owner, {})
                                if layer_name not in spec:
                                    layer = bm.loops.layers.uv[layer_name]
                                    kernel, orientation, uvspan = _uv_kernel(face, layer)
                                    if not _source_uv_orientation_ok(
                                        source_mesh, face.index, layer_name, orientation, uvspan
                                    ):
                                        raise ValueError(
                                            "source concave UV triangulation is already folded"
                                        )
                                    spec[layer_name] = (kernel, orientation, uvspan)
                    native_samples = (
                        _sample_native_uvs(bm, group, width, depth, subdivisions, context)
                        if native_uv
                        else {}
                    )
                    plans.append(
                        (
                            group,
                            width,
                            normals,
                            sources,
                            context,
                            native_samples,
                            original_vertex_keys,
                            continuous_edges,
                            seam_edges,
                            seam_projectable,
                            large_strip, long_rows,
                        )
                    )
                source_tri_cache = None
                for (
                    group,
                    width,
                    normals,
                    sources,
                    context,
                    native_samples,
                    original_vertex_keys,
                    continuous_edges,
                    seam_edges,
                    seam_projectable,
                    large_strip, long_rows,
                ) in plans:

                    def coord_key(vec):
                        return _coord_key(vec, context)

                    single_row = 1 <= len(group) <= 32 and (
                        _closed_uniform_strip(sources, original_vertex_keys, coord_key)
                        or _long_uniform_path(sources, original_vertex_keys)
                        or (len(original_vertex_keys) == 2 * len(group) + 2
                            and len(set(original_vertex_keys.values())) == len(original_vertex_keys)
                            and ((len(group) == 1 and len(group[0].verts) == 4)
                                 or _open_quad_strip(sources, minimum=2)))
                    )
                    # Continue an explicitly marked path across the new
                    # bevel only when exactly one selected internal edge
                    # and one external edge meet at this original vertex.
                    seam_paths = set()
                    if 2 <= len(group) <= 32 or long_rows:
                        selected_caps = set(group)
                        # A marked UV cut may terminate on a physical open end.
                        # Continue it only when the cut is split at this endpoint
                        # and both boundary edges belong to the verified band.
                        cut_ends = set()
                        short_rows = (
                            bool(seam_edges) and 4 <= len(group) <= 12
                            and not any(f in concave_specs for f in group)
                            and _open_quad_grid(sources, original_vertex_keys)
                        )
                        # Distinguish closed rings from the supported grids
                        # by their exact pre-inset vertex counts.
                        ring_rows = long_rows and (
                            len(original_vertex_keys)*2 == 3*len(group)
                            or len(original_vertex_keys)*3 == 4*len(group)
                        )
                        if single_row or long_rows or short_rows:
                            cut_ends = {(edge, k) for _, _, edge, _, _, gaps in seam_edges
                                        for k in edge if gaps[k] > 0}
                        for vert, original_key in original_vertex_keys.items():
                            marked = [e for e in vert.link_edges if e.seam]
                            if cut_ends and len(marked) == 1 and (single_row or ring_rows) and not vert.is_boundary:
                                if _ends_on_uv_cap(vert, marked[0], selected_caps, bm.loops.layers.uv.values()):
                                    seam_paths.add(original_key)
                            if cut_ends and len(marked) == 1 and vert.is_boundary:
                                e = marked[0]
                                ends = [b for b in vert.link_edges if b.is_boundary]
                                pair = tuple(sorted(original_vertex_keys[v] for v in e.verts
                                                    if v in original_vertex_keys))
                                if (len(ends) == 2 and len(e.link_faces) == 2
                                        and all(f in selected_caps for f in vert.link_faces)
                                        and (pair, original_key) in cut_ends):
                                    seam_paths.add(original_key)
                            if len(marked) != 2:
                                continue
                            counts = sorted(sum(f in selected_caps for f in e.link_faces)
                                            for e in marked)
                            if counts == [0, 2]:
                                seam_paths.add(original_key)
                    contacts, interior_marks = {}, {}
                    marked_rim = set()
                    if single_row:
                        selected_caps = set(group)
                        marked_rim = {
                            tuple(sorted(original_vertex_keys[v] for v in edge.verts))
                            for face in group for edge in face.edges
                            if edge.seam and len(edge.link_faces) in (1, 2)
                            and sum(f in selected_caps for f in edge.link_faces) == 1
                        }
                    else:
                        marked_rim = _disjoint_rim_marks(group, original_vertex_keys, contacts, interior_marks)
                    if len(group) == 1:
                        face = group[0]
                        normal = face.normal.copy().normalized()
                        old = set(face.verts)
                        op = bmesh.ops.inset_individual(
                            bm,
                            faces=[face],
                            thickness=width,
                            depth=depth,
                            use_even_offset=True,
                            use_interpolate=True,
                        )
                        caps = None
                    else:
                        op = bmesh.ops.inset_region(
                            bm,
                            faces=group,
                            thickness=width,
                            depth=depth,
                            use_even_offset=True,
                            use_interpolate=True,
                            use_boundary=True,
                        )
                        caps = {v for face in group for v in face.verts}
                        old = {v for side in op["faces"] for v in side.verts if v not in caps}
                        # Inset may retain the source BMVert on the cap and
                        # duplicate it on the stationary outer rim. Recover
                        # only unambiguous rim keys, never nearest neighbours.
                        # A two-quad pair may be continuous on one map and
                        # split on another. Recover rim identity only, never
                        # merge or average the two sides of a UV seam.
                        split_pair = (
                            len(group) == 2 and bool(seam_edges)
                            and len(old) == 6
                            and all(len(face.verts) == 4 and face not in concave_specs
                                    for face in group)
                            and len({edge for _, _, edge, *_ in continuous_edges + seam_edges}) == 1
                        )
                        # Every longitudinal edge may be split on every UV layer.
                        # Recover only the geometric rim, preserving both UV endpoints.
                        split_strip = (
                            not continuous_edges and bool(seam_edges)
                            and not any(face in concave_specs for face in group)
                            and (_closed_uniform_strip(sources, old, coord_key)
                                 or (len(old) == 2 * len(group) + 2
                                     and _open_quad_strip(sources, minimum=3)))
                        )
                        # The width test must use pre-inset coordinates.
                        long_path = large_strip and not long_rows and bool(seam_edges or continuous_edges)
                        if split_pair or split_strip or long_path or (continuous_edges and (
                            (len(group) == 2 and not seam_edges)
                            or _closed_uniform_strip(sources, old, coord_key)
                            or (len(old) == 2 * len(group) + 2 and _open_quad_strip(sources))
                            or (3 <= len(group) <= 4
                                and all(len(face.verts) == 4 for face in group)
                                and len(old) == 2 * len(group) + 2
                                and len({edge for _, _, edge, *_ in continuous_edges + seam_edges})
                                == len(group) - 1)
                        )):
                            keys = set(original_vertex_keys.values())
                            rim_keys = {v: coord_key(v.co) for v in old}
                            if (len(keys) == len(original_vertex_keys)
                                    and len(set(rim_keys.values())) == len(old)
                                    and set(rim_keys.values()) == keys):
                                original_vertex_keys.update(rim_keys)
                        elif (long_rows or len(group) <= 12) and (continuous_edges or seam_edges) and not any(
                                f in concave_specs for f in group):
                            recovered = _grid_rim(
                                sources, old, op["faces"], original_vertex_keys, coord_key
                            )
                            if long_rows and not recovered:
                                raise ValueError("UV seam correspondence unavailable")
                            original_vertex_keys.update(recovered)
                    for capface, _, source_values, source_by_vertex in sources:
                        if capface not in concave_specs:
                            continue
                        edges = {e for side in op["faces"] for e in side.edges}
                        spokes = [e for e in edges if (e.verts[0] in old) != (e.verts[1] in old)]
                        cap_to_origin = {
                            next(v for v in e.verts if v not in old): next(
                                v for v in e.verts if v in old
                            )
                            for e in spokes
                        }
                        factor = (1 - min(0.5, width / max(context[2], 1e-30) * 0.5)) * (
                            uv_repair_factors.get(capface[owner_layer], uv_repair_factor)
                            if uv_repair_factors
                            else uv_repair_factor
                        )
                        for name, (kernel, orientation, uvspan) in concave_specs[capface].items():
                            layer = bm.loops.layers.uv.get(name)
                            for loop in capface.loops:
                                origin = cap_to_origin.get(loop.vert)
                                if origin is None and loop.vert in source_by_vertex[name]:
                                    original = source_by_vertex[name][loop.vert]
                                elif origin is not None:
                                    original = source_values[name][coord_key(origin.co)]
                                else:
                                    raise ValueError("concave UV cap correspondence unavailable")
                                loop[layer].uv = kernel + (original - kernel) * factor
                        cap_values = {
                            layer.name: {
                                coord_key(loop.vert.co): loop[layer].uv.copy() for loop in capface.loops
                            }
                            for layer in bm.loops.layers.uv.values()
                        }
                        uv_restore.append((capface, cap_values, context))
                    if continuous_edges:
                        edges = {e for side in op["faces"] for e in side.edges}
                        spokes = [e for e in edges if (e.verts[0] in old) != (e.verts[1] in old)]
                        cap_to_origin = {
                            next(v for v in e.verts if v not in old): next(
                                v for v in e.verts if v in old
                            )
                            for e in spokes
                        }

                        def original_cap_loops(face):
                            values = {}
                            for loop in face.loops:
                                original = cap_to_origin.get(loop.vert, loop.vert)
                                key = original_vertex_keys.get(original)
                                if key is not None:
                                    values[key] = loop
                            return values

                        # Build connected face components independently per original
                        # vertex and UV layer; seams are excluded from this graph.
                        graphs = {}
                        for fa, fb, edge, name, uv_scale in continuous_edges:
                            for key in edge:
                                graph = graphs.setdefault((name, key), {})
                                graph.setdefault(fa, set()).add(fb)
                                graph.setdefault(fb, set()).add(fa)
                        for (name, key), graph in graphs.items():
                            layer = bm.loops.layers.uv[name]
                            remaining = set(graph)
                            while remaining:
                                root = remaining.pop()
                                stack = [root]
                                component = [root]
                                while stack:
                                    for other in graph[stack.pop()]:
                                        if other in remaining:
                                            remaining.remove(other)
                                            stack.append(other)
                                            component.append(other)
                                component.sort(key=lambda face: face[owner_layer])
                                loops = {face: original_cap_loops(face).get(key) for face in component}
                                if any(loop is None for loop in loops.values()):
                                    raise ValueError(_missing_cap_message(sources))
                                corrected = [
                                    loops[face][layer].uv.copy()
                                    for face in component
                                    if face in concave_specs and name in concave_specs[face]
                                ]
                                if corrected:
                                    target = sum(corrected, Vector((0, 0))) / len(corrected)
                                    other = [
                                        loops[face][layer].uv.copy()
                                        for face in component
                                        if not (face in concave_specs and name in concave_specs[face])
                                    ]
                                    if other and sync_blend != 1:
                                        target = target * sync_blend + (
                                            sum(other, Vector((0, 0))) / len(other)
                                        ) * (1 - sync_blend)
                                    for loop in loops.values():
                                        loop[layer].uv = target
                        # Check every edge again after all updates, including cycles.
                        for fa, fb, edge, name, uv_scale in continuous_edges:
                            layer = bm.loops.layers.uv[name]
                            a, b = original_cap_loops(fa), original_cap_loops(fb)
                            if any(
                                key not in a
                                or key not in b
                                or not _uv_close(a[key][layer].uv, b[key][layer].uv, uv_scale)
                                for key in edge
                            ):
                                raise ValueError("concave UV repair would split a continuous UV edge")
                        # Refresh previously captured cap loops after synchronization.
                        for face in group:
                            values = {
                                layer.name: {
                                    coord_key(loop.vert.co): loop[layer].uv.copy() for loop in face.loops
                                }
                                for layer in bm.loops.layers.uv.values()
                            }
                            uv_restore.append((face, values, context))
                    if seam_edges:
                        edges = {e for side in op["faces"] for e in side.edges}
                        spokes = [e for e in edges if (e.verts[0] in old) != (e.verts[1] in old)]
                        cap_to_origin = {
                            next(v for v in e.verts if v not in old): next(
                                v for v in e.verts if v in old
                            )
                            for e in spokes
                        }

                        def seam_cap_loops(face):
                            values = {}
                            for loop in face.loops:
                                original = cap_to_origin.get(loop.vert, loop.vert)
                                key = original_vertex_keys.get(original)
                                if key is not None:
                                    values[key] = loop
                            return values

                        for fa, fb, edge, name, uv_scale, original_gaps in seam_edges:
                            layer = bm.loops.layers.uv[name]
                            a, b = seam_cap_loops(fa), seam_cap_loops(fb)
                            if any(key not in a or key not in b for key in edge):
                                # A wide patch with interior vertices cannot use
                                # the one-to-one rim mapping of a single row.
                                if len(group) > 12 and caps and len(caps) > len(old):
                                    raise ValueError(_patch_uv_error(
                                        source_mesh, group, owner_layer, name
                                    ))
                                raise ValueError("UV seam correspondence unavailable")
                            collapsed = any(
                                original_gaps[key] > 0
                                and math.dist(a[key][layer].uv, b[key][layer].uv)
                                <= original_gaps[key] * 1e-6
                                for key in edge
                            )
                            if collapsed and seam_projectable:
                                if source_tri_cache is None:
                                    source_mesh.calc_loop_triangles()
                                    if len(source_mesh.loop_triangles) > 2500000:
                                        raise ValueError("UV seam projection work budget exceeded")
                                    source_tri_cache = {}
                                    for tri in source_mesh.loop_triangles:
                                        source_tri_cache.setdefault(tri.polygon_index, []).append(tri)
                                changed = set()
                                for key in edge:
                                    if (
                                        original_gaps[key] <= 0
                                        or math.dist(a[key][layer].uv, b[key][layer].uv)
                                        > original_gaps[key] * 1e-6
                                    ):
                                        continue
                                    graph = {face: set() for face in group}
                                    for ca, cb, ce, cn, cs in continuous_edges:
                                        if cn == name and key in ce:
                                            graph[ca].add(cb)
                                            graph[cb].add(ca)
                                    components = []
                                    for root in (fa, fb):
                                        comp = {root}
                                        stack = [root]
                                        while stack:
                                            for other in graph[stack.pop()]:
                                                if other not in comp:
                                                    comp.add(other)
                                                    stack.append(other)
                                        components.append(comp)
                                    if components[0] & components[1]:
                                        raise ValueError("UV seam correspondence unavailable")
                                    for comp in components:
                                        loops = {face: seam_cap_loops(face).get(key) for face in comp}
                                        if any(loop is None for loop in loops.values()):
                                            raise ValueError("UV seam correspondence unavailable")
                                        concave = [
                                            loops[face][layer].uv.copy()
                                            for face in comp
                                            if face in concave_specs and name in concave_specs[face]
                                        ]
                                        if concave:
                                            target = concave[0]
                                            if any(
                                                not _uv_close(target, v, uv_scale) for v in concave[1:]
                                            ):
                                                raise ValueError(
                                                    "UV seam collapse touches concave UV repair"
                                                )
                                        else:
                                            projected = []
                                            for face in comp:
                                                face_id = face[owner_layer] - 1
                                                projected.append(
                                                    _project_source_uv(
                                                        source_mesh,
                                                        face_id,
                                                        name,
                                                        loops[face].vert.co,
                                                        source_tri_cache.get(face_id, ()),
                                                    )
                                                )
                                            target = projected[0]
                                            if any(
                                                not _uv_close(target, v, uv_scale) for v in projected[1:]
                                            ):
                                                raise ValueError("UV seam correspondence unavailable")
                                        for face, loop in loops.items():
                                            loop[layer].uv = target
                                            changed.add(face)
                                for face in changed:
                                    values = {
                                        l.name: {
                                            coord_key(loop.vert.co): loop[l].uv.copy()
                                            for loop in face.loops
                                        }
                                        for l in bm.loops.layers.uv.values()
                                    }
                                    uv_restore.append((face, values, context))
                            if any(
                                original_gaps[key] > 0
                                and math.dist(a[key][layer].uv, b[key][layer].uv)
                                <= original_gaps[key] * 1e-6
                                for key in edge
                            ):
                                raise ValueError("UV seam collapsed during inset")
                    # A later component projection can touch an earlier seam.
                    # Check the complete set after every projection is finished.
                    if seam_edges:
                        for fa, fb, edge, name, uv_scale, original_gaps in seam_edges:
                            layer = bm.loops.layers.uv[name]
                            a, b = seam_cap_loops(fa), seam_cap_loops(fb)
                            for key in edge:
                                if key not in a or key not in b:
                                    raise ValueError("UV seam correspondence unavailable")
                                if (len(group) == 2 and original_gaps[key] == 0
                                        and tuple(a[key][layer].uv) != tuple(b[key][layer].uv)):
                                    raise ValueError(
                                        f"UV 层 {name} 的接缝端点会分离，请改选单面或先将接缝延伸至另一端"
                                    )
                                if (
                                    original_gaps[key] > 0
                                    and math.dist(a[key][layer].uv, b[key][layer].uv)
                                    <= original_gaps[key] * 1e-6
                                ):
                                    raise ValueError("UV seam collapsed during inset")
                    if seam_edges and continuous_edges:
                        for fa, fb, edge, name, uv_scale in continuous_edges:
                            layer = bm.loops.layers.uv[name]
                            a, b = seam_cap_loops(fa), seam_cap_loops(fb)
                            if any(
                                key not in a
                                or key not in b
                                or not _uv_close(a[key][layer].uv, b[key][layer].uv, uv_scale)
                                for key in edge
                            ):
                                raise ValueError("concave UV repair would split a continuous UV edge")
                    for side in op["faces"]:
                        seq = list(side.verts)
                        i = next(
                            (
                                i
                                for i in range(len(seq))
                                if seq[i] in old and seq[(i + 1) % len(seq)] in old
                            ),
                            None,
                        )
                        if i is None:
                            raise ValueError("cannot identify UV boundary")
                        boundary = tuple(
                            sorted((coord_key(seq[i].co), coord_key(seq[(i + 1) % len(seq)].co)))
                        )
                        match = [entry for entry in sources if boundary in entry[1]]
                        if len(match) != 1:
                            raise ValueError("ambiguous source UV boundary")
                        parent, _, source_uv, _ = match[0]
                        cap_uv = {
                            layer.name: {loop.vert: loop[layer].uv.copy() for loop in parent.loops}
                            for layer in bm.loops.layers.uv.values()
                        }
                        for loop in side.loops:
                            for layer in bm.loops.layers.uv.values():
                                if loop.vert in old:
                                    loop[layer].uv = source_uv[layer.name][coord_key(loop.vert.co)]
                                else:
                                    loop[layer].uv = cap_uv[layer.name][loop.vert]
                    if marked_rim:
                        _retain_marked_rim(bm, op["faces"], old, marked_rim, coord_key, seam_paths, contacts, interior_marks)
                    if seam_paths and not subdivisions:
                        for edge in {e for side in op["faces"] for e in side.edges}:
                            if (edge.verts[0] in old) == (edge.verts[1] in old):
                                continue
                            origin = next(v for v in edge.verts if v in old)
                            if coord_key(origin.co) in seam_paths:
                                edge.seam = True
                    if subdivisions:
                        side_edges = {edge for side in op["faces"] for edge in side.edges}
                        spokes = [
                            edge
                            for edge in side_edges
                            if (edge.verts[0] in old) != (edge.verts[1] in old)
                        ]
                        # Stable geometry order across independent Blender processes.
                        spokes.sort(
                            key=lambda edge: (
                                coord_key(next(v for v in edge.verts if v in old).co),
                                coord_key(next(v for v in edge.verts if v not in old).co),
                            )
                        )
                        rings = {}
                        for edge in spokes:
                            origin = next(v for v in edge.verts if v in old)
                            cap = next(v for v in edge.verts if v not in old)
                            start = origin.co.copy()
                            delta = cap.co - start
                            if caps is None:
                                height = normal * delta.dot(normal)
                            else:
                                key = coord_key(start)
                                ns = normals.get(key)
                                if not ns:
                                    raise ValueError("cannot identify original region vertex")
                                direction = np.linalg.lstsq(
                                    np.array(ns, dtype=float), np.ones(len(ns)), rcond=None
                                )[0]
                                height = Vector(direction.tolist()) * depth
                            planar = delta - height
                            ring = [origin]
                            for k in range(1, subdivisions + 1):
                                samples = {
                                    1: [0.70710678118655],
                                    2: [0.4890416764108675, 0.872260418896],
                                    3: [0.36809470956187, 0.70710678118655, 0.92978830106243],
                                    4: [
                                        0.29381193771159,
                                        0.58110858111492,
                                        0.81382603605107,
                                        0.95586324610697,
                                    ],
                                }
                                theta = math.asin(samples[subdivisions][k - 1])
                                ring.append(
                                    bm.verts.new(
                                        start + planar * (1 - math.cos(theta)) + height * math.sin(theta)
                                    )
                                )
                            ring.append(cap)
                            rings[origin] = ring
                        for side in op["faces"]:
                            seq = list(side.verts)
                            i = next(
                                (
                                    i
                                    for i in range(len(seq))
                                    if seq[i] in old and seq[(i + 1) % len(seq)] in old
                                ),
                                None,
                            )
                            if i is None:
                                raise ValueError("cannot identify directed boundary")
                            a, b = seq[i], seq[(i + 1) % len(seq)]
                            uv_maps = {
                                layer: {loop.vert: loop[layer].uv.copy() for loop in side.loops}
                                for layer in bm.loops.layers.uv.values()
                            }
                            boundary = tuple(sorted((coord_key(a.co), coord_key(b.co))))
                            match = [item for item in sources if boundary in item[1]]
                            if len(match) != 1:
                                raise ValueError("ambiguous source UV boundary")
                            uv_parent = match[0][0]
                            for k in range(subdivisions + 1):
                                newface = bm.faces.new(
                                    (rings[a][k], rings[b][k], rings[b][k + 1], rings[a][k + 1])
                                )
                                newface.material_index = side.material_index
                                newface.smooth = side.smooth
                                for layer_kind in (
                                    "bool",
                                    "int",
                                    "float",
                                    "float_vector",
                                    "color",
                                    "float_color",
                                    "string",
                                ):
                                    layers = getattr(bm.faces.layers, layer_kind, None)
                                    if layers is not None:
                                        for layer in layers.values():
                                            value = side[layer]
                                            newface[layer] = (
                                                value.copy() if hasattr(value, "copy") else value
                                            )
                                for loop in newface.loops:
                                    loop.copy_from_face_interp(side)
                                    for layer, uv in uv_maps.items():
                                        for origin in (a, b):
                                            if loop.vert in rings[origin]:
                                                j = rings[origin].index(loop.vert)
                                                t = j / (subdivisions + 1)
                                                if native_uv and 0 < j < subdivisions + 1:
                                                    value = native_samples.get(
                                                        (uv_parent, coord_key(origin.co), layer.name, j)
                                                    )
                                                    if value is None:
                                                        raise ValueError(
                                                            "native UV sample correspondence unavailable"
                                                        )
                                                    loop[layer].uv = value
                                                else:
                                                    loop[layer].uv = uv[origin].lerp(
                                                        uv[rings[origin][-1]], t
                                                    )
                                                break
                                layer_values = {}
                                for layer in bm.loops.layers.uv.values():
                                    uv_by_position = {}
                                    uv_scale = _uv_span(loop[layer].uv for loop in newface.loops)
                                    for loop in newface.loops:
                                        key = coord_key(loop.vert.co)
                                        value = loop[layer].uv.copy()
                                        if key in uv_by_position and not _uv_close(
                                            uv_by_position[key], value, uv_scale
                                        ):
                                            raise ValueError(
                                                "ambiguous UV at coincident generated vertices"
                                            )
                                        uv_by_position[key] = value
                                    layer_values[layer.name] = uv_by_position
                                uv_restore.append((newface, layer_values, context))
                            replaced_side_edges.update(e for e in side.edges if e not in source_edges)
                            bm.faces.remove(side)
                        if seam_paths:
                            for origin, chain in rings.items():
                                if coord_key(origin.co) in seam_paths:
                                    for u, v in zip(chain, chain[1:]):
                                        bm.edges.get((u, v)).seam = True
            # Side subdivision replaces the original bridge spans with shorter edges.
            # Discard a superseded span only after all side faces have been rebuilt.
            for edge in replaced_side_edges:
                if edge.is_valid and edge.is_wire:
                    bm.edges.remove(edge)
            for face, layer_values, context in uv_restore:
                if not face.is_valid:
                    raise ValueError("UV face changed during subsequent operations")
                for layer in bm.loops.layers.uv.values():
                    for loop in face.loops:
                        loop[layer].uv = layer_values[layer.name][_coord_key(loop.vert.co, context)]
            if reject_degenerate and any(
                face.calc_area() <= _area_tolerance(face.verts) for face in bm.faces
            ):
                raise ValueError("output contains degenerate faces")
            bm.to_mesh(mesh)
        finally:
            bm.free()
        mesh.update()
        if owner_layer is not None:
            owner_attr = mesh.attributes.get(owner_name)
            if (owner_attr is None or owner_attr.domain != "FACE"
                    or owner_attr.data_type != "INT" or owner_name in occupied):
                raise ValueError("concave UV ownership attribute unavailable")
            # The repair is accepted only when every output UV triangle has the
            # same nonzero orientation as the original source UV triangles.
            mesh.calc_loop_triangles()
            # Preserve the old path for already-valid UVs. On an orientation
            # failure only, attempt bounded joint repair; all old checks below
            # and overlap validation remain mandatory.
            needs_repair = False
            for tri in mesh.loop_triangles:
                spec = orientation_by_owner.get(owner_attr.data[tri.polygon_index].value)
                if spec is None:
                    continue
                for name, (_, orientation, uvspan) in spec.items():
                    layer = mesh.uv_layers[name]
                    a, b, c = [layer.data[i].uv for i in tri.loops]
                    signed = orientation * ((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x))
                    if signed <= uvspan * uvspan * 1e-12:
                        needs_repair = True
            if needs_repair and allow_joint:
                from .untangle import try_repair

                if not try_repair(source_mesh, mesh, owner_name, selected):
                    raise ValueError("concave UV repair did not preserve triangle orientation")
            for tri in mesh.loop_triangles:
                spec = orientation_by_owner.get(owner_attr.data[tri.polygon_index].value)
                if spec is None:
                    continue
                for name, (_, orientation, uvspan) in spec.items():
                    layer = mesh.uv_layers[name]
                    a, b, c = [layer.data[i].uv for i in tri.loops]
                    signed = orientation * ((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x))
                    if signed <= uvspan * uvspan * 1e-12:
                        raise ValueError("concave UV repair did not preserve triangle orientation")
            validate_uv_overlap(source_mesh, mesh, owner_name, uv_overlap_tasks)
            mesh.attributes.remove(owner_attr)
        return mesh
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise


def make_polygon_mesh(
    source_mesh,
    offset=0.2,
    depth=10.0,
    mask_name=None,
    limit=True,
    subdivisions=0,
    reject_degenerate=False,
    reject_concave_uv=True,
    native_uv=False,
):
    factors = (1.0, 0.75, 0.5, 0.25) if reject_concave_uv and not native_uv else (1.0,)
    last = None
    for factor in factors:
        try:
            return _make_polygon_mesh_once(
                source_mesh,
                offset,
                depth,
                mask_name,
                limit,
                subdivisions,
                reject_degenerate,
                reject_concave_uv,
                native_uv,
                factor,
            )
        except ValueError as exc:
            if str(exc) != "concave UV repair did not preserve triangle orientation":
                raise
            last = exc
    # A bounded retry blends the validated concave cap with its continuously
    # connected neighbours.  Preserve every normal orientation, seam and overlap
    # check; use only after the original fixed factors have all failed.
    if reject_concave_uv and not native_uv and len(source_mesh.polygons) <= 6400:
        for factor in (1.0, 0.75):
            for blend in (0.9, 0.97, 0.85, 0.75, 0.5, 0.25):
                try:
                    return _make_polygon_mesh_once(
                        source_mesh,
                        offset,
                        depth,
                        mask_name,
                        limit,
                        subdivisions,
                        reject_degenerate,
                        reject_concave_uv,
                        native_uv,
                        factor,
                        None,
                        blend,
                    )
                except ValueError as exc:
                    if str(exc) not in (
                        "concave UV repair did not preserve triangle orientation",
                        "UV repair introduced triangle overlap",
                    ):
                        raise
                    last = exc
    # The face-specific search is deliberately limited to five selected faces
    # and 24 attempts; every result passes the same safety checks.
    if reject_concave_uv and not native_uv:
        bm = bmesh.new()
        try:
            bm.from_mesh(source_mesh)
            bm.faces.ensure_lookup_table()
            selected = None
            if mask_name is not None:
                mask = source_mesh.attributes.get(mask_name)
                if mask is not None and mask.domain == "FACE" and mask.data_type == "BOOLEAN":
                    selected = [v.value for v in mask.data]
            ids = [
                face.index + 1
                for face in bm.faces
                if (selected is None or selected[face.index])
                and any(_uv_is_concave(face, layer) for layer in bm.loops.layers.uv.values())
            ]
        finally:
            bm.free()
        if 2 <= len(ids) <= 5:
            import itertools

            tries = 0
            for values in itertools.product((1.0, 0.5, 0.25), repeat=len(ids)):
                if len(set(values)) == 1:
                    continue
                tries += 1
                try:
                    return _make_polygon_mesh_once(
                        source_mesh,
                        offset,
                        depth,
                        mask_name,
                        limit,
                        subdivisions,
                        reject_degenerate,
                        reject_concave_uv,
                        native_uv,
                        1.0,
                        dict(zip(ids, values)),
                    )
                except ValueError as exc:
                    if str(exc) != "concave UV repair did not preserve triangle orientation":
                        raise
                    last = exc
                if tries >= 24:
                    break
    # Keep every previously accepted factor/retry result unchanged. Only after
    # their failure, attempt a bounded joint repair with the original checks.
    if reject_concave_uv and not native_uv and len(source_mesh.polygons) <= 128:
        try:
            return _make_polygon_mesh_once(
                source_mesh,
                offset,
                depth,
                mask_name,
                limit,
                subdivisions,
                reject_degenerate,
                reject_concave_uv,
                native_uv,
                1.0,
                None,
                1.0,
                True,
            )
        except ValueError as exc:
            if str(exc) not in (
                "concave UV repair did not preserve triangle orientation",
                "UV repair introduced triangle overlap",
            ):
                raise
            last = exc
    raise last

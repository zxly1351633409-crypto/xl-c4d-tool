"""Bounded screening for non-adjacent triangle intersections, including coplanar.

Shared-edge coplanar coverage is checked; boundary-touching disconnected surfaces
are reported. This finite-precision screen does not prove absence of all
self-intersections, especially where triangles share vertices.
"""

from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _coplanar_intersect(a, b):
    va = [Vector(p) for p in a]
    vb = [Vector(p) for p in b]
    na = (va[1] - va[0]).cross(va[2] - va[0])
    nb = (vb[1] - vb[0]).cross(vb[2] - vb[0])
    la = na.length
    lb = nb.length
    scales = [max((t[(i + 1) % 3] - t[i]).length for i in range(3)) for t in (va, vb)]
    scale = max(scales)
    if min(scales) < 1e-30 or la < scales[0] ** 2 * 1e-12 or lb < scales[1] ** 2 * 1e-12:
        return False
    eps = 1e-7 * min(scales)
    if na.cross(nb).length > la * lb * 1e-7:
        return False
    if any(abs((v - va[0]).dot(na)) / la > eps for v in vb):
        return False
    axis = max(range(3), key=lambda i: abs(na[i]))
    dims = [i for i in range(3) if i != axis]
    aa = [(v[dims[0]], v[dims[1]]) for v in va]
    bb = [(v[dims[0]], v[dims[1]]) for v in vb]

    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    tol = eps * scale

    def onseg(p, q, r):
        return (
            min(p[0], q[0]) - eps <= r[0] <= max(p[0], q[0]) + eps
            and min(p[1], q[1]) - eps <= r[1] <= max(p[1], q[1]) + eps
        )

    def intersects(p, q, r, s):
        a1 = orient(p, q, r)
        a2 = orient(p, q, s)
        b1 = orient(r, s, p)
        b2 = orient(r, s, q)
        if ((a1 > tol and a2 < -tol) or (a1 < -tol and a2 > tol)) and (
            (b1 > tol and b2 < -tol) or (b1 < -tol and b2 > tol)
        ):
            return True
        return any(
            abs(d) <= tol and onseg(x, y, z)
            for d, x, y, z in ((a1, p, q, r), (a2, p, q, s), (b1, r, s, p), (b2, r, s, q))
        )

    for i in range(3):
        for j in range(3):
            if intersects(aa[i], aa[(i + 1) % 3], bb[j], bb[(j + 1) % 3]):
                return True

    def inside(p, t):
        signs = [orient(t[i], t[(i + 1) % 3], p) for i in range(3)]
        return all(x >= -tol for x in signs) or all(x <= tol for x in signs)

    return inside(aa[0], bb) or inside(bb[0], aa)


def _shared_edge_coplanar_overlap(coords, a, b):
    from fractions import Fraction

    common = set(a) & set(b)
    if len(common) != 2:
        return False

    def sub(p, q):
        return tuple(p[i] - q[i] for i in range(3))

    def cross(p, q):
        return (p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0])

    def dot(p, q):
        return sum(p[i] * q[i] for i in range(3))

    edge = list(common)
    ids = (
        edge[0],
        edge[1],
        next(i for i in a if i not in common),
        next(i for i in b if i not in common),
    )
    p, q, x, y = [tuple(float(v) for v in coords[i]) for i in ids]
    direction = sub(q, p)
    n1 = cross(direction, sub(x, p))
    n2 = cross(direction, sub(y, p))
    l1 = dot(n1, n1)
    l2 = dot(n2, n2)
    if min(l1, l2) == 0:
        raise ValueError("shared-edge triangle degenerate during intersection screening")
    n_cross = cross(n1, n2)
    if dot(n_cross, n_cross) > l1 * l2 * 1e-24:
        return False
    # Only near-coplanar pairs use exact rational arithmetic on the original
    # float coordinates; normalization must not invent a plane difference.
    p, q, x, y = [tuple(Fraction.from_float(float(v)) for v in coords[i]) for i in ids]
    direction = sub(q, p)
    n1 = cross(direction, sub(x, p))
    n2 = cross(direction, sub(y, p))
    return all(v == 0 for v in cross(n1, n2)) and dot(n1, n2) > 0


def _boundary_segments_intersect(p0, p1, q0, q1):
    # Use Python double precision after local translation. Blender's Vector
    # stores floats; converting a mixed-scale segment pair to it too early
    # can make a small genuine gap look like a crossing.
    points = (p0, p1, q0, q1)
    extent = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
    if extent < 1e-30:
        return True
    origin = p0
    p, q, r, t = [tuple((float(v[i]) - float(origin[i])) / extent for i in range(3)) for v in points]

    def sub(a, b):
        return tuple(a[i] - b[i] for i in range(3))

    def dot(a, b):
        return sum(a[i] * b[i] for i in range(3))

    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    u = sub(q, p)
    v = sub(t, r)
    w = sub(p, r)
    a = dot(u, u)
    b = dot(u, v)
    c = dot(v, v)
    d = dot(u, w)
    e = dot(v, w)
    if min(a, c) < 1e-28:
        return True
    uv = cross(u, v)
    den = dot(uv, uv)
    tol = 1e-10
    if den <= a * c * 1e-24:
        wu = cross(w, u)
        if dot(wu, wu) ** 0.5 / (a**0.5) > tol:
            return False
        lo, hi = sorted((dot(sub(r, p), u) / a, dot(sub(t, p), u) / a))
        param_tol = tol / (a**0.5)
        return hi >= -param_tol and lo <= 1 + param_tol
    x = (b * e - c * d) / den
    y = (a * e - b * d) / den
    if not (-tol <= x <= 1 + tol and -tol <= y <= 1 + tol):
        return False
    delta = tuple(p[i] + u[i] * x - r[i] - v[i] * y for i in range(3))
    return dot(delta, delta) ** 0.5 <= tol


def _shared_vertex_interior_crossing(coords, ta, tb):
    # Exact sign tests on original stored floats distinguish a common point
    # from a nonzero shared segment and from coplanar positive-area overlap.
    from fractions import Fraction

    common = set(ta) & set(tb)
    if len(common) != 1:
        return False
    aid = next(iter(common))
    ids = set(ta) | set(tb)
    raw = {i: tuple(float(v) for v in coords[i]) for i in ids}
    origin_f = raw[aid]
    # An exactly axis-aligned common plane is common in large meshes. Use
    # floating orientation only with a conservative error bound; resolve
    # uncertain signs on the original float inputs with exact rationals.
    for normal_axis in (0, 1, 2):
        if not all(raw[i][normal_axis] == origin_f[normal_axis] for i in ids):
            continue
        dims = [i for i in range(3) if i != normal_axis]
        magnitude = max([abs(raw[i][k]) for i in ids for k in dims] + [1e-300])
        bound = magnitude * magnitude * 1e-14

        def orient(i, j):
            a, b = raw[i], raw[j]
            x1 = a[dims[0]] - origin_f[dims[0]]
            y1 = a[dims[1]] - origin_f[dims[1]]
            x2 = b[dims[0]] - origin_f[dims[0]]
            y2 = b[dims[1]] - origin_f[dims[1]]
            value = x1 * y2 - y1 * x2
            if abs(value) > bound:
                return 1 if value > 0 else -1
            ox, oy = (Fraction.from_float(origin_f[k]) for k in dims)
            ax, ay = (Fraction.from_float(a[k]) for k in dims)
            bx, by = (Fraction.from_float(b[k]) for k in dims)
            exact_value = (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)
            return (exact_value > 0) - (exact_value < 0)

        av = [i for i in ta if i != aid]
        bv = [i for i in tb if i != aid]
        if orient(av[0], av[1]) == 0 or orient(bv[0], bv[1]) == 0:
            raise ValueError("shared-vertex triangle degenerate during intersection screening")
        for own, other in ((av, bv), (bv, av)):
            for i in (0, 1):
                side = orient(own[i], own[1 - i])
                other_sides = [orient(own[i], v) for v in other]
                if side > 0 and all(v <= 0 for v in other_sides):
                    return False
                if side < 0 and all(v >= 0 for v in other_sides):
                    return False
        return True
    exact = {i: tuple(Fraction.from_float(float(v)) for v in raw[i]) for i in ids}
    origin = exact[aid]

    def sub(p, q):
        return tuple(p[i] - q[i] for i in range(3))

    def cross(p, q):
        return (p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0])

    def dot(p, q):
        return sum(p[i] * q[i] for i in range(3))

    aa = [sub(exact[i], origin) for i in ta if i not in common]
    bb = [sub(exact[i], origin) for i in tb if i not in common]
    n1 = cross(*aa)
    n2 = cross(*bb)
    if all(v == 0 for v in n1) or all(v == 0 for v in n2):
        raise ValueError("shared-vertex triangle degenerate during intersection screening")
    direction = cross(n1, n2)
    if all(v == 0 for v in direction):
        # At a common vertex, positive-area overlap exists iff the two open
        # triangle cones overlap. Exact half-plane tests avoid clipping polygons.
        axis = max(range(3), key=lambda i: abs(n1[i]))
        dims = [i for i in range(3) if i != axis]
        av = [(v[dims[0]], v[dims[1]]) for v in aa]
        bv = [(v[dims[0]], v[dims[1]]) for v in bb]

        def cross2(a, b):
            return a[0] * b[1] - a[1] * b[0]

        for own, other in ((av, bv), (bv, av)):
            for i in (0, 1):
                ray = own[i]
                side = cross2(ray, own[1 - i])
                other_sides = [cross2(ray, v) for v in other]
                if side > 0 and all(v <= 0 for v in other_sides):
                    return False
                if side < 0 and all(v >= 0 for v in other_sides):
                    return False
        return True

    def coefficients(edges, normal):
        return (dot(cross(direction, edges[1]), normal), dot(cross(edges[0], direction), normal))

    coeff = coefficients(aa, n1) + coefficients(bb, n2)
    return all(v >= 0 for v in coeff) or all(v <= 0 for v in coeff)


def _strict_plane_separated(coords, ta, tb):
    # A triangle strictly on one side of the other's plane cannot intersect.
    # Use exact float rationals only for uncertain, nonzero same-sign results.
    from fractions import Fraction

    def sub(p, q):
        return tuple(p[i] - q[i] for i in range(3))

    def cross(p, q):
        return (p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0])

    def dot(p, q):
        return sum(p[i] * q[i] for i in range(3))

    a, b, c = [tuple(float(v) for v in coords[i]) for i in ta]
    other = [tuple(float(v) for v in coords[i]) for i in tb]
    e1, e2 = sub(b, a), sub(c, a)
    normal = cross(e1, e2)
    dist = [dot(normal, sub(q, a)) for q in other]
    if not (all(x > 0 for x in dist) or all(x < 0 for x in dist)):
        return False
    scale = max([abs(v) for e in (e1, e2) + tuple(sub(q, a) for q in other) for v in e] + [1e-300])
    if min(abs(v) for v in dist) > scale * scale * scale * 1e-14:
        return True
    a, b, c = [tuple(Fraction.from_float(float(v)) for v in coords[i]) for i in ta]
    other = [tuple(Fraction.from_float(float(v)) for v in coords[i]) for i in tb]
    normal = cross(sub(b, a), sub(c, a))
    dist = [dot(normal, sub(q, a)) for q in other]
    return all(x > 0 for x in dist) or all(x < 0 for x in dist)


def _projection_strict_separated(coords, ta, tb):
    # Separation in any coordinate projection proves 3D separation. For a
    # near-zero gap, certify the separating axis on the original float values.
    from fractions import Fraction

    pa = [tuple(float(x) for x in coords[i]) for i in ta]
    pb = [tuple(float(x) for x in coords[i]) for i in tb]
    origin = pa[0]
    scale = max([abs(p[k] - origin[k]) for p in pa + pb for k in range(3)] + [1e-300])
    for d0, d1 in ((0, 1), (0, 2), (1, 2)):
        for tri in (pa, pb):
            for j in range(3):
                edge = (tri[(j + 1) % 3][d0] - tri[j][d0], tri[(j + 1) % 3][d1] - tri[j][d1])
                axis = (edge[1], -edge[0])
                if axis == (0, 0):
                    continue
                aa = [(p[d0] - origin[d0]) * axis[0] + (p[d1] - origin[d1]) * axis[1] for p in pa]
                bb = [(p[d0] - origin[d0]) * axis[0] + (p[d1] - origin[d1]) * axis[1] for p in pb]
                gap = max(min(bb) - max(aa), min(aa) - max(bb))
                if gap <= 0:
                    continue
                if gap > scale * scale * 1e-14:
                    return True
                fa = [[Fraction.from_float(v) for v in pt] for pt in pa]
                fb = [[Fraction.from_float(v) for v in pt] for pt in pb]
                ft = fa if tri is pa else fb
                fo = fa[0]
                fe = (ft[(j + 1) % 3][d0] - ft[j][d0], ft[(j + 1) % 3][d1] - ft[j][d1])
                fn = (fe[1], -fe[0])
                a = [(pt[d0] - fo[d0]) * fn[0] + (pt[d1] - fo[d1]) * fn[1] for pt in fa]
                b = [(pt[d0] - fo[d0]) * fn[0] + (pt[d1] - fo[d1]) * fn[1] for pt in fb]
                if max(a) < min(b) or max(b) < min(a):
                    return True
    return False


def find_nonadjacent_intersections(
    mesh,
    max_triangles=20000,
    max_candidates=250000,
    max_sweep_checks=2000000,
    max_polygon_checks=250000,
    stop_after_first=False,
):
    mesh.calc_loop_triangles()
    triangles = list(mesh.loop_triangles)
    if len(triangles) > max_triangles:
        raise ValueError("网格过大，未进行自交筛查")
    raw = [v.co[:] for v in mesh.vertices]
    hits = set()
    polygon_checks = 0
    for poly in mesh.polygons:
        loop = list(poly.vertices)
        n = len(loop)
        for i in range(n):
            for j in range(i + 1, n):
                if j == i + 1 or (i == 0 and j == n - 1):
                    continue
                polygon_checks += 1
                if polygon_checks > max_polygon_checks:
                    raise ValueError("多边形边界筛查超出计算上限")
                if _boundary_segments_intersect(
                    raw[loop[i]], raw[loop[(i + 1) % n]], raw[loop[j]], raw[loop[(j + 1) % n]]
                ):
                    hits.add((poly.index, poly.index))
                    if stop_after_first:
                        return sorted(hits)
    if not triangles:
        return sorted(hits)
    lower = [min(v[i] for v in raw) for i in range(3)]
    upper = [max(v[i] for v in raw) for i in range(3)]
    span = max(upper[i] - lower[i] for i in range(3))
    if span < 1e-30:
        raise ValueError("网格尺寸过小，未进行自交筛查")
    center = [(lower[i] + upper[i]) * 0.5 for i in range(3)]
    coords = [tuple((v[i] - center[i]) / span for i in range(3)) for v in raw]
    tri = [tuple(t.vertices) for t in triangles]
    polygon_loops = [tuple(poly.vertices) for poly in mesh.polygons]
    polygon_verts = [set(loop) for loop in polygon_loops]
    adjacency_cache = {}

    def coplanar_adjacent_disjoint(pa, pb):
        key = tuple(sorted((pa, pb)))
        if key in adjacency_cache:
            return adjacency_cache[key]
        common = polygon_verts[pa] & polygon_verts[pb]

        def edges(loop):
            return {frozenset((loop[i], loop[(i + 1) % len(loop)])) for i in range(len(loop))}

        shared_edges = edges(polygon_loops[pa]) & edges(polygon_loops[pb])
        if len(common) != 2 or len(shared_edges) != 1:
            adjacency_cache[key] = False
            return False
        e = list(next(iter(shared_edges)))
        p, q = Vector(raw[e[0]]), Vector(raw[e[1]])
        va = [Vector(raw[i]) for i in polygon_loops[pa] if i not in common]
        vb = [Vector(raw[i]) for i in polygon_loops[pb] if i not in common]
        if not va or not vb:
            adjacency_cache[key] = False
            return False
        direction = q - p
        normal = direction.cross(va[0] - p)
        scale = max([direction.length] + [(v - p).length for v in va + vb])
        if scale < 1e-30 or normal.length < scale * scale * 1e-12:
            adjacency_cache[key] = False
            return False
        if any(abs((v - p).dot(normal)) / normal.length > scale * 1e-7 for v in va + vb):
            adjacency_cache[key] = False
            return False
        sa = [direction.cross(v - p).dot(normal) for v in va]
        sb = [direction.cross(v - p).dot(normal) for v in vb]
        tol = 0.0
        disjoint = (all(x >= -tol for x in sa) and all(x <= tol for x in sb)) or (
            all(x <= tol for x in sa) and all(x >= -tol for x in sb)
        )
        adjacency_cache[key] = disjoint
        return disjoint

    def shared(a, b):
        return len(set(tri[a]) & set(tri[b]))

    def eligible(a, b):
        pa, pb = triangles[a].polygon_index, triangles[b].polygon_index
        if pa == pb:
            return False
        if len(polygon_verts[pa] & polygon_verts[pb]) >= 2 and coplanar_adjacent_disjoint(pa, pb):
            return False
        return shared(a, b) <= 2

    def extent(t):
        return max(max(raw[v][k] for v in t) - min(raw[v][k] for v in t) for k in range(3))

    extents = [extent(t) for t in tri]

    def local_pair(a, b):
        small = a if extents[a] <= extents[b] else b
        anchor = raw[tri[small][0]]
        ids = set(tri[a]) | set(tri[b])
        localspan = max(max(raw[v][k] for v in ids) - min(raw[v][k] for v in ids) for k in range(3))
        if localspan < 1e-30:
            raise ValueError("三角面尺寸过小，未进行自交筛查")
        return {v: tuple((raw[v][k] - anchor[k]) / localspan for k in range(3)) for v in ids}

    def shrunk_points(points):
        pts = [Vector(p) for p in points]
        center = sum(pts, Vector()) / 3
        return [tuple(v.lerp(center, 1e-6)) for v in pts]

    def local_crosses(a, b, lookup):
        av = [lookup[v] for v in tri[a]]
        bv = [lookup[v] for v in tri[b]]
        if shared(a, b) == 1:
            verdict = _shared_vertex_interior_crossing(raw, tri[a], tri[b])
            if verdict is not None:
                return verdict
            av = shrunk_points(av)
            bv = shrunk_points(bv)
        if _coplanar_intersect(av, bv):
            return True
        tree = BVHTree.FromPolygons(av + bv, [(0, 1, 2), (3, 4, 5)], all_triangles=True, epsilon=0.0)
        return any(x != y for x, y in tree.overlap(tree))

    def add(a, b):
        hits.add(tuple(sorted((triangles[a].polygon_index, triangles[b].polygon_index))))

    bounds = []
    for i, t in enumerate(tri):
        points = [coords[v] for v in t]
        lo = [min(p[k] for p in points) for k in range(3)]
        hi = [max(p[k] for p in points) for k in range(3)]
        bounds.append((lo[0], hi[0], lo, hi, i))
    # Y/Z binning retains the original 1e-7 broad-phase tolerance and
    # deduplicates pairs before exact triangle tests.
    checks = 0
    sweeps = 0
    seen = set()
    axis = max((1, 2), key=lambda k: max(x[3][k] for x in bounds) - min(x[2][k] for x in bounds))
    low = min(x[2][axis] for x in bounds) - 1e-7
    high = max(x[3][axis] for x in bounds) + 1e-7
    height = high - low
    bins_count = min(256, max(1, int(len(bounds) ** 0.5)))
    bins = [[] for _ in range(bins_count)]
    entries = 0
    for item in bounds:
        first = max(0, min(bins_count - 1, int((item[2][axis] - 1e-7 - low) / height * bins_count)))
        last = max(0, min(bins_count - 1, int((item[3][axis] + 1e-7 - low) / height * bins_count)))
        entries += last - first + 1
        if entries > 1000000:
            raise ValueError("自交筛查超出粗筛计算上限")
        for bucket in range(first, last + 1):
            bins[bucket].append(item)
    for bucket in bins:
        bucket.sort(key=lambda x: x[0])
        active = []
        for xmin, xmax, lo, hi, i in bucket:
            active = [x for x in active if x[1] >= xmin - 1e-7]
            for _, _, alo, ahi, j in active:
                sweeps += 1
                if sweeps > max_sweep_checks:
                    raise ValueError("自交筛查超出粗筛计算上限")
                if any(hi[k] < alo[k] - 1e-7 or ahi[k] < lo[k] - 1e-7 for k in (1, 2)) or not eligible(
                    i, j
                ):
                    continue
                pair = (min(i, j), max(i, j))
                if pair in seen:
                    continue
                seen.add(pair)
                checks += 1
                if checks > max_candidates:
                    raise ValueError("自交筛查超出计算上限")
                lookup = local_pair(i, j)
                if shared(i, j) == 2:
                    if _shared_edge_coplanar_overlap(raw, tri[i], tri[j]):
                        add(i, j)
                        if stop_after_first:
                            return sorted(hits)
                    continue
                if shared(i, j) == 0 and (
                    _strict_plane_separated(raw, tri[i], tri[j])
                    or _strict_plane_separated(raw, tri[j], tri[i])
                    or _projection_strict_separated(raw, tri[i], tri[j])
                ):
                    continue
                av = [lookup[v] for v in tri[i]]
                bv = [lookup[v] for v in tri[j]]
                if shared(i, j) == 1:
                    verdict = _shared_vertex_interior_crossing(raw, tri[i], tri[j])
                    if verdict:
                        add(i, j)
                        if stop_after_first:
                            return sorted(hits)
                    if verdict is not None:
                        continue
                    av = shrunk_points(av)
                    bv = shrunk_points(bv)
                if _coplanar_intersect(av, bv):
                    add(i, j)
                elif min(extents[i], extents[j]) < span * 1e-4 and local_crosses(i, j, lookup):
                    add(i, j)
                if hits and stop_after_first:
                    return sorted(hits)
            active.append((xmin, xmax, lo, hi, i))
    tree = BVHTree.FromPolygons(coords, tri, all_triangles=True, epsilon=0.0)
    for a, b in tree.overlap(tree):
        if (
            a < b
            and eligible(a, b)
            and min(extents[a], extents[b]) >= span * 1e-4
            and (
                (
                    shared(a, b) == 0
                    and not (
                        _strict_plane_separated(raw, tri[a], tri[b])
                        or _strict_plane_separated(raw, tri[b], tri[a])
                        or _projection_strict_separated(raw, tri[a], tri[b])
                    )
                )
                or (shared(a, b) == 1 and local_crosses(a, b, local_pair(a, b)))
            )
        ):
            add(a, b)
            if stop_after_first:
                return sorted(hits)
    return sorted(hits)

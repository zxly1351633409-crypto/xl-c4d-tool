"""Bounded experimental UV untangling; returns False without changing mesh on failure."""

import math
import numpy as np


def seam_gaps_preserved(pairs):
    for i, (before, after) in enumerate(pairs):
        for prior_before, prior_after in pairs[:i]:
            if math.dist(after, prior_after) <= math.dist(before, prior_before) * 1e-6:
                return False
    return True


def try_repair(
    source, mesh, owner_name, selected=None, max_faces=128, max_triangles=4000, max_iterations=1600
):
    source.calc_loop_triangles()
    mesh.calc_loop_triangles()
    if (
        len(source.polygons) > max_faces
        or len(mesh.loop_triangles) > max_triangles
        or len(mesh.uv_layers) > 4
    ):
        return False
    owner = mesh.attributes.get(owner_name)
    if owner is None:
        return False
    original = {layer.name: [tuple(d.uv) for d in layer.data] for layer in mesh.uv_layers}

    def restore():
        for layer in mesh.uv_layers:
            for li, p in enumerate(original[layer.name]):
                layer.data[li].uv = p

    source_coords = {tuple(v.co) for v in source.vertices}
    triangles = list(mesh.loop_triangles)
    try:
        for layer in mesh.uv_layers:
            src = source.uv_layers.get(layer.name)
            if src is None:
                raise ValueError("missing source UV layer")
            specs = {}
            for tri in source.loop_triangles:
                pts = np.array([tuple(src.data[i].uv) for i in tri.loops])
                u = pts[1] - pts[0]
                v = pts[2] - pts[0]
                signed = float(u[0] * v[1] - u[1] * v[0])
                scale = float(np.max(np.ptp(pts, axis=0)))
                if scale < 1e-15 or abs(signed) <= scale * scale * 1e-12:
                    raise ValueError("source triangle UV degenerate")
                ident = tri.polygon_index + 1
                sgn = 1 if signed > 0 else -1
                if ident in specs and specs[ident][0] != sgn:
                    raise ValueError("source UV folded")
                if ident not in specs:
                    specs[ident] = (sgn, scale)
                else:
                    specs[ident] = (sgn, max(scale, specs[ident][1]))
            groups = {}
            coords = []
            loops = []
            point_groups = []
            for li, l in enumerate(mesh.loops):
                key = (l.vertex_index, original[layer.name][li])
                g = groups.get(key)
                if g is None:
                    g = len(coords)
                    groups[key] = g
                    coords.append(key[1])
                    loops.append([])
                loops[g].append(li)
                point_groups.append(g)
            uv = np.array(coords, dtype=np.float64)
            initial = uv.copy()
            locked = np.array(
                [tuple(mesh.vertices[k[0]].co) in source_coords for k in groups], dtype=bool
            )
            # A UV corner attached to any unselected owner remains exactly fixed.
            if selected is not None:
                for poly in mesh.polygons:
                    oi = owner.data[poly.index].value - 1
                    if oi < 0 or oi >= len(selected):
                        raise ValueError("UV owner missing")
                    if not selected[oi]:
                        for li in poly.loop_indices:
                            locked[point_groups[li]] = True
            tidx = np.array([[point_groups[li] for li in t.loops] for t in triangles])
            a, b, c = tidx[:, 0], tidx[:, 1], tidx[:, 2]
            spec = [specs.get(owner.data[t.polygon_index].value) for t in triangles]
            if any(s is None for s in spec):
                raise ValueError("UV owner missing")
            sign = np.array([s[0] for s in spec], dtype=np.float64)
            scale = np.array([s[1] for s in spec])
            # Normalize extreme UV scales before optimization, then restore
            # coordinates; ordinary scales retain the existing path exactly.
            median = float(np.median(scale))
            unit = median if median < 0.01 or median > 100 else 1.0
            if not np.isfinite(unit) or unit <= 0:
                raise ValueError("UV scale too small")
            anchor = uv[0].copy() if unit != 1.0 else np.zeros(2)
            uv = (uv - anchor) / unit
            initial = uv.copy()
            scale = scale / unit
            target = np.maximum(scale * scale * 1e-7, 1e-18)

            def areas():
                x = uv[b] - uv[a]
                y = uv[c] - uv[a]
                return sign * (x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0])

            if np.all(areas() > scale * scale * 1e-12):
                continue
            velocity = np.zeros_like(uv)
            moment = np.zeros_like(uv)
            step = min(float(np.median(scale)) * 0.0003, 0.005)
            if step <= 1e-15:
                raise ValueError("UV scale too small")
            for iteration in range(1, max_iterations + 1):
                ar = areas()
                viol = np.minimum(ar - target, 0.0)
                if np.all(ar > target * 0.1):
                    break
                A = uv[a]
                B = uv[b]
                C = uv[c]
                grad = np.zeros_like(uv)
                coef = 2 * viol * sign
                ga = np.column_stack((B[:, 1] - C[:, 1], C[:, 0] - B[:, 0]))
                gb = np.column_stack((C[:, 1] - A[:, 1], A[:, 0] - C[:, 0]))
                gc = np.column_stack((A[:, 1] - B[:, 1], B[:, 0] - A[:, 0]))
                np.add.at(grad, a, coef[:, None] * ga)
                np.add.at(grad, b, coef[:, None] * gb)
                np.add.at(grad, c, coef[:, None] * gc)
                grad += 1e-10 * (uv - initial)
                grad[locked] = 0
                moment = 0.9 * moment + 0.1 * grad
                velocity = 0.999 * velocity + 0.001 * grad * grad
                uv -= (
                    step
                    * (moment / (1 - 0.9**iteration))
                    / (np.sqrt(velocity / (1 - 0.999**iteration)) + 1e-10)
                )
                uv[locked] = initial[locked]
                if (
                    not np.all(np.isfinite(uv))
                    or np.max(np.linalg.norm(uv - initial, axis=1)) > float(np.median(scale)) * 0.05
                ):
                    raise ValueError("UV repair displacement budget")
            else:
                raise ValueError("UV repair work budget")
            for i, ls in enumerate(loops):
                for li in ls:
                    layer.data[li].uv = uv[i] * unit + anchor
            # Preserve all original equality classes at each geometric vertex.
            byvertex = {}
            for (vertex, old), idx in groups.items():
                new = tuple(layer.data[loops[idx][0]].uv)
                byvertex.setdefault(vertex, []).append((old, new))
            if any(not seam_gaps_preserved(pairs) for pairs in byvertex.values()):
                raise ValueError("UV seam collapsed")
            for ti, t in enumerate(triangles):
                p = [layer.data[li].uv for li in t.loops]
                v1 = p[1] - p[0]
                v2 = p[2] - p[0]
                if sign[ti] * (v1.x * v2.y - v1.y * v2.x) <= (scale[ti] * unit) ** 2 * 1e-12:
                    raise ValueError("UV repair flipped after storage")
        return True
    except Exception:
        restore()
        return False

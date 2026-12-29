"""XL normalized bitmap lattice. Native observations inform the projection
rules; sampling, texture filtering and random sequences are XL's own.
"""
import heapq
import math

import numpy as np

from .grid94 import _density, _race


def _columns(n, spec, pixels):
    # Integrate a small footprint instead of aliasing narrow bright lines at
    # a single texel. Storage is bounded by one XY plane, never XYZ.
    x, y = np.meshgrid(np.arange(n), np.arange(n))
    xy = np.column_stack((x.ravel(), y.ravel()))
    weights = np.zeros(n * n)
    steps = min(8, max(1, math.ceil(max(spec["image"].size) / n)))
    offsets = (np.arange(steps) + .5) / steps
    for v in offsets:
        for u in offsets:
            weights += _density(spec, pixels, (xy + (u, v)) / n)
    # Native bitmap tests (2023 / 2027): the tiled luminance lookup for
    # geometric row j uses row j+1, bottom-up. Shift the weights, never
    # the geometry or the sampled Z layer. Only the new AXIS_BASE volume
    # path reaches this helper. Do not extrapolate to transformed maps.
    if (spec.get("tile", True) and not spec.get("invert", False)
            and spec.get("channel", "LUMINANCE") == "LUMINANCE"
            and spec.get("offset_u", 0.) == 0. and spec.get("offset_v", 0.) == 0.
            and spec.get("length_u", 1.) == 1. and spec.get("length_v", 1.) == 1.):
        weights = np.roll(weights.reshape(n, n), -1, axis=0).ravel()
    return xy, weights / (steps * steps)


def _volume(lo, hi, n, count, spec, pixels, rng):
    base = np.asarray(lo, dtype=float)
    span = np.asarray(hi, dtype=float) - base
    if not np.isfinite(span).all() or min(span) <= 0:
        raise ValueError("无效包围盒")
    columns, w = _columns(n, spec, pixels)
    ids = np.flatnonzero(w > 0)
    if len(ids) * n < count:
        raise ValueError("有效格点不足，请提高精度或检查亮区")

    # Each XY column represents n independent, equally weighted Z cells.
    # Exponential races collapse to a single clock per column. Pop a clock,
    # choose an unused layer uniformly and restart at the reduced total rate.
    # Sparse Fisher-Yates swaps need at most one entry per emitted point.
    clocks = list(zip(rng.exponential(size=len(ids)) / (w[ids] * n),
                      ids.tolist(), [n] * len(ids)))
    heapq.heapify(clocks)
    swaps = {}
    result = []
    for _ in range(count):
        time, col, left = heapq.heappop(clocks)
        k = int(rng.integers(left))
        z = swaps.get((col, k), k)
        left -= 1
        last = swaps.pop((col, left), left)
        if k != left:
            swaps[col, k] = last
        if left:
            heapq.heappush(clocks, (time + rng.exponential() / (w[col] * left), col, left))
        x, y = columns[col]
        result.append(tuple(base + span * ((np.array((x, y, z)) + .5) / n)))
    return result


def _uv_samples(n, count, spec, pixels, rng):
    # Stream the UV lattice; only keep the best count events from each block.
    scores = np.empty(0)
    keys = np.empty(0, dtype=np.int64)
    for start in range(0, n*n, 32768):
        block = np.arange(start, min(n*n, start + 32768))
        uv = (np.column_stack((block % n, block // n)) + .5) / n
        ids, race = _race(_density(spec, pixels, uv), rng)
        scores = np.concatenate((scores, race))
        keys = np.concatenate((keys, block[ids]))
        if len(keys) > count:
            top = np.argpartition(scores, count-1)[:count]
            scores, keys = scores[top], keys[top]
    if len(keys) < count:
        raise ValueError("基础 UV 亮区格点不足，请调整精度或检查图像")
    keys = keys[np.lexsort((keys, scores))]
    return (np.column_stack((keys % n, keys // n)) + .5) / n


def _surface(mesh, tris, uv, n, count, spec, pixels, rng):
    # Sample once in [0,1)^2, then project onto all covering triangles.
    # Tile controls texture lookup only. Uncovered UVs do not get resampled.
    # Finer surface lattice is inferred from measured bitmap cases.
    samples = _uv_samples(n * 10, count, spec, pixels, rng)
    hits = [[] for _ in samples]
    seen = set()
    total = 0
    budget = 0
    for tri in tris:
        a, b, c = np.asarray([uv.data[i].uv[:] for i in tri.loops])
        if not np.isfinite((a, b, c)).all():
            raise ValueError("UV 含非有限数值")
        ab, ac = b - a, c - a
        det = ab[0] * ac[1] - ab[1] * ac[0]
        if abs(det) < 1e-12:
            continue
        if np.any(np.minimum(np.minimum(a, b), c) >= 1.) or np.any(np.maximum(np.maximum(a, b), c) <= 0.):
            continue
        budget += count
        if budget > 15000000:
            raise ValueError("基础 UV 投射过密，请简化网格或减少点数")
        x, y = (samples - a).T
        u = (x * ac[1] - y * ac[0]) / det
        v = (ab[0] * y - ab[1] * x) / det
        bary = np.column_stack((1-u-v, u, v))
        ids = np.flatnonzero(bary.min(axis=1) >= -1e-10)
        if not len(ids):
            continue
        positions = bary[ids] @ np.asarray([mesh.vertices[i].co[:] for i in tri.vertices])
        normal = np.asarray(tri.normal[:])
        for index, p in zip(ids, positions):
            # A sample on a triangulation edge belongs to one surface.
            # Distinct overlapping islands at different positions both count.
            if min(bary[index]) <= 1e-10:
                key = (int(index), tuple(np.round(p, 10)))
                if key in seen:
                    continue
                seen.add(key)
            hits[index].append((p, normal))
            total += 1
            if total > 500:
                raise ValueError("UV 重叠投射后超过 500 点，请减少点数")
    if not total:
        raise ValueError("基础 UV 采样未命中网格，请检查 0–1 区间覆盖，旧点源已保留")
    # Keep depth independent of image, lattice resolution and rejected samples.
    # Each hit consumes its own draw, including overlapping UV surfaces.
    depth = spec.get("depth", 0.)
    depth_rng = np.random.default_rng([int(spec.get("seed", 0)), count, 1])
    return [tuple(p - normal * (depth * depth_rng.random()))
            for row in hits for p, normal in row]


def generate(spec, mesh, tris, uv, lo, hi, n, count, pixels, rng):
    if spec['mode'] == 'VOLUME':
        return _volume(lo, hi, n, count, spec, pixels, rng)
    return _surface(mesh, tris, uv, n, count, spec, pixels, rng)


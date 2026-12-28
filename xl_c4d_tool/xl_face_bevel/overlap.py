"""Bounded local positive-area UV triangle overlap screening."""


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def area(poly):
    return (
        abs(
            sum(
                poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                for i in range(len(poly))
            )
        )
        / 2
        if len(poly) >= 3
        else 0
    )


def overlap(a, b, eps):
    if cross(*a) < 0:
        a = a[::-1]
    if cross(*b) < 0:
        b = b[::-1]
    poly = list(a)
    for j in range(3):
        if not poly:
            return 0
        x, y = b[j], b[(j + 1) % 3]
        new = []
        prev = poly[-1]
        dp = cross(x, y, prev)
        for cur in poly:
            dc = cross(x, y, cur)
            if (dc >= -eps) != (dp >= -eps):
                den = dp - dc
                if abs(den) > 1e-30:
                    t = dp / den
                    new.append((prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])))
            if dc >= -eps:
                new.append(cur)
            prev, dp = cur, dc
        poly = new
    return area(poly)


def validate(source, result, owner_name, tasks, max_pairs=600000, max_sweeps=4000000):
    source.calc_loop_triangles()
    result.calc_loop_triangles()
    owner = result.attributes[owner_name]
    checks = 0
    sweeps = 0
    for name, ids in tasks:
        source_uv = source.uv_layers.get(name)
        out_uv = result.uv_layers.get(name)
        if source_uv is None or out_uv is None:
            raise ValueError("UV overlap layer unavailable")
        src = [
            [tuple(source_uv.data[i].uv) for i in t.loops]
            for t in source.loop_triangles
            if t.polygon_index + 1 in ids
        ]
        dst = [
            [tuple(out_uv.data[i].uv) for i in t.loops]
            for t in result.loop_triangles
            if owner.data[t.polygon_index].value in ids
        ]
        if not src or not dst:
            raise ValueError("UV overlap triangle correspondence unavailable")
        points = [p for tri in src for p in tri]
        span = max(max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1))
        if span < 1e-15:
            raise ValueError("UV overlap scale too small")
        for kind, tris in (("source", src), ("result", dst)):
            for tri in tris:
                extent = max(max(v[k] for v in tri) - min(v[k] for v in tri) for k in (0, 1))
                if extent < 1e-30 or abs(cross(*tri)) <= extent * extent * 1e-12:
                    raise ValueError("UV overlap screening contains degenerate triangles")
            boxes = [
                (min(p[0] for p in t), max(p[0] for p in t), min(p[1] for p in t), max(p[1] for p in t))
                for t in tris
            ]
            # Uniform Y bins plus sorted X intervals avoid scanning every row of a grid.
            low = min(box[2] for box in boxes)
            high = max(box[3] for box in boxes)
            bins_count = min(256, max(1, int(len(tris) ** 0.5)))
            height = high - low
            if height < 1e-30:
                raise ValueError("UV overlap triangle scale too small")
            bins = [[] for _ in range(bins_count)]
            entries = 0
            for i, box in enumerate(boxes):
                first = max(0, min(bins_count - 1, int((box[2] - low) / height * bins_count)))
                last = max(0, min(bins_count - 1, int((box[3] - low) / height * bins_count)))
                entries += last - first + 1
                if entries > 1000000:
                    raise ValueError("UV overlap broad-phase budget exceeded")
                for bucket in range(first, last + 1):
                    bins[bucket].append(i)
            seen = set()
            for bucket in bins:
                order = sorted(bucket, key=lambda i: boxes[i][0])
                for position, i in enumerate(order):
                    a = tris[i]
                    for pos2 in range(position + 1, len(order)):
                        j = order[pos2]
                        if boxes[j][0] > boxes[i][1]:
                            break
                        sweeps += 1
                        if sweeps > max_sweeps:
                            raise ValueError("UV overlap broad-phase budget exceeded")
                        aa, bb = boxes[i], boxes[j]
                        if aa[1] < bb[0] or bb[1] < aa[0] or aa[3] < bb[2] or bb[3] < aa[2]:
                            continue
                        pair = (min(i, j), max(i, j))
                        if pair in seen:
                            continue
                        seen.add(pair)
                        checks += 1
                        if checks > max_pairs:
                            raise ValueError("UV overlap screening budget exceeded")
                        b = tris[j]

                        def extent(tri):
                            return max(
                                max(point[k] for point in tri) - min(point[k] for point in tri)
                                for k in (0, 1)
                            )

                        sa, sb = extent(a), extent(b)
                        pair_span = max(sa, sb)
                        if min(sa, sb) < 1e-30:
                            raise ValueError("UV overlap triangle scale too small")
                        anchor = (a if sa <= sb else b)[0]
                        local_a = [
                            ((v[0] - anchor[0]) / pair_span, (v[1] - anchor[1]) / pair_span) for v in a
                        ]
                        local_b = [
                            ((v[0] - anchor[0]) / pair_span, (v[1] - anchor[1]) / pair_span) for v in b
                        ]
                        relative = min(sa, sb) / pair_span
                        local_threshold = relative * relative * 1e-9
                        local_eps = relative * relative * 1e-12
                        if overlap(local_a, local_b, local_eps) > local_threshold:
                            raise ValueError(
                                "source UV island already overlaps"
                                if kind == "source"
                                else "UV repair introduced triangle overlap"
                            )
    return checks

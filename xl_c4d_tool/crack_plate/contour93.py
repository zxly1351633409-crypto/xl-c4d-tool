"""Shared planar crack chains and evidence-ranked cell unions. Blender + NumPy."""
from collections import defaultdict, deque
import math
import time
import numpy as np
from . import crack_vector91 as exact, crack_photo92 as photo


def network_image(gray, resolution, max_short, cutoff):
    v = photo.resize_gray(gray, resolution)
    scale = max(v.shape)/1000
    # Broad highlights are a single barrier. Do not turn lettering or weak
    # one-pixel diagonals into a fan of long inferred edges.
    bright = v >= cutoff
    h,w = v.shape
    p = np.pad(bright.astype(np.uint8),1)
    near = sum(p[i:i+h,j:j+w] for i in range(3) for j in range(3))
    mask = bright & ((near>=3) | (v>=max(cutoff,200)))
    # Hysteresis: only extend through measured, contiguous mid-tone ridge pixels.
    # Keep a short reach so a remote isolated thin stroke cannot self-seed.
    faint = v>=round(.66*cutoff)
    for _ in range(max(2,round(7*scale))):
        mask |= photo.dilate(mask) & faint
    if not mask.any() or mask.mean()>.48:
        raise ValueError('亮线过少或过密，请调整亮线下限或改用黑白蒙版')
    sk,degree = photo.skeleton(mask)
    if sk.sum()>60000 or (sk & (degree==1)).sum()>10000:
        raise ValueError('交错裂线过密，请简化输入')
    return dict(gray=v,observed=mask,skeleton=sk,network=True,center=None,
                short=photo.short_bridges(sk,degree,scale,max_short),long=[],support=[])


def choose_cells(labels, sizes, minimum, target, parts):
    """Reserve only small cells backed by measured strokes for higher requests."""
    keep = {i for i,n in enumerate(sizes) if n>=minimum}
    natural = len(keep)
    if target>natural:
        measured = photo.dilate(parts[0] | parts[-1],2)
        near = photo.dilate(labels<0) & (labels>=0)
        support = np.bincount(labels[near],weights=measured[near],minlength=len(sizes))
        total = np.bincount(labels[near],minlength=len(sizes))
        extras = [(n*support[i]/total[i],i) for i,n in enumerate(sizes)
                  if max(9,minimum//4)<=n<minimum and total[i] and support[i]>=.72*total[i]]
        available = natural+len(extras)
        keep.update(i for score,i in sorted(extras,reverse=True)[:target-natural])
    else:
        available = natural
    if len(keep)>768:
        raise ValueError('候选闭合区超过 768，请简化输入')
    return keep,natural,available


def merge(labels, parts, gray, target):
    """Merge adjacent labels across their least supported interfaces first."""
    ids,areas = np.unique(labels,return_counts=True)
    if len(ids)<=target:
        return labels
    area = dict(zip(ids.tolist(),areas.tolist()))
    neighbor = {k:{} for k in area}
    parent = np.arange(int(ids.max())+1,dtype=np.int32)
    seen,short,long,manual = parts
    confidence = photo.dilate(seen,2).astype(np.float32)*.55
    confidence += np.minimum(gray.astype(np.float32)/170,1)*.45
    confidence[photo.dilate(manual,2)] += 3.
    confidence[photo.dilate(short)] += .12
    # Interface confidence, shared length and relative cell size. No corners.
    for a,b,q,s in [(labels[:-1],labels[1:],confidence[:-1],confidence[1:]),
                    (labels[:,:-1],labels[:,1:],confidence[:,:-1],confidence[:,1:])]:
        different = a!=b
        left,right = a[different],b[different]
        weights = np.maximum(q[different],s[different])
        keys = np.minimum(left,right).astype(np.int64)*len(parent)+np.maximum(left,right)
        unique,inv,n = np.unique(keys,return_inverse=True,return_counts=True)
        for key,count,score in zip(unique.tolist(),n.tolist(),np.bincount(inv,weights).tolist()):
            i,j = divmod(key,len(parent))
            old = neighbor[i].get(j,(0,0))
            neighbor[i][j] = neighbor[j][i] = (old[0]+count,old[1]+score)
    while len(area)>target:
        def candidates():
            for i,edges in neighbor.items():
                for j,(length,support) in edges.items():
                    if j<=i:
                        continue
                    size = math.sqrt(min(area[i],area[j]))
                    # Short contacts alone should not attach two large shards.
                    score = (.16+support/length)*size*(1+size/max(length,1))
                    yield score,i,j
        _,a,b = min(candidates())
        if area[a]>area[b]:
            a,b = b,a
        parent[parent==a] = b
        area[b] += area.pop(a)
        for k,(length,strength) in neighbor.pop(a).items():
            del neighbor[k][a]
            if k!=b:
                n,s = neighbor[b].get(k,(0,0))
                neighbor[b][k] = neighbor[k][b] = (length+n,strength+s)
    return parent[labels]


def _pairs(a,b,labels):
    # Ordered by the sign of the planar cross product, in image coordinates.
    h,w = labels.shape
    x,y = a
    u,v = b
    if x==u:
        row = min(y,v)
        pair = (int(labels[row,x-1]) if x else -1,int(labels[row,x]) if x<w else -1)
        return pair if v>y else pair[::-1]
    col = min(x,u)
    pair = (int(labels[y,col]) if y<h else -1,int(labels[y-1,col]) if y else -1)
    return pair if u>x else pair[::-1]


def _chains(labels):
    points,edges,info = exact.boundary_graph(labels)
    h,w = labels.shape
    adj = defaultdict(set)
    for i,j in edges:
        a,b = points[i],points[j]
        adj[a].add(b)
        adj[b].add(a)
    stops = {p for p,v in adj.items() if len(v)!=2}
    stops.update(((0,0),(0,h),(w,0),(w,h)))
    paths = []
    for start in sorted(stops)+points:
        while adj[start]:
            path = [start]
            p = start
            while adj[p]:
                q = min(adj[p])
                adj[p].remove(q)
                adj[q].remove(p)
                path.append(q)
                p = q
                if p in stops or p==start:
                    break
            sides = _pairs(path[0],path[1],labels)
            paths.append((path,sides))
    return paths,info


def _fit(path,eps):
    """Finite segment error bound. Never move endpoints or junctions."""
    stack = [(0,len(path)-1)]
    while stack:
        i,j = stack.pop()
        if j==i+1:
            yield path[i:j+1]
            continue
        x,y = path[i]
        dx,dy = path[j][0]-x,path[j][1]-y
        norm = dx*dx+dy*dy
        best,index = -1,i
        for k in range(i+1,j):
            a,b = path[k][0]-x,path[k][1]-y
            t = a*dx+b*dy
            if t<=0:
                dist = a*a+b*b
            elif t>=norm:
                dist = (a-dx)**2+(b-dy)**2
            else:
                dist = (dx*b-dy*a)**2/norm
            if dist>best:
                best,index = dist,k
        if best>eps*eps or norm==0:
            stack.extend(((index,j),(i,index)))
        else:
            yield path[i:j+1]


def _cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _conflict(a,b,c,d):
    if a==c or a==d or b==c or b==d:
        if a==c or a==d:
            p,q,r = a,b,d if a==c else c
        else:
            p,q,r = b,a,d if b==c else c
        return _cross(p,q,r)==0 and (q[0]-p[0])*(r[0]-p[0])+(q[1]-p[1])*(r[1]-p[1])>0
    if (max(a[0],b[0])<min(c[0],d[0]) or max(c[0],d[0])<min(a[0],b[0]) or
        max(a[1],b[1])<min(c[1],d[1]) or max(c[1],d[1])<min(a[1],b[1])):
        return False
    return _cross(a,b,c)*_cross(a,b,d)<=0 and _cross(c,d,a)*_cross(c,d,b)<=0


def _untangle(segments,limits,eps):
    # Retry only the colliding chords, never shrink an entire image to avoid an error.
    for _ in range(16):
        bins = defaultdict(list)
        split = set()
        for i,(path,_) in enumerate(segments):
            a,b = path[0],path[-1]
            visited = set()
            for y in range(min(a[1],b[1])//24,max(a[1],b[1])//24+1):
                for x in range(min(a[0],b[0])//24,max(a[0],b[0])//24+1):
                    bucket = bins[x,y]
                    for j in bucket:
                        if j in visited:
                            continue
                        visited.add(j)
                        other = segments[j][0]
                        if _conflict(a,b,other[0],other[-1]):
                            split.update((i,j))
                    bucket.append(i)
        if not split:
            return segments
        result = []
        for i,(path,sides) in enumerate(segments):
            if i in split and len(path)>2:
                k = len(path)//2
                tol = min(eps,*(limits.get(key,eps) for key in sides))
                for subpath in (path[:k+1],path[k:]):
                    result.extend((part,sides) for part in _fit(subpath,tol))
            else:
                result.append((path,sides))
        if len(result)==len(segments):
            break
        segments = result
    raise ValueError('边界折线相交，请减小轮廓误差')


def _cdt(segments,labels):
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt
    sides = {}
    for path,pair in segments:
        a,b = path[0],path[-1]
        sides[a,b] = pair
        sides[b,a] = pair[::-1]
    points = sorted(set(p for p,q in sides))
    indices = {p:i for i,p in enumerate(points)}
    constraints = [(indices[path[0]],indices[path[-1]]) for path,pair in segments]
    vertices,_,tris,_,_,_ = delaunay_2d_cdt([Vector(p) for p in points],constraints,[],0,1e-6)
    xy = [(int(v.x),int(v.y)) for v in vertices]
    if len(xy)!=len(points) or set(xy)!=set(points):
        raise ValueError('边界发生意外交叉')
    # Propagate labels across free diagonals. Centroids are unreliable near a fitted edge.
    links = [[] for _ in tris]
    tags = [-1]*len(tris)
    unpaired = {}
    hits = defaultdict(int)
    agenda = deque()
    areas = []
    for idx,tri in enumerate(tris):
        a,b,c = [xy[t] for t in tri]
        area = _cross(a,b,c)
        if area<=0:
            raise ValueError('三角面方向无效')
        areas.append(area)
        for u,v in ((a,b),(b,c),(c,a)):
            if (u,v) in sides:
                side = sides[u,v][0]
                if side<0 or tags[idx] not in (-1,side):
                    raise ValueError('交点两侧归属冲突')
                tags[idx] = side
                hits[u,v] += 1
            elif (v,u) in unpaired:
                other = unpaired.pop((v,u))
                links[other].append(idx)
                links[idx].append(other)
            else:
                unpaired[u,v] = idx
        if tags[idx]>=0:
            agenda.append(idx)
    if unpaired or any(hits[e]!=int(pair[0]>=0) for e,pair in sides.items()):
        raise ValueError('共享边未成对')
    while agenda:
        i = agenda.popleft()
        for j in links[i]:
            if tags[j]<0:
                tags[j] = tags[i]
                agenda.append(j)
            elif tags[j]!=tags[i]:
                raise ValueError('面归属冲突')
    ids,counts = np.unique(labels,return_counts=True)
    if set(tags)!=set(ids.tolist()) or sum(areas)!=labels.size*2:
        raise ValueError('覆盖面积或片数改变')
    regions = defaultdict(list)
    measured = defaultdict(int)
    for tag,area,tri in zip(tags,areas,tris):
        regions[tag].append(tuple(tri))
        measured[tag] += area
    relative = {int(i):abs(measured[i]/(2*int(n))-1) for i,n in zip(ids,counts)}
    # A disconnected island must not be packed into another shard of the same label.
    remaining = set(range(len(tris)))
    connected = set()
    while remaining:
        start = remaining.pop()
        if tags[start] in connected:
            raise ValueError('发现同一碎片包含多个独立区域')
        connected.add(tags[start])
        todo = [start]
        while todo:
            for other in links[todo.pop()]:
                if other in remaining:
                    remaining.remove(other)
                    todo.append(other)
    return vertices,regions,relative


def triangulate(labels,tolerance):
    if tolerance<=0:
        return exact.triangulate_labels(labels)
    t = time.perf_counter()
    paths,info = _chains(labels)
    if info['boundary_edges']>38000:
        raise ValueError('轮廓点过多，请简化输入')
    precision = {}
    for attempt in range(4):
        eps = tolerance/(2 if attempt==3 else 1)
        segments = [(part,pair) for path,pair in paths for part in
                    _fit(path,min(eps,*(precision.get(k,eps) for k in pair)))]
        segments = _untangle(segments,precision,eps)
        t1 = time.perf_counter()
        try:
            vertices,regions,relative = _cdt(segments,labels)
        except ValueError:
            if attempt==3:
                raise
            tolerance *= .5
            continue
        bad = {k for k,err in relative.items() if err>.06}
        if not bad:
            info.update(graph_seconds=t1-t,triangulation_seconds=time.perf_counter()-t1,
                        fitted_edges=len(segments),max_relative=max(relative.values()),
                        fitted_limit=eps,passes=attempt+1)
            return vertices,regions,info
        for k in bad:
            precision[k] = 0 if attempt>=1 else min(.8,eps/2)
    raise ValueError('小碎片轮廓变化过大，请减小误差或使用精确模式')


"""Guarded chart transport for the QuadWild geometry-only OBJ bridge."""
from collections import defaultdict
from math import isfinite
from mathutils import Vector
from mathutils.bvhtree import BVHTree

def edge_key(a,b):
    return (a,b) if a<b else (b,a)

def boundaries(mesh):
    sides=defaultdict(list)
    flags={edge_key(*e.vertices) for e in mesh.edges if e.use_seam}
    for face in mesh.polygons:
        loops=list(face.loop_indices)
        for i,j in zip(loops,loops[1:]+loops[:1]):
            a,b=mesh.loops[i].vertex_index,mesh.loops[j].vertex_index
            sides[edge_key(a,b)].append((face.index,i,j) if a<b else (face.index,j,i))
    cuts={}
    for key,rows in sides.items():
        if len(rows)>2:
            raise ValueError("存在非流形边，无法判定分区")
        if len(rows)==1:
            cuts[key]=('border',)
            continue
        (f,i,j),(g,k,l)=rows
        tags=[]
        if key in flags:
            tags.append('seam')
        if mesh.polygons[f].material_index!=mesh.polygons[g].material_index:
            tags.append('material')
        for layer in mesh.uv_layers:
            d=layer.data
            if (d[i].uv-d[k].uv).length>1e-6 or (d[j].uv-d[l].uv).length>1e-6:
                tags.append('uv:'+layer.name)
        if tags:
            cuts[key]=tuple(tags)
    return sides,cuts


from mathutils.kdtree import KDTree
from mathutils.geometry import barycentric_transform

class Groups:
    def __init__(self, n):
        self.ids=list(range(n))
    def root(self, i):
        while self.ids[i]!=i:
            self.ids[i]=self.ids[self.ids[i]]
            i=self.ids[i]
        return i
    def join(self, i, j):
        self.ids[self.root(j)]=self.root(i)

def groups(mesh,sides,cuts):
    faces=Groups(len(mesh.polygons))
    corners=Groups(len(mesh.loops))
    for key,rows in sides.items():
        if key not in cuts and len(rows)==2:
            (f,i,j),(g,k,l)=rows
            faces.join(f,g)
            corners.join(i,k)
            corners.join(j,l)
    return [faces.root(p.index) for p in mesh.polygons], [corners.root(i) for i in range(len(mesh.loops))]

def sided(mesh, rows, start):
    """Map directed edge orientation to face, loop at start, loop at end."""
    result={}
    for f,i,j in rows:
        if mesh.loops[i].vertex_index!=start:
            i,j=j,i
        p=mesh.polygons[f]
        forward=(i-p.loop_start+1)%p.loop_total==j-p.loop_start
        if forward in result:
            raise ValueError('边两侧法线方向不一致')
        result[forward]=(f,i,j)
    return result

def trace(source, target, xyz, sides, cuts, dst, regions, eps, limit):
    # Insert output anchors along every source boundary segment. Between
    # successive anchors a chain must have one tag, two consistent sides
    # (or one open side), and exactly one matching output edge.
    pts=[v.co.copy() for v in target.vertices]
    kd=KDTree(len(pts))
    for i,x in enumerate(pts):
        kd.insert(x,i)
    kd.balance()
    anchors={}
    inverse={}
    adj=defaultdict(list)
    arcs=[]
    points=list(xyz)
    for key in cuts:
        a,b=key
        d=xyz[b]-xyz[a]
        size=d.length
        if size<=eps*4:
            raise ValueError('引导边小于 OBJ 空间精度')
        path=[(0.,a),(1.,b)]
        for co,i,_ in kd.find_range((xyz[a]+xyz[b])*.5,size*.5+eps):
            t=max(0.,min(1.,(co-xyz[a]).dot(d)/d.length_squared))
            pos=xyz[a]+t*d
            if (pos-co).length>eps:
                continue
            if (co-xyz[a]).length<=eps:
                node=a
            elif (co-xyz[b]).length<=eps:
                node=b
            else:
                node=len(points)
                points.append(pos)
                path.append((t,node))
            if anchors.setdefault(node,i)!=i or inverse.setdefault(i,node)!=node:
                raise ValueError('分区边界重叠或过近，锚点不唯一')
        path.sort()
        for (t,n),(u,m) in zip(path,path[1:]):
            idx=len(arcs)
            arcs.append((key,n,m,t,u))
            adj[n].append(idx)
            adj[m].append(idx)
    used=set()
    mapped={}
    worst=0.
    for node,v in anchors.items():
        for first in adj[node]:
            if first in used:
                continue
            cur=node
            idx=first
            chain=[]
            signature=None
            while True:
                if idx in used:
                    raise ValueError('边界链重复或折返')
                used.add(idx)
                key,n,m,t,u=arcs[idx]
                if cur!=n:
                    n,m,t,u=m,n,u,t
                # Keep source endpoint loop indices in key order for lerp.
                src=sided(source,sides[key],key[0])
                oriented={k if t<u else not k:row for k,row in src.items()}
                sig=(cuts[key],{k:regions[row[0]] for k,row in oriented.items()})
                if signature is not None and sig!=signature:
                    raise ValueError('重构边跨越源材质或 UV 交点')
                signature=sig
                chain.append((m,oriented,t,u))
                if m in anchors:
                    break
                if len(adj[m])!=2:
                    raise ValueError('求解器未保留分区交点')
                cur=m
                idx=next(x for x in adj[m] if x!=idx)
            w=anchors[m]
            edge=edge_key(v,w)
            if v==w or edge not in dst or edge in mapped:
                raise ValueError('输出未沿材质或 UV 边界布线，请降低面尺寸倍率')
            out=sided(target,dst[edge],v)
            if out.keys()!=signature[1].keys():
                raise ValueError('输出与源边两侧不对应')
            line=pts[w]-pts[v]
            if line.length<=eps:
                raise ValueError('输出边过短')
            prev=0.
            for n,_,_,_ in chain:
                s=(points[n]-pts[v]).dot(line)/line.length_squared
                if s<prev-eps/line.length or s>1+eps/line.length:
                    raise ValueError('边界存在折返')
                prev=s
                worst=max(worst,(points[n]-pts[v].lerp(pts[w],max(0.,min(1.,s)))).length)
            if worst>limit:
                raise ValueError('边界弦偏差超过投射上限')
            mapped[edge]=(out,signature,chain[0][1],chain[0][2],chain[-1][1],chain[-1][3])
    if len(used)!=len(arcs):
        raise ValueError('输出遗漏整条材质或 UV 边界')
    if any(len(rows)==1 and key not in mapped for key,rows in dst.items()):
        raise ValueError('输出出现额外开口')
    return mapped,worst


def surface(mesh,xyz):
    mesh.calc_loop_triangles()
    triangles=list(mesh.loop_triangles)
    if not triangles:
        raise ValueError('空网格')
    if any(not isfinite(x) for pt in xyz for x in pt):
        raise ValueError('网格存在非有限坐标')
    for tri in triangles:
        a,b,c=(xyz[k] for k in tri.vertices)
        area2=(b-a).cross(c-a).length_squared
        if not isfinite(area2) or area2<=0:
            raise ValueError('存在退化三角片')
    bv=BVHTree.FromPolygons(xyz,[tuple(t.vertices) for t in triangles],all_triangles=True)
    # Exclude non-adjacent self intersections, including duplicate shells.
    for i,j in bv.overlap(bv):
        if i<j and set(triangles[i].vertices).isdisjoint(triangles[j].vertices):
            raise ValueError('曲面自交或有重叠层')
    return bv,triangles

def transport(source,target,xyz,limit,info,source_tree):
    sides,cuts=info
    dst,_=boundaries(target)
    if not isfinite(limit) or any(not isfinite(x) for v in target.vertices for x in v.co):
        raise ValueError('输出坐标或投射距离非有限')
    if len({i for key in dst for i in key})!=len(target.vertices):
        raise ValueError('求解结果含孤立点')
    if not len(target.polygons) or len(dst)!=len(target.edges):
        raise ValueError('空面或存在孤立边')
    if len(xyz)-len(sides)+len(source.polygons)!=len(target.vertices)-len(dst)+len(target.polygons):
        raise ValueError('曲面欧拉示性数改变')
    eps=max(3e-6,max(abs(a) for pt in xyz for a in pt)*5e-7)
    if limit<eps:
        raise ValueError('投射距离低于当前模型导出精度')
    src,_=groups(source,sides,cuts)
    mapped,worst=trace(source,target,xyz,sides,cuts,dst,src,eps,limit)
    pieces,wedges=groups(target,dst,mapped)
    bv,tris=source_tree
    _,out_tris=surface(target,[v.co for v in target.vertices])
    for key,rows in dst.items():
        sided(target,rows,key[0])
    layers=list(source.uv_layers)
    coords={}
    assigned={}
    reverse={}
    def match(piece,region):
        if assigned.setdefault(piece,region)!=region or reverse.setdefault(region,piece)!=piece:
            raise ValueError('新面跨区或缝两侧源区域不一致')
    def put(loop,uvs):
        old=coords.setdefault(wedges[loop],uvs)
        if any((x-y).length>2e-6 for x,y in zip(old,uvs)):
            raise ValueError('同一面角的缝侧 UV 有歧义')
    for out,(tags,owners),first,t,last,u in mapped.values():
        for orientation,(f,i,j) in out.items():
            match(pieces[f],owners[orientation])
            for loop,row,s in ((i,first[orientation],t),(j,last[orientation],u)):
                _,a,b=row
                put(loop,[layer.data[a].uv.lerp(layer.data[b].uv,s) for layer in layers])
    peak=0.
    def lookup(x,normal):
        nonlocal peak
        hit,n,index,d=bv.find_nearest(x,limit)
        if hit is None or n.dot(normal)<.35:
            reason='超过分区投射上限' if hit is None else '投射法向不一致'
            raise ValueError(f'{reason}，请检查曲面或降低面尺寸倍率')
        # A second nearby, disconnected triangle fan is a competing sheet,
        # even if its normal faces in the opposite direction.
        near=bv.find_nearest_range(x,limit+eps)
        vertices=set(tris[index].vertices)
        others=[set(tris[k].vertices) for _,_,k,_ in near if k!=index]
        while others:
            rest=[]
            for tri in others:
                if vertices.isdisjoint(tri):
                    rest.append(tri)
                else:
                    vertices.update(tri)
            if len(rest)==len(others):
                raise ValueError('投射范围内存在相邻薄壁或分离曲面')
            others=rest
        for pos,nn,k,dd in near:
            if k==index:
                continue
            if dd<=d+eps and (src[tris[k].polygon_index]!=src[tris[index].polygon_index] or
                              (pos-hit).length>eps*4 and set(tris[k].vertices).isdisjoint(tris[index].vertices)):
                raise ValueError('投射有多个等距来源')
        peak=max(peak,d)
        return tris[index],hit
    face_ids=[]
    vertex_hit={}
    for p in target.polygons:
        tri,_=lookup(p.center,p.normal)
        match(pieces[p.index],src[tri.polygon_index])
        face_ids.append(tri.polygon_index)
        for loop in p.loop_indices:
            if wedges[loop] in coords:
                continue
            v=target.vertices[target.loops[loop].vertex_index]
            if v.index not in vertex_hit:
                vertex_hit[v.index]=lookup(v.co,v.normal)
            tri,x=vertex_hit[v.index]
            match(pieces[p.index],src[tri.polygon_index])
            a,b,c=[xyz[i] for i in tri.vertices]
            weights=barycentric_transform(x,a,b,c,Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1)))
            if not all(isfinite(t) and -.0001<=t<=1.0001 for t in weights):
                raise ValueError('三角形插值权重无效')
            put(loop,[sum((layer.data[i].uv*w for i,w in zip(tri.loops,weights)),Vector((0.,0.))) for layer in layers])
    # Check both halves of non-planar quads against their tagged chart;
    # accepting a center alone can hide a crossing on the far side.
    for tri in out_tris:
        x=sum((target.vertices[i].co for i in tri.vertices),Vector((0.,0.,0.)))/3.
        hit,_=lookup(x,tri.normal)
        match(pieces[tri.polygon_index],src[hit.polygon_index])
    if set(src)!=set(reverse):
        raise ValueError('源分区未全部覆盖')
    for layer in layers:
        target.uv_layers.new(name=layer.name,do_init=False)
    if [u.name for u in target.uv_layers]!=[u.name for u in layers]:
        raise ValueError('UV 层名称或数量冲突')
    for k,layer in enumerate(target.uv_layers):
        for i,w in enumerate(wedges):
            uv=coords[w][k]
            if not all(isfinite(x) for x in uv):
                raise ValueError('UV 插值非有限')
            layer.data[i].uv=uv
        if layers[k].active_render:
            layer.active_render=True
        if layers[k].active_clone:
            layer.active_clone=True
    if layers:
        target.uv_layers.active_index=source.uv_layers.active_index
    for p,f in zip(target.polygons,face_ids):
        p.material_index=source.polygons[f].material_index
    for edge in target.edges:
        item=mapped.get(edge_key(*edge.vertices))
        if item:
            edge.use_seam=any(t=='seam' or t.startswith('uv:') for t in item[1][0])
    target.update()
    _,actual=boundaries(target)
    def attr(tags):
        return {tag for tag in tags if tag!='seam'}
    for p,f in zip(target.polygons,face_ids):
        if p.material_index!=source.polygons[f].material_index:
            raise ValueError('材质索引写入失败')
    for key in set(actual)|set(mapped):
        if attr(actual.get(key,()))!=attr(mapped[key][1][0] if key in mapped else ()):
            raise ValueError('输出 UV 缝或材质边界与源分区不一致')
    # Keep mirrored islands, but reject a newly inverted or collapsed UV
    # triangle relative to the source face sampled inside the output face.
    def winding(layer,tri):
        a,b,c=[layer.data[i].uv for i in tri.loops]
        area=(b-a).cross(c-a)
        return 0 if abs(area)<1.e-10 else (1 if area>0 else -1)
    zero_uv=0
    for original,layer in zip(source.uv_layers,target.uv_layers):
        signs=defaultdict(set)
        for tri in tris:
            signs[tri.polygon_index].add(winding(original,tri))
        for tri in target.loop_triangles:
            sign=winding(layer,tri)
            if sign not in signs[face_ids[tri.polygon_index]]:
                raise ValueError('UV 映射翻转或退化，请检查源岛或提高密度')
            zero_uv+=int(sign==0)
    prop=target.attributes.new('xl_source_face','INT','FACE')
    prop.data.foreach_set('value',face_ids)
    return dict(existing_degenerate_uv_triangles=zero_uv,regions=len(assigned),source_edges=len(cuts),output_edges=len(mapped),
                boundary_error=worst,max_sample_distance=peak,uv_layers=len(layers),
                original_faces_sampled=len(set(face_ids)))

def preflight(mesh,xyz,info):
    sides,cuts=info
    if len(mesh.edges)!=len(sides) or any(not isfinite(x) for pt in xyz for x in pt):
        raise ValueError('存在未连接边或非有限顶点')
    if any(not isfinite(x) for layer in mesh.uv_layers for uv in layer.data for x in uv.uv):
        raise ValueError('源 UV 有非有限值')
    if any(not p.area for p in mesh.polygons):
        raise ValueError('退化源面')
    for key,rows in sides.items():
        sided(mesh,rows,key[0])
    if len({v for edge in sides for v in edge})!=len(mesh.vertices):
        raise ValueError('存在孤立顶点')
    return surface(mesh,xyz)


def pin_ends(info,xyz):
    """A terminating slit can slide along a QuadWild feature. Add short
    guiding spokes to force a junction; never treat those spokes as UV cuts."""
    sides,cuts=info
    graph=defaultdict(set)
    pinned=defaultdict(set)
    for a,b in sides:
        graph[a].add(b)
        graph[b].add(a)
    for a,b in cuts:
        pinned[a].add(b)
        pinned[b].add(a)
    result=set(cuts)
    for i,neighbors in pinned.items():
        if len(neighbors)>2 or (len(neighbors)==2 and len({cuts[edge_key(i,j)] for j in neighbors})==1):
            continue
        choices=graph[i]-neighbors
        directions=[(xyz[j]-xyz[i]).normalized() for j in sorted(neighbors)]
        while choices and len(directions)<3:
            def alignment(j):
                d=(xyz[j]-xyz[i]).normalized()
                return max(d.dot(v) for v in directions),j
            j=min(choices,key=alignment)
            choices.remove(j)
            directions.append((xyz[j]-xyz[i]).normalized())
            result.add(edge_key(i,j))
    return result

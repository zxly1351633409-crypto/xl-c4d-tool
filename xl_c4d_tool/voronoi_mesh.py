import bpy,bmesh,itertools,math,json,struct
from mathutils import Vector,Matrix
from mathutils.bvhtree import BVHTree

def _cell_mesh(points, index, lo, hi, gap, linear=None):
    p=points[index];planes=[]
    for axis in range(3):
        n=Vector((0.,0.,0.));n[axis]=1.;planes.append((n.copy(),hi[axis]));n[axis]=-1.;planes.append((n.copy(),-lo[axis]))
    for j,q in enumerate(points):
        if j==index:continue
        d=q-p
        if d.length<1e-10:raise ValueError('Coincident seeds')
        if linear is None:
            n=d.normalized();planes.append((n,(q.length_squared-p.length_squared)/(2*d.length)-gap))
        else:
            world_d=linear @ d;n=linear.transposed() @ world_d.normalized()
            planes.append((n,n.dot((p+q)*.5)-gap))
    # The cell is a cutter. Keep its outer walls away from the real mesh
    # when a near-support bisector would otherwise weld to the bounds.
    if len(points)==2 and not gap:
        n,dist=planes[-1]
        reach=math.fsum(abs(n[k])*(hi[k]-lo[k])*.5 for k in range(3))
        depth=reach-abs(dist-n.dot((lo+hi)*.5))
        if 0.<depth<=reach*2.e-5:
            padding=max(1.e-4,(hi-lo).length*.01)
            planes[:6]=[(v,h+padding) for v,h in planes[:6]]
    vertices=[]
    for group in itertools.combinations(planes,3):
        matrix=Matrix(tuple(tuple(item[0]) for item in group))
        if abs(matrix.determinant())<1e-9:continue
        x=matrix.inverted() @ Vector(tuple(item[1] for item in group))
        if all(n.dot(x)<=dist+1e-6 for n,dist in planes) and all((x-v).length>1e-6 for v in vertices):vertices.append(x)
    if len(vertices)<4:return None
    bm=bmesh.new(); vs=[bm.verts.new(v) for v in vertices];bmesh.ops.convex_hull(bm,input=vs,use_existing_faces=False)
    mesh=bpy.data.meshes.new('VoronoiCell');bm.to_mesh(mesh);bm.free();mesh.update();return mesh

"""Reconstruct outer corner UV only across triangles of ONE original face."""
def _project(p, a, b, c, tolerance):
    # Double precision projected determinants avoid cancellation on thin bevels.
    u, v, d = ([float(q[k])-float(a[k]) for k in range(3)] for q in (b,c,p))
    n = [u[(k+1)%3]*v[(k+2)%3]-u[(k+2)%3]*v[(k+1)%3] for k in range(3)]
    k = max(range(3), key=lambda i:abs(n[i]))
    if abs(n[k]) < 1.e-20 or abs(math.fsum(n[i]*d[i] for i in range(3))) > tolerance*math.hypot(*n):
        return
    i,j=(k+1)%3,(k+2)%3
    w1 = (d[i]*v[j]-d[j]*v[i])/n[k]
    w2 = (u[i]*d[j]-u[j]*d[i])/n[k]
    w = (1.0-w1-w2,w1,w2)
    if min(w)<-2.e-5 or max(w)>1.00002:
        return
    return w

def _ngon_predictions(mesh, face, source, triangles, tree, layers, hits, material, tolerance):
    domains=set()
    for _,_,ti,_ in hits:
        src=source.polygons[triangles[ti].polygon_index]
        assigned=source.materials[src.material_index] if src.material_index<len(source.materials) else None
        if len(src.vertices)>4 and material==assigned and src.normal.dot(face.normal)>.999:
            domains.add(src.index)
    if len(domains)!=1:
        return
    face_id=domains.pop()
    values=[[] for layer in layers]
    for li in face.loop_indices:
        p=mesh.vertices[mesh.loops[li].vertex_index].co
        choices=[]
        for _,_,ti,_ in tree.find_nearest_range(p,tolerance):
            tri=triangles[ti]
            if tri.polygon_index!=face_id:
                continue
            weights=_project(p,*(source.vertices[i].co for i in tri.vertices),tolerance)
            if weights is None:
                continue
            data=[]
            for original,_ in layers:
                data.append(Vector(tuple(math.fsum(original.data[loop].uv[k]*w for loop,w in zip(tri.loops,weights)) for k in range(2))))
            choices.append((min(weights),data))
        if not choices:
            return
        best=max(choices,key=lambda q:q[0])[1]
        if any((a-b).length>2.e-5 for _,other in choices for a,b in zip(best,other)):
            return
        for group,coord in zip(values,best):
            group.append(coord)
    return [(layer,seq) for (_,layer),seq in zip(layers,values)]



def polygon_predictions(mesh, face, source, triangles, tree, layers, hits, material, tolerance):
    pred=_ngon_predictions(mesh,face,source,triangles,tree,layers,hits,material,tolerance)
    if pred is None:
        # Skinny bevel triangles may be missed by a single float centroid query.
        # Gather candidates also at the clipped corners. The entire output face
        # must fit one source triangle, using double-precision projected weights.
        coords=[mesh.vertices[i].co for i in face.vertices]
        candidates={hit[2] for hit in hits}
        for p in coords:
            candidates.update(hit[2] for hit in tree.find_nearest_range(p,tolerance))
        for ti in sorted(candidates):
            tri=triangles[ti]
            poly=source.polygons[tri.polygon_index]
            if len(poly.vertices)!=3 or poly.normal.dot(face.normal)<.999:continue
            assigned=source.materials[poly.material_index] if poly.material_index<len(source.materials) else None
            if material!=assigned:continue
            xyz=[source.vertices[k].co for k in tri.vertices]
            ws=[_project(p,*xyz,tolerance*.25) for p in coords]
            if any(w is None for w in ws):continue
            if pred is not None:return None
            pred=[(ol,[Vector(tuple(math.fsum(sl.data[loop].uv[k]*w for loop,w in zip(tri.loops,weights)) for k in range(2))) for weights in ws]) for sl,ol in layers]
    if pred is None:return
    # Do not rewrite previously accurate values just because of tiny roundoff.
    for layer,values in pred:
        for i,li in enumerate(face.loop_indices):
            existing=layer.data[li].uv
            if (existing-values[i]).length<=2.e-5:values[i]=existing.copy()
    return pred

def _repair_fixed_source_uv(mesh, source, marker, tolerance):
    """Repair external loops only when a single source triangle covers a face."""
    layers=[(source.uv_layers.get(l.name),l) for l in mesh.uv_layers if source.uv_layers.get(l.name)]
    if not layers:return
    source.calc_loop_triangles();triangles=list(source.loop_triangles)
    if not triangles:return
    tree=BVHTree.FromPolygons([v.co for v in source.vertices],[tuple(t.vertices) for t in triangles],all_triangles=True)
    mesh.calc_loop_triangles();output_tris={}
    for tri in mesh.loop_triangles:output_tris.setdefault(tri.polygon_index,[]).append(tri)
    marked={i for i,m in enumerate(mesh.materials) if m==marker};changed=skipped=0
    def weights(p,a,b,c):
        v0=b-a;v1=c-a;v2=p-a;d00=v0.dot(v0);d01=v0.dot(v1);d11=v1.dot(v1);d20=v2.dot(v0);d21=v2.dot(v1);den=d00*d11-d01*d01
        if abs(den)<1e-20:return None
        beta=(d11*d20-d01*d21)/den;gamma=(d00*d21-d01*d20)/den;return (1-beta-gamma,beta,gamma)
    for face in mesh.polygons:
        if face.material_index in marked:continue
        tris=output_tris.get(face.index,[])
        if not tris:skipped+=1;continue
        t=tris[0];center=sum((mesh.vertices[i].co for i in t.vertices),Vector())/3;hits=tree.find_nearest_range(center,tolerance*4);possible=[]
        output_material=mesh.materials[face.material_index] if face.material_index<len(mesh.materials) else None
        for hit in hits:
            tri=triangles[hit[2]];sface=source.polygons[tri.polygon_index];source_material=source.materials[sface.material_index] if sface.material_index<len(source.materials) else None
            if output_material!=source_material or face.normal.dot(sface.normal)<.999:continue
            a,b,c=[source.vertices[i].co for i in tri.vertices];normal=(b-a).cross(c-a)
            if normal.length<1e-12:continue
            normal.normalize();eps=min(.001,max(1e-6,tolerance/max((b-a).length,(c-a).length,1e-9)*4));ws=[];valid=True
            for li in face.loop_indices:
                p=mesh.vertices[mesh.loops[li].vertex_index].co;w=weights(p,a,b,c)
                if w is None or min(w)<-eps or max(w)>1+eps or abs(normal.dot(p-a))>tolerance*4:valid=False;break
                ws.append(w)
            if not valid:continue
            predictions=[];diffs=[]
            for sl,ol in layers:
                suv=[sl.data[k].uv.copy() for k in tri.loops];values=[suv[0]*w[0]+suv[1]*w[1]+suv[2]*w[2] for w in ws];predictions.append((ol,values))
                diffs.extend((ol.data[li].uv-pred).length for li,pred in zip(face.loop_indices,values))
            score=sorted(diffs)[len(diffs)//2] if diffs else 0;possible.append((score,predictions,tri))
        if not possible:
            # A Boolean polygon may span several loop triangles of a single
            # original n-gon. Keep material and UV islands completely separate.
            prediction=polygon_predictions(mesh,face,source,triangles,tree,layers,hits,output_material,tolerance*4)
            if not prediction:skipped+=1;continue
            possible.append((0.,prediction))
        possible.sort(key=lambda q:q[0])
        if len(possible)>1 and abs(possible[0][0]-possible[1][0])<1e-7:
            first=possible[0][1];second=possible[1][1]
            if any((v-w).length>1e-5 for (_,aa),(_,bb) in zip(first,second) for v,w in zip(aa,bb)):
                # A sliver along a seam can fall within the loose bounds of
                # both triangles. Require unique strict geometric containment.
                strict=[]
                for _,_,candidate in possible:
                    xyz=[source.vertices[i].co for i in candidate.vertices]
                    ws=[_project(mesh.vertices[i].co,*xyz,tolerance) for i in face.vertices]
                    if any(w is None or min(w)<-1.e-7 for w in ws):
                        continue
                    values=[(ol,[Vector(tuple(math.fsum(sl.data[loop].uv[k]*w for loop,w in zip(candidate.loops,weights)) for k in range(2))) for weights in ws]) for sl,ol in layers]
                    strict.append((0.,values))
                if len(strict)!=1:
                    skipped+=1;continue
                possible=strict
        for ol,values in possible[0][1]:
            for li,pred in zip(face.loop_indices,values):
                if (ol.data[li].uv-pred).length>1e-6:changed+=1
                ol.data[li].uv=pred
    mesh['_xl_fixed_uv_corrected_loops']=changed;mesh['_xl_fixed_uv_unresolved_faces']=skipped

def _color_source(mesh):
    if not mesh.color_attributes:
        return None
    mesh.calc_loop_triangles()
    triangles = {}
    for tri in mesh.loop_triangles:
        triangles.setdefault(tri.polygon_index, []).append((tuple(tri.vertices), tuple(tri.loops)))
    return triangles


def _transfer_colors(src, dst, faces, triangles, inverse=None):
    """Sample linear RGBA on the originating source face, never across a seam."""
    if triangles is None:
        return
    source = src.color_attributes
    target = dst.color_attributes
    active = source.active_color.name if source.active_color else None
    render = source[source.render_color_index].name if 0 <= source.render_color_index < len(source) else None
    for layer in source:
        if layer.name not in target:
            target.new(name=layer.name, type=layer.data_type, domain=layer.domain)
    missing = 0
    channels = []
    for layer in source:
        other = target.get(layer.name)
        if other is None or other.domain != layer.domain or other.data_type != layer.data_type:
            missing += 1
        else:
            channels.append((layer, other))
    if active and active in target:
        target.active_color_index = target.find(active)
    if render and render in target:
        target.render_color_index = target.find(render)
    coords = [(inverse @ v.co if inverse is not None else v.co.copy()) for v in dst.vertices]
    scale = max((v.co.length for v in src.vertices), default=1.)
    tolerance = max(1.e-9, scale * 3.e-6)
    for f, origin in zip(dst.polygons, faces):
        if origin is None:
            continue
        for li in f.loop_indices:
            vi = dst.loops[li].vertex_index
            p = coords[vi]
            best = None
            for vertices, loops in triangles.get(origin, ()):
                w = _project(p, *(src.vertices[i].co for i in vertices), tolerance)
                if w is not None and (best is None or min(w) > best[0]):
                    best = min(w), w, vertices, loops
            if best is None:
                missing += 1
                continue
            _, weights, vertices, loops = best
            for layer, other in channels:
                point = layer.domain == 'POINT'
                values = [tuple(layer.data[i].color) for i in (vertices if point else loops)]
                other.data[vi if point else li].color = tuple(
                    math.fsum(w * v[k] for w, v in zip(weights, values)) for k in range(4))
    if missing:
        dst['_xl_color_unresolved'] = missing



def _cut_uv(mesh, marker, interior_material, points, index, gap, world, uv_scale, tolerance):
    """Project opposite cuts in the same world-space frame."""
    marker_slots={i for i,material in enumerate(mesh.materials) if material==marker}
    layer=mesh.uv_layers.active or mesh.uv_layers.new(name='UVMap')
    attr=mesh.attributes.get('fracture_neighbor_id')
    if attr is not None:mesh.attributes.remove(attr)
    attr=mesh.attributes.new('fracture_neighbor_id','INT','FACE')
    for item in attr.data:item.value=-1
    normal_matrix=world.to_3x3().inverted().transposed()
    for face in mesh.polygons:
        if face.material_index not in marker_slots:continue
        center=sum((mesh.vertices[v].co for v in face.vertices),Vector())/len(face.vertices)
        candidates=[]
        for j,q in enumerate(points):
            if j==index:continue
            d=q-points[index];length=d.length
            if length<1e-10:continue
            wd=world.to_3x3() @ d
            n=world.to_3x3().transposed() @ wd.normalized();mid=n.dot((q+points[index])*.5)
            candidates.append((abs(n.dot(center)-mid+gap),j))
        if not candidates or min(candidates)[0]>tolerance:
            raise RuntimeError('无法可靠识别切面邻片，请调整过于贴边的点源或物体尺度')
        _,neighbor=min(candidates);attr.data[face.index].value=neighbor
        a,b=sorted((index,neighbor));world_direction=(world.to_3x3() @ (points[b]-points[a])).normalized();local_normal=(world.to_3x3().transposed() @ world_direction).normalized()
        normal=(normal_matrix@local_normal).normalized();axes=(Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1)))
        ref=min(axes,key=lambda axis:abs(axis.dot(normal)));u=ref.cross(normal).normalized();v=normal.cross(u).normalized()
        for li in face.loop_indices:
            pos=world@mesh.vertices[mesh.loops[li].vertex_index].co
            layer.data[li].uv=(pos.dot(u)*uv_scale,pos.dot(v)*uv_scale)
    for slot in marker_slots:mesh.materials[slot]=interior_material

"""Restore existing UV seam flags on subedges of the evaluated source."""
def _seam_index(src, matrix=None):
    # Build the tree once per fracture. Leave the optional edge attribute absent
    # if none of the source edges were marked.
    segments=[]
    for edge in src.edges:
        if not edge.use_seam:continue
        a,b=(tuple(src.vertices[i].co if matrix is None else matrix @ src.vertices[i].co) for i in edge.vertices)
        delta=tuple(y-x for x,y in zip(a,b))
        squared=math.fsum(v*v for v in delta)
        if squared<=1e-24:continue
        lo=tuple(min(x,y) for x,y in zip(a,b))
        hi=tuple(max(x,y) for x,y in zip(a,b))
        segments.append((lo,hi,a,delta,squared))
    if not segments:return None
    def node(items):
        low=tuple(min(t[0][k] for t in items) for k in range(3))
        high=tuple(max(t[1][k] for t in items) for k in range(3))
        if len(items)<=8:return (low,high,items,None)
        axis=max(range(3),key=lambda i:high[i]-low[i])
        items.sort(key=lambda t:t[0][axis]+t[1][axis])
        m=len(items)//2
        return (low,high,None,(node(items[:m]),node(items[m:])))
    return node(segments)

def _restore_seams(mesh,index,marker):
    if index is None:return
    inner_slots={i for i,m in enumerate(mesh.materials) if m==marker}
    if marker is None:
        neighbor=mesh.attributes['fracture_neighbor_id']
        outside={mesh.loops[li].edge_index for f in mesh.polygons if neighbor.data[f.index].value<0 for li in f.loop_indices}
    else:
        outside={mesh.loops[li].edge_index for f in mesh.polygons if f.material_index not in inner_slots for li in f.loop_indices}
    span=max(index[1][k]-index[0][k] for k in range(3))
    eps=max(1e-10,span*4e-7)
    for edge_id in outside:
        edge=mesh.edges[edge_id]
        if edge.use_seam:continue
        p,q=(tuple(mesh.vertices[i].co) for i in edge.vertices)
        size=math.dist(p,q)
        if size<=eps*4:continue
        low=tuple(min(x,y)+eps for x,y in zip(p,q))
        high=tuple(max(x,y)-eps for x,y in zip(p,q))
        stack=[index];match=False
        while stack and not match:
            a,b,items,children=stack.pop()
            if any(a[k]>low[k] or b[k]<high[k] for k in range(3)):continue
            if children:
                stack.extend(children)
                continue
            for lo,hi,origin,d,length2 in items:
                if any(lo[k]>low[k] or hi[k]<high[k] for k in range(3)):continue
                tol=min(eps,size*1e-4,math.sqrt(length2)*1e-5)
                def projects(x):
                    w=tuple(v-u for v,u in zip(x,origin))
                    t=max(0.,min(1.,math.fsum(u*v for u,v in zip(w,d))/length2))
                    return math.fsum((u-t*v)**2 for u,v in zip(w,d))<=tol*tol
                if projects(p) and projects(q):
                    match=True
                    break
        if match:edge.use_seam=True


def _match_junctions(parts,world,points,scale):
    # Only a complete, isolated triple at the skin. Never weld within a mesh.
    linear=world.to_3x3()
    normal_matrix=linear.inverted().transposed()
    groups={}
    for part in parts:
        m=part.data
        own=m.attributes['fracture_id'].data[0].value
        nb=m.attributes['fracture_neighbor_id'].data
        links={}
        for f in m.polygons:
            for li in f.loop_indices:
                links.setdefault(m.loops[li].vertex_index,[]).append((li,nb[f.index].value))
        for vi,loops in links.items():
            ids={j for _,j in loops}
            if len(ids)!=3 or -1 not in ids:continue
            key=tuple(sorted((ids-{-1})|{own}))
            co=m.vertices[vi].co.copy()
            groups.setdefault(key,[]).append((own,m,vi,loops,co))
    for key,rows in groups.items():
        if len(key)!=3:continue
        for item in rows:
            if item[0]!=key[0]:continue
            def distance(a,b):return (linear@(a[4]-b[4])).length
            near=[r for r in rows if distance(r,item)<1.e-5]
            if len(near)!=3 or sorted(r[0] for r in near)!=list(key):continue
            if any(distance(a,b)<2.e-5 for a in near for b in rows if b[0:3] not in [r[0:3] for r in near]):continue
            spread=max(distance(a,b) for a in near for b in near)
            if not 2.e-6<spread<1.e-5:continue
            # Pick an existing surface point with minimum worst displacement.
            chosen=min(near,key=lambda a:max(distance(a,b) for b in near))[4]
            if any((linear@(m.vertices[k].co-co)).length<spread*32 for own,m,vi,loops,co in near for e in m.edges if vi in e.vertices[:] for k in e.vertices if k!=vi):continue
            for own,m,vi,loops,co in near:
                m.vertices[vi].co=chosen
                for li,j in loops:
                    if j<0:continue
                    a,b=sorted((own,j))
                    wd=(linear@(points[b]-points[a])).normalized()
                    n=(normal_matrix@(linear.transposed()@wd).normalized()).normalized()
                    ref=min((Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))),key=lambda axis:abs(axis.dot(n)))
                    u=ref.cross(n).normalized();v=n.cross(u).normalized()
                    pos=world@chosen
                    m.uv_layers.active.data[li].uv=(pos.dot(u)*scale,pos.dot(v)*scale)
                m.update()


def fracture(source,gap,seed_points,interior_material):
    uv_scale=1.
    bpy.context.view_layer.update()
    if abs(source.matrix_world.to_3x3().determinant())<1e-12:raise ValueError('Object transform must be invertible for world-space cut UV')
    points=[Vector(p) for p in seed_points]
    if not 1<=len(points)<=64 or any(len(p)!=3 or not all(math.isfinite(v) for v in p) for p in points):
        raise ValueError('Point source must contain 1..64 finite 3D points')
    if any((a-b).length<1e-8 for i,a in enumerate(points) for b in points[i+1:]):
        raise ValueError('Point source contains coincident points')
    count=len(points)
    deps=bpy.context.evaluated_depsgraph_get();ev=source.evaluated_get(deps);src=bpy.data.meshes.new_from_object(ev,preserve_all_data_layers=True,depsgraph=deps)
    bm=bmesh.new();bm.from_mesh(src)
    if not bm.faces or any(not e.is_manifold for e in bm.edges):bm.free();bpy.data.meshes.remove(src);raise ValueError('Source must be a closed manifold mesh')
    if bm.calc_volume(signed=True)<0:
        bmesh.ops.reverse_faces(bm,faces=list(bm.faces));bm.to_mesh(src);src.update()
    quads=[face for face in bm.faces if len(face.verts)==4]
    if quads:
        bmesh.ops.triangulate(bm,faces=quads,quad_method='FIXED',ngon_method='BEAUTY')
        bm.to_mesh(src);src.update()
    bm.free();lo=Vector(tuple(min(v.co[i] for v in src.vertices) for i in range(3)));hi=Vector(tuple(max(v.co[i] for v in src.vertices) for i in range(3)))
    if min(hi[i]-lo[i] for i in range(3))<1e-8:bpy.data.meshes.remove(src);raise ValueError('Source has degenerate bounds')
    center=(lo+hi)*0.5;results=[];marker=bpy.data.materials.new('_XL_Fracture_InternalMarker');tolerance=max((hi-lo).length,1.)*1e-5
    try:
        seam_tree=_seam_index(src)
        colors = _color_source(src)
        if colors is not None:
            provenance = src.attributes.new('_xl_color_face', 'INT', 'FACE')
            color_key = provenance.name
            for i, value in enumerate(provenance.data):
                value.value = i + 1
        for i in range(count):
            linear=source.matrix_world.to_3x3();unit=all(abs(linear[r][c]-(1. if r==c else 0.))<1e-12 for r in range(3) for c in range(3))
            cell=_cell_mesh(points,i,lo,hi,gap,None if unit else linear)
            if cell is None:continue
            cutter=temp=temp_mesh=None
            try:
                cell.materials.append(marker);cutter=bpy.data.objects.new('_cell_tmp',cell);bpy.context.collection.objects.link(cutter)
                temp_mesh=src.copy();temp=bpy.data.objects.new('_source_tmp',temp_mesh);bpy.context.collection.objects.link(temp)
                mod=temp.modifiers.new('intersection','BOOLEAN');mod.operation='INTERSECT';mod.solver='EXACT';mod.object=cutter
                if hasattr(mod,'material_mode'):mod.material_mode='TRANSFER'
                bpy.context.view_layer.update();evaluated=temp.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=bpy.data.meshes.new_from_object(evaluated,preserve_all_data_layers=True,depsgraph=bpy.context.evaluated_depsgraph_get())
            finally:
                if temp is not None:bpy.data.objects.remove(temp,do_unlink=True)
                if temp_mesh is not None:bpy.data.meshes.remove(temp_mesh)
                if cutter is not None:bpy.data.objects.remove(cutter,do_unlink=True)
                bpy.data.meshes.remove(cell)
            if not mesh.polygons:bpy.data.meshes.remove(mesh);continue
            try:
                _restore_seams(mesh,seam_tree,marker)
                _repair_fixed_source_uv(mesh,src,marker,tolerance)
                _cut_uv(mesh,marker,interior_material,points,i,gap,source.matrix_world,uv_scale,tolerance)
                if colors is not None:
                    tag = mesh.attributes.get(color_key)
                    if tag is None:
                        mesh['_xl_color_unresolved'] = len(mesh.polygons)
                    else:
                        nb = mesh.attributes['fracture_neighbor_id']
                        origins = [tag.data[f.index].value - 1 if nb.data[f.index].value < 0 else None for f in mesh.polygons]
                        mesh.attributes.remove(tag)
                        _transfer_colors(src, mesh, origins, colors)
            except Exception:
                bpy.data.meshes.remove(mesh);raise
            if source.matrix_world.to_3x3().determinant()<0:
                flip=bmesh.new();flip.from_mesh(mesh);bmesh.ops.reverse_faces(flip,faces=list(flip.faces));flip.to_mesh(mesh);flip.free();mesh.update()
            attr=mesh.attributes.get('fracture_id')
            if attr is not None and (attr.domain!='FACE' or attr.data_type!='INT'):
                mesh.attributes.remove(attr);attr=None
            if attr is None:attr=mesh.attributes.new('fracture_id','INT','FACE')
            for item in attr.data:item.value=i
            obj=bpy.data.objects.new(f'Voronoi_{i:03d}',mesh);bpy.context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy()
            results.append(obj)
        # Empty intersections can also come from touching evaluated shells.
        # Diagnose only after failure. Never weld or edit a tuned modifier.
        if not results and not gap and source.modifiers:
            step=max(hi-lo)*1.e-6
            seen=set()
            for v in src.vertices:
                key=tuple(round((v.co[k]-lo[k])/step) for k in range(3))
                if key in seen:
                    raise ValueError('求交失败，修改器结果存在重合或极近顶点。请检查旧碎块是否贴合，可在副本上适当增大展开量后重试')
                seen.add(key)
        if not gap and len(results)>=3:
            _match_junctions(results,source.matrix_world,points,uv_scale)
    except Exception:
        for obj in results:
            mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
        raise
    finally:
        bpy.data.meshes.remove(src)
        if marker.users==0:bpy.data.materials.remove(marker)
    # Make the final object's assigned transform observable immediately to API callers.
    bpy.context.view_layer.update()
    return results

def clip(poly,n,dist):
 out=[];crossings=[]
 for a,b in zip(poly,poly[1:]+poly[:1]):
  da=n.dot(a[0])-dist;db=n.dot(b[0])-dist;ia=da<=1e-7;ib=db<=1e-7
  if ia:out.append(a)
  if ia!=ib:
   t=da/(da-db);v=(a[0].lerp(b[0],t),a[1].lerp(b[1],t));out.append(v);crossings.append(v[0])
 return out,crossings
def _planar_convex_face(face):
    # Only admit a single planar ring. Each directed edge must support
    # the entire polygon, so reflex and self-crossing caps cannot pass.
    normal = face.normal
    points = [v.co for v in face.verts]
    radius = max((p - points[0]).length for p in points)
    if not radius or normal.length_squared < .99:
        return False
    tol = radius * 1.e-6
    if any(abs((p - points[0]).dot(normal)) > tol for p in points):
        return False
    for a, b in zip(points, points[1:] + points[:1]):
        inward = normal.cross(b - a)
        if inward.length <= tol:
            return False
        inward.normalize()
        if any((p - a).dot(inward) < -tol for p in points):
            return False
    return True


def supported(source,dual=False):
 if source.type!='MESH' or source.modifiers or len(source.data.uv_layers)!=(2 if dual else 1):return False,'requires unmodified mesh with one UV layer'
 mesh=source.data;bm=bmesh.new();bm.from_mesh(mesh)
 if not bm.faces or any(not e.is_manifold for e in bm.edges):bm.free();return False,'source not closed'
 sign=1 if bm.calc_volume(signed=True)>0 else -1;tol=max((v.co.length for v in bm.verts),default=1)*1e-5
 for f in bm.faces:
  if len(f.verts)>4 and (not dual or not _planar_convex_face(f)):
   bm.free();return False,'requires planar convex caps'
  if not f.is_valid or any((v.co-f.verts[0].co).dot(f.normal)*sign>tol for v in bm.verts):bm.free();return False,'source not convex or face unsupported'
 bm.free();return True,''
# C4D 2027 source-matched brackets (world units), independent of source scale.
MAX_EXTERNAL=500

def dense_face_limit(count):
 return min(512,64000//count)

MERGE_SQUARED=5.e-7
DEFAULT_DISTANCE=math.sqrt(MERGE_SQUARED)
def _float32(v):
 return struct.unpack('f',struct.pack('f',v))[0]

PRECISE_KEY='xl_seed_local64'
def _validated_coordinates(values,stored):
 if not isinstance(values,(list,tuple)) or len(values)!=len(stored):return None
 result=[]
 for row,actual in zip(values,stored):
  if not isinstance(row,(list,tuple)) or len(row)!=3:return None
  if any(type(v) not in (int,float) or not math.isfinite(v) or _float32(v)!=a for v,a in zip(row,actual)):return None
  result.append(tuple(float(v) for v in row))
 return result

def preserve_seed_precision(point,local_coordinates):
 """Optional importer hook. Call only on the newly created point object.
 Existing objects are never written to during fracture. Local double precision
 is used only if every component still rounds to the current stored vertex.
 """
 stored=[tuple(v.co) for v in point.data.vertices]
 coords=_validated_coordinates(local_coordinates,stored)
 if coords is None or not 1<=len(stored)<=MAX_EXTERNAL:raise ValueError('Point source and high precision coordinates disagree')
 point[PRECISE_KEY]=json.dumps(coords,allow_nan=False,separators=(',',':'))

def seed_coordinates(point):
 stored=[tuple(v.co) for v in point.data.vertices]
 raw=point.get(PRECISE_KEY)
 if isinstance(raw,str) and len(raw)<65536 and 1<=len(stored)<=MAX_EXTERNAL:
  try:
   coords=_validated_coordinates(json.loads(raw),stored)
   if coords is not None:return coords,True
  except (ValueError,OverflowError,TypeError,RecursionError,struct.error):pass
 return stored,False

def retained_seeds(point,origin,threshold):
 # Compare local differences transformed by the linear part only. Translation
 # cancels analytically, even if two world float32 positions would be identical.
 M=point.matrix_world
 local,_=seed_coordinates(point)
 if not 1<=len(local)<=MAX_EXTERNAL or not all(math.isfinite(x) for v in local for x in v):
  return [],[]
 def linear(d):
  return tuple(math.fsum(M[i][j]*d[j] for j in range(3)) for i in range(3))
 def distance_squared(a,b):
  delta=linear(tuple(x-y for x,y in zip(a,b)))
  return math.fsum(v*v for v in delta)
 # RNA stores the distance slider as float32. Restore the exact squared
 # default only for that value. No padding across the measured bracket.
 limit=MERGE_SQUARED if threshold in (DEFAULT_DISTANCE,_float32(DEFAULT_DISTANCE)) else threshold*threshold
 keep=[]
 if len(local)>80:
  # Broad phase only. The XL world-space comparison and last-wins rule
  # still decide every possible match, including the exact default bracket.
  import numpy as np
  coords=np.asarray(local,dtype=np.float64)
  matrix=np.asarray([tuple(M[i])[:3] for i in range(3)])
  xyz=coords@matrix.T
  slack=1.e-12*max(1.,np.max(np.abs(coords))*np.max(np.abs(matrix)))
  if not np.isfinite(xyz).all():raise ValueError('点源坐标超出可用范围')
  alive=np.zeros(len(local),dtype=bool)
  for i in reversed(range(len(local))):
   close=alive & (np.abs(xyz[:,0]-xyz[i,0])<=math.sqrt(limit)+slack)
   if all(distance_squared(local[i],local[j])>limit for j in np.flatnonzero(close)):
    alive[i]=True
    keep.append(i)
 else:
  for i in reversed(range(len(local))):
   if all(distance_squared(local[i],local[j])>limit for j in keep):
    keep.append(i)
 keep.reverse()
 offset=tuple(M[i][3]-origin[i] for i in range(3))
 coords=[tuple(math.fsum((a,b)) for a,b in zip(offset,linear(local[i]))) for i in keep]
 return coords,keep

def tangent_bias(polys,seeds,gap,enabled):
 # Paired displacement of ONE common plane. Never offset both faces
 # independently. Empirical support-edge and support-vertex relief lengths
 # are approximate world units measured in the 2027 tangent calibration.
 if not enabled or gap or len(seeds)!=2:return 0.
 a,b=seeds
 n=(b-a).normalized()
 mid=n.dot((a+b)*.5)
 signed={tuple(p):n.dot(p)-mid for poly,_,__ in polys for p,_ in poly}
 lo=min(signed.values());hi=max(signed.values());span=hi-lo
 if span<1e-4:return 0.
 # Only near the outer support, not a plane crossing internal vertices.
 side=1 if hi < -lo else -1
 depth=min(hi,-lo)
 # Allow for roundoff of a nominally tangent projection, not a resolved miss.
 band=min(1.e-6,span*5.e-7)
 if depth < -min(band,span*6.e-8) or depth>band:return 0.
 contacts=sum(depth-side*d<=band for d in signed.values())
 if contacts>=3:
  # A coplanar support face (Wide42). Require a full polygon, a genuine
  # tangent and a bounded shift. This is an approximate relief, not a gap.
  if abs(depth)>min(band,span*6.e-8):return 0.
  if not any(all(depth-side*signed[tuple(p)]<=band for p,_ in poly) for poly,_,__ in polys):return 0.
  return -side*min(4.28708078e-4,span*.025)
 if contacts not in (1,2):return 0.
 relief=1.43107e-4 if contacts==2 else 1.785e-4
 return -side*min(relief,span*1.e-3)

class _DenseSites:
 """Seed the clip by proximity, then certify against every remaining plane."""
 def __init__(self,sites):
  import numpy as np
  from mathutils.kdtree import KDTree
  self.xyz=np.asarray(sites,dtype=np.float64)
  self.tree=KDTree(len(sites))
  for i,p in enumerate(sites):self.tree.insert(p,i)
  self.tree.balance()
  self.scale=float(np.abs(self.xyz).max())

 def planes(self,idx,gap,current,eps):
  import numpy as np
  p=self.xyz[idx]
  left=np.ones(len(self.xyz),dtype=bool)
  left[idx]=False
  for _,j,_ in self.tree.find_n(tuple(p),9):
   if left[j]:
    left[j]=False
    yield j
  # For a convex polytope each affine distance attains its maximum at a
  # vertex. Clip the worst remaining violation at each vertex, then recheck
  # the smaller cell. No fixed K cutoff. Include tied/near-contact planes.
  delta=self.xyz-p
  lengths=np.linalg.norm(delta,axis=1)
  if np.any(lengths[left]==0):raise ValueError('indistinguishable sites')
  pad=max(4*eps,self.scale*1.e-12,abs(gap)*1.e-12)
  while left.any():
   vertices=np.asarray(list(dict.fromkeys(r for face,_,__ in current() for r,_ in face)))
   ids=np.flatnonzero(left)
   normal=delta[ids]/lengths[ids,None]
   signed=(vertices-p)@normal.T - (lengths[ids]*.5-gap)
   if not np.isfinite(signed).all():raise ValueError('裁剪距离超出可用范围')
   winners=np.argmax(signed,axis=1)
   candidates=set(ids[winners[signed.max(axis=1)>=-pad]].tolist())
   if not candidates:break
   for j in sorted(candidates,key=lambda j:(lengths[j],j)):
    left[j]=False
    yield j

def _clip_many(polys,sites,idx,gap,inside_index,origin,index=None):
 # A shallow intersection of two bisectors amplifies even a single-precision
 # rounding error. Keep coordinates in double until the last cut. Share a
 # position per undirected edge per clip, but interpolate UVs per face corner.
 def dot(p,q):return math.fsum(a*b for a,b in zip(p,q))
 def sub(p,q):return tuple(a-b for a,b in zip(p,q))
 def lerp(p,q,t):return tuple(a+t*(b-a) for a,b in zip(p,q))
 fragments=[([(tuple(p),tuple(uv)) for p,uv in face],m,k) for face,m,k in polys]
 scale=max(math.hypot(*p) for face,_,__ in fragments for p,_ in face)
 eps=max(1.e-15,scale*1.e-12)
 axes=[Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))]
 order=index.planes(idx,gap,lambda:fragments,eps) if index is not None else range(len(sites))
 for j in order:
  if idx==j:continue
  q=sites[j]
  p=sites[idx]
  length=math.dist(p,q)
  if not length:raise ValueError('indistinguishable sites')
  n=tuple(v/length for v in sub(q,p))
  dist=dot(n,lerp(p,q,.5))-gap
  distances={r:dot(n,r)-dist for face,_,__ in fragments for r,_ in face}
  if max(distances.values())<=eps:continue
  if min(distances.values())>=-eps:return []
  distances={p:(0. if abs(d)<=eps else d) for p,d in distances.items()}
  cache={};boundary={};clipped=[]
  for face,material,neighbor in fragments:
   polygon=[]
   for (a,ua),(b,ub) in zip(face,face[1:]+face[:1]):
    da,db=distances[a],distances[b]
    if da<=0.:
     polygon.append((a,ua))
     if da==0.:boundary[a]=None
    if (da<0.<db) or (db<0.<da):
     key=(a,b) if a<b else (b,a)
     t=da/(da-db)
     if key not in cache:cache[key]=lerp(a,b,t)
     r=cache[key];boundary[r]=None
     polygon.append((r,lerp(ua,ub,t)))
   if len(polygon)>=3:clipped.append((polygon,material,neighbor))
  if len(boundary)<3:raise ValueError('incomplete clipping boundary')
  center=tuple(math.fsum(r[k] for r in boundary)/len(boundary) for k in range(3))
  normal=Vector(n)
  u=min(axes,key=lambda a:abs(a.dot(normal))).cross(normal).normalized()
  v=normal.cross(u)
  loop=sorted(boundary,key=lambda r:math.atan2(dot(sub(r,center),v),dot(sub(r,center),u)))
  # Reversing the normal reverses U, while V remains unchanged.
  cu=u if idx<j else -u
  cap=[(r,(dot(r,cu)+dot(origin,cu),dot(r,v)+dot(origin,v))) for r in loop]
  clipped.append((cap,inside_index,j))
  fragments=clipped
 return [([(Vector(p),Vector(uv)) for p,uv in face],m,k) for face,m,k in fragments]

def _local_cap(mesh, signed, side, shift, span):
    # A concave body may have several disjoint sections. Only isolate a
    # single corner or edge. All uncut polygons and hole boundaries survive.
    distances = [side * (d - shift) for d in signed]
    if any(abs(d) <= span * 1.e-12 for d in distances):
        return False
    tip = {i for i,d in enumerate(distances) if d > 0.}
    if len(tip) not in (1, 2):
        return False
    if len(tip) == 2 and not any(set(e.vertices) == tip for e in mesh.edges):
        return False
    ring = {}
    for face in mesh.polygons:
        indices = list(face.vertices)
        if tip.isdisjoint(indices):
            continue
        coords = [mesh.vertices[i].co for i in indices]
        scale = max((p-coords[0]).length for p in coords)
        if not scale or face.normal.length_squared < .99 or any(
                abs((p-coords[0]).dot(face.normal)) > scale * 1.e-6 for p in coords):
            return False
        # Every clipped polygon must supply exactly one section segment.
        edges = [tuple(sorted((i,j))) for i,j in zip(indices,indices[1:]+indices[:1])
                 if (i in tip) != (j in tip)]
        if len(edges) != 2:
            return False
        a,b = edges
        ring.setdefault(a, set()).add(b)
        ring.setdefault(b, set()).add(a)
    if len(ring) not in (3, 4) or any(len(adj) != 2 for adj in ring.values()):
        return False
    # A degree-two simple graph with three or four nodes is one cycle.
    # Check its actual order before using the convex cut-face projection.
    cycle = [min(ring)]
    while len(cycle) < len(ring):
        cycle.append(min(ring[cycle[-1]].difference(cycle)))
    section = []
    for i,j in cycle:
        t = distances[i] / (distances[i] - distances[j])
        a,b = mesh.vertices[i].co, mesh.vertices[j].co
        section.append(tuple(float(x) + t*(float(y)-x) for x,y in zip(a,b)))
    turns = []
    for i,p in enumerate(section):
        a = [x-y for x,y in zip(p,section[i-1])]
        b = [x-y for x,y in zip(section[(i+1)%len(section)],p)]
        turns.append(tuple(a[k-2]*b[k-1]-a[k-1]*b[k-2] for k in range(3)))
    return all(math.fsum(a*b for a,b in zip(turns[0],n)) > 0. for n in turns)


def _dual_boundary(source, points, gap, relief):
    # Return (paired offset, both pieces required). Unsupported topologies
    # may use the Boolean route, but cannot silently drop a positive sliver.
    if gap or len(points)!=2 or source.modifiers or len(source.data.uv_layers)!=2:
        return None, False
    a,b = points
    delta = tuple(y-x for x,y in zip(a,b))
    length = math.hypot(*delta)
    if not length:
        return None, False
    mid = tuple((x+y)*.5 for x,y in zip(a,b))
    linear = source.matrix_world.to_3x3()
    signed = []
    for vert in source.data.vertices:
        p = [math.fsum(row[k]*vert.co[k] for k in range(3)) for row in linear]
        signed.append(math.fsum((p[k]-mid[k])*delta[k] for k in range(3))/length)
    if not signed:
        return None, False
    high,low = max(signed),min(signed)
    span = high-low
    depth = min(high,-low)
    if depth < 0 or not span or depth > span*1.e-5:
        return None, False
    if not depth and not relief:
        return None, False
    side = 1 if high < -low else -1
    band = min(1.e-6,span*5.e-7)
    shift = 0.
    if relief and span >= 1.e-4 and depth <= band:
        hits = sum(depth-side*d<=band for d in signed)
        if hits in (1,2):
            shift = -side*min(1.43107e-4 if hits==2 else 1.785e-4,span*1.e-3)
    if not depth and not shift:
        return None, False
    if not supported(source,True)[0] and not _local_cap(source.data, signed, side, shift, span):
        return None, depth > 0.
    return shift, True


def create(source,world_points,gap,inside,relief=True,dual_shift=None):
 mesh=source.data;matrix=source.matrix_world.copy();origin=matrix.translation.copy();matrix.translation=(0,0,0);det=matrix.to_3x3().determinant();uv=mesh.uv_layers.active;polys=[]
 dual=dual_shift is not None
 def corner(i):
  if dual:return tuple(value for layer in mesh.uv_layers for value in layer.data[i].uv)
  return uv.data[i].uv.copy()
 for f in mesh.polygons:
  poly=[(matrix@mesh.vertices[mesh.loops[i].vertex_index].co,corner(i)) for i in f.loop_indices]
  if det<0:poly.reverse()
  polys.append((poly,f.index,-1))
 colors=_color_source(mesh)
 seam_tree=_seam_index(mesh,matrix)
 bias=dual_shift if dual else tangent_bias(polys,[Vector(q) for q in world_points],gap,relief)
 # Keep the previously validated paired tangent construction. For ordinary
 # cuts, including large two-site solids, avoid float32 edge interpolation.
 # The legacy tangent cap welds crossings within 1e-5 world units.
 # For smaller reliefs use the double precision edge cache for both cells.
 small_bias = dual or bool(bias and abs(bias) < 1.e-5)
 if bias and not small_bias:world_points=[Vector(q) for q in world_points]
 index=_DenseSites(world_points) if len(world_points)>80 else None
 out=[]
 try:
  for idx,p in enumerate(world_points):
   many=not bias or small_bias
   offset=gap-(bias if idx==0 else -bias) if small_bias else gap
   fragments=_clip_many(polys,world_points,idx,offset,max(1,len(mesh.materials)),origin,index) if many else [(list(q),m,k) for q,m,k in polys]
   for j,q in enumerate(() if many else world_points):
    if j==idx:continue
    n=(q-p).normalized();dist=n.dot((q+p)*.5)-gap+(bias if idx==0 else -bias);new=[];points=[]
    for poly,mat,neighbor in fragments:
     clipped,crossings=clip(poly,n,dist)
     if len(clipped)>=3:new.append((clipped,mat,neighbor))
     for v in crossings:
      if all((v-z).length>1e-5 for z in points):points.append(v)
    if len(points)>=3:
     center=sum(points,Vector())/len(points);axes=[Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))];u=min(axes,key=lambda a:abs(a.dot(n))).cross(n).normalized();v=n.cross(u);points.sort(key=lambda z:math.atan2((z-center).dot(v),(z-center).dot(u)));canonical=n if idx<j else -n;cu=min(axes,key=lambda a:abs(a.dot(canonical))).cross(canonical).normalized();cv=canonical.cross(cu);new.append(([(z,Vector((z.dot(cu)+origin.dot(cu),z.dot(cv)+origin.dot(cv)))) for z in points],max(1,len(mesh.materials)),j))
    fragments=new
    if not fragments:break
   if not fragments:continue
   weld=1.e-15 if dual or index is not None else min(1.e-6,abs(bias)*.01) if small_bias else 1.e-6
   verts=[];faces=[];uvs=[];mats=[];neighbors=[]
   for poly,mat,neighbor in fragments:
    face=[]
    for v,z in poly:
     hit=next((k for k,p0 in enumerate(verts) if (v-p0).length<weld),None)
     if hit is None:hit=len(verts);verts.append(v.copy())
     if not face or face[-1]!=hit:face.append(hit)
    if dual and len(face)!=len(poly):
     raise RuntimeError('双 UV 微片角点重合，无法安全传递 UV，请将切面向内移动')
    if len(face)<3 or len(set(face))!=len(face):raise ValueError('degenerate clipped face')
    faces.append(face);uvs.append([z for _,z in poly]);mats.append(mat);neighbors.append(neighbor)
   m=bpy.data.meshes.new('XL_Convex_Fragment');m.from_pydata(verts,[],faces);m.update();bm=bmesh.new();bm.from_mesh(m);valid=bool(bm.faces) and all(e.is_manifold for e in bm.edges) and bm.calc_volume(signed=True)>0;bm.free()
   if not valid:bpy.data.meshes.remove(m);raise ValueError('clip did not yield closed positive mesh')
   # Mesh polygons with no assigned slot still use index zero.
   if not len(mesh.materials):m.materials.append(None)
   for mat in mesh.materials:m.materials.append(mat)
   m.materials.append(inside)
   if dual:
    for layer in mesh.uv_layers:m.uv_layers.new(name=layer.name)
    m.uv_layers.active_index=mesh.uv_layers.active_index
    for layer in mesh.uv_layers:
     if layer.active_render:m.uv_layers[layer.name].active_render=True
   else:layer=m.uv_layers.new(name=uv.name)
   nb=m.attributes.new('fracture_neighbor_id','INT','FACE');fid=m.attributes.new('fracture_id','INT','FACE')
   for f,arr,mat,j in zip(m.polygons,uvs,mats,neighbors):
    f.material_index=mesh.polygons[mat].material_index if j<0 else mat;nb.data[f.index].value=j;fid.data[f.index].value=idx
    for li,z in zip(f.loop_indices,arr):
     if dual:
      for k,dst in enumerate(m.uv_layers):
       dst.data[li].uv=z[2*k:2*k+2] if j<0 else z
     else:layer.data[li].uv=z
   obj=bpy.data.objects.new('XL_Convex_%03d'%idx,m);out.append(obj);obj.location=origin
   if colors is not None:
    _transfer_colors(mesh,m,[mat if j<0 else None for mat,j in zip(mats,neighbors)],colors,matrix.inverted())
   if dual and m.get('_xl_color_unresolved'):
    raise RuntimeError('双 UV 微片无法完整传递颜色属性，请将切面向内移动')
   _restore_seams(m,seam_tree,None)
   if bias:obj['xl_tangent_shift']=bias
   bpy.context.collection.objects.link(obj)
  if (bias or dual) and len(out)!=2:
   raise RuntimeError('相切微片未完整生成，请调整点位或关闭保留相切微片')
  return out
 except Exception as exc:
  for o in out:
   m=o.data;bpy.data.objects.remove(o,do_unlink=True);bpy.data.meshes.remove(m)
  if dual and isinstance(exc,ValueError):
   raise RuntimeError('双 UV 微片超出当前网格精度，已取消操作，请将切面向内移动') from exc
  if bias and isinstance(exc,ValueError):
   raise RuntimeError('相切微片超出当前网格精度，请调整点位或关闭保留相切微片') from exc
  raise
def _project_secondary_cuts(mesh):
 # The fallback projects the active layer only. Its other layers may be
 # dedicated UV islands on the source. Touch generated interior loops only.
 if len(mesh.uv_layers)<2:return
 active=mesh.uv_layers.active
 neighbor=mesh.attributes.get('fracture_neighbor_id')
 if not active or not neighbor:raise ValueError('Missing internal UV or neighbor attribute')
 targets=[layer for layer in mesh.uv_layers if layer.name!=active.name]
 for face in mesh.polygons:
  if neighbor.data[face.index].value<0:continue
  for li in face.loop_indices:
   uv=active.data[li].uv.copy()
   for target in targets:target.data[li].uv=uv

def _fallback_with_slots(source,points,gap,inside):
 # Duplicate source materials can be collapsed by Boolean TRANSFER, causing
 # slot numbers to collide with the cutting marker. Disambiguate in a
 # temporary, private mesh only, then restore each original slot identity.
 def cut(ob):
  return fracture(ob,gap=gap,seed_points=[source.matrix_world.to_3x3().inverted()@Vector(p) for p in points],interior_material=inside)
 source_materials=list(source.data.materials)
 if len(set(source_materials))==len(source_materials):return cut(source)
 mesh=None;proxy=None;restore={};generated=[]
 try:
  mesh=source.data.copy()
  proxy=source.copy();proxy.data=mesh
  for i,mat in enumerate(source_materials):
   marker=bpy.data.materials.new('_XL_slot_proxy');restore[marker]=mat
   proxy.material_slots[i].link='DATA';mesh.materials[i]=marker
  bpy.context.collection.objects.link(proxy)
  bpy.context.view_layer.update()
  generated=cut(proxy)
  for part in generated:
   for i,mat in enumerate(list(part.data.materials)):
    if mat in restore:part.data.materials[i]=restore[mat]
  return generated
 except Exception:
  for ob in generated:
   m=ob.data;bpy.data.objects.remove(ob,do_unlink=True)
   if not m.users:bpy.data.meshes.remove(m)
  raise
 finally:
  if proxy is not None:bpy.data.objects.remove(proxy,do_unlink=True)
  if mesh is not None and not mesh.users:bpy.data.meshes.remove(mesh)
  for marker in restore:
   if not marker.users:bpy.data.materials.remove(marker)

def _inherit_object_materials(source,piece):
 # Object-linked slots override shared mesh slots on the active source.
 # Copy overrides only where the generated face still uses that source slot.
 slots=[(i,slot.material) for i,slot in enumerate(source.material_slots) if slot.link=='OBJECT']
 if not slots:return
 m=piece.data
 neighbor=m.attributes['fracture_neighbor_id']
 inner={f.material_index for f in m.polygons if neighbor.data[f.index].value>=0}
 for i,mat in slots:
  if i>=len(m.materials) or i in inner:continue
  # A modifier may have replaced or remapped material slots. Do not rewrite
  # unrelated generated materials on a positional guess.
  if i>=len(source.data.materials) or m.materials[i]!=source.data.materials[i]:continue
  target=piece.material_slots[i]
  target.link='OBJECT'
  target.material=mat

def _check_fragment(obj):
    # Evaluate volume near the piece, not around a distant object origin.
    # Do not use a fixed minimum volume: legitimate slivers can be tiny.
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        if not bm.faces or any(not e.is_manifold or not e.is_contiguous for e in bm.edges):
            raise RuntimeError('碎片有开口或面方向不一致，请调整点位或物体尺度')
        anchor = next(iter(bm.verts)).co.copy()
        for vertex in bm.verts:
            vertex.co -= anchor
        bm.normal_update()
        volume = bm.calc_volume(signed=True) * obj.matrix_world.to_3x3().determinant()
        if not math.isfinite(volume) or volume <= 0.:
            raise RuntimeError('碎片体积为零或朝向异常，请调整点位或物体尺度')
    finally:
        bm.free()


def _boundary_parts(source, points, gap, relief, inside):
    if gap or len(points) != 2:
        return None, False
    target = source
    if source.modifiers:
        from types import SimpleNamespace
        deps = bpy.context.evaluated_depsgraph_get()
        evaluated = source.evaluated_get(deps)
        target = SimpleNamespace(type='MESH', modifiers=(), data=evaluated.data,
                                 matrix_world=evaluated.matrix_world.copy())
    shift, require_pair = _dual_boundary(target, points, gap, relief)
    if shift is None:
        return None, require_pair
    if target is source:
        return create(source, points, gap, inside, relief, shift), True
    # Keep a private viewport mesh during clipping: linking pieces can
    # invalidate the evaluated object. Never apply or copy the user's stack.
    mesh = bpy.data.meshes.new_from_object(
        evaluated, preserve_all_data_layers=True, depsgraph=deps)
    try:
        target.data = mesh
        if len(mesh.uv_layers) != 2:
            raise RuntimeError('无法完整读取修改器后的双 UV，已取消操作')
        return create(target, points, gap, inside, relief, shift), True
    finally:
        bpy.data.meshes.remove(mesh)


def generate(source,point,inside,gap,merge_distance,tangent_relief):
  raw_count=len(point.data.vertices)
  if raw_count>MAX_EXTERNAL:raise ValueError('外部点源超过 500 点，请降低点数')
  dense=raw_count>80
  if dense and len(source.data.polygons)>dense_face_limit(raw_count):
   raise ValueError('高点数快裁最多支持 %d 个源面，请降低点数或简化凸体'%dense_face_limit(raw_count))
  points,original_indices=retained_seeds(point,source.matrix_world.translation,merge_distance)
  if not points:return []
  ok,reason=supported(source);pieces=[]
  if dense and not ok:raise ValueError('81–500 点仅支持单 UV、无修改器的闭合凸体（三角面或四边面）')
  try:
   boundary, require_pair = _boundary_parts(source,points,gap,tangent_relief,inside)
   if boundary is not None:
    pieces=boundary
    path='convex';ok=True
   elif ok:
    try:pieces=create(source,points,gap,inside,tangent_relief);path='convex'
    except ValueError as exc:
     if dense:raise ValueError('高点数凸体裁剪失败，已保留原件，请调整精度或点数 (%s)'%exc) from exc
     reason='convex fallback: '+str(exc);ok=False
   if not ok and (dense or len(points)>32):
    raise ValueError('超过32点仅支持凸体快速裁剪，请减少点数或使用受支持的凸体')
   if not ok:pieces=_fallback_with_slots(source,points,gap,inside);path='fallback'
   if require_pair and len(pieces)!=2:
    raise RuntimeError('切面已穿入双 UV 网格，但无法保留两片，已取消操作，请将切面向内移动')
   if not pieces:return []
   for o in pieces:
    _check_fragment(o)
    if dense and any(f.area<=0. or not math.isfinite(f.area) for f in o.data.polygons):
     raise ValueError('高点数裁剪出现退化面，请调整采样精度或点数')
    _inherit_object_materials(source,o)
    if path=='fallback':_project_secondary_cuts(o.data)
    o['xl_clip_path']=path
    for attrname in ('fracture_id','fracture_neighbor_id'):
     attr=o.data.attributes.get(attrname)
     if attr:
      for item in attr.data:
       if item.value>=0:item.value=original_indices[item.value]
   return pieces
  except Exception as exc:
   # Generated fragments only. Source material slots and data are untouched.
   for o in pieces:
    mesh=o.data;bpy.data.objects.remove(o,do_unlink=True)
    if not mesh.users:bpy.data.meshes.remove(mesh)
   raise


"""Isolate disconnected parts. Preserve existing contact geometry exactly."""
from collections import defaultdict, Counter
import bpy
import bmesh
import json
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from . import charts

def intersections(m):
    """Fingerprint pairs of actual intersecting triangles, not only counts."""
    m.calc_loop_triangles()
    ts=list(m.loop_triangles)
    xyz=[v.co.copy() for v in m.vertices]
    tree=BVHTree.FromPolygons(xyz,[tuple(t.vertices) for t in ts],all_triangles=True)
    labels=charts.Groups(len(xyz))
    for e in m.edges:
        labels.join(*e.vertices)
    part=[labels.root(f.vertices[0]) for f in m.polygons]
    frozen=set()
    pairs=Counter()
    def signature(t):
        return tuple(sorted(tuple(xyz[k]) for k in t.vertices))
    for i,j in tree.overlap(tree):
        if i>=j or not set(ts[i].vertices).isdisjoint(ts[j].vertices):
            continue
        a,b=ts[i].polygon_index,ts[j].polygon_index
        if part[a]==part[b]:
            raise ValueError("检测到部件内部自交，需要先修复")
        frozen.update((a,b))
        pairs[tuple(sorted((signature(ts[i]),signature(ts[j]))))]+=1
    return part,frozen,pairs

def subset(m,indices):
    bm=bmesh.new()
    piece=None
    try:
        bm.from_mesh(m)
        tag=bm.faces.layers.int.new('.xl_parent_face')
        bm.faces.index_update()
        for f in bm.faces:
            f[tag]=f.index
        bmesh.ops.delete(bm,geom=[f for f in bm.faces if f.index not in indices],context='FACES')
        piece=m.copy()
        bm.to_mesh(piece)
        piece.update()
        return piece
    except Exception:
        if piece is not None:bpy.data.meshes.remove(piece)
        raise
    finally:
        bm.free()

def weld_belt(a,b,frozen):
    """Keep contact faces and an extra ring of source faces. The only
    allowed transition is splitting an outside edge of the extra ring."""
    xyz=[v.co.copy() for v in a.vertices]
    sides,cuts=charts.boundaries(a)
    dst,_=charts.boundaries(b)
    origin=[item.value for item in b.attributes['xl_source_face'].data]
    belt_verts={i for f in frozen for i in a.polygons[f].vertices}
    protect={p.index for p in a.polygons if not belt_verts.isdisjoint(p.vertices)}
    if not protect or len(protect)==len(a.polygons):
        raise ValueError('交界保护范围没有可重构区域')
    outline={key for key,rows in sides.items() if len(rows)==2 and len({r[0] in protect for r in rows})>1}
    actual={key for key,rows in dst.items() if len(rows)==2 and len({origin[r[0]] in protect for r in rows})>1}
    fixed={v for key in actual for v in key}
    if not fixed:
        raise ValueError("未找到可核对的保护环")
    kd=KDTree(len(fixed))
    for i in fixed:
        kd.insert(b.vertices[i].co,i)
    kd.balance()
    eps=max(3e-6,max(abs(x) for v in xyz for x in v)*5.e-7)
    to_old={}
    to_new={}
    paths={}
    split_points={}
    covered=set()
    for i,j in sorted(outline):
        d=xyz[j]-xyz[i]
        path=[]
        for co,idx,_ in kd.find_range((xyz[i]+xyz[j])*.5,d.length*.5+eps):
            t=max(0.,min(1.,(co-xyz[i]).dot(d)/d.length_squared))
            if (xyz[i]+d*t-co).length<=eps:
                path.append((t,idx))
        path.sort()
        if len(path)<2 or path[0][0]*d.length>eps or (1-path[-1][0])*d.length>eps:
            raise ValueError("保护环锚点缺失")
        for source_id,k in ((i,path[0][1]),(j,path[-1][1])):
            if to_old.setdefault(k,source_id)!=source_id or to_new.setdefault(source_id,k)!=k:
                raise ValueError('保护环锚点不唯一')
        chain=[k for _,k in path]
        for u,v in zip(chain,chain[1:]):
            key=charts.edge_key(u,v)
            if key not in actual or key in covered:
                raise ValueError("保护环边链不连续")
            covered.add(key)
        for t,idx in path[1:-1]:
            if idx in split_points:
                raise ValueError("保护环分点不唯一")
            split_points[idx]=xyz[i].lerp(xyz[j],t)
        paths[i,j]=chain[1:-1]
        paths[j,i]=list(reversed(chain[1:-1]))
    if covered!=actual:
        raise ValueError("保护环未完整覆盖")
    pts=[v.co.copy() for v in b.vertices]
    if split_points.keys() & to_old.keys():
        raise ValueError('保护环分点与锚点冲突')
    for i,co in split_points.items():
        pts[i]=co
    for i,j in to_old.items():
        pts[i]=xyz[j]
    polys=[tuple(p.vertices) for p in b.polygons if origin[p.index] not in protect]
    transition_start=len(polys)
    for f in sorted(protect):
        vs=list(a.polygons[f].vertices)
        face=[]
        for i,j in zip(vs,vs[1:]+vs[:1]):
            if i not in to_new:
                to_new[i]=len(pts)
                pts.append(xyz[i])
            face.append(to_new[i])
            face.extend(paths.get((i,j),()))
        if len(vs)==len(face):
            polys.append(tuple(face))
        else:
            # Collinear vertices on a seam can make an n-gon's UV triangles
            # collapse. Use an explicit convex transition outside the contact.
            if f in frozen or len(vs)>4:
                raise ValueError('不可改动交叠面或复杂多边面')
            center=a.polygons[f].center.copy()
            c=len(pts)
            pts.append(center)
            for u,v in zip(face,face[1:]+face[:1]):
                normal=(pts[u]-center).cross(pts[v]-center)
                if normal.length<=eps*eps or normal.normalized().dot(a.polygons[f].normal)<.9:
                    raise ValueError('交界过渡面不规则')
                polys.append((u,v,c))
    used=sorted({i for face in polys for i in face})
    index={i:j for j,i in enumerate(used)}
    trial=bpy.data.meshes.new('XL_contact_checked')
    try:
        trial.from_pydata([pts[i] for i in used],[],[[index[i] for i in f] for f in polys])
        trial.update()
        for material in a.materials:trial.materials.append(material)
        return trial,len(protect),{index[i] for f in polys[transition_start:] for i in f}
    except Exception:
        bpy.data.meshes.remove(trial)
        raise

def combined_signature(meshes):
    """Temporary mesh for the intersection audit only. Never published."""
    v=[];f=[]
    for m in meshes:
        offset=len(v)
        v.extend(tuple(p.co) for p in m.vertices)
        f.extend([i+offset for i in p.vertices] for p in m.polygons)
    audit=bpy.data.meshes.new('XL_contact_audit')
    try:
        audit.from_pydata(v,[],f)
        audit.update()
        return intersections(audit)
    finally:
        bpy.data.meshes.remove(audit)


def run(operator,context):
    """Explicit object-mode alternative for disconnected intersecting parts.
    Solve the unique largest shell. Carry other parts as exact local copies."""
    p=context.scene.xlrt_props
    source=context.active_object
    saved=(p.transfer_mode,p.hide_original)
    selected=list(context.selected_objects)
    hidden=source.hide_get()
    garbage=[]
    objects=[]
    outputs=[]
    success=False
    try:
        if (p.use_cache or p.symmetry_x or p.symmetry_y or p.symmetry_z or
                (p.apply_modifiers and source.modifiers) or source.data.shape_keys):
            raise ValueError("分件模式只处理基础网格，请关闭对称、缓存及修改器求值")
        if any(slot.material is None for slot in source.material_slots):
            raise ValueError("材质槽不能为空")
        if source.matrix_world.to_3x3().determinant()<=0:
            raise ValueError("不支持退化或翻转变换")
        a=source.data.copy()
        garbage.append(a)
        for i,slot in enumerate(source.material_slots):
            a.materials[i]=slot.material
        a.transform(source.matrix_world.to_3x3().to_4x4())
        a.update()
        if a.attributes.get('.xl_parent_face') or a.attributes.get('xl_source_face'):
            raise ValueError('源面标识冲突')
        if (any(f.material_index>=max(1,len(a.materials)) for f in a.polygons) or
                len({k for f in a.polygons for k in f.vertices})!=len(a.vertices) or
                len(charts.boundaries(a)[0])!=len(a.edges)):
            raise ValueError('无效材质索引或存在孤立元素')
        component,contact,pairs=intersections(a)
        groups=Counter(component).most_common()
        if not pairs or len(groups)<2 or groups[0][1]<=groups[1][1]:
            raise ValueError('分件需要可区分的相交部件及唯一主网格')
        pieces=[]
        for group,count in groups:
            m=subset(a,{i for i,g in enumerate(component) if g==group})
            garbage.append(m)
            if len(m.polygons)!=count:raise ValueError('分件数量不一致')
            charts.preflight(m,[v.co.copy() for v in m.vertices],charts.boundaries(m))
            pieces.append(m)
        primary=pieces[0]
        parent=[it.value for it in primary.attributes['.xl_parent_face'].data]
        frozen={i for i,j in enumerate(parent) if j in contact}
        tmp=bpy.data.objects.new('XL_part_input',primary)
        objects.append(tmp)
        context.collection.objects.link(tmp)
        for old in selected:old.select_set(False)
        tmp.select_set(True)
        context.view_layer.objects.active=tmp
        p.transfer_mode='REFINE'
        p.hide_original=False
        if operator._solve(context,part_input=True)!={'FINISHED'}:
            raise ValueError('主部件重构未通过')
        solved=context.active_object
        objects.append(solved)
        garbage.append(solved.data)
        trial,protected,fixed=weld_belt(primary,solved.data,frozen)
        garbage.append(trial)
        xyz=[v.co.copy() for v in primary.vertices]
        info=charts.boundaries(primary)
        tree=charts.preflight(primary,xyz,info)
        detail=charts.transport(primary,trial,xyz,p.chart_distance,info,tree)
        from . import refine
        better,new_detail,log=refine.improve(primary,trial,xyz,p.chart_distance,info,tree,
                                             adjust_volume=False,repair_guard=fixed)
        if better is not trial:
            garbage.append(better)
            trial,detail=better,new_detail
        detail['shape']=log
        detail['mode']='PARTS'
        step=json.loads(solved['xl_chart_transfer'])
        detail['rejected']=step.get('rejected',[])
        if p.density_mode=='TARGET':
            detail['before_protection']={k:solved[k] for k in solved.keys() if k.startswith('xl_target_')}

        pieces[0]=trial
        _,_,after=combined_signature(pieces)
        if pairs!=after:
            raise ValueError('原有相交三角片发生变化，已取消')
        for item in trial.attributes['xl_source_face'].data:
            item.value=parent[item.value]
        for mesh in pieces[1:]:
            mesh.attributes['.xl_parent_face'].name='xl_source_face'
        for i,mesh in enumerate(pieces):
            if (list(mesh.materials)!=list(a.materials) or
                    [(l.name,l.active,l.active_render,l.active_clone) for l in mesh.uv_layers]!=
                    [(l.name,l.active,l.active_render,l.active_clone) for l in a.uv_layers]):
                raise ValueError('分件属性状态变化')
            for poly,it in zip(mesh.polygons,mesh.attributes['xl_source_face'].data):
                original=a.polygons[it.value]
                if poly.material_index!=original.material_index:
                    raise ValueError('分件材质不匹配')
                if not i:
                    continue
                def values(m,f):
                    return sorted((tuple(m.vertices[m.loops[k].vertex_index].co),
                                   tuple(tuple(l.data[k].uv) for l in m.uv_layers)) for k in f.loop_indices)
                if values(mesh,poly)!=values(a,original):
                    raise ValueError('保留部件面角数据变化')
            name=source.name+'_'+p.output_suffix+('_主件' if not i else '_保留部件_'+str(i))
            part=bpy.data.objects.new(name,mesh)
            outputs.append(part)
            for col in list(source.users_collection) or [context.collection]:
                col.objects.link(part)
            part.location=source.matrix_world.translation
            part['xl_part_policy']='protected' if i else 'solved'
            part['xl_contact_pairs']=sum(after.values())
        detail.update(protected_faces=protected,parts=len(pieces),contact_pairs=sum(after.values()),
                      exact_intersection_geometry=True,main_triangles=sum(len(f.vertices)==3 for f in trial.polygons),
                      main_quads=sum(len(f.vertices)==4 for f in trial.polygons))
        outputs[0]['xl_chart_transfer']=json.dumps(detail,ensure_ascii=False)
        for old in list(context.selected_objects):old.select_set(False)
        for part in outputs:part.select_set(True)
        context.view_layer.objects.active=outputs[0]
        if saved[1]:source.hide_set(True)
        if detail['rejected']:
            operator.report({"WARNING"},"部分目标面数候选未通过分区检查，已使用合格主件")
        if log.get('skipped'):
            operator.report({"WARNING"},"局部修形未采用，保留已验证的分件结果")
        operator.report({"WARNING"},f"主件 {len(trial.polygons)} 面，已有 UV 为近似插值，其余 {len(pieces)-1} 件原样保留。原相交仍存在，未合并，交界处可能含三角面")
        success=True
        return {"FINISHED"}
    except Exception as exc:
        operator.report({"ERROR"},f"分件重构失败：{exc}")
        return {"CANCELLED"}
    finally:
        p.transfer_mode,p.hide_original=saved
        for obj in objects+([] if success else outputs):
            bpy.data.objects.remove(obj,do_unlink=True)
        for mesh in garbage:
            if not mesh.users:bpy.data.meshes.remove(mesh)
        if not success:
            source.hide_set(hidden)
            for ob in selected:ob.select_set(True)
            context.view_layer.objects.active=source

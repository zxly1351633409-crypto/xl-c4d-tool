"""Planar convex face-preserving quad refinement, experimental, opt-in only.

This cannot reduce topology, reproduce QuadriFlow flow, or preserve arbitrary
attributes. It rejects unsupported data rather than claiming a lossless result.
"""
import math
import bpy
import bmesh
from mathutils import Vector

MAX_FACES = 200000
_BUILTIN = {'position','.edge_verts','.corner_vert','.corner_edge','material_index','sharp_edge','sharp_face','uv_seam','.select_vert','.select_edge','.select_poly'}
_EMPTY_UV_SELECTION = {'.uv_select_vert', '.uv_select_edge', '.uv_select_face'}

def _validate(mesh):
    if not mesh.polygons: raise ValueError('输入没有面')
    uv_names={uv.name for uv in mesh.uv_layers}
    unsupported=[a.name for a in mesh.attributes if a.name not in _BUILTIN and a.name not in uv_names and not (a.name in _EMPTY_UV_SELECTION and a.data_type=='BOOLEAN' and not any(x.value for x in a.data))]
    if unsupported: raise ValueError('不支持转移属性：'+', '.join(unsupported))
    bm=bmesh.new()
    try:
        bm.from_mesh(mesh)
        if any(not e.is_manifold and not e.is_boundary for e in bm.edges): raise ValueError('输入含非流形或游离边')
    finally: bm.free()
    points=[v.co for v in mesh.vertices]
    span=max((max(p[i] for p in points)-min(p[i] for p in points) for i in range(3)),default=0.0)
    tol=max(span*1e-6,1e-8)
    for poly in mesh.polygons:
        coords=[points[i] for i in poly.vertices]
        if len(coords)<3 or poly.area<=tol*tol: raise ValueError('含退化面')
        normal=poly.normal
        if any(abs((p-coords[0]).dot(normal))>tol for p in coords):raise ValueError('含非平面多边形，拒绝改变原表面')
        for i in range(len(coords)):
            a,b,c=coords[i-1],coords[i],coords[(i+1)%len(coords)]
            if (b-a).cross(c-b).dot(normal)<-tol*tol:raise ValueError('含凹多边形，拒绝改变原表面')

def _refine(mesh):
    _validate(mesh)
    verts=[tuple(v.co) for v in mesh.vertices]; mids={}; faces=[]; mapping=[]
    for poly in mesh.polygons:
        ids=list(poly.vertices); center=sum((mesh.vertices[i].co for i in ids),Vector())/len(ids);ci=len(verts);verts.append(tuple(center));edge_mids=[]
        for i,a in enumerate(ids):
            b=ids[(i+1)%len(ids)];key=tuple(sorted((a,b)))
            if key not in mids:mids[key]=len(verts);verts.append(tuple((mesh.vertices[a].co+mesh.vertices[b].co)*0.5))
            edge_mids.append(mids[key])
        for i,a in enumerate(ids):
            faces.append((a,edge_mids[i],ci,edge_mids[i-1]));mapping.append((poly.index,i))
    result=bpy.data.meshes.new(mesh.name+'_quad_surface');result.from_pydata(verts,[],faces);result.update()
    try:
        for material in mesh.materials:result.materials.append(material)
        for poly,(old_index,i) in zip(result.polygons,mapping):
            old=mesh.polygons[old_index];poly.material_index=old.material_index;poly.use_smooth=old.use_smooth
        for old_uv in mesh.uv_layers:
            uv=result.uv_layers.new(name=old_uv.name)
            for newpoly,(old_index,i) in zip(result.polygons,mapping):
                old=mesh.polygons[old_index]; loops=list(old.loop_indices); coords=[old_uv.data[k].uv.copy() for k in loops];c=sum(coords,Vector((0,0)))/len(coords)
                corners=(coords[i],(coords[i]+coords[(i+1)%len(coords)])*.5,c,(coords[i-1]+coords[i])*.5)
                for li,value in zip(newpoly.loop_indices,corners):uv.data[li].uv=value
        old_edges={tuple(sorted(e.vertices)):e for e in mesh.edges}; new_edges={tuple(sorted(e.vertices)):e for e in result.edges}
        for key,mid in mids.items():
            old=old_edges[key]
            for v in key:
                edge=new_edges[tuple(sorted((v,mid)))];edge.use_seam=old.use_seam;edge.use_edge_sharp=old.use_edge_sharp
        return result
    except Exception:
        bpy.data.meshes.remove(result);raise

def _surface_triangles(mesh):
    """Copy Blender's own triangulated surface, including per-corner UV."""
    mesh.calc_loop_triangles()
    verts=[tuple(v.co) for v in mesh.vertices]
    triangles=list(mesh.loop_triangles)
    faces=[tuple(t.vertices) for t in triangles]
    result=bpy.data.meshes.new(mesh.name+'_tessellated')
    result.from_pydata(verts,[],faces);result.update()
    try:
        for material in mesh.materials:result.materials.append(material)
        for poly,t in zip(result.polygons,triangles):
            old=mesh.polygons[t.polygon_index];poly.material_index=old.material_index;poly.use_smooth=old.use_smooth
        for original_uv in mesh.uv_layers:
            uv=result.uv_layers.new(name=original_uv.name)
            for poly,t in zip(result.polygons,triangles):
                for dest,src in zip(poly.loop_indices,t.loops):uv.data[dest].uv=original_uv.data[src].uv
        edges={tuple(sorted(e.vertices)):e for e in result.edges}
        for old in mesh.edges:
            new=edges.get(tuple(sorted(old.vertices)))
            if new is not None:new.use_seam=old.use_seam;new.use_edge_sharp=old.use_edge_sharp
        return result
    except Exception:
        bpy.data.meshes.remove(result);raise

def refine_copy(context, source, target_faces):
    if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式中的网格')
    if source.data.shape_keys or len(source.vertex_groups):raise ValueError('含形态键或顶点组，回退无法无损转移')
    if not 4<=int(target_faces)<=MAX_FACES:raise ValueError('目标面数超出范围')
    dg=context.evaluated_depsgraph_get();mesh=bpy.data.meshes.new_from_object(source.evaluated_get(dg),preserve_all_data_layers=True,depsgraph=dg)
    try:
        if getattr(mesh,'has_custom_normals',False):raise ValueError('含自定义法线，回退无法无损转移')
        must_triangulate=bool(mesh.uv_layers)
        try:
            _validate(mesh)
        except ValueError as exc:
            if not str(exc).startswith(('含非平面多边形','含凹多边形')):raise
            must_triangulate=True
        # UV interpolation on an n-gon is piecewise linear on Blender's
        # triangles. Preserve that mapping even for planar faces.
        if must_triangulate:
            triangulated=_surface_triangles(mesh);bpy.data.meshes.remove(mesh);mesh=triangulated
        _validate(mesh);first=sum(len(p.vertices) for p in mesh.polygons)
        if first>MAX_FACES:raise ValueError('面数超过安全上限')
        if target_faces<first:raise ValueError(f'保形回退不能减面，最少需要 {first} 面')
        counts=[first]
        while counts[-1]*4<=MAX_FACES:counts.append(counts[-1]*4)
        chosen=min(counts,key=lambda n:abs(n-target_faces));steps=counts.index(chosen)+1
        for _ in range(steps):
            before=bmesh.new()
            try:
                before.from_mesh(mesh);old_boundary=sum(e.is_boundary for e in before.edges)
            finally:before.free()
            nxt=_refine(mesh)
            check=bmesh.new()
            try:
                check.from_mesh(nxt)
                if any(not e.is_manifold and not e.is_boundary for e in check.edges) or sum(e.is_boundary for e in check.edges)!=2*old_boundary:
                    raise RuntimeError('保形结果的边界或流形状态异常，已拒绝输出')
            except Exception:
                bpy.data.meshes.remove(nxt);raise
            finally:check.free()
            bpy.data.meshes.remove(mesh);mesh=nxt
        result=bpy.data.objects.new(source.name+'_保形四边',mesh);(source.users_collection[0] if source.users_collection else context.collection).objects.link(result);result.matrix_world=source.matrix_world.copy()
        return result
    except Exception:
        if mesh and mesh.users==0:bpy.data.meshes.remove(mesh)
        raise

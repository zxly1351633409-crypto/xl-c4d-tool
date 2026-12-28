"""Guarded QuadriFlow candidate. Explicit approximation, not C4D equivalence.

Preserves source by operating on a fresh evaluated copy. Curved geometry may
change; strict target, closure, topology, relative volume and data checks gate
output. Sampling does not prove preservation for all possible geometry.
"""
import bpy, math
from mathutils import Vector
from .planar_reduction_v2 import _topo, _tree, _uv_at, _features
from .surface_fallback_v5 import _BUILTIN, _EMPTY_UV_SELECTION

MAX_FACES=20000

def _check_intersections(mesh):
 """Reject BVH intersections between triangles with no shared vertices.

 Adjacent-triangle intersections are not completely characterized by this
 test. This is a necessary guard, not a proof of no self-intersections.
 """
 tree,tris=_tree(mesh)
 if len(tris)>10000:raise ValueError('三角面过多，超出自交检查预算')
 for i,j in tree.overlap(tree):
  if i<j and set(tris[i].vertices).isdisjoint(tris[j].vertices):
   raise ValueError('检测到非相邻三角面相交')

def _restore_feature_marks(source,result,tol):
 """Copy only marks whose entire output segment is covered by source marks."""
 restored={}
 for kind in ('sharp','seam'):
  src=[(source.vertices[e.vertices[0]].co.copy(),source.vertices[e.vertices[1]].co.copy()) for e in source.edges if (e.use_edge_sharp if kind=='sharp' else e.use_seam)]
  if len(src)*len(result.edges)>2000000:raise ValueError('锐边/接缝过多，超出保真检查预算')
  count=0
  for edge in result.edges:
   if not src:break
   x,y=[result.vertices[i].co for i in edge.vertices];v=y-x;length2=v.length_squared
   if not length2:continue
   intervals=[]
   for p,q in src:
    tp=(p-x).dot(v)/length2;tq=(q-x).dot(v)/length2
    if (p-(x+v*tp)).length<=tol and (q-(x+v*tq)).length<=tol:
     low,high=sorted((tp,tq));low=max(0.0,low);high=min(1.0,high)
     if high>=low:intervals.append((low,high))
   reach=0.0
   for low,high in sorted(intervals):
    if low>reach+tol/math.sqrt(length2):break
    reach=max(reach,high)
   if reach>=1.0-tol/math.sqrt(length2):
    if kind=='sharp':edge.use_edge_sharp=True
    else:edge.use_seam=True
    count+=1
  restored['restored_'+kind+'_edges']=count
 return restored

def _check_attrs(mesh):
 uv_names={u.name for u in mesh.uv_layers}
 bad=[a.name for a in mesh.attributes if a.name not in _BUILTIN and a.name not in uv_names and not (a.name in _EMPTY_UV_SELECTION and a.data_type=='BOOLEAN' and not any(x.value for x in a.data))]
 if bad:raise ValueError('不支持转移属性：'+', '.join(bad))
 if getattr(mesh,'has_custom_normals',False):raise ValueError('不支持自定义法线')

def _compare(a,b,surface_tol):
 if [u.name for u in a.uv_layers]!=[u.name for u in b.uv_layers]:raise ValueError('UV 图层不一致')
 if [m.name if m else None for m in a.materials]!=[m.name if m else None for m in b.materials]:raise ValueError('材质槽不一致')
 trees=[_tree(a),_tree(b)];worst_dist=worst_uv=worst_angle=0.0;samples=0
 for source,other,(other_tree,other_tris) in ((a,b,trees[1]),(b,a,trees[0])):
  _,tris=_tree(source)
  for tri in tris:
   xyz=[source.vertices[i].co for i in tri.vertices]
   for wa,wb,wc in ((.211,.307,.482),(.67,.19,.14),(.13,.71,.16)):
    p=xyz[0]*wa+xyz[1]*wb+xyz[2]*wc;hit=other_tree.find_nearest(p)
    if hit is None:raise ValueError('表面对照失败')
    q,n,index,dist=hit;dest=other_tris[index];worst_dist=max(worst_dist,dist)
    if source.polygons[tri.polygon_index].material_index!=other.polygons[dest.polygon_index].material_index:raise ValueError('材质分区未保真')
    normal=(xyz[1]-xyz[0]).cross(xyz[2]-xyz[0]).normalized();worst_angle=max(worst_angle,math.degrees(math.acos(max(-1,min(1,normal.dot(n))))))
    for layer in source.uv_layers:
     worst_uv=max(worst_uv,(_uv_at(source,tri,p,layer)-_uv_at(other,dest,q,other.uv_layers[layer.name])).length)
    samples+=1
 if worst_dist>surface_tol:raise ValueError(f'表面偏差 {worst_dist:.7g} 超过容许值 {surface_tol:.7g}')
 if worst_angle>60.0:raise ValueError(f'局部法线偏差 {worst_angle:.2f}°，可能存在反向或错层')
 if worst_uv>1e-5:raise ValueError(f'UV 偏差 {worst_uv:.7g} 超限')
 return {'max_surface_distance':worst_dist,'surface_limit':surface_tol,'max_uv_distance':worst_uv,'max_normal_angle_degrees':worst_angle,'samples':samples}

def remesh_curved_copy(context,source,target_faces,preserve_sharp=True,max_volume_change=.10,max_surface_fraction=.03,seed=0):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式中的网格')
 if source.data.shape_keys or len(source.vertex_groups):raise ValueError('含形态键或顶点组，不能保证保真')
 if not 0<=max_volume_change<=.1000001 or not 0<max_surface_fraction<=.0300001:raise ValueError('验收容差超出安全范围')
 max_volume_change=min(max_volume_change,.10);max_surface_fraction=min(max_surface_fraction,.03)
 if not 0<=int(seed)<=1000:raise ValueError('种子超出范围')
 dg=context.evaluated_depsgraph_get();original=bpy.data.meshes.new_from_object(source.evaluated_get(dg),preserve_all_data_layers=True,depsgraph=dg);obj=None;candidate_mesh=None
 active=context.view_layer.objects.active;selected=list(context.selected_objects)
 try:
  _check_attrs(original);count=len(original.polygons);target=int(target_faces)
  if count>MAX_FACES or count<8:raise ValueError('输入面数超出范围')
  if target<4 or target>=count:raise ValueError('目标面数须至少为 4 且小于源面数')
  components,volume=_topo(original);_check_intersections(original)
  if not components or volume<=1e-12:raise ValueError('输入体积无效')
  points=[v.co for v in original.vertices];scale=max(max(v[i] for v in points)-min(v[i] for v in points) for i in range(3));surface_tol=scale*max_surface_fraction;feature_tol=max(scale*3e-6,1e-7)
  candidate_mesh=original.copy();obj=bpy.data.objects.new(source.name+'_曲面候选',candidate_mesh);context.collection.objects.link(obj)
  for item in selected:item.select_set(False)
  obj.select_set(True);context.view_layer.objects.active=obj
  status=bpy.ops.object.quadriflow_remesh(mode='FACES',target_faces=target,use_preserve_sharp=preserve_sharp,use_preserve_boundary=True,preserve_attributes=True,seed=int(seed))
  if status!={'FINISHED'} or not obj.data.polygons:raise ValueError('原生求解失败或输出为空')
  result=obj.data;outcount=len(result.polygons)
  if outcount>=count:raise ValueError('结果没有减面')
  if abs(outcount-target)>target*.35:raise ValueError('实际面数偏离目标超过 35%')
  out_components,out_volume=_topo(result);_check_intersections(result)
  if components!=out_components:raise ValueError('闭合状态或孔洞拓扑改变')
  volume_delta=abs(out_volume-volume)/volume
  if volume_delta>max_volume_change:raise ValueError(f'体积变化 {volume_delta:.2%} 超出容许值 {max_volume_change:.2%}')
  quads=sum(len(p.vertices)==4 for p in result.polygons)
  if quads/outcount<.95:raise ValueError('四边面比例不足 95%')
  evidence=_compare(original,result,surface_tol);evidence.update(_restore_feature_marks(original,result,feature_tol));evidence.update(_features(original,result,feature_tol));evidence.update(source_faces=count,target_faces=target,output_faces=outcount,quad_faces=quads,source_volume=volume,output_volume=out_volume,relative_volume_change=volume_delta,volume_limit=max_volume_change,components=components,seed=int(seed))
  obj.name=source.name+'_曲面重构';obj.matrix_world=source.matrix_world.copy()
  result_obj=obj;obj=None
  return result_obj,evidence
 finally:
  for item in context.selected_objects:item.select_set(False)
  for item in selected:
   if item.name in bpy.data.objects:item.select_set(True)
  if active and active.name in bpy.data.objects:context.view_layer.objects.active=active
  if obj is not None:
   outmesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
   if outmesh.users==0:bpy.data.meshes.remove(outmesh)
   if candidate_mesh!=outmesh:
    try:
     if candidate_mesh.users==0:bpy.data.meshes.remove(candidate_mesh)
    except ReferenceError:pass
  if original.users==0:bpy.data.meshes.remove(original)

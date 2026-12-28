"""Conservative, planar-only quad reduction candidate; no automatic fallback.

Rejects unsupported data and output that fails bounded surface/UV/material,
feature, topology and target checks. Sampling is evidence, not a proof for
arbitrary meshes; the candidate is not a C4D algorithm implementation.
"""
import bpy,bmesh,math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
from .surface_fallback_v5 import _validate,refine_copy

MAX_FACES=20000

def _topo(mesh):
 bm=bmesh.new()
 try:
  bm.from_mesh(mesh);bm.verts.ensure_lookup_table();bm.edges.ensure_lookup_table();bm.faces.ensure_lookup_table()
  if any(not e.is_manifold for e in bm.edges):raise ValueError('仅接受封闭流形网格')
  unseen=set(bm.verts);components=[]
  while unseen:
   root=unseen.pop();stack=[root];verts={root}
   while stack:
    v=stack.pop()
    for e in v.link_edges:
     w=e.other_vert(v)
     if w in unseen:unseen.remove(w);verts.add(w);stack.append(w)
   edges={e for v in verts for e in v.link_edges};faces={f for v in verts for f in v.link_faces};components.append((len(verts)-len(edges)+len(faces),len(faces)>0))
  return sorted(components),abs(bm.calc_volume(signed=True))
 finally:bm.free()

def _tree(mesh):
 mesh.calc_loop_triangles();tris=list(mesh.loop_triangles);return BVHTree.FromPolygons([v.co for v in mesh.vertices],[list(t.vertices) for t in tris],all_triangles=True),tris

def _uv_at(mesh,tri,p,layer):
 xyz=[mesh.vertices[i].co for i in tri.vertices];uv=[Vector((*layer.data[i].uv,0.0)) for i in tri.loops]
 return barycentric_transform(p,*xyz,*uv)

def _compare(a,b,tol):
 if [u.name for u in a.uv_layers]!=[u.name for u in b.uv_layers]:raise ValueError('UV 图层不一致')
 if [m.name if m else None for m in a.materials]!=[m.name if m else None for m in b.materials]:raise ValueError('材质槽不一致')
 trees=[_tree(a),_tree(b)];worst_dist=worst_uv=worst_angle=0.0;sample_count=0
 for source,other,(other_tree,other_tris) in ((a,b,trees[1]),(b,a,trees[0])):
  _,tris=_tree(source)
  for tri in tris:
   xyz=[source.vertices[i].co for i in tri.vertices]
   for wa,wb,wc in ((.211,.307,.482),(.67,.19,.14),(.13,.71,.16)):
    p=xyz[0]*wa+xyz[1]*wb+xyz[2]*wc;hit=other_tree.find_nearest(p)
    if hit is None:raise ValueError('表面对照失败')
    q,n,index,dist=hit;worst_dist=max(worst_dist,dist);dest=other_tris[index]
    if source.polygons[tri.polygon_index].material_index!=other.polygons[dest.polygon_index].material_index:raise ValueError('材质分区未保真')
    normal=(xyz[1]-xyz[0]).cross(xyz[2]-xyz[0]).normalized();angle=math.degrees(math.acos(max(-1.0,min(1.0,normal.dot(n)))));worst_angle=max(worst_angle,angle)
    for layer in source.uv_layers:
     uv1=_uv_at(source,tri,p,layer);uv2=_uv_at(other,dest,q,other.uv_layers[layer.name]);worst_uv=max(worst_uv,(uv1-uv2).length)
    sample_count+=1
 if worst_dist>tol or worst_angle>0.1 or worst_uv>1e-5:raise ValueError(f'保真采样失败：距离 {worst_dist:.7g}，法线 {worst_angle:.5g}°，UV {worst_uv:.7g}')
 return {'max_surface_distance':worst_dist,'max_normal_angle_degrees':worst_angle,'max_uv_distance':worst_uv,'samples':sample_count}

def _features(a,b,tol):
 def get(mesh,kind):
  return [(mesh.vertices[e.vertices[0]].co.copy(),mesh.vertices[e.vertices[1]].co.copy()) for e in mesh.edges if (e.use_edge_sharp if kind=='sharp' else e.use_seam)]
 result={}
 for kind in ('sharp','seam'):
  src=get(a,kind);dst=get(b,kind)
  if len(src)*len(dst)>2000000:raise ValueError('锐边/接缝过多，超出保真检查预算')
  if src and not dst:raise ValueError(f'{kind} 标记丢失')
  maxdist=0.0;point_distance_cache={}
  for x,y in src:
   v=y-x;length2=v.length_squared
   if length2==0:raise ValueError(f'{kind} 含退化边')
   intervals=[]
   for p,q in dst:
    tp=(p-x).dot(v)/length2;tq=(q-x).dot(v)/length2
    if (p-(x+v*tp)).length<=tol and (q-(x+v*tq)).length<=tol:
     low,high=sorted((tp,tq));low=max(0.0,low);high=min(1.0,high)
     if high>=low:intervals.append((low,high))
   reach=0.0
   for low,high in sorted(intervals):
    if low>reach+tol/math.sqrt(length2):break
    reach=max(reach,high)
   if reach<1.0-tol/math.sqrt(length2):raise ValueError(f'{kind} 边界存在缺口')
   for point in (x,(x+y)*.5,y):
    key=tuple(point)
    if key not in point_distance_cache:
     distances=[]
     for p,q in dst:
      v=q-p;t=max(0.0,min(1.0,(point-p).dot(v)/v.length_squared)) if v.length_squared else 0.0;distances.append((point-(p+v*t)).length)
     point_distance_cache[key]=min(distances)
    maxdist=max(maxdist,point_distance_cache[key])
  if maxdist>tol:raise ValueError(f'{kind} 边界未保真')
  result[kind+'_max_distance']=maxdist
 return result

def reduce_copy(context,source,target_faces):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式中的网格')
 if source.data.shape_keys or len(source.vertex_groups):raise ValueError('含形态键或顶点组，无法保证保真')
 dg=context.evaluated_depsgraph_get();mesh=bpy.data.meshes.new_from_object(source.evaluated_get(dg),preserve_all_data_layers=True,depsgraph=dg);temp=None;result=None
 try:
  if getattr(mesh,'has_custom_normals',False):raise ValueError('不支持自定义法线')
  _validate(mesh);src_faces=len(mesh.polygons)
  if src_faces>MAX_FACES:raise ValueError('输入过大，超出保真检查预算')
  target=int(target_faces)
  if target<4 or target>=src_faces:raise ValueError('目标面数须小于输入面数且至少为 4')
  topology,volume=_topo(mesh)
  coords=[v.co for v in mesh.vertices];scale=max(max(v[i] for v in coords)-min(v[i] for v in coords) for i in range(3));tol=max(1e-7,scale*3e-6)
  tempmesh=mesh.copy();temp=bpy.data.objects.new(source.name+'_临时共面简化',tempmesh);context.collection.objects.link(temp)
  bm=bmesh.new()
  try:
   bm.from_mesh(tempmesh);bmesh.ops.dissolve_limit(bm,angle_limit=.001,use_dissolve_boundaries=False,verts=list(bm.verts),edges=list(bm.edges),delimit={'NORMAL','MATERIAL','SEAM','SHARP','UV'});bm.to_mesh(tempmesh);tempmesh.update()
  finally:bm.free()
  if len(tempmesh.polygons)>=src_faces:raise ValueError('找不到可保形合并的共面区域')
  result=refine_copy(context,temp,target)
  outmesh=result.data;out_faces=len(outmesh.polygons)
  if out_faces>=src_faces:raise ValueError('无法在保形的同时减少面数')
  if abs(out_faces-target)>target*.35:raise ValueError(f'可用面数 {out_faces} 偏离目标 {target} 超过 35%')
  out_topo,out_volume=_topo(outmesh)
  if out_topo!=topology or abs(volume-out_volume)>max(tol*scale*scale,1e-10):raise ValueError('闭合、孔洞拓扑或体积发生变化')
  evidence=_compare(mesh,outmesh,tol);evidence.update(_features(mesh,outmesh,tol));evidence.update(source_faces=src_faces,output_faces=out_faces,target_faces=target,components=topology,tolerance=tol)
  result.name=source.name+'_平面保真减面';result.matrix_world=source.matrix_world.copy()
  return result,evidence
 except Exception:
  if result is not None:
   resultmesh=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if resultmesh.users==0:bpy.data.meshes.remove(resultmesh)
  raise
 finally:
  if temp is not None:
   tempmesh=temp.data;bpy.data.objects.remove(temp,do_unlink=True)
   if tempmesh.users==0:bpy.data.meshes.remove(tempmesh)
  if mesh.users==0:bpy.data.meshes.remove(mesh)

"""Conservative native BMesh triangle pairing; local candidate, not C4D parity."""
import bpy,bmesh
from bpy.props import IntProperty
from .surface_fallback_v5 import _validate
from .planar_reduction_v2 import _topo,_compare,_features
from .curved_reduction_v4 import _check_intersections
from .vertex_partition_proof_v2 import verify as partition_proof
from .branch_affine_pair_v2 import pair as affine_pair

def reduce_copy(context,source,target,strategy):
 if context.mode!='OBJECT' or not source or source.type!='MESH':raise ValueError('请选择对象模式网格')
 if source.modifiers or source.data.shape_keys or len(source.vertex_groups):raise ValueError('不支持修改器、形态键或顶点组')
 mesh=source.data
 if getattr(mesh,'has_custom_normals',False):raise ValueError('不支持自定义法线')
 if len({p.use_smooth for p in mesh.polygons})>1:raise ValueError('混合平滑状态暂不支持')
 _validate(mesh);topo,volume=_topo(mesh);_check_intersections(mesh)
 count=len(mesh.polygons);target=int(target)
 if target<4 or target>=count:raise ValueError('目标面数必须小于原面数')
 span=max(max(v.co[i] for v in mesh.vertices)-min(v.co[i] for v in mesh.vertices) for i in range(3));tol=max(1e-7,span*3e-6)
 result=mesh.copy();obj=None
 try:
  bm=bmesh.new()
  try:
   bm.from_mesh(result);bm.normal_update();raw=source.get('_xl_protected_triangles',[]);protected={frozenset(tuple(raw[i+j:i+j+3]) for j in (0,3,6)) for i in range(0,len(raw),9)};eligible=[face for face in bm.faces if frozenset(tuple(v.co) for v in face.verts) not in protected]
   if strategy == 'native':bmesh.ops.join_triangles(bm,faces=eligible,cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=3.14159)
   else:affine_pair(bm,protected)
   bm.to_mesh(result);result.update()
  finally:bm.free()
  for i,layer in enumerate(mesh.uv_layers):result.uv_layers[i].active_render=layer.active_render
  if mesh.uv_layers:result.uv_layers.active_index=mesh.uv_layers.active_index
  output=len(result.polygons);bounded=None
  if output<target and all(len(poly.vertices)==3 for poly in mesh.polygons):
   # Rebuild from the input triangles using only pairings proven by the full candidate.
   # This does not subdivide a completed mesh or alter any vertex positions.
   triangles={frozenset(poly.vertices):poly.index for poly in mesh.polygons}
   chosen=[];used=set()
   from itertools import combinations
   for quad in result.polygons:
    if len(quad.vertices)!=4:continue
    q=set(quad.vertices);hits=[triangles[frozenset(t)] for t in combinations(q,3) if frozenset(t) in triangles]
    if len(hits)!=2 or any(i in used for i in hits):continue
    used.update(hits);chosen.append(hits)
    if len(chosen)>=count-target:break
   if chosen:
    limited=mesh.copy();bm=bmesh.new()
    try:
     bm.from_mesh(limited);bm.faces.ensure_lookup_table();faces=list(bm.faces)
     for i,j in chosen:
      if not faces[i].is_valid or not faces[j].is_valid:continue
      bmesh.ops.join_triangles(bm,faces=[faces[i],faces[j]],cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=3.14159)
     bm.to_mesh(limited);limited.update()
    except Exception:
     if limited.users==0:bpy.data.meshes.remove(limited)
     raise
    finally:bm.free()
    if abs(len(limited.polygons)-target)<abs(output-target):
     bpy.data.meshes.remove(result);result=limited;bounded={'selected_pairs':len(chosen),'full_pair_faces':output,'bounded_faces':len(limited.polygons)};output=len(result.polygons)
     for i,layer in enumerate(mesh.uv_layers):result.uv_layers[i].active_render=layer.active_render
     if mesh.uv_layers:result.uv_layers.active_index=mesh.uv_layers.active_index
    else:bpy.data.meshes.remove(limited)
  if output>=count or abs(output-target)>target*.35:raise ValueError(f'可用面数 {output} 无法满足目标 {target}')
  if sorted(tuple(v.co) for v in mesh.vertices)!=sorted(tuple(v.co) for v in result.vertices):raise ValueError('顶点位置发生变化')
  _validate(result);after,v2=_topo(result);_check_intersections(result)
  if after!=topo or abs(volume-v2)>max(tol*span*span,1e-10):raise ValueError('拓扑或体积发生变化')
  try:evidence=_compare(mesh,result,tol);evidence['method']='sampled_surface'
  except ValueError:evidence=partition_proof(mesh,result)
  if bounded is not None:bounded['partition_proof']=partition_proof(mesh,result)
  evidence['bounded_pairing']=bounded
  evidence.update(_features(mesh,result,tol));evidence.update(source_faces=count,output_faces=output,target_faces=target,components=topo,volume_before=volume,volume_after=v2,tolerance=tol)
  obj=bpy.data.objects.new(source.name+'_保形配对',result);context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy();return obj,evidence
 except Exception:
  if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
  if result.users==0:bpy.data.meshes.remove(result)
  raise





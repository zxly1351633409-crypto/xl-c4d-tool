"""Opt-in exact local vertex reduction plus quality-gated triangle pairing."""
import bpy
from .vertex_local_proof import reduce_mesh
from .vertex_prepare_triangles import prepare as prepare_mixed
from .surface_fallback_v5 import _validate
from .planar_reduction_v2 import _topo,_features
from .curved_reduction_v4 import _check_intersections
from .branch_quality_candidate import candidate as pair_candidate,walls,check_near
from .branch_pair_collision_retry import safe_pair as direct_pair

def candidate(context,source,target,order='FORWARD',pair_method='LEGACY',map_stable=False):
 if pair_method not in ('LEGACY','MAX'):raise ValueError('未知接头配对方式')
 if order not in ('FORWARD','REVERSE'):raise ValueError('未知接头消解顺序')
 if context.mode!='OBJECT' or not source or source.type!='MESH':raise ValueError('请选择对象模式网格')
 if source.modifiers or source.data.shape_keys or len(source.vertex_groups):raise ValueError('不支持修改器、形态键或顶点组')
 original=source.data
 raw=source.get('_xl_protected_coords',[]);protected={tuple(raw[i:i+3]) for i in range(0,len(raw),3)}
 if getattr(original,'has_custom_normals',False):raise ValueError('不支持自定义法线')
 _validate(original);topology,volume=_topo(original);_check_intersections(original);input_near=check_near(original)
 n=len(original.polygons);target=int(target)
 if target<4 or target>=n:raise ValueError('目标面数必须小于原面数')
 span=max(max(v.co[i] for v in original.vertices)-min(v.co[i] for v in original.vertices) for i in range(3));tol=max(1e-7,span*3e-6);m=original.copy();temporary=None;result=None
 try:
  prep=prepare_mixed(m)
  for i,layer in enumerate(original.uv_layers):m.uv_layers[i].active_render=layer.active_render
  if original.uv_layers:m.uv_layers.active_index=original.uv_layers.active_index
  _validate(m);pt,pv=_topo(m);_check_intersections(m)
  if pt!=topology or abs(pv-volume)>max(1e-9,volume*1e-8):raise ValueError('准备三角面改变拓扑或体积')
  prep['features']=_features(original,m,tol);prep['walls']=walls(original,m);prep['near']=check_near(m)
  rounds=[];stop_reason='round_limit'
  for round_index in range(8 if order=='REVERSE' else 4):
   proposed=m.copy()
   try:
    stage=reduce_mesh(proposed,protected=protected,reverse=(order=='REVERSE'))
    if not stage['removed']:
     bpy.data.meshes.remove(proposed);stop_reason='no_more_vertices';rounds.append(stage);break
    for i,layer in enumerate(original.uv_layers):proposed.uv_layers[i].active_render=layer.active_render
    if original.uv_layers:proposed.uv_layers.active_index=original.uv_layers.active_index
    _validate(proposed);t,v=_topo(proposed);_check_intersections(proposed)
    if t!=topology or abs(v-volume)>max(1e-9,volume*1e-8):raise ValueError('局部减点改变拓扑或体积')
    if [u.name for u in proposed.uv_layers]!=[u.name for u in original.uv_layers] or [x.name if x else None for x in proposed.materials]!=[x.name if x else None for x in original.materials]:raise ValueError('UV 或材质槽不一致')
    feature=_features(original,proposed,tol);wall=walls(original,proposed);near=check_near(proposed)
   except Exception as exc:
    if proposed.users==0:bpy.data.meshes.remove(proposed)
    if not rounds:raise
    stop_reason='rejected_round: '+str(exc);break
   bpy.data.meshes.remove(m);m=proposed;rounds.append(stage)
  if not rounds or len(m.vertices)>=len(original.vertices):raise ValueError('无安全可移除顶点')
  proof={'rounds':rounds,'stop_reason':stop_reason,'order':order}
  temporary=bpy.data.objects.new(source.name+'_减点中间',m);context.collection.objects.link(temporary)
  if raw:temporary['_xl_protected_coords']=list(raw)
  protected_triangles=source.get('_xl_protected_triangles',[])
  if protected_triangles:temporary['_xl_protected_triangles']=list(protected_triangles)
  final_matrix=source.get('_xl_final_matrix',[])
  if final_matrix:temporary['_xl_final_matrix']=list(final_matrix)
  blocked_edges=source.get('_xl_blocked_edges',[])
  if blocked_edges:temporary['_xl_blocked_edges']=list(blocked_edges)
  try:
   if pair_method=='MAX':
    from .matching_pair_candidate import candidate as max_pair
    try:result,pair=max_pair(context,temporary,target,map_stable=map_stable)
    except (ValueError,RuntimeError,TypeError) as match_exc:
     result,pair=direct_pair(context,temporary,target,'native') if blocked_edges else pair_candidate(context,temporary,target)
     pair['matching_fallback_reason']=str(match_exc)
   else:result,pair=direct_pair(context,temporary,target,'native') if blocked_edges else pair_candidate(context,temporary,target)
   if len(result.data.polygons)>=n:
    bad=result.data;bpy.data.objects.remove(result,do_unlink=True);result=None
    if bad.users==0:bpy.data.meshes.remove(bad)
    result,pair=direct_pair(context,temporary,target,'native');pair['strategy']='native_after_face_count';pair['wall_checks']=walls(m,result.data);pair['near_checks']=check_near(result.data)
  except ValueError as exc:
   if blocked_edges:raise
   if result is not None:
    bad=result.data;bpy.data.objects.remove(result,do_unlink=True);result=None
    if bad.users==0:bpy.data.meshes.remove(bad)
   try:
    result,pair=direct_pair(context,temporary,target,'native');pair['strategy']='native_after_proof_failure';pair['prior_reason']=str(exc)
   except (ValueError,RuntimeError,TypeError) as retry_exc:
    if abs(len(m.polygons)-target)>target*.35 or len(m.polygons)>=n:raise retry_exc
    result=temporary;temporary=None;pair={'strategy':'unpaired_triangles','reason':str(retry_exc)}
  if protected_triangles:pair['_pair_input_edges']=[tuple(sorted((tuple(m.vertices[e.vertices[0]].co),tuple(m.vertices[e.vertices[1]].co)))) for e in m.edges]
  final=result.data;ft,fv=_topo(final);_check_intersections(final)
  if ft!=topology or abs(fv-volume)>max(1e-9,volume*1e-8):raise ValueError('配对改变拓扑或体积')
  if len(final.vertices)>=len(original.vertices):raise ValueError('最终结果未减点')
  if len(final.polygons)>=n:raise ValueError('最终结果没有减少面数')
  evidence={'source_vertices':len(original.vertices),'output_vertices':len(final.vertices),'source_faces':n,'output_faces':len(final.polygons),'target_faces':target,'triangulation_proof':prep,'local_proof':proof,'local_features':feature,'local_walls':wall,'input_near':input_near,'local_near':near,'pair_stage':pair,'final_walls':walls(original,final),'final_near':check_near(final),'final_features':_features(original,final,tol),'source_volume':volume,'output_volume':fv}
  # The unpaired fallback can return its working object; never persist internal state.
  for key in ('_xl_protected_coords','_xl_protected_triangles','_xl_blocked_edges','_xl_final_matrix'):
   if key in result:del result[key]
  result.name=source.name+'_保形减点';result.matrix_world=source.matrix_world.copy();return result,evidence
 except Exception:
  if result is not None:
   result_mesh=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if result_mesh.users==0:bpy.data.meshes.remove(result_mesh)
  raise
 finally:
  if temporary is not None:bpy.data.objects.remove(temporary,do_unlink=True)
  if m.users==0:bpy.data.meshes.remove(m)







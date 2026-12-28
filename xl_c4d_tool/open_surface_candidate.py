"""Conservative planar open-surface reduction with exact boundary retention."""
import bpy,bmesh
from .vertex_local_proof import reduce_mesh
from .vertex_prepare_triangles import prepare
from .vertex_partition_proof_v2 import verify as partition_proof
from .branch_affine_pair_v2 import pair as affine_pair
from .curved_reduction_v4 import _check_attrs,_check_intersections
from .planar_reduction_v2 import _compare,_features
from .adjacent_collision_guard import check as check_adjacent
from .nonadjacent_coplanar_guard import check as check_coplanar

def _boundary(mesh):
 bm=bmesh.new();bm.from_mesh(mesh)
 try:
  if any(not (e.is_manifold or e.is_boundary) for e in bm.edges) or any(not v.link_faces for v in bm.verts):raise ValueError('需要无游离元素的流形开放面')
  if any(sum(e.is_boundary for e in v.link_edges) not in (0,2) for v in bm.verts):raise ValueError('边界存在交叉或分叉')
  edges=[tuple(sorted(tuple(round(c,8) for c in v.co) for v in e.verts)) for e in bm.edges if e.is_boundary]
  if not edges:raise ValueError('需要开放边界')
  unseen=set(bm.verts);components=0
  while unseen:
   root=unseen.pop();stack=[root];components+=1
   while stack:
    for e in stack.pop().link_edges:
     v=e.verts[0] if e.verts[1] not in unseen else e.verts[1]
     if v in unseen:unseen.remove(v);stack.append(v)
  pending={e for e in bm.edges if e.is_boundary};loops=0
  while pending:
   root=pending.pop();stack=[root];loops+=1
   while stack:
    for v in stack.pop().verts:
     for e in v.link_edges:
      if e in pending:pending.remove(e);stack.append(e)
  return sorted(edges),len(bm.verts)-len(bm.edges)+len(bm.faces),components,loops
 finally:bm.free()

def candidate(context,source,target):
 if context.mode!='OBJECT' or source.type!='MESH' or source.modifiers or source.data.shape_keys or source.vertex_groups:raise ValueError('仅支持无修改器、形态键和顶点组的网格')
 original=source.data
 if any(len(p.vertices) not in (3,4) for p in original.polygons):raise ValueError('开放面仅支持三角及共面四边输入')
 mixed=any(len(p.vertices)==4 for p in original.polygons)
 if len(original.polygons)>10000:raise ValueError('网格超出检查预算')
 _check_attrs(original);before=_boundary(original);_check_intersections(original);check_adjacent(original);check_coplanar(original)
 span=max(max(v.co[i] for v in original.vertices)-min(v.co[i] for v in original.vertices) for i in range(3));tol=max(1e-7,span*3e-6);mesh=original.copy();obj=None;trials=[];rounds=[];stage_failures=[];lower=max(1,(len(before[0])-2*before[1]+1)//2)
 try:
  prep=prepare(mesh) if mixed else None
  for limit in (None,4):
   if limit is not None:
    bpy.data.meshes.remove(mesh);mesh=original.copy();prepare(mesh) if mixed else None;rounds=[]
   for _ in range(64 if limit else 12):
    try:stage=reduce_mesh(mesh,limit=limit)
    except (ValueError,RuntimeError,TypeError) as exc:
     if not trials:raise
     stage_failures.append(str(exc));break
    rounds.append(stage)
    if not stage['removed']:break
    trial=mesh.copy();pairing=None
    try:
     if mixed:
      tri=trial.copy();bm=bmesh.new()
      try:bm.from_mesh(trial);bm.normal_update();affine_pair(bm,max_pairs=max(0,len(trial.polygons)-target));bm.to_mesh(trial);trial.update()
      finally:bm.free()
      try:pairing=partition_proof(tri,trial)
      finally:bpy.data.meshes.remove(tri)
     if len(trial.vertices)<len(original.vertices) and len(trial.polygons)<len(original.polygons):trials.append((abs(len(trial.polygons)-target),trial,pairing,list(rounds)));trial=None
    finally:
     if trial is not None and trial.users==0:bpy.data.meshes.remove(trial)
  if not trials:raise ValueError('未找到安全可移除的内部顶点；边界、材质和 UV 受到保护')
  best=min(trials,key=lambda t:(t[0],len(t[1].polygons)));best_count=len(best[1].polygons)
  if best[0]>target*.35:raise ValueError(f'目标 {target} 面未达容差；本次预筛候选最接近 {best_count} 面（密度 {best_count/len(original.polygons):.3f}），边界理论下限 {lower} 面（非可达承诺），建议调整密度')
  trials.sort(key=lambda t:(t[0],len(t[1].polygons)));reasons=[];chosen=None
  for error,trial,pairing,history in trials:
   if error>target*.35:continue
   try:
    if _boundary(trial)!=before:raise ValueError('开放边界或欧拉数变化')
    if [m.name if m else None for m in trial.materials]!=[m.name if m else None for m in original.materials]:raise ValueError('材质槽变化')
    for i,layer in enumerate(original.uv_layers):trial.uv_layers[i].active_render=layer.active_render
    if original.uv_layers:trial.uv_layers.active_index=original.uv_layers.active_index
    _check_intersections(trial);adj=check_adjacent(trial);cop=check_coplanar(trial);cmp=_compare(original,trial,tol);features=_features(original,trial,tol);chosen=trial;break
   except (ValueError,RuntimeError,TypeError) as exc:reasons.append(str(exc))
  if chosen is None:raise ValueError('目标附近候选未通过保真检查：'+('；'.join(reasons[:2]) or '无可用候选'))
  evidence={'source_faces':len(original.polygons),'output_faces':len(chosen.polygons),'source_vertices':len(original.vertices),'output_vertices':len(chosen.vertices),'boundary_edges':len(before[0]),'theoretical_boundary_lower_bound':lower,'connected_components':before[2],'boundary_loops':before[3],'candidate_faces':sorted({len(t[1].polygons) for t in trials}),'stage_failures':stage_failures,'preparation':prep,'pairing':pairing,'rounds':history,'comparison':cmp,'features':features,'adjacent':adj,'coplanar':cop}
  obj=bpy.data.objects.new(source.name+'_开放面保形',chosen);context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy();return obj,evidence
 except Exception:
  if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
  raise
 finally:
  if mesh.users==0:bpy.data.meshes.remove(mesh)
  for _,trial,_,_ in trials:
   if trial.users==0:bpy.data.meshes.remove(trial)


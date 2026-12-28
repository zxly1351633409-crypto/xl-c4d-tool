"""Run guarded remesh on an isolated world-space mesh and map it back."""
import bpy,bmesh,math
from collections import Counter
from itertools import combinations
from mathutils import Matrix
from .curved_reduction_v4 import _check_intersections
from .planar_reduction_v2 import _compare, _features
from .adjacent_collision_guard import check as check_adjacent
from .nonadjacent_coplanar_guard import check as check_coplanar
from .branch_near_guard import check as check_near

def verify_roundtrip(a,b,tol):
 if len(a.vertices)!=len(b.vertices) or len(a.edges)!=len(b.edges) or len(a.polygons)!=len(b.polygons):raise ValueError('世界空间往返改变拓扑')
 distance=max(((x.co-y.co).length for x,y in zip(a.vertices,b.vertices)),default=0.0)
 if distance>tol:raise ValueError('世界空间往返坐标误差超限')
 if [u.name for u in a.uv_layers]!=[u.name for u in b.uv_layers]:raise ValueError('世界空间往返改变 UV 层')
 if [m.name if m else None for m in a.materials]!=[m.name if m else None for m in b.materials]:raise ValueError('世界空间往返改变材质')
 for x,y in zip(a.edges,b.edges):
  if set(x.vertices)!=set(y.vertices) or x.use_seam!=y.use_seam or x.use_edge_sharp!=y.use_edge_sharp:raise ValueError('世界空间往返改变边或标记')
 def face_key(face):
  vertices=list(face.vertices);return (min(tuple(vertices[k:]+vertices[:k]) for k in range(len(vertices))),face.material_index,face.use_smooth)
 lookup={}
 for face in b.polygons:
  key=face_key(face)
  if key in lookup:raise ValueError('世界空间往返存在重复或歧义面')
  lookup[key]=face
 uvmax=0.0
 for x in a.polygons:
  y=lookup.pop(face_key(x),None)
  if y is None:raise ValueError('世界空间往返改变面或绕序')
  for ua,ub in zip(a.uv_layers,b.uv_layers):
   xx={a.loops[i].vertex_index:ua.data[i].uv for i in x.loop_indices};yy={b.loops[i].vertex_index:ub.data[i].uv for i in y.loop_indices}
   for v in xx:uvmax=max(uvmax,(xx[v]-yy[v]).length)
 if lookup:raise ValueError('世界空间往返新增面')
 if uvmax>1e-7:raise ValueError('世界空间往返改变 UV')
 return {'max_vertex_distance':distance,'max_uv_distance':uvmax,'vertices_checked':len(a.vertices),'faces_checked':len(a.polygons)}

def world_nonplanar_quads(mesh,matrix):
 coords=[tuple(sum(float(matrix[i][k])*float(v.co[k]) for k in range(3))+float(matrix[i][3]) for i in range(3)) for v in mesh.vertices]
 def sub(a,b):return tuple(a[i]-b[i] for i in range(3))
 def cross(a,b):return(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
 bad=[];worst=0.0
 for face in mesh.polygons:
  if len(face.vertices)!=4:continue
  xyz=[coords[v] for v in face.vertices];i,j,k=max(combinations(range(4),3),key=lambda t:sum(z*z for z in cross(sub(xyz[t[1]],xyz[t[0]]),sub(xyz[t[2]],xyz[t[0]]))));n=cross(sub(xyz[j],xyz[i]),sub(xyz[k],xyz[i]));length=math.sqrt(sum(z*z for z in n))
  if length<1e-12:raise ValueError('世界空间四边面退化')
  error=max(abs(sum((point[q]-xyz[i][q])*n[q] for q in range(3)))/length for point in xyz);worst=max(worst,error)
  if error>1e-7:bad.append(face.index)
 return bad,worst

def triangle_signature(mesh):
 mesh.calc_loop_triangles();signature=[]
 for tri in mesh.loop_triangles:
  face=mesh.polygons[tri.polygon_index];verts=list(tri.vertices);corner=[]
  for v,loop in zip(tri.vertices,tri.loops):corner.append((v,tuple(tuple(float(c) for c in uv.data[loop].uv) for uv in mesh.uv_layers)))
  variants=[tuple(corner[i:]+corner[:i]) for i in range(3)];signature.append((min(variants),face.material_index,face.use_smooth))
 edges={tuple(sorted(e.vertices)):(e.use_edge_sharp,e.use_seam) for e in mesh.edges}
 return Counter(signature),edges

def split_preserving(mesh,indices,method):
 before,edges=triangle_signature(mesh);copy=mesh.copy();bm=bmesh.new()
 try:
  bm.from_mesh(copy);bm.faces.ensure_lookup_table();bmesh.ops.triangulate(bm,faces=[bm.faces[i] for i in indices],quad_method=method,ngon_method='BEAUTY');bm.to_mesh(copy);copy.update()
  if len(mesh.vertices)!=len(copy.vertices) or any(a.co!=b.co for a,b in zip(mesh.vertices,copy.vertices)):raise ValueError('三角化改变顶点')
  after,newedges=triangle_signature(copy)
  if before!=after or any(newedges.get(k)!=v for k,v in edges.items()):raise ValueError('三角化改变原面片、UV 或边界')
  for i,layer in enumerate(mesh.uv_layers):copy.uv_layers[i].active_render=layer.active_render
  if mesh.uv_layers:copy.uv_layers.active_index=mesh.uv_layers.active_index
  return copy
 except Exception:
  if copy.users==0:bpy.data.meshes.remove(copy)
  raise
 finally:bm.free()

def _run_attempt(context, source, algorithm, args, offset, final_matrix=None, exact_affine_recovery=False):
 if source.modifiers or source.data.shape_keys or len(source.vertex_groups):raise ValueError('不支持带修改器、形态键或顶点组的源网格')
 if getattr(source.data,'has_custom_normals',False):raise ValueError('不支持自定义法线')
 context.view_layer.update()
 matrix=source.matrix_world.copy();linear=matrix.to_3x3();scales=[linear.col[i].length for i in range(3)]
 if min(scales)<1e-9 or abs(linear.determinant())<=1e-12:raise ValueError('零缩放或退化变换不支持')
 mirrored=linear.determinant()<0
 if any(abs(linear.col[i].normalized().dot(linear.col[j].normalized()))>1e-6 for i in range(3) for j in range(i)):raise ValueError('剪切变换暂不支持，请在副本上应用变换')
 if not source.data.vertices:raise ValueError('网格没有顶点')
 shift=offset or (0.0,0.0,0.0);metric=Matrix.Translation(tuple(-v for v in shift)) @ Matrix.Diagonal((*scales,1.0));inverse=matrix.inverted();mesh=source.data.copy();temporary=None;result=None
 try:
  world=source.data.copy();input_proof=None
  try:
   world.transform(matrix);world.update();world_span=max(max(v.co[i] for v in world.vertices)-min(v.co[i] for v in world.vertices) for i in range(3))
   if offset is None:mesh.transform(metric)
   else:
    for a,b in zip(source.data.vertices,mesh.vertices):b.co=tuple(float(a.co[k])*float(metric[k][k])+float(metric[k][3]) for k in range(3))
   mesh.update();metric_span=max(max(v.co[i] for v in mesh.vertices)-min(v.co[i] for v in mesh.vertices) for i in range(3))
   use_metric=(algorithm.__module__.endswith('open_surface_candidate') or (offset is not None and algorithm.__module__.endswith('branch_vertex_candidate_v3'))) and metric_span<=world_span
   if use_metric:
    check_input=mesh.copy()
    try:
     check_input.transform(matrix @ metric.inverted());check_input.update();input_proof=verify_roundtrip(world,check_input,max(1e-7,world_span*3e-6));_check_intersections(world);check_adjacent(world);check_coplanar(world)
    finally:bpy.data.meshes.remove(check_input)
  finally:bpy.data.meshes.remove(world)
  if not use_metric:
   bpy.data.meshes.remove(mesh);mesh=source.data.copy();mesh.transform(matrix);mesh.flip_normals() if mirrored else None;mesh.update()
  else:inverse=metric.inverted()
  flip_back=mirrored and not use_metric
  temporary=bpy.data.objects.new(source.name+'_世界空间临时',mesh);context.collection.objects.link(temporary)
  for key in ('_xl_protected_coords','_xl_protected_triangles','_xl_blocked_edges'):
   if source.get(key):temporary[key]=list(source[key])
  if algorithm.__module__.endswith('branch_vertex_candidate_v3') and len(args)>=4 and args[3]:
   if use_metric:raise ValueError('映回预筛暂不支持度量坐标重试')
   prediction_matrix=final_matrix if final_matrix is not None else matrix
   temporary['_xl_final_matrix']=[float(prediction_matrix[i][j]) for i in range(4) for j in range(4)]
  if algorithm.__module__.endswith('branch_vertex_candidate_v3'):
   source_bad,source_error=world_nonplanar_quads(source.data,matrix)
   if source_bad:raise ValueError('源对象世界空间存在不共面四边形，拒绝改变原表面')
  result,evidence=algorithm(context,temporary,*args)
  exact_indices=None
  if exact_affine_recovery:
   if not algorithm.__module__.endswith('open_surface_candidate') or source.parent is not None or len(source.constraints):raise ValueError('渐变源对象含暂不支持的父级或约束')
   if len(mesh.vertices)!=len(source.data.vertices):raise ValueError('渐变输入顶点索引已改变')
   index_by_coord={}
   for v in mesh.vertices:
    key=tuple(float(x) for x in v.co)
    if key in index_by_coord:raise ValueError('渐变度量输入顶点坐标不唯一')
    index_by_coord[key]=v.index
   result_keys=[tuple(float(x) for x in v.co) for v in result.data.vertices]
   if len(set(result_keys))!=len(result_keys) or any(key not in index_by_coord for key in result_keys):raise ValueError('渐变度量输出顶点无法唯一对应源点')
   exact_indices=[index_by_coord[key] for key in result_keys]
  checked=result.data.copy();roundtrip=None
  try:
   result.data.transform(inverse);result.data.flip_normals() if flip_back else None
   if exact_indices is not None:
    for vertex,index in zip(result.data.vertices,exact_indices):vertex.co=source.data.vertices[index].co
    result.rotation_mode=source.rotation_mode;result.location=source.location;result.rotation_euler=source.rotation_euler;result.rotation_quaternion=source.rotation_quaternion;result.rotation_axis_angle=source.rotation_axis_angle;result.scale=source.scale;result.delta_location=source.delta_location;result.delta_rotation_euler=source.delta_rotation_euler;result.delta_rotation_quaternion=source.delta_rotation_quaternion;result.delta_scale=source.delta_scale
   else:result.matrix_world=matrix
   result.data.update();context.view_layer.update()
   if exact_indices is not None:
    if any(float(source.matrix_world[i][j])!=float(result.matrix_world[i][j]) for i in range(4) for j in range(4)):raise ValueError('渐变源变换矩阵无法逐位恢复')
    for vertex,index in zip(result.data.vertices,exact_indices):
     reference=source.data.vertices[index]
     if tuple(vertex.co)!=tuple(reference.co) or tuple(result.matrix_world@vertex.co)!=tuple(source.matrix_world@reference.co):raise ValueError('渐变源顶点无法逐位恢复')
    evidence['exact_source_vertex_recovery']={'vertices_checked':len(exact_indices),'unique_metric_coordinates':True,'local_and_world_coordinates_exact':True}
   if algorithm.__module__.endswith('branch_vertex_candidate_v3'):
    bad,world_error=world_nonplanar_quads(result.data,result.matrix_world);repair={'source_max':source_error,'output_max_before':world_error,'split_count':len(bad)}
    if bad:
     fixed_a=fixed_b=None;failure=[]
     for method in ('FIXED','ALTERNATE','BEAUTY'):
      try:
       fixed_a=split_preserving(result.data,bad,method);fixed_b=split_preserving(checked,bad,method);break
      except (ValueError,RuntimeError,TypeError) as exc:
       failure.append(str(exc))
       if fixed_a is not None and fixed_a.users==0:bpy.data.meshes.remove(fixed_a)
       if fixed_b is not None and fixed_b.users==0:bpy.data.meshes.remove(fixed_b)
       fixed_a=fixed_b=None
     if fixed_a is None or fixed_b is None:raise ValueError('无法在保持原三角划分和 UV 时消除世界非共面面：'+'；'.join(failure[:2]))
     old=result.data;result.data=fixed_a
     if old.users==0:bpy.data.meshes.remove(old)
     if checked.users==0:bpy.data.meshes.remove(checked)
     checked=fixed_b;repair['method']=method
     if len(result.data.polygons)>=len(source.data.polygons) or abs(len(result.data.polygons)-int(args[0]))>int(args[0])*.35:raise ValueError('保形三角化后未达到实际减面或目标容差')
    remaining,world_error=world_nonplanar_quads(result.data,result.matrix_world)
    if remaining:raise ValueError('结果世界空间仍有非共面四边形')
    repair['output_max_after']=world_error;repair['output_faces_after']=len(result.data.polygons);evidence['world_quad_repair']=repair;evidence['output_faces']=len(result.data.polygons);evidence['output_vertices']=len(result.data.vertices)
   if use_metric:
    checked.transform(matrix @ metric.inverted());checked.flip_normals() if mirrored else None;checked.update()
   roundtrip=result.data.copy();roundtrip.transform(result.matrix_world);roundtrip.flip_normals() if mirrored else None;roundtrip.update()
   span=max(max(v.co[i] for v in checked.vertices)-min(v.co[i] for v in checked.vertices) for i in range(3));tol=max(1e-7,span*3e-6)
   verification=verify_roundtrip(checked,roundtrip,tol);features=_features(checked,roundtrip,tol);_check_intersections(roundtrip)
   if verification['max_vertex_distance']==0 and verification['max_uv_distance']==0:
    adj=cop=near={'reused_exact_candidate_checks':True}
   else:
    adj=check_adjacent(roundtrip);cop=check_coplanar(roundtrip);near=check_near(roundtrip)
   evidence['world_roundtrip']={'comparison':verification,'features':features,'adjacent':adj,'coplanar':cop,'near':near,'tolerance':tol}
   if use_metric:
    world_source=source.data.copy()
    try:
     world_source.transform(matrix);world_source.flip_normals() if mirrored else None;world_source.update();source_tol=max(1e-7,world_span*3e-6)
     if algorithm.__module__.endswith('open_surface_candidate'):
      evidence['world_source_comparison']=_compare(world_source,roundtrip,source_tol)
     else:
      from .branch_quality_candidate import walls
      evidence['world_wall_checks']=walls(world_source,roundtrip);evidence['world_source_near']=check_near(world_source)
     evidence['world_source_features']=_features(world_source,roundtrip,source_tol)
    finally:bpy.data.meshes.remove(world_source)
  finally:
   if roundtrip is not None and roundtrip.users==0:bpy.data.meshes.remove(roundtrip)
   if checked.users==0:bpy.data.meshes.remove(checked)
  result.name=source.name+'_重构结果';evidence['world_space_checks']=True;evidence['metric_frame_used']=use_metric;evidence['world_input_roundtrip']=input_proof;evidence['metric_span']=metric_span;evidence['input_world_span']=world_span;evidence['mirrored_winding_corrected']=mirrored;evidence['source_transform_determinant']=linear.determinant();return result,evidence
 except Exception:
  if result is not None:
   data=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if data.users==0:bpy.data.meshes.remove(data)
  raise
 finally:
  if temporary is not None:bpy.data.objects.remove(temporary,do_unlink=True)
  if mesh.users==0:bpy.data.meshes.remove(mesh)


def split_bad_source_faces(mesh,matrix):
 from mathutils import Vector
 from mathutils.geometry import barycentric_transform
 bad,worst=world_nonplanar_quads(mesh,matrix);bad=set(bad)
 if worst>1e-6:raise ValueError('源四边面的世界非共面误差超出局部保形处理范围')
 for face in mesh.polygons:
  if len(face.vertices) not in (3,4):raise ValueError('局部保形回退仅支持三角与四边面')
  if len(face.vertices)==3:continue
  xyz=[mesh.vertices[i].co for i in face.vertices];i,j,k=max(combinations(range(4),3),key=lambda t:(xyz[t[1]]-xyz[t[0]]).cross(xyz[t[2]]-xyz[t[0]]).length_squared);normal=(xyz[j]-xyz[i]).cross(xyz[k]-xyz[i])
  if normal.length<1e-12:raise ValueError('源多边形退化')
  normal.normalize()
  if max(abs((v-xyz[i]).dot(normal)) for v in xyz)>1e-7:bad.add(face.index)
  for layer in mesh.uv_layers:
   uv=[Vector((*layer.data[li].uv,0)) for li in face.loop_indices]
   if any((barycentric_transform(xyz[n],xyz[i],xyz[j],xyz[k],uv[i],uv[j],uv[k])-uv[n]).length>1e-6 for n in range(4) if n not in (i,j,k)):bad.add(face.index);break
 return sorted(bad),worst

def coordinate_triangle_signature(mesh,selected=None):
 mesh.calc_loop_triangles();items=[]
 for tri in mesh.loop_triangles:
  if selected is not None and tri.polygon_index not in selected:continue
  face=mesh.polygons[tri.polygon_index];corners=[]
  for vertex,loop in zip(tri.vertices,tri.loops):corners.append((tuple(mesh.vertices[vertex].co),tuple(tuple(float(c) for c in uv.data[loop].uv) for uv in mesh.uv_layers)))
  items.append((min(tuple(corners[k:]+corners[:k]) for k in range(3)),face.material_index,face.use_smooth))
 return Counter(items)

def unoriented_triangle_signature(mesh):
 mesh.calc_loop_triangles();items=[]
 for tri in mesh.loop_triangles:
  face=mesh.polygons[tri.polygon_index];corners=[]
  for vertex,loop in zip(tri.vertices,tri.loops):corners.append((vertex,tuple(tuple(float(c) for c in uv.data[loop].uv) for uv in mesh.uv_layers)))
  items.append((tuple(sorted(corners)),face.material_index,face.use_smooth))
 return Counter(items)

class PairingCollision(ValueError):
 def __init__(self,message,edges):super().__init__(message);self.edges=edges

def collision_diagonals(roundtrip,checked,source_edges):
 from .planar_reduction_v2 import _tree
 tree,tris=_tree(roundtrip);source_edges=set(source_edges);lookup={frozenset(face.vertices):face for face in checked.polygons};edges=set()
 for i,j in tree.overlap(tree):
  if i>=j or not set(tris[i].vertices).isdisjoint(tris[j].vertices):continue
  for tri in (tris[i],tris[j]):
   face=roundtrip.polygons[tri.polygon_index]
   if len(face.vertices)!=4:continue
   match=lookup.get(frozenset(face.vertices))
   if match is None or len(match.vertices)!=4:continue
   ids=list(match.vertices)
   for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
    edge=tuple(sorted((tuple(checked.vertices[u].co),tuple(checked.vertices[v].co))))
    if edge in source_edges:edges.add(edge)
  if len(edges)>32:raise ValueError('相交候选过多，拒绝局部重试')
 return sorted(edges)

def _run_presplit(context,source,algorithm,args,blocked=None):
 context.view_layer.update();matrix=source.matrix_world.copy();mirrored=matrix.to_3x3().determinant()<0;world=source.data.copy();tempmesh=None;temp=None;result=None;checked=None;roundtrip=None
 try:
  before_triangles=unoriented_triangle_signature(source.data);_,before_edges=triangle_signature(source.data)
  world.transform(matrix);world.flip_normals() if mirrored else None;world.update()
  after_triangles=unoriented_triangle_signature(world);_,after_edges=triangle_signature(world)
  if before_triangles!=after_triangles or before_edges!=after_edges:raise ValueError('应用变换会改变源三角划分、UV 或边标记，拒绝回退')
  _check_intersections(world);check_adjacent(world);check_coplanar(world);check_near(world)
  bad,worst=split_bad_source_faces(world,Matrix.Identity(4))
  if not bad:raise ValueError('没有可保留原三角的不合格四边面')
  wanted=coordinate_triangle_signature(world,set(bad));world.calc_loop_triangles();vertices=sorted({v for i in bad for v in world.polygons[i].vertices})
  if len({tuple(world.vertices[v].co) for v in vertices})!=len(vertices):raise ValueError('受保护顶点坐标重复，拒绝回退')
  for method in ('FIXED','ALTERNATE','BEAUTY'):
   try:tempmesh=split_preserving(world,bad,method);break
   except (ValueError,RuntimeError,TypeError):continue
  if tempmesh is None:raise ValueError('无法保持源面原三角、UV 与边界')
  temp=bpy.data.objects.new(source.name+'_局部保留临时',tempmesh);context.collection.objects.link(temp);temp['_xl_protected_coords']=[float(world.vertices[i].co[k]) for i in vertices for k in range(3)];temp['_xl_protected_triangles']=[float(world.vertices[v].co[k]) for tri in world.loop_triangles if tri.polygon_index in bad for v in tri.vertices for k in range(3)]
  if blocked:temp['_xl_blocked_edges']=[float(c) for edge in blocked for point in edge for c in point]
  result,evidence=_run_attempt(context,temp,algorithm,args,None,final_matrix=matrix)
  source_pair_edges=evidence.get('pair_stage',{}).pop('_pair_input_edges',[])
  missing=wanted-coordinate_triangle_signature(result.data)
  if missing:raise ValueError('受保护原三角、UV、材质或绕序未完整保留')
  if len(result.data.polygons)>=len(source.data.polygons):raise ValueError(f'保留局部原三角后结果 {len(result.data.polygons)} 面未低于原网格 {len(source.data.polygons)} 面')
  if abs(len(result.data.polygons)-int(args[0]))>int(args[0])*.35:raise ValueError('保留原三角后目标面数超出既有容差')
  _check_intersections(result.data);final_adjacent=check_adjacent(result.data);final_coplanar=check_coplanar(result.data);final_near=check_near(result.data)
  from .branch_quality_candidate import walls
  final_walls=walls(world,result.data);evidence['presplit_world_validation']={'adjacent':final_adjacent,'coplanar':final_coplanar,'near':final_near,'walls':final_walls}
  checked=result.data.copy();result.data.transform(matrix.inverted());result.data.flip_normals() if mirrored else None;result.data.update();result.matrix_world=matrix;context.view_layer.update();roundtrip=result.data.copy();roundtrip.transform(result.matrix_world);roundtrip.flip_normals() if mirrored else None;roundtrip.update()
  quad_bad,quad_max=world_nonplanar_quads(result.data,result.matrix_world);mapped_repair={'split_count':len(quad_bad),'max_before':quad_max}
  if quad_bad:
   fixed_a=fixed_b=None;failure=[]
   for method in ('FIXED','ALTERNATE','BEAUTY'):
    try:fixed_a=split_preserving(result.data,quad_bad,method);fixed_b=split_preserving(checked,quad_bad,method);break
    except (ValueError,RuntimeError,TypeError) as exc:
     failure.append(str(exc))
     if fixed_a is not None and fixed_a.users==0:bpy.data.meshes.remove(fixed_a)
     if fixed_b is not None and fixed_b.users==0:bpy.data.meshes.remove(fixed_b)
     fixed_a=fixed_b=None
   if fixed_a is None or fixed_b is None:raise ValueError('映回后无法保留原三角划分：'+'；'.join(failure[:2]))
   old=result.data;result.data=fixed_a
   if old.users==0:bpy.data.meshes.remove(old)
   bpy.data.meshes.remove(checked);checked=fixed_b;bpy.data.meshes.remove(roundtrip);roundtrip=result.data.copy();roundtrip.transform(result.matrix_world);roundtrip.flip_normals() if mirrored else None;roundtrip.update();mapped_repair['method']=method
   if len(result.data.polygons)>=len(source.data.polygons) or abs(len(result.data.polygons)-int(args[0]))>int(args[0])*.35:raise ValueError('映回保形三角化后未达到实际减面或目标容差')
  quad_bad,quad_max=world_nonplanar_quads(result.data,result.matrix_world)
  if quad_bad:raise ValueError('映回后结果存在超限的世界非共面四边面')
  mapped_repair['max_after']=quad_max;span=max(max(v.co[i] for v in world.vertices)-min(v.co[i] for v in world.vertices) for i in range(3));tol=max(1e-7,span*3e-6);map_proof=verify_roundtrip(checked,roundtrip,tol)
  try:_check_intersections(roundtrip)
  except ValueError as exc:
   edges=collision_diagonals(roundtrip,checked,source_pair_edges)
   if edges:raise PairingCollision(str(exc),edges)
   raise
  mapped_adjacent=check_adjacent(roundtrip);mapped_coplanar=check_coplanar(roundtrip);mapped_near=check_near(roundtrip);mapped_walls=walls(world,roundtrip)
  evidence['output_faces']=len(result.data.polygons);evidence['output_vertices']=len(result.data.vertices);evidence['presplit_mapped_validation']={'mapping':map_proof,'adjacent':mapped_adjacent,'coplanar':mapped_coplanar,'near':mapped_near,'walls':mapped_walls,'world_max_quad_error':quad_max,'repair':mapped_repair}
  evidence['source_faces']=len(source.data.polygons);evidence['source_vertices']=len(source.data.vertices);evidence['preserved_source_triangles']={'source_quads':len(bad),'protected_vertices':len(vertices),'triangles':sum(wanted.values()),'missing':0,'split_method':method,'max_source_world_nonplanarity':worst,'source_faces_after_split':len(tempmesh.polygons)}
  result.name=source.name+'_重构结果';return result,evidence
 except Exception:
  if result is not None:
   data=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if data.users==0:bpy.data.meshes.remove(data)
  raise
 finally:
  if roundtrip is not None and roundtrip.users==0:bpy.data.meshes.remove(roundtrip)
  if checked is not None and checked.users==0:bpy.data.meshes.remove(checked)
  if temp is not None:bpy.data.objects.remove(temp,do_unlink=True)
  if tempmesh is not None and tempmesh.users==0:bpy.data.meshes.remove(tempmesh)
  if world.users==0:bpy.data.meshes.remove(world)

def run(context,source,algorithm,*args,exact_affine_recovery=False):
 try:return _run_attempt(context,source,algorithm,args,None,exact_affine_recovery=exact_affine_recovery)
 except (ValueError,RuntimeError,TypeError) as first:
  if not algorithm.__module__.endswith('branch_vertex_candidate_v3'):raise
  reason=str(first);reasons=[reason]
  if '混合面不满足共面证明' in reason:
   context.view_layer.update();linear=source.matrix_world.to_3x3();scales=[linear.col[i].length for i in range(3)]
   if not source.data.vertices:raise
   span=[(max(v.co[i] for v in source.data.vertices)-min(v.co[i] for v in source.data.vertices))*scales[i] for i in range(3)]
   directions=((0,-1,1),(-1,-1,-1),(1,-1,1),(0,1,-1))
   for step,direction in enumerate(directions,1):
    offset=tuple(direction[i]*span[i]*.125 for i in range(3))
    try:
     result,evidence=_run_attempt(context,source,algorithm,args,offset);evidence['metric_offset_retry']=step;evidence['metric_offset']=offset;return result,evidence
    except (ValueError,RuntimeError,TypeError) as exc:reasons.append(str(exc))
  elif '源对象世界空间存在不共面四边形' not in reason:raise
  blocked=set()
  for attempt in range(4):
   try:
    result,evidence=_run_presplit(context,source,algorithm,args,sorted(blocked));evidence['postmap_pairing_retries']=attempt;evidence['postmap_blocked_edges']=len(blocked);return result,evidence
   except PairingCollision as exc:
    reasons.append(str(exc));fresh=set(exc.edges)-blocked
    if not fresh:break
    blocked.update(fresh)
   except (ValueError,RuntimeError,TypeError) as exc:reasons.append(str(exc));break
  raise ValueError('安全候选均未通过：'+'；'.join(dict.fromkeys(reasons)))

"""Experimental explicit paired-ring tube reduction.

Requires a caller-supplied, fully validated vertex ring correspondence. No
automatic recognition; rejects unsupported data. Uses no global scaling.
"""
import bpy,bmesh,math
from .curved_reduction_v4 import _topo,_check_intersections,_compare,_check_attrs

def reduce_paired_tube(context,source,outer_rings,inner_rings,target_faces,volume_limit=.10,surface_fraction=.03,thickness_fraction=.02):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式的网格')
 if source.data.shape_keys or len(source.vertex_groups):raise ValueError('形态键或顶点组不受支持')
 if not 0<=volume_limit<=.1000001 or not 0<surface_fraction<=.0300001 or not 0<thickness_fraction<=.0200001:raise ValueError('容差超过允许范围')
 volume_limit=min(volume_limit,.10);surface_fraction=min(surface_fraction,.03);thickness_fraction=min(thickness_fraction,.02)
 dg=context.evaluated_depsgraph_get();src=bpy.data.meshes.new_from_object(source.evaluated_get(dg),preserve_all_data_layers=True,depsgraph=dg);result_mesh=None;created_obj=None
 try:
  _check_attrs(src)
  if getattr(src,'has_custom_normals',False):raise ValueError('此配对环候选不支持自定义法线')
  if any(mat is None for mat in src.materials):raise ValueError('空材质槽不受支持')
  if len(src.polygons)>20000:raise ValueError('输入过大，超出验证预算')
  nr=len(outer_rings);n=len(outer_rings[0]) if nr else 0
  if nr<3 or n<3 or len(inner_rings)!=nr or any(len(row)!=n for row in list(outer_rings)+list(inner_rings)):raise ValueError('配对环数量不一致')
  indices=[i for row in outer_rings for i in row]+[i for row in inner_rings for i in row]
  if len(indices)!=len(src.vertices) or set(indices)!=set(range(len(src.vertices))):raise ValueError('配对环必须无重复且完整覆盖源顶点')
  fmap={frozenset(p.vertices):(p.index,tuple(p.vertices)) for p in src.polygons}
  if len(fmap)!=len(src.polygons) or len(src.polygons)!=2*n*nr:raise ValueError('不是受支持的封闭双壁环网格')
  for i in range(nr-1):
   for ring in (outer_rings,inner_rings):
    for j in range(n):
     k=(j+1)%n;key=frozenset((ring[i][j],ring[i][k],ring[i+1][j],ring[i+1][k]))
     if key not in fmap:raise ValueError('壁面环连接不匹配')
  for i in (0,nr-1):
   for j in range(n):
    k=(j+1)%n
    if frozenset((outer_rings[i][j],outer_rings[i][k],inner_rings[i][j],inner_rings[i][k])) not in fmap:raise ValueError('端面配对不匹配')
  edge_flags={tuple(sorted(e.vertices)):(bool(e.use_edge_sharp),bool(e.use_seam)) for e in src.edges}
  topology,volume=_topo(src);_check_intersections(src)
  if volume<=1e-12:raise ValueError('输入体积无效')
  target=int(target_faces);count=len(src.polygons)
  if target<4 or target>=count:raise ValueError('目标面数须至少为 4 且小于源面数')
  keep_count=min(range(2,nr),key=lambda x:(abs(2*n*x-target),-x))
  expected=2*n*keep_count
  if abs(expected-target)>target*.35:raise ValueError('可用面数偏离目标超过 35%')
  keep=[round(i*(nr-1)/(keep_count-1)) for i in range(keep_count)]
  if len(set(keep))!=len(keep):raise ValueError('环采样重复')
  for i in set(range(nr))-set(keep):
   for ring in (outer_rings,inner_rings):
    for j in range(n):
     if any(edge_flags[tuple(sorted((ring[i][j],ring[i][(j+1)%n])))]) :raise ValueError('待删除截面环含锐边或接缝')
  points=[v.co.copy() for v in src.vertices];scale=max(max(p[k] for p in points)-min(p[k] for p in points) for k in range(3));tol=scale*surface_fraction
  max_wall_rel=max_local=0.0;min_original_wall=float('inf');min_result_wall=float('inf');min_local_ratio=float('inf')
  for a,b in zip(keep,keep[1:]):
   for i in range(a,b+1):
    t=(i-a)/(b-a)
    for j in range(n):
     so=points[outer_rings[i][j]];si=points[inner_rings[i][j]];o=points[outer_rings[a][j]].lerp(points[outer_rings[b][j]],t);inn=points[inner_rings[a][j]].lerp(points[inner_rings[b][j]],t)
     before=so-si;after=o-inn;thick=before.length
     if thick<=scale*1e-6 or after.dot(before)<=0:raise ValueError('配对壁厚退化或翻转')
     min_original_wall=min(min_original_wall,thick);min_result_wall=min(min_result_wall,after.length);min_local_ratio=min(min_local_ratio,after.length/thick);max_wall_rel=max(max_wall_rel,abs(after.length-thick)/thick);max_local=max(max_local,(o-so).length,(inn-si).length)
  # Sample inside paired ring cells as well as vertices. These discrete
  # samples are necessary guards, not a mathematical non-intersection proof.
  wall_samples=0
  def at(rings,i,j,s):
   return points[rings[i][j]].lerp(points[rings[i][(j+1)%n]],s)
  for a,b in zip(keep,keep[1:]):
   for i in range(a,b):
    for u in (0.0,.5,1.0):
     t=(i+u-a)/(b-a)
     for j in range(n):
      for s in (0.0,.25,.5,.75,1.0):
       so=at(outer_rings,i,j,s).lerp(at(outer_rings,i+1,j,s),u);si=at(inner_rings,i,j,s).lerp(at(inner_rings,i+1,j,s),u)
       o=at(outer_rings,a,j,s).lerp(at(outer_rings,b,j,s),t);inn=at(inner_rings,a,j,s).lerp(at(inner_rings,b,j,s),t)
       before=so-si;after=o-inn;thick=before.length
       if thick<=scale*1e-6 or after.dot(before)<=0:raise ValueError('配对壁厚采样退化或翻转')
       min_original_wall=min(min_original_wall,thick);min_result_wall=min(min_result_wall,after.length);min_local_ratio=min(min_local_ratio,after.length/thick);max_wall_rel=max(max_wall_rel,abs(after.length-thick)/thick);max_local=max(max_local,(o-so).length,(inn-si).length);wall_samples+=1
  if max_wall_rel>thickness_fraction:raise ValueError(f'局部配对壁厚变化 {max_wall_rel:.2%} 超过 {thickness_fraction:.2%}')
  if max_local>tol:raise ValueError('局部轮廓偏移超限')
  old_to_new={};verts=[]
  for i in keep:
   for row in (outer_rings[i],inner_rings[i]):
    for old in row:old_to_new[old]=len(verts);verts.append(tuple(points[old]))
  faces=[];face_attrs=[];corner_sources=[];segments=[]
  for a,b in zip(keep,keep[1:]):
   for ring in (outer_rings,inner_rings):
    for j in range(n):
     k=(j+1)%n;chain=[fmap[frozenset((ring[i][j],ring[i][k],ring[i+1][j],ring[i+1][k]))] for i in range(a,b)];flags={(bool(src.polygons[idx].use_smooth),int(src.polygons[idx].material_index)) for idx,_ in chain}
     if len(flags)!=1:raise ValueError('待合并面的平滑着色或材质状态不一致')
     first,last=chain[0][0],chain[-1][0];prev=chain[0][1];replace={ring[a+1][j]:ring[b][j],ring[a+1][k]:ring[b][k]};faces.append(tuple(old_to_new[replace.get(x,x)] for x in prev));face_attrs.append(flags.pop());corner_sources.append([(last,replace[x]) if x in replace else (first,x) for x in prev]);segments.append((ring,a,b,j,k,chain))
  for i in (0,nr-1):
   for j in range(n):
    k=(j+1)%n;idx,face=fmap[frozenset((outer_rings[i][j],outer_rings[i][k],inner_rings[i][j],inner_rings[i][k]))];faces.append(tuple(old_to_new[x] for x in face));face_attrs.append((bool(src.polygons[idx].use_smooth),int(src.polygons[idx].material_index)));corner_sources.append([(idx,x) for x in face])
  result_mesh=bpy.data.meshes.new(source.name+'_成对环减面');result_mesh.from_pydata(verts,[],faces);result_mesh.update()
  for mat in src.materials:result_mesh.materials.append(mat)
  for p,(smooth,material) in zip(result_mesh.polygons,face_attrs):p.use_smooth=smooth;p.material_index=material
  for old_uv in src.uv_layers:
   new_uv=result_mesh.uv_layers.new(name=old_uv.name)
   for p,sources in zip(result_mesh.polygons,corner_sources):
    for out_loop,(source_face,source_vertex) in zip(p.loop_indices,sources):
     original_loop=next(i for i in src.polygons[source_face].loop_indices if src.loops[i].vertex_index==source_vertex);new_uv.data[out_loop].uv=old_uv.data[original_loop].uv
  new_edges={tuple(sorted(e.vertices)):e for e in result_mesh.edges}
  def put(a,b,flags):
   edge=new_edges[tuple(sorted((old_to_new[a],old_to_new[b])))];edge.use_edge_sharp=flags[0];edge.use_seam=flags[1]
  for i in keep:
   for ring in (outer_rings,inner_rings):
    for j in range(n):
     a,b=ring[i][j],ring[i][(j+1)%n];put(a,b,edge_flags[tuple(sorted((a,b)))])
  for a,b in zip(keep,keep[1:]):
   for ring in (outer_rings,inner_rings):
    for j in range(n):
     flags=[edge_flags[tuple(sorted((ring[i][j],ring[i+1][j])))] for i in range(a,b)]
     if len(set(flags))!=1:raise ValueError('待合并边的锐边或接缝标记不一致')
     put(ring[a][j],ring[b][j],flags[0])
  for i in (0,nr-1):
   for j in range(n):
    a,b=outer_rings[i][j],inner_rings[i][j];put(a,b,edge_flags[tuple(sorted((a,b)))])
  # Preserve UV as a field over the caller's ring/cross-section parameters.
  # A source face must be affine in those coordinates so a new quad's
  # triangulation cannot silently change its UV interpolation.
  uv_error=0.0;uv_checks=0
  def uv_of(layer,face_index,vertex_index):
   loop_index=next(i for i in src.polygons[face_index].loop_indices if src.loops[i].vertex_index==vertex_index)
   return layer.data[loop_index].uv.copy()
  for old_uv in src.uv_layers:
   new_uv=result_mesh.uv_layers[old_uv.name]
   for poly,sources in zip(result_mesh.polygons,corner_sources):
    for out_loop,(face_index,vertex_index) in zip(poly.loop_indices,sources):
     uv_error=max(uv_error,(new_uv.data[out_loop].uv-uv_of(old_uv,face_index,vertex_index)).length);uv_checks+=1
   for ring,a,b,j,k,chain in segments:
    first,last=chain[0][0],chain[-1][0];lo={q:uv_of(old_uv,first,ring[a][q]) for q in (j,k)};hi={q:uv_of(old_uv,last,ring[b][q]) for q in (j,k)}
    for step,(face_index,_) in enumerate(chain):
     i=a+step;corners={}
     for ring_i in (i,i+1):
      t=(ring_i-a)/(b-a)
      for q in (j,k):
       value=uv_of(old_uv,face_index,ring[ring_i][q]);corners[(ring_i,q)]=value;uv_error=max(uv_error,(value-lo[q].lerp(hi[q],t)).length);uv_checks+=1
     affine=corners[(i,j)]+corners[(i+1,k)]-corners[(i+1,j)]-corners[(i,k)];uv_error=max(uv_error,affine.length);uv_checks+=1
  if uv_error>1e-5:raise ValueError(f'UV 参数映射偏差 {uv_error:.7g} 超限')
  out_topology,out_volume=_topo(result_mesh);_check_intersections(result_mesh)
  if out_topology!=topology:raise ValueError('连通分量或孔洞拓扑变化')
  change=abs(out_volume-volume)/volume
  if change>volume_limit:raise ValueError(f'体积变化 {change:.2%} 超限')
  if len(result_mesh.polygons)>=count or len(result_mesh.polygons)!=expected:raise ValueError('未得到预期的真正减面')
  # Geometry and material matching use nearest surfaces. UV uses the explicit
  # correspondence proof above, not ambiguous nearest-face matches at seams.
  a=None;b=None
  try:
   a=src.copy();b=result_mesh.copy()
   while a.uv_layers:a.uv_layers.remove(a.uv_layers[0])
   while b.uv_layers:b.uv_layers.remove(b.uv_layers[0])
   evidence=_compare(a,b,tol)
   evidence.pop('max_uv_distance',None)
   evidence['uv_nearest_surface_status']='not evaluated; UV checked against explicit ring parameter correspondence'
  finally:
   if a is not None:bpy.data.meshes.remove(a)
   if b is not None:bpy.data.meshes.remove(b)
  evidence.update(uv_parameter_max_error=uv_error,uv_parameter_checks=uv_checks,source_faces=count,output_faces=len(result_mesh.polygons),target_faces=target,source_volume=volume,output_volume=out_volume,relative_volume_change=change,components=topology,kept_rings=keep,local_pair_thickness_max_relative=max_wall_rel,local_pair_source_min_thickness=min_original_wall,local_pair_result_min_thickness=min_result_wall,local_pair_min_thickness_ratio=min_local_ratio,local_ring_surface_max_displacement=max_local,thickness_limit=thickness_fraction,paired_wall_samples=wall_samples)
  created_obj=bpy.data.objects.new(source.name+'_成对环减面',result_mesh);(source.users_collection[0] if source.users_collection else context.collection).objects.link(created_obj);created_obj.matrix_world=source.matrix_world.copy();result_mesh=None
  obj=created_obj;created_obj=None
  return obj,evidence
 finally:
  if created_obj is not None:bpy.data.objects.remove(created_obj,do_unlink=True)
  if result_mesh is not None and result_mesh.users==0:bpy.data.meshes.remove(result_mesh)
  if src.users==0:bpy.data.meshes.remove(src)

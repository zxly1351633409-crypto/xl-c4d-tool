"""Strict local-triangle repair and reduction for indexed paired-wall tubes.

Only joins a pair when it provably reconstructs an expected planar quad with
unchanged triangulation, material, shading, per-corner UV, and surviving edges.
Original data is never modified; unsupported cases are rejected.
"""
import bpy,bmesh,math,itertools
from mathutils import Vector
from .curved_reduction_v4 import _check_attrs,_topo,_check_intersections
from .paired_tube_data_v5 import reduce_paired_tube

def _layout(mesh):
 count=len(mesh.vertices);faces=list(mesh.polygons)
 if count<18 or count>20000 or any(len(p.vertices) not in (3,4) for p in faces):raise ValueError('不是可识别的双壁三角/四边网格')
 quads={};tris={}
 for p in faces:
  key=frozenset(p.vertices);bucket=quads if len(p.vertices)==4 else tris
  if key in bucket:raise ValueError('含重复面')
  bucket[key]=p.index
 matches=[]
 for n in range(3,min(128,count//6)+1):
  if count%(2*n):continue
  nr=count//(2*n)
  if nr<3:continue
  outer=[[i*2*n+j for j in range(n)] for i in range(nr)];inner=[[i*2*n+n+j for j in range(n)] for i in range(nr)]
  expected=[]
  for i in range(nr-1):
   for ring in (outer,inner):
    for j in range(n):
     k=(j+1)%n;expected.append((ring[i][j],ring[i][k],ring[i+1][k],ring[i+1][j]))
  for i in (0,nr-1):
   for j in range(n):
    k=(j+1)%n;expected.append((outer[i][j],outer[i][k],inner[i][k],inner[i][j]))
  used=set();pairs=[];ok=True
  for q in expected:
   key=frozenset(q)
   if key in quads:
    idx=quads[key]
    if idx in used:ok=False;break
    used.add(idx);continue
   possible=[(frozenset(c),tris[frozenset(c)]) for c in itertools.combinations(q,3) if frozenset(c) in tris]
   choices=[];diags=({q[0],q[2]},{q[1],q[3]})
   for (ta,ia),(tb,ib) in itertools.combinations(possible,2):
    if ta|tb==key and set(ta&tb) in diags:choices.append((ia,ib))
   if len(choices)!=1:ok=False;break
   ia,ib=choices[0]
   if ia in used or ib in used:ok=False;break
   used.update((ia,ib));pairs.append((q,ia,ib))
  if ok and len(used)==len(faces):matches.append((outer,inner,pairs))
 if len(matches)!=1:raise ValueError('无法唯一识别可修复的双壁环布局')
 return matches[0]

def _corner_uv(mesh,layer,poly,vertex):
 loop=next(li for li in poly.loop_indices if mesh.loops[li].vertex_index==vertex)
 return layer.data[loop].uv.copy()

def _normalize(mesh,pairs):
 """Mutate only a fresh temporary mesh, and verify all surviving data."""
 if not pairs:return 0
 coords=[v.co.copy() for v in mesh.vertices];scale=max(max(v[i] for v in coords)-min(v[i] for v in coords) for i in range(3));tol=max(1e-8,scale*1e-7)
 edges={frozenset(e.vertices):e for e in mesh.edges};original_faces={frozenset(p.vertices):p for p in mesh.polygons};pair_specs=[];used=set()
 for q,ia,ib in pairs:
  p1,p2=mesh.polygons[ia],mesh.polygons[ib];shared=set(p1.vertices)&set(p2.vertices);edge=edges.get(frozenset(shared))
  if len(shared)!=2 or edge is None or edge.use_edge_sharp or edge.use_seam:raise ValueError('三角对角线为锐边或接缝，无法安全合并')
  if p1.material_index!=p2.material_index or p1.use_smooth!=p2.use_smooth:raise ValueError('三角对的材质或平滑状态不一致')
  p=[coords[i] for i in q];normal=(p[1]-p[0]).cross(p[2]-p[0])
  if normal.length<=tol*tol or abs((p[3]-p[0]).dot(normal.normalized()))>tol:raise ValueError('三角对无法构成平面四边面')
  if any((p[(i+1)%4]-p[i]).cross(p[(i+2)%4]-p[(i+1)%4]).dot(normal)<-tol*tol for i in range(4)):raise ValueError('三角对无法构成凸四边面')
  if p1.normal.dot(p2.normal)<.99999:raise ValueError('三角对法线方向不一致')
  for uv in mesh.uv_layers:
   for v in shared:
    if (_corner_uv(mesh,uv,p1,v)-_corner_uv(mesh,uv,p2,v)).length>1e-6:raise ValueError('三角对角线处 UV 不连续')
  pair_specs.append((frozenset(q),frozenset(p1.vertices),frozenset(p2.vertices),p1.material_index,bool(p1.use_smooth),frozenset(shared)));used.update((ia,ib))
 before=[]
 for p in mesh.polygons:
  before.append({'key':frozenset(p.vertices),'material':p.material_index,'smooth':bool(p.use_smooth),'uv':{u.name:{v:tuple(_corner_uv(mesh,u,p,v)) for v in p.vertices} for u in mesh.uv_layers}})
 before_edges={frozenset(e.vertices):(bool(e.use_edge_sharp),bool(e.use_seam)) for e in mesh.edges};uv_names=[u.name for u in mesh.uv_layers];uv_active=mesh.uv_layers.active_index if mesh.uv_layers else None;uv_render={u.name for u in mesh.uv_layers if u.active_render};mat_names=[m.name if m else None for m in mesh.materials]
 bm=bmesh.new()
 try:
  bm.from_mesh(mesh);bm.verts.index_update();bm.faces.index_update();lookup={frozenset(v.index for v in f.verts):f for f in bm.faces}
  for q,ta,tb,_,_,_ in pair_specs:
   f1,f2=lookup[ta],lookup[tb]
   result=bmesh.ops.join_triangles(bm,faces=[f1,f2],cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_vcols=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=math.pi)
   if not any(f.is_valid and frozenset(v.index for v in f.verts)==q for f in result['faces']):raise ValueError('Blender 未能安全合并三角对')
  bm.to_mesh(mesh);mesh.update()
 finally:bm.free()
 if len(mesh.vertices)!=len(coords) or any((v.co-coords[v.index]).length>tol for v in mesh.vertices):raise ValueError('合并改变了顶点或索引')
 if [u.name for u in mesh.uv_layers]!=uv_names or [m.name if m else None for m in mesh.materials]!=mat_names:raise ValueError('合并改变了 UV 或材质槽')
 if mesh.uv_layers:
  mesh.uv_layers.active_index=uv_active
  for layer in mesh.uv_layers:layer.active_render=layer.name in uv_render
  if mesh.uv_layers.active_index!=uv_active or {u.name for u in mesh.uv_layers if u.active_render}!=uv_render:raise ValueError('合并后无法保留活动或渲染 UV 图层')
 after={frozenset(p.vertices):p for p in mesh.polygons};mesh.calc_loop_triangles();by_poly={}
 for t in mesh.loop_triangles:by_poly.setdefault(t.polygon_index,[]).append(frozenset(t.vertices))
 removed_edges={x[5] for x in pair_specs};after_edges={frozenset(e.vertices):(bool(e.use_edge_sharp),bool(e.use_seam)) for e in mesh.edges}
 if {k:v for k,v in before_edges.items() if k not in removed_edges}!=after_edges:raise ValueError('合并改变了既有边或边标记')
 for idx,row in enumerate(before):
  if idx in used:continue
  p=after.get(row['key'])
  if p is None or p.material_index!=row['material'] or bool(p.use_smooth)!=row['smooth']:raise ValueError('合并改变了未触及的面')
  for layer in mesh.uv_layers:
   for v in p.vertices:
    if (_corner_uv(mesh,layer,p,v)-Vector(row['uv'][layer.name][v])).length>1e-6:raise ValueError('合并改变了未触及的 UV')
 for q,ta,tb,material,smooth,_ in pair_specs:
  p=after.get(q)
  if p is None or p.material_index!=material or bool(p.use_smooth)!=smooth or set(by_poly.get(p.index,[]))!={ta,tb}:raise ValueError('合并改变了三角化、材质或平滑状态')
  for layer in mesh.uv_layers:
   for v in p.vertices:
    values=[row['uv'][layer.name][v] for row in before if row['key'] in (ta,tb) and v in row['key']]
    if not values or any((_corner_uv(mesh,layer,p,v)-Vector(value)).length>1e-6 for value in values):raise ValueError('合并改变了 UV')
 return len(pairs)

def reduce_irregular_tube(context,source,target_faces):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式的网格')
 if source.data.shape_keys or len(source.vertex_groups):raise ValueError('形态键或顶点组不受支持')
 dg=context.evaluated_depsgraph_get();mesh=bpy.data.meshes.new_from_object(source.evaluated_get(dg),preserve_all_data_layers=True,depsgraph=dg);temp=None;result=None
 try:
  original_faces=len(mesh.polygons);_check_attrs(mesh);_topo(mesh);_check_intersections(mesh);outer,inner,pairs=_layout(mesh);joined=_normalize(mesh,pairs);normalized_faces=len(mesh.polygons);_topo(mesh);_check_intersections(mesh)
  temp=bpy.data.objects.new(source.name+'_临时三角处理',mesh);context.collection.objects.link(temp);temp.matrix_world=source.matrix_world.copy()
  result,evidence=reduce_paired_tube(context,temp,outer,inner,target_faces);result.name=source.name+'_不规则环减面';result.matrix_world=source.matrix_world.copy();evidence.update(original_source_faces=original_faces,normalized_source_faces=normalized_faces,safely_joined_triangle_pairs=joined)
  obj=result;result=None
  return obj,evidence
 except Exception:
  if result is not None:
   rmesh=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if rmesh.users==0:bpy.data.meshes.remove(rmesh)
  raise
 finally:
  if temp is not None:bpy.data.objects.remove(temp,do_unlink=True)
  if mesh.users==0:bpy.data.meshes.remove(mesh)


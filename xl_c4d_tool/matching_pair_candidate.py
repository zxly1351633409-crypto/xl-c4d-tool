"""Guarded matching experiment: maximum disjoint admissible triangle pairs."""
import bpy,bmesh,math
from itertools import combinations
from mathutils import Vector,Matrix
from mathutils.geometry import barycentric_transform
from .blossom_matching import maximum_matching
from .planar_reduction_v2 import _topo,_features
from .curved_reduction_v4 import _check_intersections
from .vertex_partition_proof_v2 import verify
from .adjacent_collision_guard import check as adjacent
from .nonadjacent_coplanar_guard import check as coplanar
from .branch_quality_candidate import walls,check_near

def candidate(context,source,target,strategy=None,map_stable=False):
 depth=int(source.get('_xl_match_retry',0))
 if depth>12:raise ValueError('配对修复超过次数')
 src=source.data;topo,vol=_topo(src);span=max(max(v.co[i] for v in src.vertices)-min(v.co[i] for v in src.vertices) for i in range(3));tol=max(span*3e-6,1e-7);raw=source.get('_xl_protected_triangles',[]);protected={frozenset(tuple(raw[i+j:i+j+3]) for j in (0,3,6)) for i in range(0,len(raw),9)};raw=source.get('_xl_blocked_edges',[])
 if len(raw)%6:raise ValueError('待禁用边数组长度不完整')
 external=[frozenset((tuple(raw[i:i+3]),tuple(raw[i+3:i+6]))) for i in range(0,len(raw),6)];matches={x:[] for x in external}
 if len(matches)!=len(external) or any(len(x)!=2 for x in external):raise ValueError('待禁用边坐标重复或退化')
 for e in src.edges:
  key=frozenset(tuple(src.vertices[i].co) for i in e.vertices)
  if key in matches:matches[key].append(tuple(sorted(e.vertices)))
 if any(len(x)!=1 for x in matches.values()):raise ValueError('待禁用边未全部唯一定位')
 blocked={v[0] for v in matches.values()};mapped=None
 if map_stable:
  raw_matrix=source.get('_xl_final_matrix',[])
  if len(raw_matrix)!=16:raise ValueError('缺少映回验证矩阵')
  matrix=Matrix([list(raw_matrix[i:i+4]) for i in range(0,16,4)]);local=src.copy()
  try:
   local.transform(matrix.inverted());local.update();mapped=[tuple(sum(float(matrix[i][k])*float(v.co[k]) for k in range(3))+float(matrix[i][3]) for i in range(3)) for v in local.vertices]
  finally:bpy.data.meshes.remove(local)
 m=src.copy();obj=None;bm=bmesh.new()
 try:
  bm.from_mesh(m);bm.normal_update();bm.verts.ensure_lookup_table();bm.verts.index_update();bm.faces.ensure_lookup_table();bm.faces.index_update();faces=list(bm.faces);layers=list(bm.loops.layers.uv.values());pairs=[];rejected={}
  def reject(key):rejected[key]=rejected.get(key,0)+1
  for e in list(bm.edges):
   if not e.is_manifold or e.seam or not e.smooth:reject('feature');continue
   f,g=e.link_faces
   if any(frozenset(tuple(v.co) for v in x.verts) in protected for x in (f,g)):reject('protected');continue
   if len(f.verts)!=3 or len(g.verts)!=3 or f.material_index!=g.material_index or f.smooth!=g.smooth:reject('face_data');continue
   if tuple(sorted(v.index for v in e.verts)) in blocked:reject('blocked');continue
   if f.normal.dot(g.normal)<math.cos(.001):reject('normal');continue
   a,b,c=list(f.verts);other=[v for v in g.verts if v not in f.verts]
   if len(other)!=1:reject('topology');continue
   d=other[0];points=[a.co,b.co,c.co,d.co]
   if abs((d.co-a.co).dot(f.normal))>1e-7:reject('plane');continue
   ids=max(combinations(range(4),3),key=lambda ix:(points[ix[1]]-points[ix[0]]).cross(points[ix[2]]-points[ix[0]]).length_squared);x,y,z=[points[i] for i in ids];normal=(y-x).cross(z-x);k=next(i for i in range(4) if i not in ids)
   if normal.length<1e-12 or abs((points[k]-x).dot(normal.normalized()))>1e-7:reject('quad_plane');continue
   good=True
   for layer in layers:
    uvf={l.vert:l[layer].uv.copy() for l in f.loops};uvg={l.vert:l[layer].uv.copy() for l in g.loops}
    if any((uvf[v]-uvg[v]).length>1e-7 for v in e.verts):good=False;break
    expected=barycentric_transform(d.co,a.co,b.co,c.co,*[Vector((*uvf[v],0)) for v in (a,b,c)])
    if (expected-Vector((*uvg[d],0))).length>1e-6:good=False;break
   if not good:reject('uv');continue
   if mapped is not None:
    xyz=[mapped[v.index] for v in (a,b,c,d)]
    def sub(x,y):return tuple(x[i]-y[i] for i in range(3))
    def cross(x,y):return(x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0])
    ia,ib,ic=max(combinations(range(4),3),key=lambda t:sum(x*x for x in cross(sub(xyz[t[1]],xyz[t[0]]),sub(xyz[t[2]],xyz[t[0]]))));normal=cross(sub(xyz[ib],xyz[ia]),sub(xyz[ic],xyz[ia]));length=math.sqrt(sum(x*x for x in normal));other_index=next(i for i in range(4) if i not in (ia,ib,ic))
    if length<1e-12 or abs(sum((xyz[other_index][k]-xyz[ia][k])*normal[k] for k in range(3)))/length>1e-7:reject('roundtrip_plane');continue
   pairs.append((f.index,g.index))
  needed=len(src.polygons)-int(target)
  if needed<=0:raise ValueError('三角阶段已不高于目标面数')
  chosen=maximum_matching(len(faces),pairs);maximum=len(chosen);joined=0;banned=set();attempts=0;failures=0
  for attempt in range(5):
   pending=[(i,j) for i,j in pairs if tuple(sorted((i,j))) not in banned]
   chosen=maximum_matching(len(faces),pending)[:needed]
   if not chosen:break
   failures=0;attempts+=1;joined=0
   for i,j in chosen:
    f,g=faces[i],faces[j]
    if not f.is_valid or not g.is_valid:raise ValueError('匹配面失效')
    r=bmesh.ops.join_triangles(bm,faces=[f,g],cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=3.14159)
    if any(len(x.verts)==4 for x in r.get('faces',[])):joined+=1
    else:banned.add(tuple(sorted((i,j))));failures+=1
   if not failures:break
   if attempt<4:
    bm.free();bm=bmesh.new();bm.from_mesh(m);bm.normal_update();bm.faces.ensure_lookup_table();bm.faces.index_update();faces=list(bm.faces)
  bm.to_mesh(m);m.update();bm.free();bm=None
  for i,layer in enumerate(src.uv_layers):m.uv_layers[i].active_render=layer.active_render
  if src.uv_layers:m.uv_layers.active_index=src.uv_layers.active_index
  m.calc_loop_triangles();src_edges={tuple(sorted(e.vertices)) for e in src.edges};out_edges={tuple(sorted(e.vertices)) for e in m.edges};bad=set();epsilon=max(span*1e-7,1e-8)
  for tri in m.loop_triangles:
   a,b,c=[m.vertices[x].co for x in tri.vertices]
   if (b-a).cross(c-a).length>=epsilon*epsilon:continue
   poly=m.polygons[tri.polygon_index]
   if len(poly.vertices)!=4:raise ValueError('源三角退化')
   ids=list(poly.vertices)
   for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
    edge=tuple(sorted((u,v)))
    if edge in src_edges and edge not in out_edges and edge not in blocked:bad.add(edge)
  def retry(bad,reason):
   if not bad:raise ValueError('无法定位需禁用的局部配对：'+reason)
   temp=bpy.data.objects.new(source.name+'_重试临时',src)
   try:
    temp.matrix_world=source.matrix_world.copy();temp['_xl_match_retry']=depth+1
    for name in ('_xl_protected_triangles','_xl_protected_coords','_xl_final_matrix'):
     if name in source:temp[name]=list(source[name])
    temp['_xl_blocked_edges']=list(raw)+[float(src.vertices[v].co[k]) for edge in sorted(bad) for v in edge for k in range(3)]
    result,evidence=candidate(context,temp,target,strategy,map_stable=map_stable);evidence.setdefault('repair_history',[]).append({'reason':reason,'blocked':len(bad)});return result,evidence
   finally:bpy.data.objects.remove(temp,do_unlink=True)
  if bad:return retry(bad,'退化三角')
  for poly in m.polygons:
   if len(poly.vertices)!=4:continue
   ids=list(poly.vertices);xyz=[m.vertices[v].co for v in ids];i,j,k=max(combinations(range(4),3),key=lambda z:(xyz[z[1]]-xyz[z[0]]).cross(xyz[z[2]]-xyz[z[0]]).length_squared);q=next(z for z in range(4) if z not in (i,j,k));normal=(xyz[j]-xyz[i]).cross(xyz[k]-xyz[i])
   if normal.length>=1e-12 and abs((xyz[q]-xyz[i]).dot(normal.normalized()))<=1e-7:continue
   for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
    edge=tuple(sorted((u,v)))
    if edge in src_edges and edge not in out_edges and edge not in blocked:bad.add(edge)
  if bad:return retry(bad,'四边面非共面')
  t,v=_topo(m)
  if t!=topo or abs(v-vol)>max(tol*span*span,1e-10):raise ValueError('配对改变拓扑或体积')
  _check_intersections(m)
  try:ad=adjacent(m)
  except ValueError as exc:
   trace=exc.__traceback__;pair=None
   while trace is not None:
    local=trace.tb_frame.f_locals
    if trace.tb_frame.f_code.co_name=='check' and all(k in local for k in ('i','j','tris')):
     pair=[local['tris'][local['i']],local['tris'][local['j']]];break
    trace=trace.tb_next
   if pair is None:raise
   bad=set()
   for tri in pair:
    poly=m.polygons[tri.polygon_index]
    if len(poly.vertices)!=4:continue
    ids=list(poly.vertices)
    for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
     edge=tuple(sorted((u,v)))
     if edge in src_edges and edge not in out_edges and edge not in blocked:bad.add(edge)
   return retry(bad,'相邻面检查: '+str(exc))
  co=coplanar(m);pro=verify(src,m);feat=_features(src,m,tol);wall=walls(src,m);near=check_near(m)
  if len(m.polygons)>=len(src.polygons) or abs(len(m.polygons)-target)>target*.35:raise ValueError('配对目标超出既有容差')
  obj=bpy.data.objects.new(source.name+'_匹配实验',m);context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy();return obj,{'strategy':'max_matching_experiment','roundtrip_filter':bool(map_stable),'eligible_pairs':len(pairs),'maximum_pairs':maximum,'remaining_graph_max_pairs':len(maximum_matching(len(faces),[(i,j) for i,j in pairs if tuple(sorted((i,j))) not in banned])),'joined':joined,'matching_rounds':attempts,'matching_stabilized':failures==0,'unjoinable_pairs':len(banned),'rejected':rejected,'proof':pro,'features':feat,'walls':wall,'near':near,'adjacent':ad,'coplanar':co,'output_faces':len(m.polygons)}
 finally:
  if bm is not None:bm.free()
  if obj is None and m.users==0:bpy.data.meshes.remove(m)

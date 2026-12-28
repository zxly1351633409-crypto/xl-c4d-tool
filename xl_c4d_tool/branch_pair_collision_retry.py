"""Retry pair generation by blocking implicated diagonals; never ignores collisions."""
import bpy,bmesh
from itertools import combinations
from .surface_fallback_v5 import _validate
from .planar_reduction_v2 import _topo,_features,_tree
from .curved_reduction_v4 import _check_intersections
from .vertex_partition_proof_v2 import verify
from .branch_quality_candidate import walls,check_near

def safe_pair(context,source,target,strategy=None):
 src=source.data;_validate(src);topology,volume=_topo(src);_check_intersections(src);src_edges={tuple(sorted(e.vertices)):e.use_seam for e in src.edges};span=max(max(v.co[i] for v in src.vertices)-min(v.co[i] for v in src.vertices) for i in range(3));tol=max(span*3e-6,1e-7);blocked=set();history=[]
 raw=source.get('_xl_blocked_edges',[])
 if len(raw)%6:raise ValueError('待禁用边数组长度不完整')
 external=[]
 for i in range(0,len(raw),6):
  edge=frozenset((tuple(raw[i:i+3]),tuple(raw[i+3:i+6])))
  if len(edge)!=2 or edge in external:raise ValueError('待禁用边坐标重复或退化')
  external.append(edge)
 if external:
  matches={key:[] for key in external}
  for edge in src.edges:
   key=frozenset(tuple(src.vertices[v].co) for v in edge.vertices)
   if key in matches:matches[key].append(tuple(sorted(edge.vertices)))
  if any(len(items)!=1 for items in matches.values()):raise ValueError('待禁用边未全部唯一定位')
  blocked={items[0] for items in matches.values()}
 for attempt in range(12):
  m=src.copy();result=None
  try:
   for e in m.edges:
    if tuple(sorted(e.vertices)) in blocked:e.use_seam=True
   bm=bmesh.new()
   try:
    bm.from_mesh(m);bm.normal_update();raw=source.get('_xl_protected_triangles',[]);protected={frozenset(tuple(raw[i+j:i+j+3]) for j in (0,3,6)) for i in range(0,len(raw),9)};eligible=[face for face in bm.faces if frozenset(tuple(v.co) for v in face.verts) not in protected];bmesh.ops.join_triangles(bm,faces=eligible,cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=3.14159);bm.to_mesh(m);m.update()
   finally:bm.free()
   if len(src.vertices)!=len(m.vertices) or any((a.co-b.co).length>1e-8 for a,b in zip(src.vertices,m.vertices)):raise ValueError('配对顶点变化')
   for e in m.edges:
    key=tuple(sorted(e.vertices))
    if key in blocked:e.use_seam=src_edges[key]
   for i,layer in enumerate(src.uv_layers):m.uv_layers[i].active_render=layer.active_render
   if src.uv_layers:m.uv_layers.active_index=src.uv_layers.active_index
   tree,tris=_tree(m);pairs=[(i,j) for i,j in tree.overlap(tree) if i<j and set(tris[i].vertices).isdisjoint(tris[j].vertices)]
   if len(tris)>10000:raise ValueError('三角面过多，超出自交检查预算')
   if pairs:
    out_edges={tuple(sorted(e.vertices)) for e in m.edges};new=set()
    for i,j in pairs:
     for tri in (tris[i],tris[j]):
      p=m.polygons[tri.polygon_index]
      if len(p.vertices)!=4:continue
      ids=list(p.vertices)
      for a,b in ((ids[0],ids[2]),(ids[1],ids[3])):
       k=tuple(sorted((a,b)))
       if k in src_edges and k not in out_edges and k not in blocked:new.add(k)
    history.append({'attempt':attempt+1,'collisions':len(pairs),'new_blocked':len(new)})
    if not new:raise ValueError('无法定位可禁止的相交相关配对')
    blocked.update(new);continue
   m.calc_loop_triangles();out_edges={tuple(sorted(e.vertices)) for e in m.edges};degenerate=set();epsilon=max(span*1e-7,1e-8)
   for tri in m.loop_triangles:
    a,b,c=[m.vertices[v].co for v in tri.vertices]
    if (b-a).cross(c-a).length>=epsilon*epsilon:continue
    poly=m.polygons[tri.polygon_index]
    if len(poly.vertices)!=4:raise ValueError('配对后存在退化三角面')
    ids=list(poly.vertices)
    for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
     edge=tuple(sorted((u,v)))
     if edge in src_edges and edge not in out_edges and edge not in blocked:degenerate.add(edge)
   if degenerate:
    history.append({'attempt':attempt+1,'degenerate_diagonals_blocked':len(degenerate)});blocked.update(degenerate);continue
   _validate(m);after,v=_topo(m);_check_intersections(m)
   if after!=topology or abs(v-volume)>max(tol*span*span,1e-10):raise ValueError('配对改变拓扑或体积')
   faces=len(m.polygons)
   if faces>=len(src.polygons) or abs(faces-target)>target*.35:raise ValueError('配对未满足目标面数')
   # Retry only by forbidding diagonals producing quads that fail the existing proof.
   out_edges={tuple(sorted(e.vertices)) for e in m.edges};bad=set()
   for q in m.polygons:
    if len(q.vertices)!=4:continue
    ids=list(q.vertices);xyz=[m.vertices[v].co for v in ids];i,j,k=max(combinations(range(4),3),key=lambda t:(xyz[t[1]]-xyz[t[0]]).cross(xyz[t[2]]-xyz[t[0]]).length_squared);l=next(z for z in range(4) if z not in (i,j,k));normal=(xyz[j]-xyz[i]).cross(xyz[k]-xyz[i])
    if normal.length>=1e-12 and abs((xyz[l]-xyz[i]).dot(normal.normalized()))<=1e-7:continue
    for u,v in ((ids[0],ids[2]),(ids[1],ids[3])):
     edge=tuple(sorted((u,v)))
     if edge in src_edges and edge not in out_edges and edge not in blocked:bad.add(edge)
   if bad:
    history.append({'attempt':attempt+1,'nonplanar_diagonals_blocked':len(bad)});blocked.update(bad);continue
   proof=verify(src,m);features=_features(src,m,tol);wall=walls(src,m);near=check_near(m)
   result=bpy.data.objects.new(source.name+'_安全配对',m);context.collection.objects.link(result);result.matrix_world=source.matrix_world.copy();return result,{'strategy':'collision_avoiding_native','attempts':history,'blocked_edges':len(blocked),'proof':proof,'features':features,'walls':wall,'near':near,'output_faces':faces}
  finally:
   if result is None and m.users==0:bpy.data.meshes.remove(m)
 raise ValueError('多次配对仍无法避开相交候选')


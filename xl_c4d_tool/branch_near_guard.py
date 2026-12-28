"""Finite vertex-to-nonlocal-triangle near-gap guard; not a complete distance proof."""
from mathutils.bvhtree import BVHTree

def check(mesh):
 mesh.calc_loop_triangles();tris=list(mesh.loop_triangles)
 if len(tris)>10000:raise ValueError('近碰撞检测超出预算')
 points=[v.co for v in mesh.vertices];span=max(max(p[i] for p in points)-min(p[i] for p in points) for i in range(3));threshold=max(span*1e-5,1e-7)
 tree=BVHTree.FromPolygons(points,[list(t.vertices) for t in tris],all_triangles=True);neighbors=[{i} for i in range(len(points))]
 for e in mesh.edges:
  a,b=e.vertices;neighbors[a].add(b);neighbors[b].add(a)
 for i,p in enumerate(points):
  for _,_,index,dist in tree.find_nearest_range(p,threshold):
   if neighbors[i].isdisjoint(tris[index].vertices):raise ValueError(f'非邻接表面间距小于 {threshold:.7g}')
 return {'sampled_vertices':len(points),'near_gap_threshold':threshold}

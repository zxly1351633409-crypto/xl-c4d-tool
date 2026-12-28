"""Experimental matched-wall edge collapse, each proposal requires validation."""
import bmesh,math
from mathutils.kdtree import KDTree
from .curved_collapse_protection import protected

def proposals(mesh):
 bm=bmesh.new();bm.from_mesh(mesh);bm.normal_update();bm.verts.ensure_lookup_table();bm.verts.index_update();bm.edges.ensure_lookup_table();mask,_=protected(mesh);vs=list(bm.verts);coords=[v.co for v in vs];span=max(max(v[i] for v in coords)-min(v[i] for v in coords) for i in range(3));tree=KDTree(len(vs))
 for v in vs:tree.insert(v.co,v.index)
 tree.balance();mate={}
 for v in vs:
  if v.index in mask:continue
  possibilities=[]
  for _,idx,dist in tree.find_range(v.co,span*.15):
   if idx==v.index or idx in mask or dist<span*.015:continue
   w=vs[idx];direction=(w.co-v.co).normalized()
   if v.normal.dot(w.normal)>-.90 or direction.dot(v.normal)>-.75 or (-direction).dot(w.normal)>-.75:continue
   possibilities.append((dist,idx))
  if possibilities:mate[v.index]=min(possibilities)[1]
 pairs=[]
 for e in bm.edges:
  a,b=e.verts;i,j=a.index,b.index
  if i in mask or j in mask or i not in mate or j not in mate:continue
  x,y=mate[i],mate[j]
  if x==y or mate.get(x)!=i or mate.get(y)!=j or len({i,j,x,y})!=4:continue
  other=bm.edges.get((vs[x],vs[y]))
  if other is None or not e.is_manifold or not other.is_manifold or e.seam or other.seam:continue
  first=tuple(sorted((i,j)));second=tuple(sorted((x,y)))
  if first>second:continue
  if e.calc_face_angle(0)>math.radians(5) or other.calc_face_angle(0)>math.radians(5):continue
  star={z for v in (a,b,vs[x],vs[y]) for z in v.link_edges if z.is_manifold};score=max((z.calc_face_angle(0) for z in star),default=0.0)
  if score>math.radians(8):continue
  pairs.append((score,first,second))
 bm.free();return sorted(pairs),{'protected':len(mask),'paired_vertices':len(mate)}

def collapse(mesh,first,second):
 bm=bmesh.new()
 try:
  bm.from_mesh(mesh);bm.verts.ensure_lookup_table();bm.edges.ensure_lookup_table();a,b=first;c,d=second;e=bm.edges.get((bm.verts[a],bm.verts[b]));f=bm.edges.get((bm.verts[c],bm.verts[d]))
  if e is None or f is None:raise ValueError('配对边不存在')
  bmesh.ops.collapse(bm,edges=[e,f],uvs=True);bm.normal_update();bm.to_mesh(mesh);mesh.update()
 finally:bm.free()


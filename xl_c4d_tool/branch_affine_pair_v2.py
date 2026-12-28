"""Join only adjacent triangle pairs proven affine in every UV layer."""
import bmesh,math
from itertools import combinations
from mathutils import Vector
from mathutils.geometry import barycentric_transform

def pair(bm, protected=None, max_pairs=None):
 protected=protected or set()
 layers=list(bm.loops.layers.uv.values());paired=0
 for e in list(bm.edges):
  if max_pairs is not None and paired>=max_pairs:break
  if not e.is_valid or not e.is_manifold or e.seam or not e.smooth:continue
  f,g=e.link_faces
  if any(frozenset(tuple(v.co) for v in face.verts) in protected for face in (f,g)):continue
  if not f.is_valid or not g.is_valid or len(f.verts)!=3 or len(g.verts)!=3 or f.material_index!=g.material_index or f.smooth!=g.smooth:continue
  if f.normal.dot(g.normal)<math.cos(.001):continue
  a,b,c=[v for v in f.verts];other=[v for v in g.verts if v not in f.verts]
  if len(other)!=1:continue
  d=other[0]
  if abs((d.co-a.co).dot(f.normal))>1e-7:continue
  points=[a.co,b.co,c.co,d.co];stable=True
  for ids in combinations(range(4),3):
   x,y,z=[points[i] for i in ids];normal=(y-x).cross(z-x)
   if normal.length<1e-12:stable=False;break
   k=next(i for i in range(4) if i not in ids)
   if abs((points[k]-x).dot(normal.normalized()))>5e-8:stable=False;break
  if not stable:continue
  good=True
  for layer in layers:
   uvf={l.vert:l[layer].uv.copy() for l in f.loops};uvg={l.vert:l[layer].uv.copy() for l in g.loops}
   if any((uvf[v]-uvg[v]).length>1e-7 for v in e.verts):good=False;break
   u=[Vector((*uvf[v],0.0)) for v in (a,b,c)];expected=barycentric_transform(d.co,a.co,b.co,c.co,*u);actual=Vector((*uvg[d],0.0))
   if (expected-actual).length>1e-6:good=False;break
  if not good:continue
  res=bmesh.ops.join_triangles(bm,faces=[f,g],cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,angle_face_threshold=.001,angle_shape_threshold=3.14159)
  if any(len(x.verts)==4 for x in res.get('faces',[])):paired+=1
 return paired


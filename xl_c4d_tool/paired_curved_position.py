"""Paired collapse with common interpolation, guarded by strict post-checks."""
import bmesh

def collapse_at(mesh,first,second,t):
 bm=bmesh.new()
 try:
  bm.from_mesh(mesh);bm.verts.ensure_lookup_table();a,b=[bm.verts[i] for i in first];c,d=[bm.verts[i] for i in second]
  if (a.co-d.co).length+(b.co-c.co).length < (a.co-c.co).length+(b.co-d.co).length:c,d=d,c
  e=bm.edges.get((a,b));f=bm.edges.get((c,d))
  if e is None or f is None:raise ValueError('配对边不存在')
  for x,y in ((a,b),(c,d)):
   new=x.co.lerp(y.co,t)
   for layer in bm.loops.layers.uv.values():
    ux=[l[layer].uv.copy() for face in x.link_faces for l in face.loops if l.vert==x];uy=[l[layer].uv.copy() for face in y.link_faces for l in face.loops if l.vert==y]
    if not ux or not uy or any((u-ux[0]).length>1e-7 for u in ux) or any((u-uy[0]).length>1e-7 for u in uy):raise ValueError('顶点跨 UV 岛')
    target=ux[0].lerp(uy[0],t)
    for face in set(x.link_faces)|set(y.link_faces):
     for loop in face.loops:
      if loop.vert in (x,y):loop[layer].uv=target
   x.co=new;y.co=new
  bmesh.ops.collapse(bm,edges=[e,f],uvs=True);bm.normal_update();bm.to_mesh(mesh);mesh.update()
 finally:bm.free()

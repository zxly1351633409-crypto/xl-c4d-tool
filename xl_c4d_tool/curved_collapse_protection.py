"""Mark hard, discontinuous, high-curvature vertices for guarded collapse."""
import bmesh,math

def protected(mesh,angle=math.radians(12)):
 bm=bmesh.new();bm.from_mesh(mesh);bm.normal_update();bm.verts.ensure_lookup_table();layers=list(bm.loops.layers.uv.values());out=set();reasons={'sharp_or_seam':0,'angle':0,'material':0,'uv':0}
 try:
  for e in bm.edges:
   unsafe=False
   if not e.is_manifold or e.seam or not e.smooth:unsafe=True;reasons['sharp_or_seam']+=1
   if e.is_manifold:
    f,g=e.link_faces
    if f.material_index!=g.material_index or f.smooth!=g.smooth:unsafe=True;reasons['material']+=1
    if e.calc_face_angle(0)>angle:unsafe=True;reasons['angle']+=1
    for layer in layers:
     a={l.vert:l[layer].uv.copy() for l in f.loops};b={l.vert:l[layer].uv.copy() for l in g.loops}
     if any((a[v]-b[v]).length>1e-7 for v in e.verts):unsafe=True;reasons['uv']+=1;break
   if unsafe:out.update(v.index for v in e.verts)
 finally:bm.free()
 return out,reasons

"""Conservatively prove mixed polygons before native triangulation."""
import bmesh
from itertools import combinations
from mathutils import Vector
from mathutils.geometry import barycentric_transform

def prepare(mesh):
 stats={'mixed_faces':0,'max_plane_error':0.0,'max_uv_error':0.0,'triangles_before':sum(len(p.vertices)==3 for p in mesh.polygons)}
 for p in mesh.polygons:
  if len(p.vertices)==3:continue
  if len(p.vertices)<3:raise ValueError('退化面')
  stats['mixed_faces']+=1;xyz=[mesh.vertices[i].co for i in p.vertices];abc=max(combinations(range(len(xyz)),3),key=lambda t:(xyz[t[1]]-xyz[t[0]]).cross(xyz[t[2]]-xyz[t[0]]).length_squared);i,j,k=abc;normal=(xyz[j]-xyz[i]).cross(xyz[k]-xyz[i])
  if normal.length<1e-12:raise ValueError('多边形退化')
  normal.normalize();plane=max(abs((v-xyz[i]).dot(normal)) for v in xyz);stats['max_plane_error']=max(stats['max_plane_error'],plane)
  if plane>1e-7:raise ValueError('混合面不满足共面证明')
  for layer in mesh.uv_layers:
   uv=[Vector((*layer.data[l].uv,0)) for l in p.loop_indices]
   for n in range(len(xyz)):
    if n in abc:continue
    val=barycentric_transform(xyz[n],xyz[i],xyz[j],xyz[k],uv[i],uv[j],uv[k]);err=(val-uv[n]).length;stats['max_uv_error']=max(stats['max_uv_error'],err)
    if err>1e-6:raise ValueError('混合面 UV 非仿射，拒绝重新三角化')
 bm=bmesh.new()
 try:
  bm.from_mesh(mesh);bmesh.ops.triangulate(bm,faces=list(bm.faces),quad_method='BEAUTY',ngon_method='BEAUTY');bm.normal_update();bm.to_mesh(mesh);mesh.update();stats['triangles_after']=len(mesh.polygons)
 finally:bm.free()
 return stats

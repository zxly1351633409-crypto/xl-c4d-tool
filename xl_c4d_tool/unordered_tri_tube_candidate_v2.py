"""Strict unordered locally-triangulated marked tube candidate.

Triangles are joined only with a unique, planar, convex, UV/material-safe
partner and are then revalidated by the existing exact normalizer. The source
is never mutated. Unknown or ambiguous topology is rejected.
"""
import bpy,math
from .curved_reduction_v4 import _check_attrs,_topo,_check_intersections
from .irregular_tube_candidate_v5 import _normalize,_corner_uv
from .topological_tube_candidate import detect_marked_tube
from .paired_tube_data_v5 import reduce_paired_tube

def _triangle_pairs(mesh):
 polys=list(mesh.polygons);tris=[p for p in polys if len(p.vertices)==3]
 if any(len(p.vertices) not in (3,4) for p in polys):raise ValueError('仅支持三角面和四边面')
 if not tris:return []
 edges={frozenset(e.vertices):e for e in mesh.edges};uses={}
 for p in polys:
  ids=list(p.vertices)
  for j,v in enumerate(ids):uses.setdefault(frozenset((v,ids[(j+1)%len(ids)])),[]).append(p)
 coords=[v.co for v in mesh.vertices];scale=max(max(v[i] for v in coords)-min(v[i] for v in coords) for i in range(3));tol=max(1e-8,scale*1e-7);choices={p.index:[] for p in tris}
 for edge_key,faces in uses.items():
  if len(faces)!=2 or any(len(p.vertices)!=3 for p in faces):continue
  a,b=faces;edge=edges[edge_key]
  if edge.use_edge_sharp or edge.use_seam or a.material_index!=b.material_index or a.use_smooth!=b.use_smooth or a.normal.dot(b.normal)<.99999:continue
  if any((_corner_uv(mesh,uv,a,v)-_corner_uv(mesh,uv,b,v)).length>1e-6 for uv in mesh.uv_layers for v in edge_key):continue
  directed=[]
  for p in (a,b):
   ids=list(p.vertices)
   for j,v in enumerate(ids):
    w=ids[(j+1)%len(ids)]
    if frozenset((v,w))!=edge_key:directed.append((v,w))
  nexts={v:w for v,w in directed}
  if len(nexts)!=4 or len({w for _,w in directed})!=4:continue
  first=min(nexts);q=[first]
  for _ in range(3):q.append(nexts.get(q[-1],-1))
  if len(set(q))!=4 or nexts.get(q[-1])!=first:continue
  pts=[coords[i] for i in q];normal=(pts[1]-pts[0]).cross(pts[2]-pts[0])
  if normal.length<=tol*tol or abs((pts[3]-pts[0]).dot(normal.normalized()))>tol:continue
  if any((pts[(i+1)%4]-pts[i]).cross(pts[(i+2)%4]-pts[(i+1)%4]).dot(normal)<-tol*tol for i in range(4)):continue
  candidate=(tuple(q),a.index,b.index);choices[a.index].append(candidate);choices[b.index].append(candidate)
 if any(len(options)!=1 for options in choices.values()):raise ValueError('三角面对缺少唯一可安全合并的配对')
 pairs=[];seen=set()
 for p in tris:
  if p.index in seen:continue
  q,a,b=choices[p.index][0]
  if a in seen or b in seen or choices[a][0]!=(q,a,b) or choices[b][0]!=(q,a,b):raise ValueError('三角面对存在歧义')
  seen.update((a,b));pairs.append((q,a,b))
 return pairs

def reduce_unordered_triangle_tube(context,source,target_faces):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式的网格')
 if source.data.shape_keys or len(source.vertex_groups):raise ValueError('形态键或顶点组不受支持')
 if source.modifiers:raise ValueError('不支持带修改器的源网格')
 mesh=source.data.copy();temp=None;result=None
 try:
  original_faces=len(mesh.polygons);_check_attrs(mesh);_topo(mesh);_check_intersections(mesh);pairs=_triangle_pairs(mesh);joined=_normalize(mesh,pairs);normalized_faces=len(mesh.polygons);_topo(mesh);_check_intersections(mesh);outer,inner=detect_marked_tube(mesh)
  temp=bpy.data.objects.new(source.name+'_临时无序环处理',mesh);context.collection.objects.link(temp);temp.matrix_world=source.matrix_world.copy()
  result,evidence=reduce_paired_tube(context,temp,outer,inner,target_faces);result.name=source.name+'_无序环减面';result.matrix_world=source.matrix_world.copy();evidence.update(original_source_faces=original_faces,normalized_source_faces=normalized_faces,safely_joined_triangle_pairs=joined,detected_ring_count=len(outer),detected_ring_width=len(outer[0]))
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

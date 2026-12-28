"""Strict topology-based detector for a marked, capped double-wall tube.

Only supports all-quads and two isolated cap sharp-edge networks. Ambiguous
cross sections, extra sharp networks, branches and mixed triangles are refused.
"""
import bpy
from mathutils import Vector
from .paired_tube_data_v5 import reduce_paired_tube

def detect_marked_tube(mesh):
 if len(mesh.vertices)<18 or len(mesh.vertices)>20000 or any(len(p.vertices)!=4 for p in mesh.polygons):raise ValueError('仅支持封闭全四边双壁环；局部三角化请使用有序入口')
 adjacency={i:set() for i in range(len(mesh.vertices))};marked={}
 for e in mesh.edges:
  a,b=e.vertices;adjacency[a].add(b);adjacency[b].add(a)
  if e.use_edge_sharp:marked.setdefault(a,set()).add(b);marked.setdefault(b,set()).add(a)
 unseen=set(marked);groups=[]
 while unseen:
  seed=unseen.pop();stack=[seed];part={seed}
  while stack:
   v=stack.pop()
   for w in marked[v]:
    if w in unseen:unseen.remove(w);part.add(w);stack.append(w)
  groups.append(part)
 if len(groups)!=2 or len(groups[0])!=len(groups[1]) or len(groups[0])%2:raise ValueError('端面锐边网络不唯一或不完整')
 n=len(groups[0])//2
 if n<3 or n>128:raise ValueError('端面环宽不受支持')
 for part in groups:
  if any(len(marked[v]&part)!=3 for v in part):raise ValueError('端面锐边不是可验证的双环封口')
 def center(part):return sum((mesh.vertices[i].co for i in part),Vector())/len(part)
 groups.sort(key=lambda part:tuple(round(x,7) for x in center(part)))
 start,end=groups
 centroid=center(start);rank=sorted(((mesh.vertices[i].co-centroid).length,i) for i in start);inner={i for _,i in rank[:n]};outer={i for _,i in rank[n:]}
 span=max((mesh.vertices[i].co-centroid).length for i in start)
 if rank[n][0]-rank[n-1][0]<=max(span*1e-5,1e-8):raise ValueError('端面内外环无法可靠区分')
 def cycle(group):
  if any(len(adjacency[v]&group)!=2 for v in group):raise ValueError('端面环连接不唯一')
  first=min(group);out=[first];previous=None;current=first
  while True:
   options=sorted((adjacency[current]&group)-({previous} if previous is not None else set()))
   if not options:raise ValueError('端面环中断')
   nxt=options[0]
   if nxt==first:
    if len(out)!=len(group):raise ValueError('端面环提前闭合')
    return out
   if nxt in out:raise ValueError('端面环存在分支')
   out.append(nxt);previous,current=current,nxt
 outer0=cycle(outer);inner0=[]
 for v in outer0:
  mates=adjacency[v]&inner
  if len(mates)!=1:raise ValueError('端面内外壁配对不唯一')
  inner0.append(next(iter(mates)))
 if len(set(inner0))!=n or any(inner0[(j+1)%n] not in adjacency[inner0[j]] for j in range(n)):raise ValueError('端面内外环顺序不一致')
 outer_rings=[outer0];inner_rings=[inner0];previous=set(start);visited=set(start)
 while True:
  current=set(outer_rings[-1])|set(inner_rings[-1])
  if current==end:break
  def advance(row):
   result=[]
   for v in row:
    options=adjacency[v]-current-previous
    if len(options)!=1:raise ValueError('双壁环存在分支、三角化或错层')
    result.append(next(iter(options)))
   return result
  no=advance(outer_rings[-1]);ni=advance(inner_rings[-1]);nset=set(no)|set(ni)
  if len(nset)!=2*n or nset&visited:raise ValueError('环路径重复或配对不唯一')
  if nset&end and nset!=end:raise ValueError('两个壁面未同时到达端面')
  previous=current;visited|=nset;outer_rings.append(no);inner_rings.append(ni)
  if len(outer_rings)>1000:raise ValueError('环数量过大')
 if visited!=set(range(len(mesh.vertices))):raise ValueError('存在未覆盖顶点或分支')
 return outer_rings,inner_rings

def reduce_topological_tube(context,source,target_faces):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式的网格')
 ev=source.evaluated_get(context.evaluated_depsgraph_get());mesh=ev.to_mesh()
 try:outer,inner=detect_marked_tube(mesh)
 finally:ev.to_mesh_clear()
 obj,evidence=reduce_paired_tube(context,source,outer,inner,target_faces);evidence['detected_ring_count']=len(outer);evidence['detected_ring_width']=len(outer[0]);return obj,evidence

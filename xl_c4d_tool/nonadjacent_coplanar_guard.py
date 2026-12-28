"""Spatial-hash guard for nonadjacent coplanar triangle overlaps."""
import math
from itertools import combinations
from .planar_reduction_v2 import _tree
from .adjacent_collision_guard import inside,segment_cross

def check(mesh,max_pairs=None,region=None):
 _,tris=_tree(mesh)
 if len(tris)>10000:raise ValueError('共面相交检查超出预算')
 pts=[v.co for v in mesh.vertices];lo=[min(p[i] for p in pts) for i in range(3)];span=max(max(p[i] for p in pts)-lo[i] for i in range(3));eps=max(span*1e-7,1e-8);cell=max(span/24,1e-8);bins={};members=0;bounds=[]
 for i,t in enumerate(tris):
  p=[pts[k] for k in t.vertices];mn=[min(v[k] for v in p) for k in range(3)];mx=[max(v[k] for v in p) for k in range(3)]
  bounds.append((mn,mx))
  if region is not None:
   rlo,rhi=region
   if any(mx[k]<rlo[k] or mn[k]>rhi[k] for k in range(3)):continue
  a=[math.floor((mn[k]-lo[k]-eps)/cell) for k in range(3)];b=[math.floor((mx[k]-lo[k]+eps)/cell) for k in range(3)];count=(b[0]-a[0]+1)*(b[1]-a[1]+1)*(b[2]-a[2]+1)
  if count>4096:raise ValueError('单面空间范围超出预算')
  members+=count
  if members>2000000:raise ValueError('空间网格超出预算')
  for x in range(a[0],b[0]+1):
   for y in range(a[1],b[1]+1):
    for z in range(a[2],b[2]+1):bins.setdefault((x,y,z),[]).append(i)
 pairs=set()
 for ids in bins.values():
  pairs.update(combinations(sorted(set(ids)),2))
  if len(pairs)>500000:raise ValueError('共面候选对超出预算')
 tested=0;coplanar=0
 for i,j in sorted(pairs):
  if max_pairs is not None and tested>=max_pairs:break
  aidx=list(tris[i].vertices);bidx=list(tris[j].vertices)
  if set(aidx)&set(bidx) or tris[i].polygon_index==tris[j].polygon_index:continue
  a=[pts[k] for k in aidx];b=[pts[k] for k in bidx];tested+=1
  if any(bounds[i][1][k]<bounds[j][0][k]-eps or bounds[j][1][k]<bounds[i][0][k]-eps for k in range(3)):continue
  na=(a[1]-a[0]).cross(a[2]-a[0]);nb=(b[1]-b[0]).cross(b[2]-b[0])
  if na.length<eps*eps or nb.length<eps*eps:raise ValueError('退化三角面')
  na.normalize();nb.normalize()
  if abs(abs(na.dot(nb))-1)>=1e-6 or any(abs((v-a[0]).dot(na))>eps for v in b):continue
  coplanar+=1;axis=max(range(3),key=lambda k:abs(na[k]));proj=lambda p:tuple(p[k] for k in range(3) if k!=axis);aa=[proj(x) for x in a];bb=[proj(x) for x in b];eps2=eps*span
  if any(inside(p,bb,eps2) for p in aa) or any(inside(p,aa,eps2) for p in bb):raise ValueError('非邻接共面三角面内部重叠')
  for u in range(3):
   for v in range(3):
    if segment_cross(aa[u],aa[(u+1)%3],bb[v],bb[(v+1)%3],eps2):raise ValueError('非邻接共面三角边重叠或穿插')
 return {'broadphase_pairs':len(pairs),'pairs_checked':tested,'coplanar_pairs_checked':coplanar,'tolerance':eps}

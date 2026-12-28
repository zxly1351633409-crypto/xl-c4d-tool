"""Additional adjacent-triangle intrusion guard; finite precision, not a proof."""
from mathutils import Vector

def intersect_line_tri(a,b,c,x,y,clip=True):
 def sub(p,q):return tuple(float(p[i])-float(q[i]) for i in range(3))
 def cross(p,q):return (p[1]*q[2]-p[2]*q[1],p[2]*q[0]-p[0]*q[2],p[0]*q[1]-p[1]*q[0])
 def dot(p,q):return sum(p[i]*q[i] for i in range(3))
 e1=sub(b,a);e2=sub(c,a);direction=sub(y,x);h=cross(direction,e2);det=dot(e1,h)
 if abs(det)<1e-18:return None
 inv=1.0/det;s=sub(x,a);u=inv*dot(s,h)
 if u < -1e-9 or u > 1.000000001:return None
 q=cross(s,e1);v=inv*dot(direction,q)
 if v < -1e-9 or u+v>1.000000001:return None
 t=inv*dot(e2,q)
 if t < -1e-9 or t > 1.000000001:return None
 return Vector(tuple(float(x[i])+direction[i]*t for i in range(3)))
from .planar_reduction_v2 import _tree
from itertools import combinations

def cross2(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def inside(p,t,eps):
 s=[cross2(t[i],t[(i+1)%3],p) for i in range(3)]
 return (all(x>eps for x in s) or all(x<-eps for x in s))
def segment_cross(a,b,c,d,eps):
 x,y,z,w=cross2(a,b,c),cross2(a,b,d),cross2(c,d,a),cross2(c,d,b)
 if ((x>eps and y<-eps) or (x<-eps and y>eps)) and ((z>eps and w<-eps) or (z<-eps and w>eps)):return True
 if max(abs(x),abs(y),abs(z),abs(w))<=eps:
  axis=0 if abs(a[0]-b[0])>=abs(a[1]-b[1]) else 1
  lo=max(min(a[axis],b[axis]),min(c[axis],d[axis]));hi=min(max(a[axis],b[axis]),max(c[axis],d[axis]));return hi-lo>eps
 return False

def exact_shared_hit(triangle,x,y,common):
 # All coordinates are stored IEEE floats. Fraction computes their exact rational intersection.
 from fractions import Fraction as F
 def cv(p):return tuple(F(float(v)) for v in p)
 def sub(a,b):return tuple(a[i]-b[i] for i in range(3))
 def cross(a,b):return(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
 def dot(a,b):return sum(a[i]*b[i] for i in range(3))
 a,b,c=map(cv,triangle);x=cv(x);y=cv(y);e1=sub(b,a);e2=sub(c,a);direction=sub(y,x);h=cross(direction,e2);det=dot(e1,h)
 if not det:return False
 d=sub(x,a);u=dot(d,h)/det;q=cross(d,e1);v=dot(direction,q)/det;t=dot(e2,q)/det
 if not (0<=u<=1 and 0<=v and u+v<=1 and 0<=t<=1):return False
 hit=tuple(x[i]+direction[i]*t for i in range(3));points=list(map(cv,common))
 if len(points)==1:return hit==points[0]
 if len(points)!=2:return False
 edge=sub(points[1],points[0]);rel=sub(hit,points[0]);length=dot(edge,edge)
 return bool(length and cross(edge,rel)==(0,0,0) and 0<=dot(rel,edge)<=length)

def check(mesh,max_pairs=None,region=None):
 tree,tris=_tree(mesh)
 if len(tris)>10000:raise ValueError('相邻面检查超出预算')
 pts=[v.co for v in mesh.vertices];span=max(max(p[i] for p in pts)-min(p[i] for p in pts) for i in range(3));eps=max(span*1e-7,1e-8);tested=0
 adjacency={}
 for i,tri in enumerate(tris):
  for k in tri.vertices:adjacency.setdefault(k,[]).append(i)
 pairs=set()
 for ids in adjacency.values():
  if len(ids)>300:raise ValueError('顶点相邻三角面超出预算')
  pairs.update(combinations(sorted(ids),2))
  if len(pairs)>500000:raise ValueError('相邻面检查超出预算')
 for i,j in sorted(pairs):
  if max_pairs is not None and tested>=max_pairs:break
  if tris[i].polygon_index==tris[j].polygon_index:continue
  if region is not None:
   lo,hi=region;co=[pts[k] for k in (*tris[i].vertices,*tris[j].vertices)]
   if any(max(p[k] for p in co)<lo[k] or min(p[k] for p in co)>hi[k] for k in range(3)):continue
  ai=list(tris[i].vertices);bi=list(tris[j].vertices);shared=set(ai)&set(bi)
  if not shared:continue
  if len(shared)>=3:continue
  a=[pts[k] for k in ai];b=[pts[k] for k in bi];na=(a[1]-a[0]).cross(a[2]-a[0]);nb=(b[1]-b[0]).cross(b[2]-b[0])
  if na.length<eps*eps or nb.length<eps*eps:raise ValueError('退化三角面')
  na.normalize();nb.normalize();tested+=1
  coplanar=abs(abs(na.dot(nb))-1)<1e-6 and all(abs((p-a[0]).dot(na))<=eps for p in b)
  if coplanar:
   axis=max(range(3),key=lambda k:abs(na[k]));project=lambda p:tuple(p[k] for k in range(3) if k!=axis);aa=[project(x) for x in a];bb=[project(x) for x in b];eps2=eps*span
   if any(inside(p,bb,eps2) for p in aa) or any(inside(p,aa,eps2) for p in bb):raise ValueError('相邻共面三角面内部重叠')
   for u in range(3):
    for v in range(3):
     ka={ai[u],ai[(u+1)%3]};kb={bi[v],bi[(v+1)%3]}
     if ka==kb:continue
     if segment_cross(aa[u],aa[(u+1)%3],bb[v],bb[(v+1)%3],eps2):raise ValueError('相邻共面三角边穿插')
  else:
   common=[pts[k] for k in shared]
   def face_edges(poly):
    vertices=list(poly.vertices);return {tuple(sorted((vertices[k],vertices[(k+1)%len(vertices)]))) for k in range(len(vertices))}
   shared_edges=face_edges(mesh.polygons[tris[i].polygon_index]) & face_edges(mesh.polygons[tris[j].polygon_index])
   def on_segment(q,x,y):
    v=y-x;t=max(0,min(1,(q-x).dot(v)/v.length_squared)) if v.length_squared else 0
    return (q-(x+v*t)).length<=eps*4
   def allowed(q):
    if len(common)==1 and (q-common[0]).length<=eps*4:return True
    if len(common)==2 and on_segment(q,*common):return True
    return any(on_segment(q,pts[a],pts[b]) for a,b in shared_edges)
   for u,v in ((a,b),(b,a)):
    for k in range(3):
     x,y=u[k],u[(k+1)%3];hit=intersect_line_tri(v[0],v[1],v[2],x,y,True)
     if hit is None:continue
     delta=y-x;t=(hit-x).dot(delta)/delta.length_squared if delta.length_squared else -1
     if -1e-7<=t<=1+1e-7 and not allowed(hit) and not exact_shared_hit(v,x,y,common):raise ValueError(f'相邻三角面在共享边界外穿插 i={i} j={j} a={ai} b={bi} shared={list(shared)} hit={tuple(hit)} common={[tuple(z) for z in common]} t={t} eps={eps}')
 return {'adjacent_pairs_checked':tested,'tolerance':eps}






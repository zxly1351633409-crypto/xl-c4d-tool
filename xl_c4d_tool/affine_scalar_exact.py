"""Exact rational proof for a single planar component and affine point values."""
from fractions import Fraction as F
import math,struct

def prove(mesh,attribute):
 if len(mesh.vertices)<3 or len(mesh.vertices)>10000:raise ValueError('顶点数超出仿射证明预算')
 points=[];values=[];lookup={}
 for vertex,item in zip(mesh.vertices,attribute.data):
  coords=tuple(float(x) for x in vertex.co);value=float(item.value)
  if not all(math.isfinite(x) for x in coords) or not math.isfinite(value):raise ValueError('坐标或属性含非有限值')
  if struct.pack('!f',value)==b'\x80\x00\x00\x00':raise ValueError('渐变中含负零，无法证明符号语义')
  if coords in lookup:raise ValueError('源顶点坐标重复')
  lookup[coords]=value;points.append(tuple(F(x) for x in coords));values.append(F(value))
 if len(points)!=len(attribute.data):raise ValueError('点属性数量与顶点数不一致')
 p0=points[0];p1=next((p for p in points[1:] if p!=p0),None)
 if p1 is None:raise ValueError('平面退化或顶点共线')
 d1=tuple(p1[i]-p0[i] for i in range(3));p2=None
 for p in points[1:]:
  d2=tuple(p[i]-p0[i] for i in range(3));n=(d1[1]*d2[2]-d1[2]*d2[1],d1[2]*d2[0]-d1[0]*d2[2],d1[0]*d2[1]-d1[1]*d2[0])
  if any(n):p2=p;break
 if p2 is None:raise ValueError('平面退化或顶点共线')
 if any(sum((p[i]-p0[i])*n[i] for i in range(3))!=0 for p in points):raise ValueError('源顶点不严格共面')
 axis=max(range(3),key=lambda i:abs(n[i]));u,v=[i for i in range(3) if i!=axis];i1=points.index(p1);i2=points.index(p2);du1=p1[u]-p0[u];dv1=p1[v]-p0[v];du2=p2[u]-p0[u];dv2=p2[v]-p0[v];det=du1*dv2-dv1*du2
 z0=values[0];dz1=values[i1]-z0;dz2=values[i2]-z0;cu=(dz1*dv2-dz2*dv1)/det;cv=(du1*dz2-du2*dz1)/det
 if any(z0+cu*(pt[u]-p0[u])+cv*(pt[v]-p0[v])!=z for pt,z in zip(points,values)):raise ValueError('并非严格仿射点属性')
 return lookup,{'source_vertices':len(points),'projection_axes':[u,v],'exact_rational':True}

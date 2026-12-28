"""Exact face-partition proof for triangle-pair output; conservative fallback."""
from itertools import combinations
from mathutils import Vector
from mathutils.geometry import barycentric_transform

def verify(src,dst):
 if any(len(p.vertices)!=3 for p in src.polygons):raise ValueError('精确验证仅支持三角面输入')
 if len(src.vertices)!=len(dst.vertices) or any((a.co-b.co).length>1e-8 for a,b in zip(src.vertices,dst.vertices)):raise ValueError('顶点编号或位置变化')
 if [u.name for u in src.uv_layers]!=[u.name for u in dst.uv_layers]:raise ValueError('UV 层变化')
 lookup={}
 for p in src.polygons:lookup.setdefault(frozenset(p.vertices),[]).append(p)
 used=set();worst=0.0
 for q in dst.polygons:
  ids=list(q.vertices)
  if len(ids) not in (3,4):raise ValueError('存在非三角或四边形')
  parts=[]
  for sub in combinations(ids,3):
   for p in lookup.get(frozenset(sub),[]):
    if p.index not in used:parts.append(p)
  if len(parts)!=(1 if len(ids)==3 else 2):raise ValueError('无法唯一对应原始三角面')
  if len(ids)==4 and len(set(parts[0].vertices)&set(parts[1].vertices))!=2:raise ValueError('四边形分区不成立')
  for p in parts:
   if p.material_index!=q.material_index or p.use_smooth!=q.use_smooth:raise ValueError('面属性改变')
   used.add(p.index)
   for sl,dl in zip(src.uv_layers,dst.uv_layers):
    sm={src.loops[i].vertex_index:sl.data[i].uv for i in p.loop_indices};dm={dst.loops[i].vertex_index:dl.data[i].uv for i in q.loop_indices}
    for v in p.vertices:worst=max(worst,(sm[v]-dm[v]).length)
  if len(ids)==4:
   # A single affine UV map on each planar quad is diagonal-independent.
   xyz=[dst.vertices[i].co for i in ids]
   abc=max(combinations(range(4),3),key=lambda t:(xyz[t[1]]-xyz[t[0]]).cross(xyz[t[2]]-xyz[t[0]]).length_squared)
   i,j,k=abc;l=next(z for z in range(4) if z not in abc);normal=(xyz[j]-xyz[i]).cross(xyz[k]-xyz[i])
   if normal.length<1e-12:raise ValueError('四边形退化')
   if abs((xyz[l]-xyz[i]).dot(normal.normalized()))>1e-7:raise ValueError('四边形并非严格共面')
   for layer in dst.uv_layers:
    uv=[Vector((*layer.data[z].uv,0)) for z in q.loop_indices];mapped=barycentric_transform(xyz[l],xyz[i],xyz[j],xyz[k],uv[i],uv[j],uv[k]);worst=max(worst,(mapped-uv[l]).length)
 if len(used)!=len(src.polygons):raise ValueError('未覆盖全部源面')
 if worst>1e-5:raise ValueError(f'UV 精确分区差值过大：{worst}')
 return {'method':'triangle_partition_affine_uv','max_uv_distance':worst,'source_triangles':len(used)}


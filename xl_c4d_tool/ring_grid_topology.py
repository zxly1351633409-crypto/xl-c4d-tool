"""Identify one connected valence-4, all-quad toroidal grid without coordinates."""

def identify(mesh, direction="AUTO"):
 if not mesh.polygons or any(len(p.vertices)!=4 for p in mesh.polygons):raise ValueError('仅支持纯四边面环网格')
 count=len(mesh.vertices);neighbors=[set() for _ in range(count)];edge_faces={};vertex_faces=[set() for _ in range(count)]
 for p in mesh.polygons:
  vs=list(p.vertices)
  for v in vs:vertex_faces[v].add(p.index)
  for i,a in enumerate(vs):
   b=vs[(i+1)%4];neighbors[a].add(b);neighbors[b].add(a);edge_faces.setdefault(tuple(sorted((a,b))),[]).append(p.index)
 if any(len(n)!=4 for n in neighbors) or any(len(f)!=2 for f in edge_faces.values()):raise ValueError('需要封闭四价流形网格')
 def opposite(prev,cur):
  fs=edge_faces[tuple(sorted((prev,cur)))];adj={prev}
  for fi in fs:adj.update(mesh.polygons[fi].vertices)
  xs=neighbors[cur]-adj
  if len(xs)!=1:raise ValueError('环方向不唯一')
  return next(iter(xs))
 def cycle(start,nxt):
  row=[start];prev=start;cur=nxt
  while cur!=start:
   if cur in row or len(row)>count:raise ValueError('环不闭合')
   row.append(cur);prev,cur=cur,opposite(prev,cur)
  return row
 origin=0;ns=sorted(neighbors[origin]);rowa=cycle(origin,ns[0]);other=next((v for v in ns if v not in rowa),None)
 if other is None:raise ValueError('无法区分两方向')
 rowb=cycle(origin,other)
 if direction not in ('AUTO','A','B'):raise ValueError('环方向无效')
 if len(rowa)==len(rowb) and direction=='AUTO':raise ValueError('等长环方向不唯一，请明确选择方向 A 或 B')
 minor=(rowa if direction=='A' else rowb) if direction!='AUTO' else (rowa if len(rowa)<len(rowb) else rowb);major_neighbor=other if minor is rowa else ns[0];rows=[];facegrid=[];current=minor;nextfirst=major_neighbor;seen=set()
 while True:
  if tuple(current) in seen:raise ValueError('网格重复行')
  seen.add(tuple(current));rows.append(current);nextrow=[nextfirst];faces=[]
  for j in range(len(current)):
   a=current[j];b=current[(j+1)%len(current)];c=nextrow[j];common=vertex_faces[a]&vertex_faces[b]&vertex_faces[c]
   if len(common)!=1:raise ValueError('环带面片不唯一')
   fi=next(iter(common));faces.append(fi);fourth=set(mesh.polygons[fi].vertices)-{a,b,c}
   if len(fourth)!=1:raise ValueError('环带面片异常')
   v=next(iter(fourth))
   if j+1<len(current):nextrow.append(v)
   elif v!=nextrow[0]:raise ValueError('环带闭合失败')
  facegrid.append(faces)
  if nextrow==minor:break
  if len(rows)>count:raise ValueError('环带不闭合')
  nextfirst=opposite(current[0],nextrow[0]);current=nextrow
 if len(rows)*len(minor)!=count or len(facegrid)*len(minor)!=len(mesh.polygons):raise ValueError('环带不覆盖整个网格')
 return rows,facegrid

def seam_rows(mesh,rows,faces):
 M,N=len(rows),len(rows[0]);major=set();minor=set()
 def uv_map(fi,layer):
  p=mesh.polygons[fi];return {mesh.loops[li].vertex_index:layer.data[li].uv.copy() for li in p.loop_indices}
 for i in range(M):
  for j in range(N):
   for axis in (0,1):
    if axis==0:a,b=rows[i][j],rows[i][(j+1)%N];f,g=faces[(i-1)%M][j],faces[i][j];bucket=major;idx=i
    else:a,b=rows[i][j],rows[(i+1)%M][j];f,g=faces[i][(j-1)%N],faces[i][j];bucket=minor;idx=j
    for layer in mesh.uv_layers:
     u,v=uv_map(f,layer),uv_map(g,layer)
     if (u[a]-v[a]).length>1e-7 or (u[b]-v[b]).length>1e-7:bucket.add(idx)
 return sorted(major),sorted(minor)

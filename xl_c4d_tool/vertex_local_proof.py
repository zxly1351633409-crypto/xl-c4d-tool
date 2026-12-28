"""Exact local convex triangle-star replacement proof; native BMesh only."""
import bmesh,math
from mathutils import Vector
from mathutils.geometry import barycentric_transform

def reduce_mesh(mesh, limit=None, protected=None, reverse=False):
 if any(len(p.vertices)!=3 for p in mesh.polygons):raise ValueError('局部证明仅支持全三角输入，拒绝改变其他面的三角化')
 bm=bmesh.new();bm.from_mesh(mesh);bm.normal_update();layers=list(bm.loops.layers.uv.values());chosen=[];occupied=set();stats={'selected':0,'removed':0,'max_plane_error':0.0,'max_uv_error':0.0,'max_boundary_uv_error':0.0,'rejections':{}}
 try:
  def reject(key):stats['rejections'][key]=stats['rejections'].get(key,0)+1
  protected=protected or set()
  for v in (reversed(list(bm.verts)) if reverse else bm.verts):
   if tuple(v.co) in protected:reject('protected');continue
   fs=list(v.link_faces);es=list(v.link_edges)
   if len(fs)<3:reject('valence');continue
   if any(not e.is_manifold or e.seam or not e.smooth for e in es):reject('boundary_seam_sharp');continue
   if any(f in occupied for f in fs):reject('occupied');continue
   f0=fs[0]
   if len(f0.verts)!=3 or any(len(f.verts)!=3 for f in fs):reject('nontriangle');continue
   if any(f.material_index!=f0.material_index or f.smooth!=f0.smooth for f in fs):reject('material_smooth');continue
   if any(f.normal.dot(f0.normal)<math.cos(.0001) for f in fs):reject('normal');continue
   xyz=[x.co.copy() for x in f0.verts];pe=max(abs((w.co-xyz[0]).dot(f0.normal)) for f in fs for w in f.verts)
   if pe>1e-7:reject('plane');continue
   boundary=[e for f in fs for e in f.edges if v not in e.verts];boundary=list(set(boundary))
   if len(boundary)!=len(fs):reject('boundary_count');continue
   adj={}
   for e in boundary:
    a,b=e.verts;adj.setdefault(a,[]).append(b);adj.setdefault(b,[]).append(a)
   if len(adj)!=len(boundary) or any(len(x)!=2 for x in adj.values()):reject('boundary_topology');continue
   first=next(iter(adj));ring=[first];previous=None;cur=first
   while True:
    nxt=next((x for x in adj[cur] if x is not previous),None)
    if nxt is first:break
    if nxt is None or nxt in ring:break
    ring.append(nxt);previous,cur=cur,nxt
   if nxt is not first or len(ring)!=len(adj):reject('boundary_ring');continue
   orient=sum((ring[(i+1)%len(ring)].co-ring[i].co).cross(v.co-ring[i].co).dot(f0.normal) for i in range(len(ring)))
   if orient<0:ring.reverse()
   if any((ring[(i+1)%len(ring)].co-ring[i].co).cross(v.co-ring[i].co).dot(f0.normal)<-1e-10 for i in range(len(ring))):reject('star_convex');continue
   if any((ring[(i+1)%len(ring)].co-ring[i].co).cross(ring[(i+2)%len(ring)].co-ring[(i+1)%len(ring)].co).dot(f0.normal)<-1e-10 for i in range(len(ring))):reject('ring_convex');continue
   uvmax=0.0;uv_expected=[]
   for layer in layers:
    base={l.vert:l[layer].uv.copy() for l in f0.loops};refs=[Vector((*base[x],0)) for x in f0.verts];expected={}
    for f in fs:
     for l in f.loops:
      wanted=barycentric_transform(l.vert.co,*xyz,*refs);uvmax=max(uvmax,(wanted-Vector((*l[layer].uv,0))).length)
      if l.vert in adj:expected[l.vert]=l[layer].uv.copy()
    uv_expected.append(expected)
   if uvmax>1e-6:reject('uv');continue
   chosen.append((v,fs,ring,f0.material_index,f0.smooth,f0.normal.copy(),uv_expected,pe,uvmax));occupied.update(fs)
  if limit is not None:chosen=chosen[:max(0,int(limit))]
  stats['selected']=len(chosen)
  for v,fs,ring,material,smooth,normal,expected,pe,ue in chosen:
   if not v.is_valid or any(not f.is_valid for f in fs):raise ValueError('局部区域相互干扰')
   bmesh.ops.dissolve_verts(bm,verts=[v],use_face_split=False,use_boundary_tear=False)
   matched=[f for f in ring[0].link_faces if set(f.verts)==set(ring)]
   if len(matched)!=1:raise ValueError('替换面不匹配原边界')
   f=matched[0]
   f.normal_update()
   if f.normal.dot(normal)<.999999:raise ValueError('替换面方向发生变化')
   if f.material_index!=material or f.smooth!=smooth:raise ValueError('替换面材质或平滑发生变化')
   for layer,exp in zip(layers,expected):
    for loop in f.loops:
     error=(loop[layer].uv-exp[loop.vert]).length;stats['max_boundary_uv_error']=max(stats['max_boundary_uv_error'],error)
     if error>1e-6:raise ValueError('替换边界 UV 改变')
   stats['max_plane_error']=max(stats['max_plane_error'],pe);stats['max_uv_error']=max(stats['max_uv_error'],ue);stats['removed']+=1
  bmesh.ops.triangulate(bm,faces=list(bm.faces),quad_method='BEAUTY',ngon_method='BEAUTY');bm.normal_update();bm.to_mesh(mesh);mesh.update();return stats
 finally:bm.free()



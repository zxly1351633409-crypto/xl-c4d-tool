"""Local rejection prefilter; never replaces full post-validation."""
import math
from .planar_reduction_v2 import _tree,_uv_at

def compare(src,dst,coords,margin=.26):
 trees=[_tree(src),_tree(dst)];lo=[min(p[i] for p in coords)-margin for i in range(3)];hi=[max(p[i] for p in coords)+margin for i in range(3)];count=0;worst=0
 for a,b,(tree,other),(_,tris) in ((src,dst,trees[1],trees[0]),(dst,src,trees[0],trees[1])):
  for t in tris:
   p=[a.vertices[i].co for i in t.vertices]
   if any(max(v[i] for v in p)<lo[i] or min(v[i] for v in p)>hi[i] for i in range(3)):continue
   for x,y,z in ((.211,.307,.482),(.67,.19,.14),(.13,.71,.16)):
    q=p[0]*x+p[1]*y+p[2]*z;hit=tree.find_nearest(q)
    if hit is None:raise ValueError('local missing surface')
    pt,n,idx,dist=hit;target=other[idx]
    if dist>.003:raise ValueError('local surface')
    if a.polygons[t.polygon_index].material_index!=b.polygons[target.polygon_index].material_index:raise ValueError('local material')
    for layer in a.uv_layers:
     err=(_uv_at(a,t,q,layer)-_uv_at(b,target,pt,b.uv_layers[layer.name])).length;worst=max(worst,err)
     if err>1e-5:raise ValueError('local UV')
    count+=1
 return {'local_samples':count,'max_local_uv':worst}


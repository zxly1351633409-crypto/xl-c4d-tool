"""Opt-in lattice for grayscale bitmaps. XL grid and RNG, not Maxon code."""
import math
import numpy as np

def _density(spec, pixels, coords):
    image=spec['image']
    channel=spec.get('channel','LUMINANCE')
    lengths=np.array([spec.get('length_u',1.),spec.get('length_v',1.)],dtype=float)
    offsets=np.array([spec.get('offset_u',0.),spec.get('offset_v',0.)],dtype=float)
    if not np.isfinite([lengths,offsets]).all() or np.any(np.abs(lengths)<1e-12):
        raise ValueError('纹理位置或长度无效')
    mapped=(coords-offsets)/lengths
    if not np.isfinite(mapped).all():raise ValueError('网格映射无效')
    inside=np.all((mapped>=0)&(mapped<1),axis=1)
    xy=((mapped%1)*np.array(image.size)).astype(np.int64)
    xy=np.minimum(xy,np.array(image.size)-1)
    rgba=pixels[xy[:,1],xy[:,0]]
    if channel=='A' and (rgba.shape[1]<4 or image.alpha_mode=='NONE' or image.depth in (8,24,48,96)):
        channel='LUMINANCE'
    if channel=='LUMINANCE':
        v=rgba[:,0]*.2126+rgba[:,1]*.7152+rgba[:,2]*.0722
    else:v=rgba[:,{'R':0,'G':1,'B':2,'A':3}[channel]]
    if not np.isfinite(v).all():raise ValueError('图像含非有限数值')
    w=np.clip(1-v if spec.get('invert') else v,0.,1.)
    return w if spec.get('tile',True) else np.where(inside,w,0.)

def _race(weights,rng):
    """Weighted sampling without replacement. Preserve prefixes for fixed seeds."""
    idx=np.flatnonzero(weights>0)
    return idx,rng.exponential(size=len(idx))/weights[idx]

def _volume(lo,hi,n,count,spec,pixels,rng):
    lo=np.array(lo);span=np.array(hi)-lo
    if not np.isfinite(span).all() or min(span)<=0:raise ValueError('无效包围盒')
    nx,ny,nz=np.maximum(1,np.ceil(n*span/max(span)).astype(int))
    coords=np.stack(np.meshgrid((np.arange(nx)+.5)/nx,(np.arange(ny)+.5)/ny),-1).reshape(-1,2)
    w=_density(spec,pixels,coords)
    # Only retain the front of each z slice, including when n=150.
    pool=[]
    for k in range(nz):
        ids,score=_race(w,rng)
        for j in np.argsort(score,kind='stable')[:count]:
            u,v=coords[ids[j]]
            pool.append((score[j],u,v,(k+.5)/nz))
    if len(pool)<count:raise ValueError('体积有效格点不足，请提高精度或调整图像')
    return [tuple(lo+span*np.asarray(row[1:])) for row in sorted(pool)[:count]]

def _surface(mesh,tris,uv,occupied,n,count,spec,pixels,rng):
    if not occupied or len(occupied)*count>500:raise ValueError('表面各 UV 区块的点数合计须在 2 至 500 之间')
    pool={k:[] for k in occupied}
    # Top-left edge ownership is resolved by object position on shared edges.
    seen=set();budget=0
    for t in tris:
        abc=np.array([uv.data[i].uv[:] for i in t.loops],dtype=float)
        a,b,c=abc
        ab,ac=b-a,c-a
        det=ab[0]*ac[1]-ab[1]*ac[0]
        if abs(det)<1e-12:continue
        x0,y0=np.ceil(abc.min(axis=0)*n-.5).astype(int)
        x1,y1=np.floor(abc.max(axis=0)*n-.5).astype(int)
        budget+=(x1-x0+1)*(y1-y0+1)
        if budget>1500000:raise ValueError('表面网格过密，请降低精度或简化 UV')
        if x1<x0 or y1<y0:continue
        ij=np.stack(np.meshgrid(np.arange(x0,x1+1),np.arange(y0,y1+1)),-1).reshape(-1,2)
        coords=(ij+.5)/n
        x,y=(coords-a).T
        u=(x*ac[1]-y*ac[0])/det;v=(ab[0]*y-ab[1]*x)/det
        bary=np.column_stack((1-u-v,u,v))
        valid=bary.min(axis=1)>=-1e-10
        ij,coords,bary=ij[valid],coords[valid],bary[valid]
        if not len(ij):continue
        co=bary@np.array([mesh.vertices[i].co[:] for i in t.vertices])
        normals=np.asarray(t.normal[:])
        weights=_density(spec,pixels,coords)
        ids,scores=_race(weights,rng)
        for j,score in zip(ids,scores):
            key=tuple(ij[j]//n)
            if key not in pool:continue
            if min(bary[j])<=1e-10:
                tag=(tuple(ij[j]),tuple(np.round(co[j],10)))
                if tag in seen:continue
                seen.add(tag)
            candidates=pool[key]
            candidates.append((score,co[j].copy(),normals))
            if len(candidates)>=count+256:
                candidates.sort(key=lambda x:x[0])
                del candidates[count:]
    result=[]
    for key in sorted(pool):
        values=sorted(pool[key],key=lambda x:x[0])
        if len(values)<count:raise ValueError('UV 区块 %s 的有效格点不足，请检查平铺、亮区或提高精度'%(key,))
        for _,p,normal in values[:count]:
            result.append(tuple(p-normal*(rng.random()*spec.get('depth',0.))))
    return result

def generate(spec,mesh,tris,uv,occupied,lo,hi):
    n=int(spec.get('precision',64));count=int(spec['count']);seed=int(spec.get('seed',0))
    if not 1<=n<=150 or not 2<=count<=500 or not 0<=seed<=2147483647:
        raise ValueError('格点采样需要精度 1–150、点数 2–500、非负种子')
    rng=np.random.default_rng(seed)
    image=spec['image']
    w,h=image.size
    size=len(image.pixels)
    if size not in (w*h*3,w*h*4):raise ValueError('仅支持 RGB 或 RGBA 图像')
    pixels=np.empty(size,dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels=pixels.reshape(h,w,-1)
    if spec.get('grid_rule')=='AXIS_BASE':
        from .grid96 import generate as normalized
        return normalized(spec,mesh,tris,uv,lo,hi,n,count,pixels,rng)
    if spec['mode']=='VOLUME':return _volume(lo,hi,n,count,spec,pixels,rng)
    return _surface(mesh,tris,uv,occupied,n,count,spec,pixels,rng)


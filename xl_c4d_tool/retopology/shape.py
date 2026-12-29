"""Bounded coordinate proposals on a fixed quad graph. No UV assignment here."""
import numpy as np

def lengths(x):
    return np.linalg.norm(x,axis=-1)

def unit(x):
    return x/np.maximum(lengths(x)[...,None],1.e-15)

def dots(a,b):
    return np.sum(a*b,axis=-1)

def volume(v,f):
    a,b,c,d=v[f].transpose(1,0,2)
    return float(np.sum(dots(a,np.cross(b,c))+dots(a,np.cross(c,d)))/6.)

def corners(v,f):
    q=v[f]
    e=np.roll(q,-1,axis=1)-q
    a=unit(e)
    b=-np.roll(a,1,axis=1)
    return e,a,b,np.clip(dots(a,b),-1,1)

def stats(v,f):
    e,a,b,k=corners(v,f)
    theta=np.rad2deg(np.arccos(k))
    return dict(min_angle=float(theta.min()),max_angle=float(theta.max()),mean_deviation=float(np.mean(abs(theta-90))),
                extreme=int(np.sum(abs(theta-90)>35)),volume=volume(v,f))

def redistribute(v,f,fixed,project):
    original=v.copy()
    e,a,b,k=corners(v,f)
    q=v[f]
    initial_cross=unit(np.cross(q[:,2]-q[:,0],q[:,3]-q[:,1]))[:,None,:]
    threshold=np.minimum(0.,dots(initial_cross,np.cross(a,b)))
    scale=lengths(e)
    step=np.full(len(v),np.inf)
    np.minimum.at(step,f,np.minimum(scale,np.roll(scale,1,axis=1)))
    active=np.zeros(len(v),dtype=bool)
    active[f[np.max(abs(k),axis=1)>.46].ravel()]=True
    active[f[np.any(active[f],axis=1)].ravel()]=True
    active[fixed]=False
    ids=np.flatnonzero(active)
    if not len(ids):
        return v
    # Penalise the tail of the corner distribution, not just mean edge length.
    def score(x):
        edges,u,w,cos=corners(x,f)
        if np.any(dots(initial_cross,np.cross(u,w))<threshold-1e-9) or np.any(lengths(edges)<scale*.48):
            return float('inf')
        return float(np.sum(50*cos**20+cos**4+.08*cos**2)+.05*np.sum(((x[ids]-original[ids])/step[ids,None])**2))
    cost=score(v)
    for _ in range(14):
        e,a,b,k=corners(v,f)
        h=(1000*k**19+4*k**3+.16*k)[...,None]
        da=h*(b-k[...,None]*a)/lengths(e)[...,None]
        db=h*(a-k[...,None]*b)/np.roll(lengths(e),1,axis=1)[...,None]
        grad=np.zeros_like(v)
        np.add.at(grad,f,np.roll(da,1,axis=1)+np.roll(db,-1,axis=1)-da-db)
        grad=grad[ids]+.1*(v[ids]-original[ids])/step[ids,None]**2
        descent=-grad*step[ids,None]**2
        descent/=np.maximum(1.,lengths(descent)[:,None]/step[ids,None])
        keep=False
        for factor in (.14,.06,.025,.008):
            x=v.copy()
            delta=x[ids]-original[ids]+factor*descent
            delta/=np.maximum(1.,lengths(delta)[:,None]/(.42*step[ids,None]))
            x[ids]=project(ids,original[ids]+delta)
            if np.any(lengths(x[ids]-original[ids])>.45*step[ids]):
                continue
            new=score(x)
            if new+1.e-9<cost:
                cost=new
                v=x
                keep=True
                break
        if not keep:
            break
    old,after=stats(original,f),stats(v,f)
    if (after['min_angle']<old['min_angle']-.001 or after['max_angle']>old['max_angle']+.001
            or after['extreme']>old['extreme']):
        return original
    return v

def restore(v,f,fixed,source_vol,limit):
    # Distribute the integral residual by the signed volume derivative; the
    # displacement cap is per vertex. Hard boundaries have zero weight.
    before=volume(v,f)
    if source_vol*before<=0 or not .0005 < (source_vol-before)/source_vol < .12:
        return v
    q=v[f]
    grad=np.zeros_like(v)
    for i,j,k in [(0,1,2),(0,2,3)]:
        for a,b,c in [(i,j,k),(j,k,i),(k,i,j)]:
            np.add.at(grad,f[:,a],np.cross(q[:,b],q[:,c])/6)
    grad[fixed]=0
    weight=lengths(grad)
    if not weight.sum():return v
    step=np.full(len(v),np.inf)
    np.minimum.at(step,f,lengths(np.roll(q,-1,axis=1)-q))
    amount=np.minimum(np.minimum(step*.10,limit*.24),.78*(source_vol-before)/weight.sum())
    x=v+unit(grad)*amount[:,None]
    if abs(volume(x,f)-source_vol)>=abs(before-source_vol):return v
    return x


def repair(v,f,fixed,project):
    """Lift nearly flat corners into the face interior under a signed-turn barrier.
    Only for the final primary part, away from its exact contact collar."""
    original=v.copy()
    q=v[f]
    n=unit(np.cross(q[:,2]-q[:,0],q[:,3]-q[:,1]))[:,None,:]
    e,a,b,k=corners(v,f)
    base=dots(n,np.cross(a,b))
    active=np.zeros(len(v),bool)
    active[f[np.min(base,axis=1)<.27].ravel()]=True
    active[f[np.any(active[f],axis=1)].ravel()]=True
    active[fixed]=False
    ids=np.flatnonzero(active)
    if not len(ids):return v
    scale=lengths(e)
    step=np.full(len(v),np.inf)
    np.minimum.at(step,f,np.minimum(scale,np.roll(scale,1,axis=1)))
    def loss(x):
        ed,u,w,cos=corners(x,f)
        signed=dots(n,np.cross(u,w))
        # Reserve additional weight for thin wedges. Keep the same movement
        # cap, locked lines and per-face orientation constraints.
        return np.sum(60*np.minimum(signed-.33,0.)**2
                      +650*np.minimum(signed-.265,0.)**2+cos**4+.03*cos**2)
    cost=loss(v)
    for _ in range(20):
        e,a,b,k=corners(v,f)
        sign=dots(n,np.cross(a,b))
        h=(4*k**3+.06*k)[...,None]
        t=(120*np.minimum(sign-.33,0.)+1300*np.minimum(sign-.265,0.))[...,None]
        da=(h*(b-k[...,None]*a)+t*(np.cross(b,n)-sign[...,None]*a))/lengths(e)[...,None]
        db=(h*(a-k[...,None]*b)+t*(np.cross(n,a)-sign[...,None]*b))/np.roll(lengths(e),1,axis=1)[...,None]
        grad=np.zeros_like(v)
        np.add.at(grad,f,np.roll(da,1,axis=1)+np.roll(db,-1,axis=1)-da-db)
        direction=-grad[ids]*step[ids,None]**2
        direction/=np.maximum(1.,lengths(direction)[:,None]/step[ids,None])
        for factor in (.12,.05,.015,.004):
            x=v.copy()
            d=x[ids]-original[ids]+direction*factor
            d/=np.maximum(1.,lengths(d)[:,None]/(.22*step[ids,None]))
            x[ids]=project(ids,original[ids]+d)
            for _ in range(5):
                ed,u,w,cos=corners(x,f)
                bad=(dots(n,np.cross(u,w))<np.minimum(.02,base)-1e-9)|(lengths(ed)<.6*scale)
                if not np.any(bad):break
                frozen=f[np.any(bad,axis=1)].ravel()
                x[frozen]=v[frozen]
            else:continue
            new=loss(x)
            if new+1e-8<cost:
                cost=new
                v=x
                break
        else:break
    return v

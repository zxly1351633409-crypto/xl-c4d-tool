"""Bright cracks on a dark ground. Image coordinates start at top left.
Only NumPy is needed. Inferred segments remain separate from measurements.
"""
from collections import defaultdict
import math
import numpy as np


def read_gray(image, photo):
    if not image or image.source not in ('FILE', 'GENERATED'):
        raise ValueError('请选择单帧静态图像')
    w, h = image.size[:]
    if min(w, h) < 2 or not image.has_data:
        raise ValueError('无法读取图像')
    if (photo and (max(w,h) > 8192 or w*h > 12582912)) or (
            not photo and (max(w,h) > 2048 or w*h > 1500000)):
        raise ValueError('输入超过图像安全预算')
    a = np.empty((h, w, 4), np.float32)
    image.pixels.foreach_get(a.reshape(-1))
    if not np.isfinite(a).all():
        raise ValueError('像素数值无效')
    if not photo:
        # Unchanged threshold in Blender pixel space for legacy binary masks.
        result = np.flipud(a[:, :, :3].max(axis=2) > .5)
    else:
        gray = np.empty((h,w), np.uint8)
        # Some Blender versions expose normalized source bytes in foreach_get,
        # others expose scene-linear floats. An 8-bit byte buffer lands on n/255.
        sample = a[::max(1,h//256),::max(1,w//256),:3]*255
        byte_grid = not image.is_float and np.max(abs(sample-np.rint(sample))) < 1e-4
        encode = not image.colorspace_settings.is_data and not byte_grid
        for row in range(0,h,128):
            rgb = a[row:row+128,:,:3].clip(0,1)
            if encode:
                rgb = np.where(rgb <= .0031308, 12.92*rgb, 1.055*rgb**(1/2.4)-.055)
            r,g,b = np.rint(rgb*255).astype(np.int32).transpose(2,0,1)
            gray[row:row+128] = (19595*r + 38470*g + 7471*b + 32768) >> 16
        result = np.flipud(gray)
    if not result.any():
        raise ValueError('图像全黑，没有裂纹')
    return result


def _scale_axis(a, size):
    # Separable 3-lobe Lanczos. Renormalize clipped support at the plate edge.
    if a.shape[1] == size:
        return a
    ratio = a.shape[1] / size
    radius = max(ratio, 1.)
    center = (np.arange(size)+.5)*ratio - .5
    k = math.ceil(3*radius)
    idx = np.floor(center).astype(int)[:,None]+np.arange(-k+1,k+1)
    d = (idx-center[:,None])/radius
    kernel = np.sinc(d)*np.sinc(d/3)
    kernel[(idx<0)|(idx>=a.shape[1])|(abs(d)>=3)] = 0
    weights = np.rint(kernel/kernel.sum(axis=1,keepdims=True)*(1<<22)).astype(np.int32)
    out = np.full((size,a.shape[0]), 1<<21, np.int32)
    for col in range(idx.shape[1]):
        out += a.T[idx[:,col].clip(0,a.shape[1]-1)] * weights[:,col,None]
    return (out.T >> 22).clip(0,255).astype(np.uint8)


def resize_gray(gray, resolution):
    h,w = gray.shape
    ratio = min(1, resolution/max(h,w))
    width,height = round(w*ratio),round(h*ratio)
    if min(width,height)<32:
        raise ValueError('照片短边至少需要 32 个采样点')
    return _scale_axis(_scale_axis(gray,width).T,height).T


def _blur(a, sigma):
    # Three extended box passes per axis, fractional edge weights.
    variance = sigma*sigma/3
    r = int((math.sqrt(12*variance+1)-1)/2)
    extra = (2*r+1)*(r*(r+1)-3*variance)/(6*(variance-(r+1)**2))
    scale = 1<<24
    weight = int(scale/(2*(r+extra)+1))
    end = (scale-weight*(2*r+1))//2
    for _ in range(2):
        for _ in range(3):
            buf = np.pad(a, ((0,0),(r+1,r+1)), mode='edge').astype(np.uint32)
            sums = np.cumsum(buf,axis=1,dtype=np.uint32)
            middle = sums[:,2*r+1:-1]-sums[:,:-2*r-2]
            a = ((middle*weight+(buf[:,:-2*r-2]+buf[:,2*r+2:])*end+(scale//2))>>24).astype(np.uint8)
        a = a.T
    return a


def dilate(mask,radius=1):
    result = mask
    for _ in range(radius):
        buf = np.pad(result,1)
        rows = buf[1:-1] | buf[:-2] | buf[2:]
        result = rows[:,1:-1] | rows[:,:-2] | rows[:,2:]
    return result


def skeleton(mask):
    a = np.pad(mask,1).astype(np.uint8)
    p = a[1:-1,1:-1]
    n = (a[:-2,1:-1],a[:-2,2:],a[1:-1,2:],a[2:,2:],a[2:,1:-1],a[2:,:-2],a[1:-1,:-2],a[:-2,:-2])
    for _ in range(200):
        changed = False
        for phase in (0,1):
            count = sum(n)
            trans = sum((n[i]==0)&(n[(i+1)%8]==1) for i in range(8))
            cond = ((n[0]*n[2]*n[4]==0)&(n[2]*n[4]*n[6]==0)) if phase==0 else (
                (n[0]*n[2]*n[6]==0)&(n[0]*n[4]*n[6]==0))
            erase = (p==1)&(count>=2)&(count<=6)&(trans==1)&cond
            changed |= bool(erase.any())
            p[erase] = 0
        if not changed:
            break
    return p.astype(bool),sum(n)


NEIGHBORS = ((-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1))


def short_bridges(sk, degree, scale, limit):
    if limit<=0:
        return []
    h,w = sk.shape
    ys,xs = np.where(sk & (degree==1))
    ends = list(zip(xs.tolist(),ys.tolist()))
    def direction(end):
        prev,cur = None,end
        for _ in range(max(3,round(5*scale))):
            x,y = cur
            options = [(x+dx,y+dy) for dx,dy in NEIGHBORS if 0<=x+dx<w and 0<=y+dy<h
                       and sk[y+dy,x+dx] and (x+dx,y+dy)!=prev]
            if len(options)!=1:
                break
            prev,cur = cur,options[0]
        dx,dy = end[0]-cur[0],end[1]-cur[1]
        length = math.hypot(dx,dy)
        return (dx/length,dy/length) if length>max(1,2*scale) else None
    dirs = {p:direction(p) for p in ends}
    step = max(1,round(limit*scale))
    bins = defaultdict(list)
    for p in ends:
        if dirs[p]:
            bins[p[0]//step,p[1]//step].append(p)
    pairs = []
    for p in ends:
        if not dirs[p]:
            continue
        bx,by = p[0]//step,p[1]//step
        for x in range(bx-1,bx+2):
            for y in range(by-1,by+2):
                for q in bins.get((x,y),()):
                    if q<=p:
                        continue
                    dx,dy = q[0]-p[0],q[1]-p[1]
                    length = math.hypot(dx,dy)
                    if not max(1,2*scale)<length<=step:
                        continue
                    ux,uy = dx/length,dy/length
                    if dirs[p][0]*ux+dirs[p][1]*uy>=.8 and -(dirs[q][0]*ux+dirs[q][1]*uy)>=.8:
                        pairs.append((length,p,q))
    used,links = set(),[]
    for _,p,q in sorted(pairs):
        if p not in used and q not in used:
            used.update((p,q))
            links.append((p,q))
    return links


def impact(mask,sk,degree,scale):
    # Windowed local branch density. A single point is only a hypothesis.
    r = max(3,round(38*scale))
    weight = mask.astype(np.int32) + 6*(sk & (degree>=3)).astype(np.int32)
    v = np.pad(weight,((r+1,r),(r+1,r))).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32)
    n = 2*r+1
    score = v[n:,n:]+v[:-n,:-n]-v[n:,:-n]-v[:-n,n:]
    y,x = np.unravel_index(score.argmax(),score.shape)
    return int(x),int(y)


def long_bridges(mask,center,scale,gap,edge):
    if gap<=0 and edge<=0:
        return [],[]
    h,w = mask.shape
    cx,cy = center
    near = dilate(mask,max(1,round(2*scale)))
    candidates = []
    for i in range(1440):
        angle = i*2*math.pi/1440
        dx,dy = math.cos(angle),math.sin(angle)
        end_x = (w-1-cx)/dx if dx>0 else -cx/dx if dx<0 else 1e9
        end_y = (h-1-cy)/dy if dy>0 else -cy/dy if dy<0 else 1e9
        rr = np.arange(max(2,round(12*scale)),int(min(end_x,end_y))+1)
        xx = np.rint(cx+rr*dx).astype(int)
        yy = np.rint(cy+rr*dy).astype(int)
        ix = np.flatnonzero(near[yy,xx])
        if len(ix)<max(12,60*scale):
            continue
        first,last = int(ix[0]),int(ix[-1])
        span = last-first+1
        ratio = len(ix)/span
        if span<110*scale or ratio<.30 or len(set((rr[ix]//max(1,round(40*scale))).tolist()))<3:
            continue
        candidates.append((len(ix)*ratio,angle,ix,rr,xx,yy,ratio))
    chosen,links,records = [],[],[]
    for _,angle,ix,rr,xx,yy,ratio in sorted(candidates,key=lambda item:-item[0]):
        if any(abs((angle-prev+math.pi)%(2*math.pi)-math.pi)<math.radians(3) for prev in chosen):
            continue
        chosen.append(angle)
        def point(j):
            return int(xx[j]),int(yy[j])
        start = len(links)
        for j in np.flatnonzero(np.diff(ix)>1):
            if ix[j+1]-ix[j]-1<=round(gap*scale):
                links.append((point(ix[j]),point(ix[j+1])))
        if rr[ix[0]]<=min(45,gap)*scale:
            links.append((center,point(ix[0])))
        if edge>0 and rr[-1]-rr[ix[-1]]<=edge*scale:
            links.append((point(ix[-1]),point(-1)))
        records.append((round(math.degrees(angle),2),len(ix),round(ratio,4),len(links)-start))
        if len(chosen)>=26:
            break
    return links,records


def detect(gray,resolution=1000,center=None,short=12,gap=90,edge=150):
    v = resize_gray(gray,resolution)
    h,w = v.shape
    scale = max(h,w)/1000
    mask = (v>=7) & ((v.astype(np.int16)-_blur(v,7*scale))>=4)
    if not mask.any() or mask.mean()>.25:
        raise ValueError('没有可用的清晰亮裂纹，或背景纹理过密；请使用黑底白线蒙版')
    sk,degree = skeleton(mask)
    if sk.sum()>60000 or (sk & (degree==1)).sum()>10000:
        raise ValueError('图像细节过密，请简化蒙版')
    if center is None:
        center = impact(mask,sk,degree,scale)
    else:
        center = round(center[0]*(w-1)),round((1-center[1])*(h-1))
    short_lines = short_bridges(sk,degree,scale,short)
    long_lines,records = long_bridges(mask,center,scale,gap,edge)
    return dict(gray=v,observed=mask,skeleton=sk,short=short_lines,long=long_lines,
                center=center,support=records)


def line(mask,a,b):
    h,w = mask.shape
    x,y = a
    dx,dy = abs(b[0]-x),abs(b[1]-y)
    sx,sy = (1 if b[0]>=x else -1),(1 if b[1]>=y else -1)
    err = dx-dy
    for _ in range(max(dx,dy)+1):
        if 0<=y<h and 0<=x<w:
            mask[y,x] = True
        twice = err*2
        if twice>=-dy:
            err -= dy
            x += sx
        if twice<=dx:
            err += dx
            y += sy


def raster(shape,paths):
    out = np.zeros(shape,bool)
    for path in paths:
        for a,b in zip(path,path[1:]):
            line(out,a,b)
    return out



def guide_mask(shape,paths,width=2):
    """Rasterize two-pixel strokes as narrow quads in image space."""
    if width == 1:
        return raster(shape,paths)
    h,w = shape
    out = np.zeros(shape,bool)
    for path in paths:
        for (x,y),(u,v) in zip(path,path[1:]):
            dx,dy = u-x,v-y
            length = math.hypot(dx,dy)
            if not length:
                line(out,(x,y),(u,v))
                continue
            sx,sy = round(dy/length),round(dx/length)
            quad = [(x+sx,y),(x,y+sy),(u,v+sy),(u+sx,v)]
            low,high = max(0,min(y,v,y+sy,v+sy)),min(h-1,max(y,v,y+sy,v+sy))
            for row in range(low,high+1):
                cuts = [ax+(bx-ax)*(row-ay)/(by-ay)
                        for (ax,ay),(bx,by) in zip(quad,quad[1:]+quad[:1])
                        if ay!=by and min(ay,by)<=row<=max(ay,by)]
                if cuts:
                    left,right = math.floor(min(cuts)+.5),math.ceil(max(cuts)-.5)
                    if left<w and right>=0:
                        out[row,max(0,left):right+1] = True
    return out


def paths_from_skeleton(sk):
    """Trace chains once, split at junctions, preserve rings and exact raster turns."""
    ys,xs = np.where(sk)
    points = set(zip(xs.tolist(),ys.tolist()))
    graph = {}
    for x,y in sorted(points):
        graph[x,y] = {(x+dx,y+dy) for dx,dy in NEIGHBORS if (x+dx,y+dy) in points
                      and not (dx and dy and ((x+dx,y) in points or (x,y+dy) in points))}
    stops = {p for p in graph if len(graph[p])!=2}
    paths = []
    for point in sorted(stops)+sorted(points-stops):
        if not graph[point] and point in stops and not any(
                (point[0]+dx,point[1]+dy) in points for dx,dy in NEIGHBORS):
            paths.append([point,point])
        while graph[point]:
            path = [point]
            current = point
            while graph[current]:
                nxt = min(graph[current])
                graph[current].remove(nxt)
                graph[nxt].remove(current)
                if len(path)>=2 and (nxt[0]+path[-2][0]-2*current[0],
                                     nxt[1]+path[-2][1]-2*current[1])==(0,0):
                    path.pop()
                path.append(nxt)
                current = nxt
                if current in stops or current==point:
                    break
            paths.append(path)
    if len(paths)>6000:
        raise ValueError('建议分支过多，请简化图像或直接使用蒙版')
    return paths


def edited_observation(observed,skeleton,edited):
    """Keep original stroke widths on unchanged runs. Rebuild changed runs as pencil lines."""
    removed = skeleton & ~edited
    if not removed.any():
        return observed | edited
    keep = skeleton & edited
    free = observed & ~skeleton
    for _ in range(200):
        left = dilate(removed) & free
        right = dilate(keep) & free
        if not (left.any() or right.any()):
            break
        removed |= left & ~right
        keep |= right
        free &= ~(left | right)
    return (observed & ~removed) | edited

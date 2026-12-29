import math

def tiles_for_triangles(triangles, max_tiles=32):
    tiles=set()
    for triangle in triangles:
        x0=math.floor(min(x for x,y in triangle)); x1=math.ceil(max(x for x,y in triangle))-1
        y0=math.floor(min(y for x,y in triangle)); y1=math.ceil(max(y for x,y in triangle))-1
        if (x1-x0+1)*(y1-y0+1)>4096:raise ValueError('UV 覆盖范围过大')
        for x in range(x0,x1+1):
            for y in range(y0,y1+1):
                poly=list(triangle)
                for axis,bound,lower in ((0,x,True),(0,x+1,False),(1,y,True),(1,y+1,False)):
                    out=[]
                    if not poly:break
                    prev=poly[-1]; inside=lambda p: p[axis]>=bound if lower else p[axis]<=bound
                    for cur in poly:
                        if inside(cur)!=inside(prev):
                            t=(bound-prev[axis])/(cur[axis]-prev[axis])
                            out.append(tuple(prev[k]+t*(cur[k]-prev[k]) for k in (0,1)))
                        if inside(cur):out.append(cur)
                        prev=cur
                    poly=out
                area=abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(poly,poly[1:]+poly[:1])))*.5 if poly else 0
                if area>1e-12:tiles.add((x,y))
                if len(tiles)>max_tiles:raise ValueError('UV tile 超过点源上限')
    return sorted(tiles)

def channel_value(rgba, channel, has_alpha=True):
    gray=.2126*rgba[0]+.7152*rgba[1]+.0722*rgba[2]
    if channel=='LUMINANCE':return gray
    if channel=='A':return rgba[3] if has_alpha and len(rgba)>3 else gray
    return rgba[{'R':0,'G':1,'B':2}[channel]]

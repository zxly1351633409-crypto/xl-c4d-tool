"""Two-float edge representation, independent of carrier positions and field values."""
import numpy as np

def split(v):
    hi=np.asarray(v,dtype=np.float32)
    return hi,(v-hi.astype(np.float64)).astype(np.float32)

def edges_from_controls(splines,matrix):
    # Rebuild the rotation readback convention observed for proper, nonsingular TRS.
    axes=np.array([[1.,0,0],[0,0,1.],[0,-1.,0]])
    matrix=np.array(matrix);basis=axes.T@matrix[:3,:3]@axes
    scales=np.linalg.norm(basis,axis=0)
    if min(scales)<=0 or np.linalg.det(basis)<=0:raise ValueError('Unsupported frame')
    z=basis[:,2]/scales[2]
    x=basis[:,0]-np.dot(basis[:,0],z)*z
    x/=np.linalg.norm(x)
    affine=axes@((np.column_stack([x,np.cross(z,x),z])*scales))@axes.T
    starts=[];vectors=[];connections=[]
    for sp in splines:
        if sp['type']!='BEZIER' or not sp['closed']:raise ValueError('Expected closed Bezier')
        vertices=[]
        for i,start in enumerate(sp['anchors']):
            end=sp['anchors'][(i+1)%len(sp['anchors'])]
            controls=np.array([start['co'],start['right'],end['left'],end['co']])
            for k in range(sp['resolution']):
                t=k/sp['resolution'];u=1.-t
                point=np.array([u**3,3*u*u*t,3*u*t*t,t**3])@controls
                vertices.append(affine@point+matrix[:3,3])
        vertices=np.array(vertices);offset=len(starts)
        connections.extend((offset+i,offset+(i+1)%len(vertices)) for i in range(len(vertices)))
        starts.extend(vertices);vectors.extend(np.roll(vertices,-1,axis=0)-vertices)
    return np.array(starts),np.array(vectors),connections



def edges_from_short_open_controls(splines,matrix):
    # Match the proper/non-sheared TRS readback basis of the existing closed
    # cache, but keep a distinct terminal vertex without an outgoing edge.
    axes=np.array([[1.,0,0],[0,0,1.],[0,-1.,0]])
    matrix=np.array(matrix);basis=axes.T@matrix[:3,:3]@axes
    scales=np.linalg.norm(basis,axis=0)
    if min(scales)<=0 or np.linalg.det(basis)<=0:raise ValueError("Unsupported frame")
    z=basis[:,2]/scales[2]
    x=basis[:,0]-np.dot(basis[:,0],z)*z;x/=np.linalg.norm(x)
    affine=axes@((np.column_stack([x,np.cross(z,x),z])*scales))@axes.T
    positions=[];starts=[];vectors=[];edges=[]
    if len(splines)!=2 or not any(not s["closed"] for s in splines):
        raise ValueError("Expected short open pair")
    for s in splines:
        aa=s["anchors"]
        if s["type"]!="BEZIER" or s["resolution"]!=1 or len(aa)!=2 or not all(
            p["co"]==p["left"]==p["right"] for p in aa):
            raise ValueError("Expected straight two-knot segment")
        p,q=[affine@np.asarray(a["co"])+matrix[:3,3]for a in aa]
        j=len(positions)
        positions.extend((p,q))
        starts.append(p);vectors.append(q-p);edges.append((j,j+1))
        if s["closed"]:
            starts.append(q);vectors.append(p-q);edges.append((j+1,j))
    return np.array(starts),np.array(vectors),edges,np.array(positions)

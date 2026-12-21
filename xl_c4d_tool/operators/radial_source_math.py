"""Import-side controller coordinate data for isolated XL Radial candidates.
Pack before casting source coordinates to float32. No stored angle, axis, weight,
socket preset, object label or evaluation result. The caller supplies an opaque
immutable revision from the importer and the current object + controller poses.
No implicit acceptance of a dropped revision or a stale evaluated geometry.
"""
import math,struct,hashlib
from dataclasses import dataclass

def vec(v,n=3):
 v=tuple(map(float,v))
 if len(v)!=n or not all(map(math.isfinite,v)):raise ValueError('invalid coordinate')
 return v

def f32(v):
 try:return struct.unpack('<f',struct.pack('<f',v))[0]
 except OverflowError:raise ValueError('unrepresentable coordinate') from None

def bl(v):
 x,y,z=vec(v);return tuple(f32(u*.01)for u in (x,-z,y))

def matrix(mat):
 rows=tuple(vec(row,4)for row in mat)
 if len(rows)!=4 or rows[3]!=(0.,0.,0.,1.):raise ValueError('affine matrix required')
 return rows

def projected(mat,p):
 w=(*p,1.)
 def component(row):
  terms=[a*b for a,b in zip(row,w,strict=True)]
  v=math.fsum(terms)
  # Cancellation at an exact seam can leave a few last-place bits. No distance epsilon.
  return 0. if abs(v)<=8*math.ulp(math.fsum(map(abs,terms))) else v
 return bl(component(row) for row in mat[:3])

def digest(rows,code):
 h=hashlib.sha256()
 for r in rows:
  h.update(struct.pack('<I',len(r)));h.update(struct.pack('<'+code*len(r),*r))
 return h.digest()

def state(owner,controller,positions):
 owner=matrix(owner)
 ctl=matrix(controller) if controller is not None else ()
 return (bool(ctl),digest((*owner,*ctl),'f'),digest((vec(p)for p in positions),'f'))

@dataclass(frozen=True,slots=True)
class ImportedCoordinates:
 source_revision:str
 source_hash:bytes
 signature:tuple
 local_m:tuple
 def read(self,*,revision,owner,controller,positions):
  """Return None to retain the original XL path on any stale or incomplete input."""
  if not revision or self.source_revision!=revision:return None
  try:key=state(owner,controller,positions)
  except (TypeError,ValueError,OverflowError,struct.error):return None
  return self.local_m if key==self.signature else None

def bind(points_cm,owner_to_controller,*,revision,owner,controller,positions):
 """The importer validates source identity and supplies matching evaluated poses."""
 if type(revision)is not str or not revision:raise ValueError('missing source revision')
 pts=tuple(vec(p)for p in points_cm)
 if not pts:raise ValueError('empty source')
 mat=matrix(owner_to_controller);sig=state(owner,controller,positions)
 if digest((bl(p)for p in pts),'f')!=sig[2]:raise ValueError('point order or source scale mismatch')
 prepared=tuple(projected(mat,p)for p in pts)
 return ImportedCoordinates(revision,digest((*mat,*pts),'d'),sig,prepared)

IDENTITY=tuple(tuple(float(i==j)for j in range(4))for i in range(4))
def pose(m):
 """C4D column-frame expressed in Blender axes and metres."""
 a=matrix(m);ids=(0,2,1);sign=(1,-1,1)
 return tuple(tuple(f32(a[i][j]*sign[u]*sign[v])for v,j in enumerate(ids))+(f32(a[i][3]*sign[u]*.01),)for u,i in enumerate(ids))+(IDENTITY[-1],)

def bind_source(points_cm,relative_cm,source_owner_cm,source_controller_cm,**scene):
 """Check the authored affine composition and imported frame before binding."""
 o=matrix(source_owner_cm);rel=matrix(relative_cm)
 c=matrix(source_controller_cm) if source_controller_cm is not None else IDENTITY
 if (source_controller_cm is None)!=(scene['controller'] is None):raise ValueError('controller identity')
 for i in range(4):
  for j in range(4):
   v=math.fsum(c[i][k]*rel[k][j] for k in range(4))
   if not math.isclose(o[i][j],v,rel_tol=1e-12,abs_tol=1e-10):raise ValueError('relative pose')
 for src,now in [(o,scene['owner']),(c,scene['controller'] if scene['controller']is not None else IDENTITY)]:
  if any(not math.isclose(a,b,rel_tol=2e-6,abs_tol=2e-6) for p,q in zip(pose(src),matrix(now),strict=True)for a,b in zip(p,q,strict=True)):
   raise ValueError('stale imported pose')
 return bind(points_cm,rel,**scene)

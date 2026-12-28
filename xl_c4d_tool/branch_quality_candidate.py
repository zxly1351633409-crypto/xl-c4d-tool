"""Standalone XL-style quality retries for closed curved junctions.
Native Blender mesh processing only. Sampling is not a full wall proof.
"""
import bpy,math,json
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from .branch_pair_engine import reduce_copy
from .branch_near_guard import check as check_near

def walls(a,b):
 def tree(m):
  m.calc_loop_triangles();ts=list(m.loop_triangles);return BVHTree.FromPolygons([v.co for v in m.vertices],[list(t.vertices) for t in ts],all_triangles=True),ts
 ta,tris=tree(a);tb,_=tree(b);coords=[v.co for v in a.vertices];span=max(max(p[i] for p in coords)-min(p[i] for p in coords) for i in range(3));eps=max(span*1e-6,1e-8);maxdiff=0.0;minimum=float('inf');hits=0
 stride=max(1,len(tris)//128)
 for tri in tris[::stride]:
  x,y,z=[a.vertices[i].co for i in tri.vertices];normal=(y-x).cross(z-x).normalized();p=x*.211+y*.307+z*.482;direction=-normal;start=p+direction*eps
  h1=ta.ray_cast(start,direction,span*3)[0];h2=tb.ray_cast(start,direction,span*3)[0]
  if (h1 is None)!=(h2 is None):raise ValueError('壁厚射线前后不一致')
  if h1 is None:continue
  d1=(h1-p).length;d2=(h2-p).length;minimum=min(minimum,d1,d2);hits+=1
  if d1<16*eps or d2<16*eps:raise ValueError('采样到过近表面或薄壁，无法安全重构')
  delta=abs(d1-d2);maxdiff=max(maxdiff,delta)
  if delta>max(eps*3,d1*.02):raise ValueError('局部壁厚采样变化超过 2%')
 if hits<8:raise ValueError('有效壁厚样本不足')
 return {'samples':hits,'min_sampled_wall':minimum,'max_sampled_wall_change':maxdiff,'near_gap_limit':16*eps}

def candidate(context,source,target):
 source_near=check_near(source.data)
 failures=[]
 for strategy in ('affine','native'):
  obj=None
  try:
   obj,evidence=reduce_copy(context,source,target,strategy);evidence['wall_checks']=walls(source.data,obj.data);evidence['near_checks']={'source':source_near,'output':check_near(obj.data)};evidence['strategy']=strategy;evidence['prior_failures']=failures;return obj,evidence
  except (ValueError,RuntimeError,TypeError) as e:
   failures.append({'strategy':strategy,'reason':str(e)})
   if obj is not None:
    m=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
    if m.users==0:bpy.data.meshes.remove(m)
 raise ValueError(json.dumps(failures,ensure_ascii=False))

class OBJECT_OT_xl_branch_quality_candidate(bpy.types.Operator):
 bl_idname='object.xl_branch_quality_candidate';bl_label='XL 曲率分叉重构（独立候选）';bl_options={'REGISTER','UNDO'}
 target_faces:bpy.props.IntProperty(name='多边形数量',default=300,min=4)
 def execute(self,context):
  try:
   obj,evidence=candidate(context,context.active_object,self.target_faces);obj['quality_evidence']=json.dumps(evidence,ensure_ascii=False);return {'FINISHED'}
  except (ValueError,RuntimeError,TypeError) as e:self.report({'WARNING'},str(e));return {'CANCELLED'}
def register():bpy.utils.register_class(OBJECT_OT_xl_branch_quality_candidate)
def unregister():bpy.utils.unregister_class(OBJECT_OT_xl_branch_quality_candidate)


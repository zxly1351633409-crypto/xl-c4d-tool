"""Experimental matched-wall approximate curvature reduction; strict abort on target failure."""
import bpy,time,math
from .paired_curved_collapse import proposals
from .paired_curved_position import collapse_at
from .paired_curved_prefilter import compare as local_compare
from .curved_reduction_v4 import _compare,_check_intersections
from .planar_reduction_v2 import _topo,_features
from .branch_quality_candidate import walls,check_near
from .surface_fallback_v5 import _validate

def candidate(context,source,target,time_budget=38.0):
 if context.mode!='OBJECT' or not source or source.type!='MESH':raise ValueError('请选择对象模式网格')
 if source.modifiers or source.data.shape_keys or len(source.vertex_groups):raise ValueError('不支持修改器、形态键或顶点组')
 orig=source.data
 if getattr(orig,'has_custom_normals',False):raise ValueError('不支持自定义法线')
 _validate(orig);ot,ov=_topo(orig);_check_intersections(orig);check_near(orig)
 if any(len(p.vertices)!=3 for p in orig.polygons):raise ValueError('仅支持三角面曲面输入')
 count=len(orig.polygons);target=int(target)
 if target<4 or target>=count:raise ValueError('目标面数须小于输入面数')
 span=max(max(v.co[i] for v in orig.vertices)-min(v.co[i] for v in orig.vertices) for i in range(3));tol=max(span*3e-6,1e-7);m=orig.copy();obj=None;start=time.perf_counter();steps=[];failures={};tested=0;seen=set()
 try:
  while len(m.polygons)>target+2:
   if time.perf_counter()-start>time_budget:raise ValueError(f'保护约束下达到 {len(m.polygons)} 面，未达到目标 {target}')
   pairs,meta=proposals(m);success=False
   for score,a,b in pairs:
    coords=[m.vertices[i].co.copy() for i in (*a,*b)];key=tuple(sorted(tuple(round(v,7) for v in p) for p in coords))
    for t in (1.0,0.0,.75,.25):
     stamp=(key,t)
     if stamp in seen:continue
     seen.add(stamp);tested+=1;n=m.copy()
     try:
      collapse_at(n,a,b,t);local_compare(m,n,coords)
      _validate(n);top,vol=_topo(n)
      if top!=ot or abs(vol-ov)>ov*.02:raise ValueError('拓扑或体积超限')
      evidence=_compare(orig,n,span*.001)
      if evidence['max_normal_angle_degrees']>8:raise ValueError('局部曲率角偏差超过 8°')
      feature=_features(orig,n,tol);wall=walls(orig,n);near=check_near(n);_check_intersections(n)
     except (ValueError,RuntimeError,TypeError) as exc:
      k=str(exc);k='UV' if 'UV' in k else ('wall' if '壁厚' in k else ('surface' if 'surface' in k or '表面' in k else k));failures[k]=failures.get(k,0)+1;bpy.data.meshes.remove(n)
      if time.perf_counter()-start>time_budget:break
      continue
     bpy.data.meshes.remove(m);m=n;steps.append({'t':t,'score_degrees':math.degrees(score),'faces':len(m.polygons),'vertices':len(m.vertices),'surface':evidence,'walls':wall});success=True;break
    if success or time.perf_counter()-start>time_budget:break
   if not success:raise ValueError(f'保护约束下达到 {len(m.polygons)} 面，未达到目标 {target}')
  if len(m.vertices)>=len(orig.vertices) or len(m.polygons)>=count:raise ValueError('未同时减少点和面')
  for i,layer in enumerate(orig.uv_layers):m.uv_layers[i].active_render=layer.active_render
  if orig.uv_layers:m.uv_layers.active_index=orig.uv_layers.active_index
  e={'source_vertices':len(orig.vertices),'output_vertices':len(m.vertices),'source_faces':count,'output_faces':len(m.polygons),'target_faces':target,'steps':steps,'tested':tested,'failures':failures,'seconds':time.perf_counter()-start,'final_surface':_compare(orig,m,span*.001),'final_walls':walls(orig,m),'final_near':check_near(m),'final_features':_features(orig,m,tol)}
  obj=bpy.data.objects.new(source.name+'_配对曲面减点',m);context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy();return obj,e
 except Exception:
  if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
  if m.users==0:bpy.data.meshes.remove(m)
  raise



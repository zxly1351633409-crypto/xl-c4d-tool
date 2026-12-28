"""Optional isolated XL adapter for regular quad torus band reconstruction."""
import bpy
from .ring_grid_topology import identify
from .ring_band_candidate_v2 import build

def candidate(context,source,target,mode,direction="AUTO"):
 if context.mode!='OBJECT' or source is None or source.type!='MESH':raise ValueError('请选择对象模式网格')
 rows,_=identify(source.data,direction);minor=len(rows[0]);major=max(4,round(int(target)/minor));mesh=None;obj=None
 try:
  mesh,evidence=build(source,major,mode,direction)
  if abs(len(mesh.polygons)-int(target))>int(target)*.35:raise ValueError('结果面数偏离目标超过 35%')
  obj=bpy.data.objects.new(source.name+'_环带重构',mesh);context.collection.objects.link(obj);obj.matrix_world=source.matrix_world.copy();return obj,evidence
 except Exception:
  if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
  if mesh is not None and mesh.users==0:bpy.data.meshes.remove(mesh)
  raise


"""Opt-in lossless transfer of uniform point colors and material-class faces."""
import bpy,math,struct
from mathutils.kdtree import KDTree
from .surface_fallback_v5 import _BUILTIN
from .world_space_remesh import run as world_run

def run(context,source,algorithm,*args,corner_colors_enabled=False,affine_scalars_enabled=False):
 mesh=source.data;uv_names={x.name for x in mesh.uv_layers};colors=list(mesh.color_attributes);point_colors=[a for a in colors if a.domain=='POINT' and a.data_type in {'FLOAT_COLOR','BYTE_COLOR'}];face_attrs=[a for a in mesh.attributes if a.domain=='FACE' and a.data_type=='INT' and a.name not in _BUILTIN and a.name not in uv_names];corner_colors=[a for a in colors if corner_colors_enabled and a.domain=='CORNER' and a.data_type in {'FLOAT_COLOR','BYTE_COLOR'}];point_floats=[a for a in mesh.attributes if a.domain=='POINT' and a.data_type=='FLOAT' and a.name not in _BUILTIN and a.name not in uv_names];allowed={x.name for x in point_colors+face_attrs+corner_colors+point_floats}
 if not allowed:return world_run(context,source,algorithm,*args)
 # A constant color per connected component survives every internal merge.
 # Components are mapped one-to-one before any result attribute is written.
 def components(m):
  parent=list(range(len(m.vertices)))
  def root(x):
   while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
   return x
  for edge in m.edges:
   a,b=edge.vertices;ra,rb=root(a),root(b)
   if ra!=rb:parent[rb]=ra
  return [root(i) for i in range(len(parent))]
 source_components=components(mesh) if point_colors or face_attrs or corner_colors or point_floats else [];component_set=set(source_components);color_values={}
 for a in point_colors:
  if not len(a.data):raise ValueError('点色彩没有数据：'+a.name)
  per_component={}
  for i,item in enumerate(a.data):
   linear=tuple(float(x) for x in item.color);encoded=tuple(float(x) for x in item.color_srgb) if a.data_type=='BYTE_COLOR' else None
   if not all(math.isfinite(x) for x in linear):raise ValueError('点色彩含非有限值：'+a.name)
   value=(linear,encoded);component=source_components[i]
   if component in per_component and per_component[component]!=value:raise ValueError('点色彩在同一连通区域内不一致，暂无法无损重构：'+a.name)
   per_component[component]=value
  color_values[a.name]={'type':a.data_type,'components':per_component}
 scalar_values={};affine_values={};affine_proof={}
 for a in point_floats:
  per_component={};variable=False
  if not len(a.data):raise ValueError('点域浮点属性没有数据：'+a.name)
  for i,item in enumerate(a.data):
   value=float(item.value);component=source_components[i]
   if not math.isfinite(value):raise ValueError('点域浮点属性含非有限值：'+a.name)
   value=(value,struct.pack('!f',value))
   if component in per_component and per_component[component][1]!=value[1]:variable=True
   per_component[component]=value
  if variable:
   if not affine_scalars_enabled or len(component_set)!=1:raise ValueError('点域浮点属性在同一连通区域内不一致：'+a.name)
   from .affine_scalar_exact import prove
   try:affine_values[a.name],affine_proof[a.name]=prove(mesh,a)
   except (ValueError,OverflowError,ZeroDivisionError) as exc:raise ValueError('点域浮点渐变无法证明精确仿射：'+a.name+' ('+str(exc)+')') from exc
  else:scalar_values[a.name]=per_component
 corner_values={};corner_needs_components=False
 for a in corner_colors:
  per_region={};per_material={}
  for poly in mesh.polygons:
   material=int(poly.material_index);component=source_components[poly.vertices[0]];key=(component,material)
   for loop_index in poly.loop_indices:
    item=a.data[loop_index];linear=tuple(float(x) for x in item.color);encoded=tuple(float(x) for x in item.color_srgb) if a.data_type=='BYTE_COLOR' else None
    if not all(math.isfinite(x) for x in linear):raise ValueError('面角颜色含非有限值：'+a.name)
    value=(linear,encoded)
    if key in per_region and per_region[key]!=value:raise ValueError('面角颜色在同一连通区域的材质区内不一致：'+a.name)
    if material in per_material and per_material[material]!=value:corner_needs_components=True
    per_region[key]=value;per_material[material]=value
  if not per_region:raise ValueError('面角颜色没有面数据：'+a.name)
  corner_values[a.name]={'type':a.data_type,'regions':per_region,'materials':per_material}
 face_maps={};face_global={};face_needs_components=False
 for a in face_attrs:
  mapping={};global_map={}
  for poly in mesh.polygons:
   material=int(poly.material_index);component=source_components[poly.vertices[0]];key=(component,material);value=int(a.data[poly.index].value)
   if key in mapping and mapping[key]!=value:raise ValueError('面分类在同一连通区域的材质区不一致，暂无法无损重构：'+a.name)
   if material in global_map and global_map[material]!=value:face_needs_components=True
   mapping[key]=value;global_map[material]=value
  face_maps[a.name]=mapping;face_global[a.name]=global_map
 def color_names(m):
  c=m.color_attributes;names=[x.name for x in c];return (names[c.active_color_index] if 0<=c.active_color_index<len(names) else None,names[c.render_color_index] if 0<=c.render_color_index<len(names) else None)
 active_name,render_name=color_names(mesh);working_mesh=None;working=None;result=None
 try:
  working_mesh=mesh.copy();working=source.copy();working.data=working_mesh;context.collection.objects.link(working)
  for name in allowed:
   attribute=working_mesh.attributes.get(name)
   if attribute is None:raise ValueError('属性副本缺失：'+name)
   working_mesh.attributes.remove(attribute)
  result,evidence=world_run(context,working,algorithm,*args,exact_affine_recovery=True) if affine_values else world_run(context,working,algorithm,*args);out=result.data
  output_components=None
  if point_colors or point_floats or face_needs_components or corner_needs_components:
   if len(component_set)==1:
    output_components=[next(iter(component_set))]*len(out.vertices)
   else:
    coords=[source.matrix_world@v.co for v in mesh.vertices];span=max(max(v[k] for v in coords)-min(v[k] for v in coords) for k in range(3));tol=max(span*3e-6,1e-7);tree=KDTree(len(coords))
    for i,co in enumerate(coords):tree.insert(co,i)
    tree.balance();output_components=[];used=set()
    for vertex in out.vertices:
     hits=tree.find_range(result.matrix_world@vertex.co,tol)
     if len(hits)!=1:raise ValueError('属性区域映射存在重合或歧义顶点')
     index=hits[0][1]
     if index in used:raise ValueError('属性区域映射不是一对一')
     used.add(index);output_components.append(source_components[index])
    result_components=components(out);forward={};reverse={}
    for src_id,dst_id in zip(output_components,result_components):
     if dst_id in forward and forward[dst_id]!=src_id:raise ValueError('输出连通区域混合源属性区域')
     if src_id in reverse and reverse[src_id]!=dst_id:raise ValueError('源属性区域被拆分')
     forward[dst_id]=src_id;reverse[src_id]=dst_id
    if set(reverse)!=component_set:raise ValueError('源属性区域未完整映射')
  for source_color in colors:
   name=source_color.name
   if name not in color_values and name not in corner_values:continue
   if out.attributes.get(name) is not None:raise ValueError('输出存在同名属性冲突：'+name)
   new_color=out.color_attributes.new(name=name,type=source_color.data_type,domain=source_color.domain)
   if new_color.name!=name:raise ValueError('输出属性名发生变化：'+name)
  for name,description in color_values.items():
   a=out.color_attributes[name]
   for item,component in zip(a.data,output_components):
    linear,encoded=description['components'][component]
    if encoded is None:item.color=linear
    else:item.color_srgb=encoded
   for item,component in zip(a.data,output_components):
    linear,encoded=description['components'][component]
    if tuple(float(x) for x in item.color)!=linear or (encoded is not None and tuple(float(x) for x in item.color_srgb)!=encoded):raise ValueError('点色彩恢复不精确：'+name)
  if affine_values:
   if any(float(source.matrix_world[i][j])!=float(result.matrix_world[i][j]) for i in range(4) for j in range(4)):raise ValueError('渐变映射时物体矩阵不完全一致')
   output_coords=[tuple(float(x) for x in v.co) for v in out.vertices]
   if len(set(output_coords))!=len(output_coords):raise ValueError('渐变输出顶点坐标存在歧义')
   for name,lookup in affine_values.items():
    if out.attributes.get(name) is not None:raise ValueError('输出存在同名属性冲突：'+name)
    if any(co not in lookup for co in output_coords):raise ValueError('渐变输出顶点不能与源顶点精确对应')
    a=out.attributes.new(name=name,type='FLOAT',domain='POINT')
    if a.name!=name:raise ValueError('输出属性名发生变化：'+name)
    for item,co in zip(a.data,output_coords):item.value=lookup[co]
    if any(struct.pack('!f',float(item.value))!=struct.pack('!f',lookup[co]) for item,co in zip(a.data,output_coords)):raise ValueError('渐变属性恢复不精确：'+name)
  for name,per_component in scalar_values.items():
   if out.attributes.get(name) is not None:raise ValueError('输出存在同名属性冲突：'+name)
   a=out.attributes.new(name=name,type='FLOAT',domain='POINT')
   if a.name!=name:raise ValueError('输出属性名发生变化：'+name)
   for item,component in zip(a.data,output_components):item.value=per_component[component][0]
   for item,component in zip(a.data,output_components):
    if struct.pack('!f',float(item.value))!=per_component[component][1]:raise ValueError('点域浮点属性恢复不精确：'+name)
  for name,description in corner_values.items():
   a=out.color_attributes[name]
   for poly in out.polygons:
    material=(output_components[poly.vertices[0]],int(poly.material_index)) if output_components is not None else int(poly.material_index);table=description['regions'] if output_components is not None else description['materials']
    if material not in table:raise ValueError('面角颜色材质区无法映射：'+name)
    linear,encoded=table[material]
    for loop_index in poly.loop_indices:
     item=a.data[loop_index]
     if encoded is None:item.color=linear
     else:item.color_srgb=encoded
   for poly in out.polygons:
    material=(output_components[poly.vertices[0]],int(poly.material_index)) if output_components is not None else int(poly.material_index);table=description['regions'] if output_components is not None else description['materials'];linear,encoded=table[material]
    for loop_index in poly.loop_indices:
     item=a.data[loop_index]
     if tuple(float(x) for x in item.color)!=linear or (encoded is not None and tuple(float(x) for x in item.color_srgb)!=encoded):raise ValueError('面角颜色恢复不精确：'+name)
  for name,mapping in face_maps.items():
   if out.attributes.get(name) is not None:raise ValueError('输出存在同名属性冲突：'+name)
   a=out.attributes.new(name=name,type='INT',domain='FACE')
   if a.name!=name:raise ValueError('输出属性名发生变化：'+name)
   for poly in out.polygons:
    key=(output_components[poly.vertices[0]],int(poly.material_index)) if output_components is not None else int(poly.material_index)
    table=mapping if output_components is not None else face_global[name]
    if key not in table:raise ValueError('输出区域无法映射面分类：'+name)
    a.data[poly.index].value=table[key]
   for poly in out.polygons:
    key=(output_components[poly.vertices[0]],int(poly.material_index)) if output_components is not None else int(poly.material_index)
    table=mapping if output_components is not None else face_global[name]
    if int(a.data[poly.index].value)!=table[key]:raise ValueError('面分类恢复失败：'+name)
  names=[x.name for x in out.color_attributes]
  if active_name is not None:
   if active_name not in names:raise ValueError('活动颜色层无法恢复')
   out.color_attributes.active_color_index=names.index(active_name)
  if render_name is not None:
   if render_name not in names:raise ValueError('渲染颜色层无法恢复')
   out.color_attributes.render_color_index=names.index(render_name)
  if color_names(out)!=(active_name,render_name):raise ValueError('颜色层活动或渲染状态无法恢复')
  evidence['preserved_named_attributes']={'component_constant_point_colors':list(color_values),'source_components':len(component_set),'component_material_face_classes':list(face_maps),'component_material_constant_corner_colors':list(corner_values),'component_constant_point_floats':list(scalar_values),'exact_planar_affine_point_floats':affine_proof,'active_color':active_name,'render_color':render_name};return result,evidence
 except Exception:
  if result is not None:
   data=result.data;bpy.data.objects.remove(result,do_unlink=True)
   if data.users==0:bpy.data.meshes.remove(data)
  raise
 finally:
  if working is not None:bpy.data.objects.remove(working,do_unlink=True)
  if working_mesh is not None and working_mesh.users==0:bpy.data.meshes.remove(working_mesh)

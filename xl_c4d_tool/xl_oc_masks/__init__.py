bl_info={"name":"XL · Cycles 材质","author":"XL","version":(0,23,0),"blender":(5,2,0),"location":"着色器编辑器 > N > c4d小工具","description":"追加本地 Cycles 原生中文材质组。可与原 XL 工具并用。","category":"Node"}
import bpy
from pathlib import Path
LABELS=('污渍','衰减','曲率','三平面映射','C4D噪波','木纹','砖瓦图案','大理石','投影坐标','实例范围','实例随机','实例颜色','实例图像坐标')
KEYS=['XL_OC_'+s for s in LABELS]
HELP=('污渍用于平滑遮罩。颗粒混色按遮挡逐次采样材质，适合接入混色系数。包含对象 2、隔离度 1 可穿过两层自身表面查找外部遮挡。','视角随相机变化。方向 90° 在直角处饱和，方向 180° 保留背面渐变。可接入凹凸法线。','前三口提取凹凸边缘。第四口只作接触对照，不受模式、容差和包含对象控制。','手动连接六向纹理，或选中一张图像纹理后用三平面按钮自动接线','10 种近似。灰度限制在 0 到 1，高动态灰度保留强度放大后超过 1 的值。','默认使用世界坐标。选中后可将木丝转向物体局部 X、Y 或 Z 轴。','默认读取 UV，未展开时可启用自动投影。六角按行分色，鱼鳞和三角按缝隙宽度收边。','变化为 0 时，偏移每 2π 循环一次。可输出灰度、颜色和脉络。','无需 UV，图像模式默认尺寸 2。各轴按原面方向投影，翻到背面也保持纹理朝向。')
HELP+=('按散布编号生成灰度，超过最大编号后从 0 循环。','同一编号和种子生成相同随机值，重排后保留差异。','自动读取散布点的线性颜色和透明度，缺色时使用回退值。','填写图片像素宽高，接图像纹理的矢量，插值用最近邻，延伸用扩展。')
LABELS += ('颜色转UVW',)
KEYS.append('XL_OC_颜色转UVW')
HELP += ('把线性 RGB 转为 OC 颜色投影坐标 (R, −B, G)，接入大理石的外接坐标。世界坐标无需转换。',)
LABELS += ('动态噪波',)
KEYS.append('XL_OC_动态噪波')
HELP += ('沿 XZ 平面采样原生三维噪波，调整时间或插入关键帧。图案与二维模式不同。',)
LABELS += ('动态噪波 · 独立种子',)
KEYS.append('XL_OC_动态噪波独立种子')
HELP += ('新建四维切片，种子与平面位置独立。图案与原动态噪波不同，种子范围 ±32767。',)
def rgb_to_uvw():
 for group in bpy.data.node_groups:
  if group.library is None and group.bl_idname=='ShaderNodeTree' and group.name.split('.')[0]==KEYS[13] and group.get('xl_oc_revision')=='xl-color-uvw-1':
   return group,False
 g=bpy.data.node_groups.new(KEYS[13],'ShaderNodeTree')
 try:
  g['xl_oc_revision']='xl-color-uvw-1'
  g.interface.new_socket(name='颜色',in_out='INPUT',socket_type='NodeSocketVector')
  g.interface.new_socket(name='坐标',in_out='OUTPUT',socket_type='NodeSocketVector')
  def create(typ,x,y,label=''):
   n=g.nodes.new(typ);n.location=(x,y);n.label=label;return n
  a=create('NodeGroupInput',-650,0)
  b=create('NodeGroupOutput',230,0)
  sp=create('ShaderNodeSeparateXYZ',-445,0,'拆分线性 RGB')
  neg=create('ShaderNodeMath',-225,-140,'蓝色取负')
  neg.operation='MULTIPLY';neg.inputs[1].default_value=-1
  c=create('ShaderNodeCombineXYZ',0,0,'组合 R、−B、G')
  for u,v in ((a.outputs[0],sp.inputs[0]),(sp.outputs[0],c.inputs[0]),(sp.outputs[2],neg.inputs[0]),(neg.outputs[0],c.inputs[1]),(sp.outputs[1],c.inputs[2]),(c.outputs[0],b.inputs[0])):
   g.links.new(u,v)
  return g,True
 except Exception:
  bpy.data.node_groups.remove(g)
  raise
def tree(ctx):
 sp=ctx.space_data
 if sp and sp.type=='NODE_EDITOR':
  if sp.tree_type!='ShaderNodeTree':return None
  t=sp.edit_tree
  return t if t and t.is_editable else None
 mat=getattr(ctx.object,'active_material',None)
 return mat.node_tree if mat and mat.node_tree and mat.node_tree.is_editable else None
LABELS+=('曲率 · 单距','大理石 · 漫反射')
KEYS.extend(['XL_OC_曲率_单距接触','XL_OC_大理石直连漫反射'])
HELP+=('可选墙角、台阶接触输出。光滑曲面建议沿用原曲率。','仅新增直连漫反射输出，零八度为黑色。保留原大理石、颜色和脉络输出。')
LABELS += ('噪波坐标',)
KEYS.append('XL_OC_噪波坐标')
HELP += ('世界坐标按 OC 三轴偏移、尺度转换，接噪波向量并启用外部向量。',)
LABELS += ('大理石 · 颜色投影变换',)
KEYS.append('XL_OC_颜色投影变换')
HELP += ('将线性 RGB 按 OC 默认旋转顺序和非零尺度转换为大理石外接坐标。接入坐标口并启用「使用外接坐标」，无需再接颜色转 UVW。',)
def asset(i):
 if i==19:
  from .uvw_transform import build
  return build()
 if i==18:
  from .noise_space import build
  return build()
 if i==16:
  from .contact_live import build
  return build()
 if i==17:
  from .marble_direct import build
  return build()
 if i==15:
  from .dynamic_seed import build
  return build()
 if i==14:
  from .dynamic_noise import build
  return build()
 if i==13:return rgb_to_uvw()
 name=KEYS[i]
 if i in (1,3,4,6,7,8) or i>=9:
  files={1:('XL_Falloff.blend','oc2027.1-r19'),7:('XL_Marble.blend','xl-marble-1'),8:('XL_Projection.blend','xl-projection-2'),3:('XL_Triplanar.blend','xl-triplanar-2'),4:('XL_Noise.blend','xl-noise-abs10-dent-hdr-4'),6:('XL_Tiles.blend','xl-tiles-2')}
  filename,revision=files.get(i,('XL_Instance.blend','xl-instance-1'))
  for group in bpy.data.node_groups:
   if (group.library is None and group.bl_idname=='ShaderNodeTree'
       and group.name.split('.')[0]==name and group.get('xl_oc_revision')==revision):
    return group,False
  with bpy.data.libraries.load(str(Path(__file__).with_name(filename)),link=False) as (src,dst):
   if name not in src.node_groups:raise RuntimeError('材质库中未找到 '+name)
   dst.node_groups=[name]
  group=dst.node_groups[0]
  group.use_fake_user=False
  return group,True
 for group in bpy.data.node_groups:
  if (i!=0 or group.get("xl_oc_variant")=="Q") and group.library is None and group.name.split('.')[0]==name and group.get('xl_oc_revision')==('oc2027.1-r17' if i==0 else 'oc2027.1-r5'):return group,False
 with bpy.data.libraries.load(str(Path(__file__).with_name("XL_OC_Assets.blend")),link=False) as (src,dst):
  if name not in src.node_groups:raise RuntimeError('节点库中未找到 '+name)
  dst.node_groups=[name]
 group=dst.node_groups[0];group.asset_clear();group.use_fake_user=False
 return group,True
class NODE_OT_xl_cycles_oc_material(bpy.types.Operator):
 bl_idname='node.xl_cycles_oc_material'
 bl_label='放置 XL 材质组'
 bl_options={'REGISTER','UNDO','BLOCKING'}
 depth_box:bpy.props.BoolProperty(default=False,options={'SKIP_SAVE','HIDDEN'})
 animated_box:bpy.props.BoolProperty(default=False,options={'SKIP_SAVE','HIDDEN'})
 idx:bpy.props.IntProperty(min=0,max=len(LABELS)-1,options={'SKIP_SAVE'})
 @classmethod
 def description(cls,context,properties):
  if properties.idx==4 and properties.depth_box:return '四维方格专用，深度与时间连续，格内图案会改变。'
  if properties.idx==4 and properties.animated_box:return '方格支持二维和四维动画。凹痕设类型 2，关闭四维后连续形变。两种模式均支持三轴近零尺度。'
  return HELP[properties.idx]
 @classmethod
 def poll(cls,context):return tree(context) is not None
 def add(self,ctx):
  t=tree(ctx);self.t=t;self.sel=[x for x in t.nodes if x.select];self.active=t.nodes.active
  if self.idx==4 and (self.animated_box or self.depth_box):
   from .motion2_coord import build as coordinates
   if self.depth_box:
    from .depth_edge import build
    from .depth_core import clean_time
   else:
    from .motion_edge import build
    from .motion2_time import clean_time
   coord=source=None
   added=created=False
   try:
    from .motion_check import find_complete
    self.g=find_complete(bpy.data.node_groups,self.depth_box)
    self.fresh=False
    if self.g is None:
     coord,added=coordinates()
     source,created=clean_time(Path(__file__).with_name('XL_Noise.blend'),KEYS[4])
     self.g,self.fresh=build(source,coord)
   except Exception as exc:
    for g,owned in ((source,created),(coord,added)):
     if owned and g.users==0:bpy.data.node_groups.remove(g)
    self.report({'WARNING'},'噪波组结构不兼容，未添加节点。'+type(exc).__name__)
    return False
   if self.fresh and not self.depth_box:
    self.g.name='XL_OC_方格与凹痕动画'
    self.g['xl_oc_revision']='xl-box-edge-time-16'
    self.g.description='方格连续时间。凹痕选类型 2 并关闭四维，时间驱动连续形变。'
   self.edge_children=[g for g,owned in ((source,created),(coord,added)) if owned]
  else:self.g,self.fresh=asset(self.idx)
  if self.g==t or self.g.contains_tree(t):
   if self.fresh and not self.g.users:
    bpy.data.node_groups.remove(self.g)
    for owned in getattr(self,'edge_children',()):
     if not owned.users:bpy.data.node_groups.remove(owned)
   self.report({'WARNING'},'不可将组放进自身');return False
  for x in self.sel:x.select=False
  self.n=t.nodes.new('ShaderNodeGroup');self.n.node_tree=self.g;self.n.width=270
  if self.idx==4 and self.animated_box and not self.depth_box:
   self.n.inputs['噪波类型'].default_value=0
   self.n.inputs['使用四维噪波'].default_value=True
  self.n.select=True;t.nodes.active=self.n
  return True
 def execute(self,context):
  if not self.add(context):return {'CANCELLED'}
  if context.space_data and context.space_data.type=='NODE_EDITOR':self.n.location=context.space_data.cursor_location
  else:self.n.location=(-620-330*(self.idx%3),540-850*(self.idx//3))
  return {'FINISHED'}
 def move(self,e):
  r=self.region;self.n.location=r.view2d.region_to_view(e.mouse_x-r.x,e.mouse_y-r.y)
 def invoke(self,context,event):
  self.region=next((r for r in context.area.regions if r.type=='WINDOW'),None)
  if not self.region or not self.add(context):return {'CANCELLED'}
  self.move(event);context.window_manager.modal_handler_add(self)
  context.area.header_text_set("左键放置  ·  右键或 Esc 取消")
  return {'RUNNING_MODAL'}
 def cancel(self,context):
  if self.n:
   self.t.nodes.remove(self.n);self.n=None
   for x in self.sel:x.select=True
   self.t.nodes.active=self.active
   if self.fresh and self.g.users==0:
    children={n.node_tree for n in self.g.nodes if n.type=='GROUP' and n.node_tree and n.node_tree.get('xl_dirt_ray')}
    bpy.data.node_groups.remove(self.g)
    children.update(getattr(self,'edge_children',()))
    for tree in children:
     if tree.users==0:bpy.data.node_groups.remove(tree)
  if context.area:context.area.header_text_set(None)
 def modal(self,context,event):
  if event.type in {'RIGHTMOUSE','ESC','WINDOW_DEACTIVATE'}:
   self.cancel(context);return {'CANCELLED'}
  if event.type=='MOUSEMOVE':self.move(event);context.area.tag_redraw()
  if event.type=='LEFTMOUSE' and event.value=='PRESS':
   self.move(event);context.area.header_text_set(None);return {'FINISHED'}
  return {'RUNNING_MODAL'}
class NODE_PT_xl_cycles_oc_materials(bpy.types.Panel):
 bl_label="XL · Cycles 材质"
 bl_space_type="NODE_EDITOR"
 bl_region_type="UI"
 bl_category="c4d小工具"
 @classmethod
 def poll(cls,context):return context.space_data.tree_type=='ShaderNodeTree'
 def draw(self,context):
  lay=self.layout;lay.operator_context='INVOKE_DEFAULT'
  if not tree(context):
   lay.label(text='请先打开可编辑材质',icon='INFO');return
  grid=lay.grid_flow(columns=2,row_major=True,even_columns=True,align=True)
  icons=['MOD_MASK','SHADING_RENDERED','MOD_BEVEL','ORIENTATION_NORMAL','MOD_NOISE','MATCUBE','TEXTURE','MATERIAL']
  # The original OC texture section owns Dirt and Falloff. Keep asset indices stable.
  for i,label in enumerate(LABELS[2:8], start=2):
   grid.operator('node.xl_cycles_oc_material',text=label,icon=icons[i]).idx=i
  coords=lay.grid_flow(columns=2,row_major=True,even_columns=True,align=True)
  coords.operator('node.xl_cycles_oc_material',text='投影坐标',icon='UV').idx=8
  coords.operator('node.xl_cycles_oc_material',text='颜色转 UVW',icon='COLOR').idx=13
  lay.operator('node.xl_cycles_oc_material',text='动态噪波',icon='MOD_NOISE').idx=14
  lay.operator('node.xl_cycles_oc_material',text=LABELS[15],icon='MOD_NOISE').idx=15
  alt=lay.grid_flow(columns=2,row_major=True,even_columns=True,align=True)
  alt.operator('node.xl_cycles_oc_material',text=LABELS[16],icon='MOD_BEVEL').idx=16
  alt.operator('node.xl_cycles_oc_material',text=LABELS[17],icon='MATERIAL').idx=17
  lay.operator('node.xl_cycles_oc_material',text=LABELS[18],icon='ORIENTATION_GLOBAL').idx=18
  if tree(context) and quick_index(tree(context).nodes.active) in (7,17):
   lay.operator('node.xl_cycles_oc_material',text=LABELS[19],icon='ORIENTATION_GLOBAL').idx=19
  if contact_adaptive.XL_OT_contact_adaptive.poll(context):
   lay.operator('node.xl_contact_adaptive',icon='NODETREE')
  if contact_first.XL_OT_contact_first.poll(context):
   lay.operator('node.xl_contact_first',icon='NODETREE')
  else:
   n=tree(context).nodes.active
   if n and n.select and n.type=='GROUP' and n.node_tree and n.node_tree.get('xl_oc_revision') in ('xl-curvature-contact-183','xl-curvature-preview-569',contact_preview.ANGLE_REV,contact_preview.COLOR_REV):
    flag=n.inputs.get('仅切面换侧')
    flip=n.inputs.get('反转法线')
    if flag and flip and n.outputs.get('切面首击'):
     box=lay.box()
     box.label(text='切面首击 · 全部物体',icon='NODETREE')
     if not flag.is_linked:
      row=box.row()
      row.enabled=flip.is_linked or bool(flip.default_value)
      row.prop(flag,'default_value',text='仅切面换侧')
     if not flip.is_linked and not flip.default_value:
      box.label(text='开启反转法线后可换侧')
     if contact_preview.XL_OT_contact_preview.poll(context):
      box.operator('node.xl_contact_preview',text='添加快速预览 · 12 射线',icon='ADD')
      if contact_preview.XL_OT_contact_angle.poll(context):
       box.operator('node.xl_contact_angle',text='添加角向扩散 · 24 射线',icon='ADD')
       box.operator('node.xl_color_angle',text='新建彩色半径副本',icon='DUPLICATE')
     elif n.node_tree.get('xl_oc_revision')==contact_preview.COLOR_REV:
      red=n.inputs.get(contact_preview.USE_RED)
      color=n.inputs.get(contact_preview.COLOR)
      if red and not red.is_linked:
       box.prop(red,'default_value',text='角向使用红通道')
      if color and not color.is_linked:
       box.label(text='颜色接「角向彩色半径图」',icon='INFO')
      box.label(text='将「角向扩散 · 24」接到材质')
     elif n.node_tree.get('xl_oc_revision')==contact_preview.ANGLE_REV:
      side=n.inputs.get(contact_preview.SIDE)
      if side and not side.is_linked:
       row=box.row()
       row.enabled=flip.is_linked or bool(flip.default_value) or not side.default_value
       row.prop(side,'default_value',text='角向反转仅换侧')
      angle=n.outputs.get(contact_preview.KEY)
      first=n.outputs['切面首击']
      if angle and contact_preview.XL_OT_switch_angle.poll(context):
       route='切回切面首击' if angle.is_linked else '使用角向扩散'
       count=len(angle.links) if angle.is_linked else len(first.links)
       box.operator('node.xl_switch_angle',text=f'{route} · {count} 路',icon='NODETREE')
      elif angle:
       box.label(text='可手动连接角向扩散输出',icon='INFO')
      if angle and not angle.is_linked:
       box.operator('node.xl_restore_angle',text='恢复角向扩散前的组',icon='LOOP_BACK')
     elif contact_preview.XL_OT_restore_contact.poll(context):
      fast=n.outputs.get(contact_preview.TITLE)
      linked=bool(fast and fast.is_linked)
      if linked:
       box.operator('node.xl_finalize_contact',text=f'切回定稿 · {len(fast.links)} 路',icon='NODETREE')
      else:
       box.label(text='预览接「切面预览 · 12」',icon='INFO')
      row=box.row()
      row.enabled=bool(fast) and not linked
      row.operator('node.xl_restore_contact',text='恢复预览前的曲率组',icon='LOOP_BACK')
  motion=lay.operator('node.xl_cycles_oc_material',text='方格与凹痕动画',icon='NODETREE')
  motion.idx=4
  motion.animated_box=True
  depth=lay.operator('node.xl_cycles_oc_material',text='四维方格 · 空间动画',icon='NODETREE')
  depth.idx=4
  depth.depth_box=True
  if XL_OT_order_key.poll(context):
   lay.operator('node.xl_noise_order_key',icon='KEY_HLT')
  if XL_OT_depth_seed.poll(context):
   lay.operator('node.xl_depth_seed',icon='DUPLICATE')
  draw_tools(lay,context)
  if wood_upgrade.XL_OT_wood_optional.poll(context):
   lay.operator('node.xl_wood_optional',text='木丝噪声控制',icon='NODETREE')
  elif wood_cover.XL_OT_wood_cover.poll(context):
   lay.operator('node.xl_wood_cover',text='添加木丝覆盖年轮',icon='NODETREE')
  lay.separator()
  lay.label(text='散布 · 实例着色')
  instances=lay.grid_flow(columns=2,row_major=True,even_columns=True,align=True)
  for idx,icon in enumerate(('IPO_LINEAR','RNDCURVE','COLOR','IMAGE_DATA'),start=9):
   instances.operator('node.xl_cycles_oc_material',text=LABELS[idx],icon=icon).idx=idx
  lay.operator("node.xl_instance_attribute", icon='PROPERTIES')
  draw_reference(lay,context)
  draw_decode(lay,context)
  draw_sequence(lay,context)
from .order_key import XL_OT_order_key
from .depth_seed import XL_OT_depth_seed
from .custom1163 import XL_OT_instance_attribute
from .quick_tools import CLASSES, draw_tools, index as quick_index
from .instance_reference_ui import CLASSES as REF_CLASSES, draw_reference
from .instance_decode import XL_OT_instance_decode, XL_OT_instance_snapshot, draw_decode
from .instance_sequence import XL_OT_instance_sequence, draw_sequence
INSTANCE_EXTRA=(XL_OT_instance_decode,XL_OT_instance_snapshot,XL_OT_instance_sequence)
from . import wood_upgrade, wood_cover, contact_adaptive, contact_first, contact_preview
def register():
 for cls in (NODE_OT_xl_cycles_oc_material,XL_OT_depth_seed,XL_OT_order_key,XL_OT_instance_attribute,*CLASSES,*REF_CLASSES,*INSTANCE_EXTRA,wood_upgrade.XL_OT_wood_optional,wood_cover.XL_OT_wood_cover,contact_adaptive.XL_OT_contact_adaptive,contact_first.XL_OT_contact_first,contact_preview.XL_OT_contact_preview,contact_preview.XL_OT_restore_contact,contact_preview.XL_OT_finalize_contact,contact_preview.XL_OT_contact_angle,contact_preview.XL_OT_color_angle,contact_preview.XL_OT_switch_angle,contact_preview.XL_OT_restore_angle,NODE_PT_xl_cycles_oc_materials):bpy.utils.register_class(cls)
def unregister():
 for cls in (NODE_PT_xl_cycles_oc_materials,contact_preview.XL_OT_restore_angle,contact_preview.XL_OT_switch_angle,contact_preview.XL_OT_color_angle,contact_preview.XL_OT_contact_angle,contact_preview.XL_OT_finalize_contact,contact_preview.XL_OT_restore_contact,contact_preview.XL_OT_contact_preview,contact_first.XL_OT_contact_first,contact_adaptive.XL_OT_contact_adaptive,wood_cover.XL_OT_wood_cover,wood_upgrade.XL_OT_wood_optional,*reversed(INSTANCE_EXTRA),*reversed(REF_CLASSES),*reversed(CLASSES),XL_OT_instance_attribute,XL_OT_order_key,XL_OT_depth_seed,NODE_OT_xl_cycles_oc_material):bpy.utils.unregister_class(cls)

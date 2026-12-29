"""Context controls for XL shader groups. Existing links have priority."""
import bpy
import math
from .triplanar_wiring import build_triplanar_from_image
from .instance_image_helper import add_instance_image, image_dimensions

PICKS={
    2: (('模式', ('全部','凹部','凸部')), ('包含对象', ('全部','仅自身','仅其他'))),
    3: (('坐标空间', ('物体','OC 世界')),),
    4: (('噪波类型', ('平滑方格','噪波','凹痕','湍流','扭曲湍流','脊状分形','细胞','细胞色块','最近距离','次近距离')),),
    6: (('模式', ('错缝砖','八角花砖','六角','鱼鳞','三角','随机晶格')),),
    8: (('坐标空间', ('物体','OC 世界')),),
}

def index(node):
    if not node or node.type!='GROUP' or not node.node_tree:
        return -1
    from . import KEYS
    group=node.node_tree
    name=group.name.split('.')[0]
    if not group.get('xl_oc_revision') or name not in KEYS:
        return -1
    return KEYS.index(name)

def active(ctx):
    from . import tree
    t=tree(ctx)
    n=t.nodes.active if t else None
    return t,n if n and n.select else None

def paired(tri):
    """Accept three through six samplers only if the entire chain is dedicated."""
    if not tri or tri.mute or index(tri) != 3:
        return None

    def incoming(socket):
        if not socket or not socket.enabled or len(socket.links) != 1:
            return None
        edge = socket.links[0]
        if edge.is_muted or not edge.is_valid or edge.from_node.mute:
            return None
        return edge.from_socket

    projections = set()
    samplers = set()
    expected_inputs = set()
    expected_outputs = set()
    for axis in 'XYZ':
        for sign in '正负':
            texture = tri.inputs.get(sign + axis + '纹理')
            color = incoming(texture)
            if not color or color.node.type != 'TEX_IMAGE' or color != color.node.outputs.get('Color'):
                return None
            image = color.node
            vector = image.inputs.get('Vector')
            projected = incoming(vector)
            if not projected or index(projected.node) != 8 or projected.name != axis + '投影向量':
                return None
            samplers.add(image)
            projections.add(projected.node)
            expected_inputs.add((projected, vector))
            expected_outputs.add((color, texture))
    if len(projections) != 1:
        return None

    def destinations(nodes):
        return {(edge.from_socket, edge.to_socket) for node in nodes
                for socket in node.outputs for edge in socket.links}

    if destinations(projections) != expected_inputs or destinations(samplers) != expected_outputs:
        return None
    return next(iter(projections))


def choose(t,node):
    for n in t.nodes:
        n.select=(n==node)
    t.nodes.active=node

def restore(t,before,groups,sel,act):
    for n in set(t.nodes)-before:
        t.nodes.remove(n)
    for g in set(bpy.data.node_groups)-groups:
        if not g.users and not g.library:bpy.data.node_groups.remove(g)
    for n in t.nodes:n.select=n in sel
    t.nodes.active=act

def remember(t):
    return set(t.nodes),set(bpy.data.node_groups),{n for n in t.nodes if n.select},t.nodes.active

def origin(node):
    return tuple(getattr(node,'location_absolute',node.location))

def origin_below(t,original,source):
    # New nodes remain outside any pre-existing frame, in canvas coordinates.
    x,y=origin(source)
    floor=min([y]+[origin(n)[1]-max(n.dimensions.y,350) for n in original if abs(origin(n)[0]-x)<1200])
    return x,floor-100

class XL_OT_image_setup(bpy.types.Operator):
    bl_idname='node.xl_oc_image_setup'
    bl_label='从图像纹理创建接线'
    bl_options={'REGISTER','UNDO'}
    kind:bpy.props.EnumProperty(items=[('TRI','三平面',''),('INSTANCE','实例着色','')],options={'SKIP_SAVE'})
    @classmethod
    def description(cls,ctx,props):
        if props.kind=='INSTANCE':return '按所选图片的实际宽高生成实例坐标和最近邻纹理，保留原节点及接线'
        return '同一张图片沿三轴投影，自动接好六向混合。无需 UV，保留原节点及接线'
    def execute(self,ctx):
        from . import asset
        t,src=active(ctx)
        if not src or src.type!='TEX_IMAGE':
            self.report({'WARNING'},'请选中一个带图片的图像纹理节点')
            return {'CANCELLED'}
        saved=remember(t)
        try:
            image_dimensions(src.image)
            if src.image.source not in {'FILE','GENERATED'}:
                raise ValueError('请选择静态图片或生成图像')
            def load(i):
                g,new=asset(i)
                if not g or g==t or g.contains_tree(t):raise ValueError('不能在当前节点组内递归接线')
                return g,new
            x,y=origin_below(t,saved[0],src)
            if self.kind=='TRI':
                result=build_triplanar_from_image(t,src,load)
                projection=result['projection'];out=result['triplanar']
                projection.width=225;out.width=240
                projection.location=(x,y-315);out.location=(x+635,y-275)
                for i,n in enumerate(result['images']):
                    n.location=(x+290,y-i*335)
                    n.width=250
            else:
                coord,out=add_instance_image(t,src,load)
                coord.width=220;coord.location=(x,y)
                out.location=(x+290,y);out.width=245
            choose(t,out)
        except Exception as e:
            restore(t,*saved)
            self.report({'WARNING'},str(e))
            return {'CANCELLED'}
        return {'FINISHED'}

class XL_OT_pick_mode(bpy.types.Operator):
    bl_idname='node.xl_oc_pick_mode'
    bl_label='切换材质模式'
    bl_description='设置当前节点的参数，保留已有连线'
    bl_options={'UNDO'}
    key:bpy.props.StringProperty(options={'SKIP_SAVE'})
    idx:bpy.props.IntProperty(options={'SKIP_SAVE'})
    value:bpy.props.IntProperty(options={'SKIP_SAVE'})
    def execute(self,ctx):
        t,n=active(ctx)
        opts=dict(PICKS.get(self.idx,())).get(self.key,())
        if index(n)!=self.idx or not 0<=self.value<len(opts):return {'CANCELLED'}
        targets=[n]
        if self.idx==3:
            proj=paired(n)
            if proj:targets.append(proj)
        elif self.idx==8:
            linked=[q for q in t.nodes if index(q)==3 and paired(q)==n]
            if len(linked)==1:targets.extend(linked)
        sockets=[q.inputs.get(self.key) for q in targets]
        if any(not s or s.is_linked or not s.enabled for s in sockets):
            self.report({'WARNING'},'参数正由外接节点控制或当前不可用')
            return {'CANCELLED'}
        old=[s.default_value for s in sockets]
        try:
            for s in sockets:s.default_value=self.value
        except Exception as e:
            for s,v in zip(sockets,old):
                if s.default_value!=v:s.default_value=v
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        return {'FINISHED'}

class XL_OT_wood_axis(bpy.types.Operator):
    bl_idname='node.xl_oc_wood_axis'
    bl_label='木纹走向'
    bl_description='沿物体局部轴排列木丝。世界使用原来的世界坐标，保留外接节点'
    bl_options={'UNDO'}
    axis:bpy.props.EnumProperty(items=[(v,v,'') for v in ('X','Y','Z','WORLD')],options={'SKIP_SAVE'})
    def execute(self,ctx):
        t,n=active(ctx)
        if index(n)!=5:return {'CANCELLED'}
        coord=n.inputs.get('坐标');enabled=n.inputs.get('使用外接坐标')
        if not coord or not enabled or enabled.is_linked:return {'CANCELLED'}
        from .wood_axis_guard import has_axis_animation
        if has_axis_animation(t, coord, enabled, self.axis):
            self.report({'WARNING'}, '木纹方向已有动画或驱动，已保留原设置')
            return {'CANCELLED'}
        if self.axis=='WORLD':
            enabled.default_value=False
            return {'FINISHED'}
        mapping=coord.links[0].from_node if coord.is_linked else None
        if mapping and (mapping.type!='MAPPING' or not mapping.get('xl_wood_axis')
                        or not mapping.inputs['Vector'].is_linked or mapping.inputs['Vector'].links[0].from_node.type!='TEX_COORD'
                        or mapping.inputs['Rotation'].is_linked or len(mapping.outputs[0].links)!=1):
            self.report({'WARNING'},'已有自定义坐标，未改动原接线')
            return {'CANCELLED'}
        saved=remember(t);was=enabled.default_value
        old=tuple(mapping.inputs['Rotation'].default_value) if mapping else None
        try:
            if not mapping:
                x,y=origin(n)
                tex=t.nodes.new('ShaderNodeTexCoord');tex.location=(x-540,y-260)
                mapping=t.nodes.new('ShaderNodeMapping');mapping.width=210
                mapping.location=(x-275,y-260);mapping.label='木纹 · 局部方向'
                mapping['xl_wood_axis']=True
                t.links.new(tex.outputs['Object'],mapping.inputs['Vector'])
                t.links.new(mapping.outputs[0],coord)
            mapping.inputs['Rotation'].default_value={'X':(0,0,math.pi/2),'Y':(0,0,0),'Z':(-math.pi/2,0,0)}[self.axis]
            enabled.default_value=True;choose(t,n)
        except Exception as e:
            if old is not None:mapping.inputs['Rotation'].default_value=old
            enabled.default_value=was;restore(t,*saved)
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        return {'FINISHED'}

class XL_OT_tile_layout(bpy.types.Operator):
    bl_idname='node.xl_oc_tile_layout'
    bl_label='接入 UV 布局'
    bl_description='对活动 UV 围绕中心调整倍率、旋转和偏移，保留已接入的自定义坐标'
    bl_options={'UNDO'}
    def execute(self,ctx):
        from .tile_uv import build_uv_group
        t,n=active(ctx)
        if index(n)!=6:return {'CANCELLED'}
        c=n.inputs.get('坐标');use=n.inputs.get('使用外接坐标')
        if not c or not use or use.is_linked:return {'CANCELLED'}
        from .animated_inputs import has_animation
        if has_animation(t,{s.path_from_id('default_value') for s in (c,use)}):
            self.report({'WARNING'},'砖瓦坐标已有动画或驱动，已保留原设置')
            return {'CANCELLED'}
        if c.is_linked:
            existing=c.links[0].from_node
            if existing.type=='GROUP' and existing.node_tree and existing.node_tree.get('xl_oc_revision')=='xl-tile-uv-1':
                use.default_value=True;choose(t,existing)
                return {'FINISHED'}
            self.report({'WARNING'},'已接入自定义坐标，原接线保持不变')
            return {'CANCELLED'}
        saved=remember(t);prior=use.default_value
        try:
            g,_=build_uv_group()
            if g==t or g.contains_tree(t):raise ValueError('不能在布局组内递归接线')
            uv=t.nodes.new('ShaderNodeGroup');uv.node_tree=g;uv.width=220
            x,y=origin(n);uv.location=(x-290,y-180)
            t.links.new(uv.outputs['坐标'],c)
            use.default_value=True;choose(t,uv)
        except Exception as e:
            use.default_value=prior;restore(t,*saved)
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        return {'FINISHED'}

class XL_OT_color_position(bpy.types.Operator):
    bl_idname='node.xl_oc_color_position'
    bl_label='接入颜色转 UVW'
    bl_description='把颜色映射为 (R, −B, G) 并接入大理石，保留已有的坐标连线'
    bl_options={'UNDO'}
    def execute(self,ctx):
        from . import asset
        t,n=active(ctx)
        if index(n)!=7:return {'CANCELLED'}
        c=n.inputs.get('坐标');use=n.inputs.get('使用外接坐标')
        if not marble_available(t,n):return {'CANCELLED'}
        saved=remember(t);prior=use.default_value
        try:
            g,_=asset(13)
            if g==t or g.contains_tree(t):raise ValueError('不能在转换组内递归接线')
            a=t.nodes.new('ShaderNodeGroup');a.node_tree=g;a.width=215
            x,y=origin(n);a.location=(x-275,y-170)
            t.links.new(a.outputs[0],c);use.default_value=True;choose(t,a)
        except Exception as e:
            use.default_value=prior;restore(t,*saved)
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        return {'FINISHED'}

from .marble_projection import XL_OT_marble_projection, available as marble_available
from .triplanar_rgba import XL_OT_triplanar_rgba
from .tile_sync import XL_OT_tile_sync, draw_sync
from .triplanar_normal_clip import XL_OT_triplanar_normal_clip
from .row_edge import XL_OT_row_edge, draw_row
from .seam_bump_safe import XL_OT_seam_bump
from .triplanar_surface import XL_OT_triplanar_surface
from .corner_normals import XL_OT_corner_normal
CLASSES=(XL_OT_marble_projection,XL_OT_corner_normal,XL_OT_triplanar_surface,XL_OT_triplanar_rgba,XL_OT_image_setup,XL_OT_pick_mode,XL_OT_wood_axis,XL_OT_tile_layout,XL_OT_color_position,XL_OT_tile_sync,XL_OT_triplanar_normal_clip,XL_OT_row_edge,XL_OT_seam_bump)

from .cycle_ui import TILE_CLASSES, draw_tile_extras
CLASSES=(*CLASSES,*TILE_CLASSES)

def draw_tools(lay,ctx):
    t,node=active(ctx)
    if not node:return
    if node.type=='TEX_IMAGE':
        box=lay.box()
        if not node.image:
            box.label(text='先在图像纹理中选择图片',icon='INFO');return
        box.label(text='从所选图片创建',icon='IMAGE_DATA')
        row=box.row(align=True)
        row.operator('node.xl_oc_image_setup',text='三平面').kind='TRI'
        row.operator('node.xl_oc_image_setup',text='实例图').kind='INSTANCE'
        box.operator('node.xl_triplanar_rgba',text='三平面贴图（含 Alpha）')
        if node.extension=='CLIP' and node.image.colorspace_settings.is_data:
            box.operator('node.xl_triplanar_normal_clip',text='三平面 · 裁剪法线颜色')
        return
    if node.type=='GROUP' and node.node_tree and node.node_tree.get('xl_oc_revision') in {'xl-normal-uvless-surface-1','xl-corner-private-v1'} and node.inputs.get('切线法线颜色'):
        row=lay.row(align=True)
        row.operator('node.xl_corner_normal',text='启用面角法线').remove=False
        row.operator('node.xl_corner_normal',text='移除面角法线').remove=True
        return
    idx=index(node)
    if idx==3 or (node.type=='GROUP' and node.node_tree and node.node_tree.get('xl_clip_normal')==1):
        lay.operator('node.xl_triplanar_surface',text='三平面 · 无 UV 法线').black_border=False
        if node.node_tree.get('xl_clip_normal')==1:
            lay.operator('node.xl_triplanar_surface',text='无 UV 法线（保留黑边）').black_border=True
    if idx not in (*PICKS.keys(),5,7,14,17):return
    box=lay.box()
    from . import LABELS
    box.label(text=LABELS[idx],icon='NODETREE')
    for key,items in PICKS.get(idx,()):
        s=node.inputs.get(key)
        if not s:continue
        if idx==2:box.label(text=key)
        if s.is_linked:
            box.label(text=key+'由连线控制',icon='LINKED');continue
        grid=box.grid_flow(columns=3 if len(items)%3==0 else 2,row_major=True,even_columns=True,align=True)
        for i,label in enumerate(items):
            p=grid.operator('node.xl_oc_pick_mode',text=label,depress=(s.default_value==i))
            p.idx=idx;p.key=key;p.value=i
    if idx==2:
        box.label(text='范围只影响前三个输出',icon='INFO')
    elif idx==3 and paired(node):
        box.label(text='切换时同步投影坐标',icon='LINKED')
    elif idx==8 and any(index(q)==3 and paired(q)==node for q in t.nodes):
        box.label(text='切换时同步三平面混合',icon='LINKED')
    elif idx==5:
        box.label(text='木丝走向')
        row=box.row(align=True)
        for axis in ('WORLD','X','Y','Z'):
            row.operator('node.xl_oc_wood_axis',text='世界' if axis=='WORLD' else axis).axis=axis
    elif idx==6:
        box.operator('node.xl_oc_tile_layout',icon='UV')
        draw_sync(box,node)
        draw_tile_extras(box,node,ctx)
        box.operator('node.xl_oc_seam_bump',icon='NORMALS_FACE')
    elif idx in (7,17):
        if idx==7 and node.inputs.get('坐标') and not node.inputs['坐标'].is_linked:
            box.operator('node.xl_oc_color_position',icon='COLOR')
        box.operator('node.xl_marble_projection',text='投影与缩放…',icon='ORIENTATION_GLOBAL')
    elif idx==14:
        for key in ('时间','细节'):
            socket=node.inputs.get(key)
            if socket and not socket.is_linked:box.prop(socket,'default_value',text=key)

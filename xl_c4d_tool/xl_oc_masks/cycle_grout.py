"""Opt-in raw render UV ramp. No changes to tile coordinates or arbitrary linked colors."""
import bpy
KEY='缝隙色'

def has_motion(tree,color):
    ad=tree.animation_data
    if not ad:return False
    path=color.path_from_id('default_value')
    def touches(curves):return any(f.data_path==path for f in curves)
    def action(owner):
        act=owner.action
        if not act:return False
        slot=owner.action_slot
        return any(touches(bag.fcurves)
                   for layer in act.layers for strip in layer.strips for bag in strip.channelbags
                   if slot is None or bag.slot_handle==slot.handle)
    def nla(strips):
        return any((s.type=='CLIP' and action(s)) or (s.type=='META' and nla(s.strips)) for s in strips)
    return touches(ad.drivers) or action(ad) or any(nla(track.strips) for track in ad.nla_tracks)

def uv_hint(context,tree):
    obj=getattr(context,'object',None)
    if not obj or obj.type!='MESH' or not obj.active_material or obj.active_material.node_tree!=tree:
        return '请确认材质使用对象的渲染 UV'
    layer=next((v for v in obj.data.uv_layers if v.active_render),None)
    if not layer:return '当前原网格无渲染 UV，请检查求值结果'
    if len(obj.data.uv_layers)>1 or len(obj.material_slots)>1:
        return '当前对象渲染 UV · '+layer.name
    return ''

def is_repeat(node):
    def source(pin):
        if not pin or not pin.is_linked or pin.links[0].is_muted:return None
        p=pin.links[0].from_socket
        return None if p.node.mute else p
    end=source(node.inputs.get(KEY))
    if not end or end.node.type!='MATH' or end.node.operation!='FRACT' or not end.node.get('xl_repeat_grout'):return False
    x=source(end.node.inputs[0])
    if not x or x.node.type!='SEPXYZ' or x.name!='X':return False
    uv=source(x.node.inputs[0])
    return bool(uv and uv.node.type=='TEX_COORD' and uv.name=='UV' and not uv.node.from_instancer)

def add_repeat(tree,node):
    if not tree or tree.library or not tree.is_editable or not node or node.id_data!=tree or node.mute:
        raise ValueError('请选中可编辑的本地砖瓦节点')
    color=node.inputs.get(KEY)
    if not color or color.type!='RGBA' or color.is_linked or not color.enabled:
        raise ValueError('缝隙色已连接或不可用，保留原接线')
    if has_motion(tree,color):
        raise ValueError('缝隙色已有关键帧或驱动，保留原动画')
    x=node.location.x-705;y=node.location.y-390
    for n in tree.nodes:
        if n.parent==node.parent and n.location.x+n.width>x-40 and n.location.x<node.location.x:
            y=min(y,n.location.y-max(n.dimensions.y,315)-40)
    created=[]
    try:
        def make(typ,label,dx):
            n=tree.nodes.new(typ);created.append(n)
            n.parent=node.parent;n.location=(x+dx,y);n.width=185;n.label=label;return n
        uv=make('ShaderNodeTexCoord','渲染 UV',0)
        sep=make('ShaderNodeSeparateXYZ','横向 U',235)
        fract=make('ShaderNodeMath','循环渐变 · 缝色',470);fract.operation='FRACT'
        for a,b in [(uv.outputs['UV'],sep.inputs[0]),(sep.outputs[0],fract.inputs[0]),(fract.outputs[0],color)]:
            if not tree.links.new(a,b).is_valid:raise ValueError('无法添加渐变接线')
        fract['xl_repeat_grout']=True
        from .cycle_gradient import CYCLE,STAMP
        flag=node.inputs.get(CYCLE)
        if flag and node.node_tree.get('xl_gradient_revision')==STAMP and not flag.is_linked and not has_motion(tree,flag):
            flag.default_value=True
        return fract
    except Exception:
        for n in reversed(created):tree.nodes.remove(n)
        raise

class XL_OT_repeat_grout(bpy.types.Operator):
    bl_idname='node.xl_oc_repeat_grout'
    bl_label='缝色接入 U 循环渐变'
    bl_description='使用渲染 UV 的 U 小数部分，含负坐标。独立于砖瓦布局，断开后恢复原缝色'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        t,n=active(context)
        if index(n)!=6:return {'CANCELLED'}
        try:add_repeat(t,n)
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        for q in t.nodes:q.select=q==n
        t.nodes.active=n
        return {'FINISHED'}

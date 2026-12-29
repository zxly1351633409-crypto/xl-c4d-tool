from .animation_copy import isolate_actions,discard_unused
"""Optional signed normal output for textured grout on staggered bricks."""
import bpy
from .brick_relative import NAME,REV,DISTANCE,REFERENCE_HEIGHT
STAMP='xl-brick-gradient-signed-v2'
CYCLE='循环 U 断点保护'
OUTPUT='渐变缝色法线'
HEIGHT='渐变法线高度'
def build_gradient(src):
    if src.library or src.get('xl_relative_red')!=REV or src.interface.items_tree.get(OUTPUT) or src.interface.items_tree.get(HEIGHT):
        raise ValueError('需要本地砖色相对高度组，且没有同名输出')
    g=src.copy()
    try:
        g.name='XL_OC_砖瓦图案.渐变缝色'
        g.use_fake_user=False;g['xl_gradient_revision']=STAMP
        nodes=g.nodes;link=g.links.new
        out=next(n for n in nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        def source(name):
            p=out.inputs[name]
            if not p.is_linked or p.links[0].is_muted:raise ValueError('原有输出已改动')
            return p.links[0].from_socket
        col,seam,old=[source(k) for k in ['颜色','缝隙',NAME]]
        x,y=out.location
        def add(typ,label,dx,dy):
            n=nodes.new('ShaderNode'+typ);n.label=label;n.location=(x+dx,y+dy);n.width=190;return n
        h=g.interface.new_socket(name=HEIGHT,in_out='INPUT',socket_type='NodeSocketFloat')
        h.default_value=REFERENCE_HEIGHT;h.description='只控制渐变缝色法线，零为平面，负值反转，默认 0.01。不会改动原凹凸接线'
        protect=g.interface.new_socket(name=CYCLE,in_out='INPUT',socket_type='NodeSocketBool')
        protect.default_value=False
        protect.description='仅在缝色红值与渲染 UV 的 U 小数部分一致时抑制跨周期假峰'
        i=nodes.new('NodeGroupInput');i.location=(x-1460,y-2450)
        for p in i.outputs:p.hide=p.name not in ('缝隙宽度','模式',HEIGHT,CYCLE)
        def bump(sock,distance,label,dy):
            n=add('Bump',label,-1150,dy)
            n.inputs['Distance'].default_value=distance;n.inputs['Filter Width'].default_value=.1
            link(sock,n.inputs['Height']);return n.outputs[0]
        original=bump(old,DISTANCE,'原相对高度 · 过缝',-1440)
        red=add('SeparateColor','可见色红通道',-1450,-1790)
        link(col,red.inputs[0])
        visible=bump(red.outputs[0],REFERENCE_HEIGHT,'连续区域 · 可见颜色',-1770)
        scale=add('Math','过缝相对距离',-1460,-1490);scale.operation='MULTIPLY'
        link(i.outputs[HEIGHT],scale.inputs[0]);scale.inputs[1].default_value=DISTANCE/REFERENCE_HEIGHT
        link(scale.outputs[0],original.node.inputs['Distance'])
        link(i.outputs[HEIGHT],visible.node.inputs['Distance'])
        cell=nodes.get('White Noise Texture.001')
        if not cell or cell.type!='TEX_WHITE_NOISE' or not cell.inputs[0].is_linked or cell.inputs[0].links[0].from_node!=nodes.get('Combine XYZ.001'):
            raise ValueError('原错缝砖格号已改动，保留已有接线')
        tag=add('Math','砖格标记',-1670,-2080);tag.operation='ADD'
        link(cell.outputs['Value'],tag.inputs[0]);tag.inputs[1].default_value=1.
        marker=add('Mix','缝内统一标记',-1430,-2060);marker.data_type='FLOAT'
        link(seam,marker.inputs[0]);link(tag.outputs[0],marker.inputs[2]);marker.inputs[3].default_value=0.
        uv=add('TexCoord','渲染 UV',-2670,-2410)
        ux=add('SeparateXYZ','原始 U',-2430,-2410);link(uv.outputs['UV'],ux.inputs[0])
        phase=add('Math','循环 U',-2200,-2620);phase.operation='FRACT';link(ux.outputs[0],phase.inputs[0])
        period=add('Math','所在周期',-2200,-2340);period.operation='FLOOR';link(ux.outputs[0],period.inputs[0])
        parity=add('Math','负向周期标记',-1960,-2340);parity.operation='FLOORED_MODULO'
        link(period.outputs[0],parity.inputs[0]);parity.inputs[1].default_value=-2.
        enabled=add('Math','仅手动启用循环',-1700,-2370);enabled.operation='MULTIPLY'
        link(parity.outputs[0],enabled.inputs[0]);link(i.outputs[CYCLE],enabled.inputs[1])
        match=add('Math','核对可见 U 渐变',-1960,-2650);match.operation='COMPARE'
        link(phase.outputs[0],match.inputs[0]);link(red.outputs[0],match.inputs[1]);match.inputs[2].default_value=1e-7
        bound=add('Math','仅匹配的缝内周期',-1690,-2660);bound.operation='MULTIPLY'
        link(enabled.outputs[0],bound.inputs[0]);link(match.outputs[0],bound.inputs[1])
        link(bound.outputs[0],marker.inputs[3])
        detector=bump(marker.outputs[0],1,'检测跨缝或跨砖',-2100)
        normal=add('NewGeometry','基础法线',-1150,-2420)
        diff=add('VectorMath','遮罩法线变化',-885,-2130);diff.operation='DISTANCE'
        link(detector,diff.inputs[0]);link(normal.outputs['Normal'],diff.inputs[1])
        def math(op,a,b,label,dx,dy):
            m=add('Math',label,dx,dy);m.operation=op
            link(a,m.inputs[0])
            if isinstance(b,float):m.inputs[1].default_value=b
            else:link(b,m.inputs[1])
            return m.outputs[0]
        interior=math('LESS_THAN',diff.outputs['Value'],1e-6,'未跨缝',-660,-2140)
        width=math('GREATER_THAN',i.outputs['缝隙宽度'],0.,'非零缝',-900,-2420)
        brick=math('COMPARE',i.outputs['模式'],0.,'错缝砖',-900,-2650)
        enabled=math('MULTIPLY',width,brick,'仅正宽错缝砖',-650,-2490)
        gate=math('MULTIPLY',enabled,interior,'保留边缘',-430,-2230)
        mix=add('Mix','连续面与缝边',-210,-1670);mix.data_type='VECTOR'
        link(gate,mix.inputs[0]);link(original,mix.inputs[4]);link(visible,mix.inputs[5])
        p=g.interface.new_socket(name=OUTPUT,in_out='OUTPUT',socket_type='NodeSocketVector')
        p.description='正宽错缝砖连续面使用可见红色的斜率，过缝时保留相对高度。独立高度，不接管原法线'
        link(mix.outputs[1],out.inputs[OUTPUT])
        if not all(l.is_valid for l in g.links):raise ValueError('接线无效')
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise
class XL_OT_grout_gradient(bpy.types.Operator):
    bl_idname='node.xl_oc_grout_gradient'
    bl_label='添加渐变缝色法线输出'
    bl_description='仅为当前节点副本增加可调法线与相对高度输出，不替换材质接线'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        t,n=active(context)
        if index(n)!=6 or not t.is_editable or n.mute:return {'CANCELLED'}
        created=[];g=temp=None
        try:
            from .brick_relative import build_relative
            old=n.node_tree
            if old.get('xl_gradient_revision') or any(i.name in (HEIGHT,OUTPUT,CYCLE) for i in old.interface.items_tree):
                raise ValueError('已有渐变法线或同名接口，保留原节点')
            if old.get('xl_relative_red')!=REV:temp=build_relative(old)
            g=build_gradient(temp or old)
            isolate_actions(old,g,created)
            from .cycle_grout import is_repeat
            auto=is_repeat(n)
            n.node_tree=g
            if auto:n.inputs[CYCLE].default_value=True
            return {'FINISHED'}
        except Exception as e:
            if g and n.node_tree==g:n.node_tree=old
            if g and not g.users:bpy.data.node_groups.remove(g)
            discard_unused(created)
            self.report({'WARNING'},str(e));return {'CANCELLED'}

        finally:
            if temp and not temp.users:bpy.data.node_groups.remove(temp)

from .animation_copy import isolate_actions,discard_unused
"""Local XL 145 copy. Signed red difference from the live grout input."""
import bpy
NAME='砖色相对高度'
REV='xl-relative-red-2'
DISTANCE=5e-5
REFERENCE_HEIGHT=.01

def build_relative(source):
    if source.library or source.get('xl_relative_red') or source.interface.items_tree.get(NAME):
        raise ValueError('不支持此来源或已包含同名输出')
    if source.get('xl_oc_revision')=='xl-tiles-2':
        from .tile_sync import build_sync_group
        g=build_sync_group(source)
    elif source.get('xl_oc_revision')=='xl-tiles-sync-2':
        g=source.copy()
    else:raise ValueError('请使用原版砖瓦或三角同步组')
    try:
        g.name='XL_OC_砖瓦图案.砖色相对高度'
        g.use_fake_user=False
        if g.asset_data:g.asset_clear()
        g['xl_relative_red']=REV
        nodes,L=g.nodes,g.links
        out=next(n for n in nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        port=g.interface.new_socket(name=NAME,in_out='OUTPUT',socket_type='NodeSocketFloat')
        port.description='正缝取相对红差，零缝直接取砖色红通道，适合接凹凸高度。原高度保持不变'
        color_port=out.inputs.get('颜色')
        if not color_port or len(color_port.links)!=1 or color_port.links[0].from_node!=nodes.get('Mix.022'):
            raise ValueError('原有颜色输出已改动，保留已有节点')
        color=color_port.links[0].from_socket
        x,y=out.location
        def add(kind,label,dx,dy):
            n=nodes.new(kind);n.label=label;n.location=(x+dx,y+dy);n.width=170
            return n
        i=add('NodeGroupInput','缝色',-1390,-940)
        for q in i.outputs:q.hide=q.name not in ('缝隙色','缝隙宽度')
        a=add('ShaderNodeSeparateColor','输出红通道',-1150,-690)
        b=add('ShaderNodeSeparateColor','缝隙红通道',-1150,-940)
        a.mode=b.mode='RGB'
        L.new(color,a.inputs[0]);L.new(i.outputs['缝隙色'],b.inputs[0])
        sub=add('ShaderNodeMath','相对缝色',-930,-760);sub.operation='SUBTRACT'
        L.new(a.outputs[0],sub.inputs[0]);L.new(b.outputs[0],sub.inputs[1])
        pair=add('ShaderNodeCombineXYZ','色差与参考坡度',-710,-760)
        pair.inputs[1].default_value=DISTANCE/REFERENCE_HEIGHT
        L.new(sub.outputs[0],pair.inputs[0])
        nm=add('ShaderNodeVectorMath','有向坡度归一化',-490,-760);nm.operation='NORMALIZE'
        L.new(pair.outputs[0],nm.inputs[0])
        sep=add('ShaderNodeSeparateXYZ','相对高度',-260,-760)
        L.new(nm.outputs[0],sep.inputs[0]);gate=add('ShaderNodeMath','存在缝隙',-730,-1170)
        gate.operation='GREATER_THAN';gate.inputs[1].default_value=0
        L.new(i.outputs['缝隙宽度'],gate.inputs[0])
        sel=add('ShaderNodeMix','零缝直接读取砖色',-240,-1170)
        sel.data_type='FLOAT';L.new(gate.outputs[0],sel.inputs[0])
        L.new(a.outputs[0],sel.inputs[2]);L.new(sep.outputs[0],sel.inputs[3])
        L.new(sel.outputs[0],out.inputs[NAME])
        if not all(l.is_valid for l in L):raise ValueError('新接线无效')
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

def add_relative(tree,src):
    if not tree or tree.library or not tree.is_editable or not src or src.id_data!=tree or src.type!='GROUP' or not src.node_tree or src.mute:
        raise ValueError('请选中可编辑的砖瓦节点')
    old=src.node_tree
    new=None
    if old.get('xl_relative_red')==REV:
        if not src.outputs.get(NAME) or src.outputs[NAME].type!='VALUE':
            raise ValueError('缺少原有相对高度输出，保留已有节点')
        found=[l.to_node for l in src.outputs[NAME].links if l.is_valid and not l.is_muted and l.to_node.type=='BUMP' and not l.to_node.mute and l.to_node.get('xl_relative_bump')==REV and l.to_socket==l.to_node.inputs['Height']]
        if len(found)>1:raise ValueError('有多条相对高度接线，未修改')
        if found:return found[0],False
    else:new=build_relative(old)
    created=[];bn=None
    try:
        if new:
            isolate_actions(old,new,created)
            src.node_tree=new
        x,y=src.location;x+=src.width+75;y-=285
        for n in tree.nodes:
            if n.parent==src.parent and x<n.location.x+n.width+25 and n.location.x<x+235:
                y=min(y,n.location.y-max(300,n.dimensions.y)-25)
        bn=tree.nodes.new('ShaderNodeBump');bn.parent=src.parent;bn.location=(x,y);bn.width=190
        bn.label='相对砖色 · 法线';bn['xl_relative_bump']=REV
        bn.inputs['Distance'].default_value=DISTANCE;bn.inputs['Strength'].default_value=1;bn.inputs['Filter Width'].default_value=.1
        tree.links.new(src.outputs[NAME],bn.inputs['Height'])
        return bn,True
    except Exception:
        if bn:tree.nodes.remove(bn)
        if new:
            src.node_tree=old
            if not new.users:bpy.data.node_groups.remove(new)
        discard_unused(created)
        raise

class XL_OT_relative_bump(bpy.types.Operator):
    bl_idname='node.xl_oc_relative_bump'
    bl_label='按砖色与缝色添加凹凸'
    bl_description='仅为当前节点建立副本。红通道相对缝色决定方向，等红无起伏，保留已接入法线'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        t,n=active(context)
        if index(n)!=6:return {'CANCELLED'}
        try:bn,_=add_relative(t,n)
        except Exception as e:
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        for q in t.nodes:q.select=q==bn
        t.nodes.active=bn
        return {'FINISHED'}

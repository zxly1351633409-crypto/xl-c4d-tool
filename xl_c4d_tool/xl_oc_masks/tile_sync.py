"""Optional per-instance triangular joint correction for xl_oc_masks."""
import bpy
from .animation_copy import isolate_actions, discard_unused
from .quick_tools import active, index

REV='xl-tiles-sync-2'
KEY='三角缝宽同步'

def build_sync_group(source):
    if source.get('xl_oc_revision')!='xl-tiles-2' or source.library:
        raise ValueError('只支持本地原版砖瓦组')
    n=source.nodes
    def edge(a,b,k):
        x=n[b].inputs[k]
        return len(x.links)==1 and x.links[0].from_node==n[a]
    if not (n['Math.155'].operation=='MINIMUM' and edge('Math.155','Math.156',1)
            and edge('Math.156','Math.185',0) and edge('Math.185','Mix.016',3)
            and edge('Mix.016','Mix.018',2) and edge('Mix.018','Math.176',0)
            and edge('Mix.018','Math.178',0) and n['Math.176'].operation=='LESS_THAN'
            and abs(n['Math.185'].inputs[1].default_value-1/.9)<1e-6
            and not any(i.name==KEY for i in source.interface.items_tree)):
        raise ValueError('原有距离接线不同，未修改')
    g=source.copy()
    try:
        g.name='XL_OC_砖瓦图案.三角同步'
        g['xl_oc_revision']=REV
        g.use_fake_user=False
        if g.asset_data:g.asset_clear()
        port=g.interface.new_socket(name=KEY,in_out='INPUT',socket_type='NodeSocketBool')
        port.default_value=False
        port.description='仅三角图案。开启后颜色、缝隙与高度共用格轴距离，关闭保留原宽度'
        n=g.nodes
        target=n['Mix.016']
        x,y=target.location
        mix=n.new('ShaderNodeMix');mix.data_type='FLOAT';mix.label='三角缝宽 · 原版 / 同步'
        mix.location=(x-245,y-560)
        inp=n.new('NodeGroupInput');inp.location=(x-490,y-560)
        for o in inp.outputs:
            if o.identifier!=port.identifier:o.hide=True
        g.links.new(inp.outputs[KEY],mix.inputs[0])
        g.links.new(n['Math.185'].outputs[0],mix.inputs[2])
        # Translate the old distance by (1-scale)*width/2. This preserves
        # its slope, including the complete original height at zero width.
        half=n['Math.175']
        scale=n['Math.156'].inputs[0].default_value*n['Math.185'].inputs[1].default_value
        if not edge('Math.175','Math.176',1) or half.operation!='MULTIPLY' or abs(scale-0.96225045)>1e-6:
            raise ValueError('缝宽倍率不同，未修改')
        bias=n.new('ShaderNodeMath');bias.operation='MULTIPLY_ADD'
        bias.label='平移缝边 · 保留高度斜率'
        bias.location=(x-490,y-760)
        bias.inputs[1].default_value=1-scale
        g.links.new(half.outputs[0],bias.inputs[0])
        g.links.new(n['Math.185'].outputs[0],bias.inputs[2])
        g.links.new(bias.outputs[0],mix.inputs[3])
        g.links.new(mix.outputs[0],target.inputs[3])
        if not all(l.is_valid for l in g.links):raise ValueError('新组连接无效')
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

class XL_OT_tile_sync(bpy.types.Operator):
    bl_idname='node.xl_oc_tile_sync'
    bl_label='启用三角缝宽同步'
    bl_description='仅为所选砖瓦节点建立独立副本，颜色、缝隙和高度共用三角格轴宽度'
    bl_options={'UNDO'}
    def execute(self,context):
        t,n=active(context)
        if index(n)!=6:return {'CANCELLED'}
        old=n.node_tree
        if old.get('xl_oc_revision')==REV:
            flag=n.inputs.get(KEY)
            if not flag or flag.is_linked:return {'CANCELLED'}
            flag.default_value=True
            return {'FINISHED'}
        g=None
        created_actions = []
        try:
            g=build_sync_group(old)
            isolate_actions(old, g, created_actions)
            n.node_tree=g
            n.inputs[KEY].default_value=True
        except Exception as e:
            if g:
                n.node_tree=old
                if not g.users:bpy.data.node_groups.remove(g)
            discard_unused(created_actions)
            self.report({'WARNING'},str(e))
            return {'CANCELLED'}
        return {'FINISHED'}

def draw_sync(box,node):
    if node.node_tree.get('xl_oc_revision')==REV:
        s=node.inputs.get(KEY)
        if s and not s.is_linked:box.prop(s,'default_value',text=KEY)
    elif node.node_tree.get('xl_oc_revision')=='xl-tiles-2':
        box.operator('node.xl_oc_tile_sync')

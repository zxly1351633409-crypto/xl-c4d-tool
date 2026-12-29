"""Optional row-edge alignment for 145. No registration or writes on import."""
KEY='错缝砖横缝锚定'
REV='xl-tiles-row-edge-1'
def build_row_group(source):
    if source.get('xl_row_revision') or source.library or source.get('xl_oc_revision') not in ('xl-tiles-2','xl-tiles-sync-2'):
        raise ValueError('仅支持本地 145 砖瓦或三角同步组')
    n=source.nodes
    row=n['Math.006'];dist=n['Math.020'];half=n['Math.175']
    if not (row.operation=='ADD' and not row.inputs[1].is_linked and abs(row.inputs[1].default_value+.05)<1e-6
        and dist.operation=='MULTIPLY' and not dist.inputs[0].is_linked and abs(dist.inputs[0].default_value-.205)<1e-6
        and half.inputs[0].links[0].from_socket.name=='缝隙宽度' and n['Math.005'].inputs[1].default_value==7.5):
        raise ValueError('行相位或宽度接线与原组不同')
    g=source.copy()
    try:
        g.name='XL_OC_砖瓦图案.横缝锚定'
        g['xl_oc_revision']='xl-tiles-sync-2' if '三角缝宽同步' in source.interface.items_tree else REV;g['xl_row_revision']=REV;g.use_fake_user=False
        if g.asset_data:g.asset_clear()
        socket=g.interface.new_socket(name=KEY,in_out='INPUT',socket_type='NodeSocketBool')
        socket.default_value=False;socket.description='错缝砖横缝从整行起点向上展开，原有纵缝随机铺法保持不变'
        n=g.nodes;L=g.links
        x,y=n['Math.006'].location
        inp=n.new('NodeGroupInput');inp.location=(x-930,y-820)
        for o in inp.outputs:
            if o.name not in (KEY,'缝隙宽度'):o.hide=True
        mul=n.new('ShaderNodeMath');mul.operation='MULTIPLY';mul.label='横缝中心 · 半宽换算行高';mul.location=(x-680,y-820)
        L.new(inp.outputs['缝隙宽度'],mul.inputs[0]);mul.inputs[1].default_value=-2.5
        gate=n.new('ShaderNodeMath');gate.operation='GREATER_THAN';gate.inputs[1].default_value=0
        gate.location=(x-680,y-1050);gate.label='非零缝宽'
        L.new(inp.outputs['缝隙宽度'],gate.inputs[0])
        use=n.new('ShaderNodeMath');use.operation='MULTIPLY';use.location=(x-680,y-1250);use.label='启用横缝锚定'
        L.new(gate.outputs[0],use.inputs[0]);L.new(inp.outputs[KEY],use.inputs[1])
        for i,(dest,k,val) in enumerate([('Math.006',1,None),('Math.020',0,.2)]):
            select=n.new('ShaderNodeMix');select.data_type='FLOAT';select.location=(x-425,y-820-i*260)
            select.label=['横缝中心','横向砖缝距离'][i]
            L.new(use.outputs[0],select.inputs[0]);select.inputs[2].default_value=n[dest].inputs[k].default_value
            if val is None:L.new(mul.outputs[0],select.inputs[3])
            else:select.inputs[3].default_value=val
            L.new(select.outputs[0],n[dest].inputs[k])
        if not all(l.is_valid for l in L):raise ValueError('无效接线')
        return g
    except Exception:
        import bpy
        bpy.data.node_groups.remove(g)
        raise

import bpy
from .animation_copy import isolate_actions, discard_unused
class XL_OT_row_edge(bpy.types.Operator):
    bl_idname='node.xl_oc_row_edge'
    bl_label='锚定错缝砖横缝'
    bl_description='只修改所选节点的副本，横缝和高度随宽度从行起点展开'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        from .tile_sync import build_sync_group
        t,node=active(context)
        if index(node)!=6:return {'CANCELLED'}
        old=node.node_tree
        if old.get('xl_row_revision')==REV:
            flag=node.inputs.get(KEY)
            if not flag or flag.is_linked:return {'CANCELLED'}
            flag.default_value=True
            return {'FINISHED'}
        temp=g=None
        created_actions = []
        try:
            if old.get('xl_oc_revision')=='xl-tiles-2':
                temp=build_sync_group(old)
            g=build_row_group(temp or old)
            isolate_actions(old, g, created_actions)
            node.node_tree=g
            node.inputs[KEY].default_value=True
        except Exception as exc:
            if g:
                node.node_tree=old
                if not g.users:bpy.data.node_groups.remove(g)
            discard_unused(created_actions)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        finally:
            if temp and not temp.users:bpy.data.node_groups.remove(temp)
        return {'FINISHED'}

def draw_row(box,node):
    if node.node_tree.get('xl_row_revision')==REV:
        flag=node.inputs.get(KEY)
        if flag and not flag.is_linked:box.prop(flag,'default_value',text=KEY)
    elif node.node_tree.get('xl_oc_revision') in ('xl-tiles-2','xl-tiles-sync-2'):
        box.operator('node.xl_oc_row_edge')

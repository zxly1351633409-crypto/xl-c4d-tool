"""Native opt-in hard seam normal. No links to existing material inputs changed."""
import bpy
def add_seam_bump(tree,source):
    if not tree or not tree.is_editable or tree.library:
        raise ValueError('链接或只读材质不能添加凹凸节点')
    if not source or source.id_data!=tree or source.type!='GROUP' or not source.node_tree or source.node_tree.get('xl_oc_revision') not in ('xl-tiles-2','xl-tiles-sync-2'):
        raise ValueError('请选中本地砖瓦节点')
    if source.mute:
        raise ValueError('请先取消砖瓦节点静音')
    seam=source.outputs.get('缝隙')
    if not seam or seam.type!='VALUE':raise ValueError('缝隙输出不兼容')
    candidates=[]
    for link in seam.links:
        if not link.is_valid or link.is_muted:continue
        node=link.to_node
        if not node.mute and node.get('xl_seam_inv') and node.type=='MATH' and link.to_socket==node.inputs[1] and node.operation=='SUBTRACT' and not node.inputs[0].is_linked and node.inputs[0].default_value==1:
            for l in node.outputs[0].links:
                if not l.to_node.mute and l.is_valid and not l.is_muted and l.to_node.type=='BUMP' and l.to_node.get('xl_seam_bump') and l.to_socket==l.to_node.inputs['Height']:
                    candidates.append(l.to_node)
    if len(candidates)>1:
        raise ValueError('已有多条硬缝凹凸接线，未改动原节点')
    if candidates:return candidates[0],False
    created=[]
    try:
        x,y=source.location
        inv=tree.nodes.new('ShaderNodeMath');created.append(inv);inv.operation='SUBTRACT'
        inv.inputs[0].default_value=1;inv.label='砖面 1 · 缝隙 0';inv['xl_seam_inv']=True
        bn=tree.nodes.new('ShaderNodeBump');created.append(bn)
        bn.label='硬缝凹凸 · 接入法线';bn['xl_seam_bump']=True
        bn.inputs['Strength'].default_value=1;bn.inputs['Distance'].default_value=.00005
        bn.inputs['Filter Width'].default_value=.1
        # Keep a recreated pair clear of existing and user-edited nodes.
        while any(n not in created and n.parent==source.parent
                  and x+source.width+65<n.location.x+n.width+25
                  and n.location.x<x+source.width+495
                  and y-310>n.location.y-max(300,n.dimensions.y)-15
                  and y-610<n.location.y+15 for n in tree.nodes):
            y-=335
        for n,dx in [(inv,source.width+65),(bn,source.width+285)]:
            n.parent=source.parent;n.location=(x+dx,y-310);n.width=185
        tree.links.new(seam,inv.inputs[1]);tree.links.new(inv.outputs[0],bn.inputs['Height'])
        return bn,True
    except Exception:
        for n in reversed(created):tree.nodes.remove(n)
        raise

class XL_OT_seam_bump(bpy.types.Operator):
    bl_idname='node.xl_oc_seam_bump'
    bl_label='添加砖瓦硬缝凹凸'
    bl_description='用缝隙反相生成独立凹凸节点，保留原有法线接线。距离为小幅度起点，可自行调整'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        tree,src=active(context)
        if index(src)!=6:return {'CANCELLED'}
        try:
            result,fresh=add_seam_bump(tree,src)
        except Exception as e:
            self.report({'WARNING'},str(e));return {'CANCELLED'}
        for n in tree.nodes:n.select=n==result
        tree.nodes.active=result
        return {'FINISHED'}

import bpy
from .depth_core import set_seed

def active_group(context):
    sp=context.space_data
    if sp and sp.type=='NODE_EDITOR':
        tree=sp.edit_tree
    else:
        mat=getattr(context.object,'active_material',None)
        tree=mat.node_tree if mat else None
    if not tree or tree.bl_idname!='ShaderNodeTree' or not tree.is_editable:
        return None
    node=tree.nodes.active
    if node and node.type=='GROUP' and node.node_tree:
        rev=node.node_tree.get('xl_oc_revision')
        if rev in ('xl-box-edge-time-14','xl-box-edge-time-16'):
            mode=node.inputs.get('噪波类型')
            return node if mode and not mode.is_linked and mode.default_value in (0,2) else None
        if rev in ('xl-box-edge-time-11','xl-box-edge-time-12','xl-box-edge-time-13'):
            mode=node.inputs.get('噪波类型');four=node.inputs.get('使用四维噪波')
            if not mode or not four or mode.is_linked or four.is_linked:return None
            if mode.default_value==2 and (not four.default_value or rev=='xl-box-edge-time-13'):return node
            if mode.default_value==0 and not four.default_value and rev!='xl-box-edge-time-11':return node
            return None
    if not node or node.type!='GROUP' or not node.node_tree or node.node_tree.get('xl_oc_revision') not in ('xl-box-depth-edge-1','xl-box-depth-edge-2','xl-box-depth-edge-3','xl-box-depth-edge-4','xl-box-depth-edge-5'):
        return None
    return node

def safe_to_copy(n):
    pins=[n.inputs.get(k) for k in ('随机种子','使用分段种子','种子高位','种子低位')]
    if any(p is None or p.is_linked for p in pins):return False
    if [p.type for p in pins]!=["INT","BOOLEAN","INT","INT"] or pins[1].default_value:return False
    ad=n.id_data.animation_data
    if not ad:return True
    if ad.nla_tracks:return False
    paths={p.path_from_id('default_value') for p in pins}
    if any(fc.data_path in paths for fc in ad.drivers):return False
    if ad.action:
        for layer in ad.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if any(fc.data_path in paths for fc in bag.fcurves):return False
    return True

class XL_OT_depth_seed(bpy.types.Operator):
    bl_idname='node.xl_depth_seed'
    bl_label='噪波种子快照 · 拆分高低位'
    bl_description='一次性复制未接线、无动画的整数种子。分段后图案改变，不跟随原种子，关闭分段恢复原图'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        n=active_group(context)
        return n is not None and safe_to_copy(n)
    def execute(self,context):
        n=active_group(context)
        if not n or not safe_to_copy(n):return {'CANCELLED'}
        set_seed(n,n.inputs['随机种子'].default_value)
        return {'FINISHED'}

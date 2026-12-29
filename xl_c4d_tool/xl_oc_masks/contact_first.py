"""Append-only first-contact output for an isolated copy of a 145 curvature group."""
import bpy
from pathlib import Path
TITLE='切面首击'
CORE='XL_切面首击_24'
REV='xl-curvature-contact-156'
VERSIONS={'xl-optional-single-contact-1':5,'xl-adaptive-contact-103-1':6}
def extend(group):
    """Caller owns the new copy, including any cleanup on failure."""
    out=next((n for n in group.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output),None)
    sockets=[s for s in group.interface.items_tree if getattr(s,'in_out',None)=='OUTPUT']
    if (group.library or not out or len(sockets)!=VERSIONS.get(group.get('xl_oc_revision'))
        or sockets[4].name!='单距接触' or any(not out.inputs[s.name].is_linked for s in sockets)
        or any(not e.is_valid for e in group.links)):
        raise ValueError('需使用已复制的单距或自适应曲率组，原输出接线须完整')
    path=Path(__file__).with_name('contact_core.blend')
    with bpy.data.libraries.load(str(path),link=False) as (src,dst):
        if CORE not in src.node_groups:raise ValueError('缺少切面首击节点组')
        dst.node_groups=[CORE]
    core=dst.node_groups[0]
    core.use_fake_user=False
    try:
        ports={s.name:s.socket_type for s in group.interface.items_tree if getattr(s,'in_out',None)=='INPUT'}
        if core.get('xl_oc_revision')!=REV or any(ports.get(s.name)!=s.socket_type for s in core.interface.items_tree if getattr(s,'in_out',None)=='INPUT'):
            raise ValueError('曲率接口不匹配')
        from .swap import build
        base=core
        core=build(base)
        if not base.users:bpy.data.node_groups.remove(base)
        option=group.interface.new_socket(name='仅切面换侧',in_out='INPUT',socket_type='NodeSocketBool',description='仅影响切面首击。反转法线时改变切向起点，保留原半球。')
        option.default_value=False
        y=min(n.location.y-n.height for n in group.nodes)-280
        group.interface.new_socket(name=TITLE,in_out='OUTPUT',socket_type='NodeSocketFloat',description='含自身和其他物体的切面接触，24条射线，建议用半径和偏移调节')
        inp=group.nodes.new('NodeGroupInput');inp.location=(out.location.x-740,y)
        q=group.nodes.new('ShaderNodeGroup');q.node_tree=core;q.location=(out.location.x-390,y);q.width=245
        for i in q.inputs:group.links.new(inp.outputs[i.name],i)
        group.links.new(q.outputs[TITLE],out.inputs[TITLE])
        if any(not e.is_valid for e in group.links):raise ValueError('接线无效')
        group['xl_oc_revision']='xl-curvature-contact-183'
    except Exception:
        if not core.users:bpy.data.node_groups.remove(core)
        raise

def compatible(node):
    return bool(node and node.type=='GROUP' and node.node_tree and not node.mute
                and not node.node_tree.library and not node.node_tree.override_library
                and len(node.outputs)==VERSIONS.get(node.node_tree.get('xl_oc_revision'))
                and node.outputs.get(TITLE) is None and node.outputs[4].name=='单距接触'
                and (len(node.outputs)==5 or node.outputs[5].name=='自适应接触'))

class XL_OT_contact_first(bpy.types.Operator):
    bl_idname='node.xl_contact_first'
    bl_label='添加切面首击输出'
    bl_description='复制活动曲率组并追加全部物体的24射线接触。如需自适应请先添加自适应。仅 Cycles'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,node=active(context)
        return bool(tree and tree.is_editable and compatible(node))
    def execute(self,context):
        from .quick_tools import active
        from .animation_copy import isolate_actions,discard_unused
        tree,node=active(context)
        if not self.poll(context):return {'CANCELLED'}
        old=node.node_tree
        new=old.copy()
        new.use_fake_user=False
        new.name=old.name+'.首击'
        actions=[]
        try:
            isolate_actions(old,new,actions)
            extend(new)
            node.node_tree=new
        except Exception as error:
            if node.node_tree==new:node.node_tree=old
            if not new.users:bpy.data.node_groups.remove(new)
            discard_unused(actions)
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

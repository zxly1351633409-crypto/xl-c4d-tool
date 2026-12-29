"""Optional sixth contact output for existing single-distance curvature groups."""
import bpy
from .animation_copy import isolate_actions, discard_unused
from .quick_tools import active, index
from .contact_live import REV, NAME

LABEL = '自适应接触'
REVISION = 'xl-adaptive-contact-103-1'

def compatible(node):
    return (index(node) == 16 and not node.mute and not node.node_tree.library
            and node.node_tree.get('xl_oc_revision') == REV
            and node.outputs.get(LABEL) is None
            and node.outputs.get('单距接触') is not None
            and node.outputs.get('OC 接触对照') is not None)

def extend(group):
    out = next((n for n in group.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output), None)
    if out is None:
        raise ValueError('曲率组缺少活动输出')
    sources = []
    for label in ('单距接触', 'OC 接触对照'):
        socket = out.inputs.get(label)
        if not socket or len(socket.links) != 1 or not socket.links[0].is_valid or socket.links[0].is_muted:
            raise ValueError('曲率接触输出接线已更改，保留原组')
        sources.append(socket.links[0].from_socket)
    y = min(n.location.y - n.height for n in group.nodes) - 340
    group.interface.new_socket(name=LABEL, in_out='OUTPUT', socket_type='NodeSocketFloat')
    new, link = group.nodes.new, group.links.new
    geo = new('ShaderNodeNewGeometry')
    diff = new('ShaderNodeVectorMath')
    diff.operation = 'DISTANCE'
    link(geo.outputs['Normal'], diff.inputs[0])
    link(geo.outputs['True Normal'], diff.inputs[1])
    gate = new('ShaderNodeMath')
    gate.operation = 'GREATER_THAN'
    gate.inputs[1].default_value = 1e-5
    gate.label = '着色法线偏离几何法线'
    link(diff.outputs['Value'], gate.inputs[0])
    mix = new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    mix.label = '平面单距 · 平滑面原接触'
    link(gate.outputs[0], mix.inputs[0])
    link(sources[0], mix.inputs[2])
    link(sources[1], mix.inputs[3])
    link(mix.outputs[0], out.inputs[LABEL])
    for i, node in enumerate((geo, diff, gate, mix)):
        node.location = (out.location.x - 940 + i * 225, y)
    if not all(l.is_valid for l in group.links):
        raise ValueError('曲率组存在无效连线')
    group['xl_oc_revision'] = REVISION

class XL_OT_contact_adaptive(bpy.types.Operator):
    bl_idname = 'node.xl_contact_adaptive'
    bl_label = '添加自适应接触输出'
    bl_description = '仅复制选中的单距曲率组。平面取单距，着色法线偏离时用原接触。自定义法线可能影响判断'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return compatible(active(context)[1])

    def execute(self, context):
        tree, node = active(context)
        if not tree or not tree.is_editable or not compatible(node):
            return {'CANCELLED'}
        old = node.node_tree
        new = old.copy()
        new.use_fake_user = False
        created_actions = []
        try:
            new.name = NAME + '.自适应'
            extend(new)
            isolate_actions(old, new, created_actions)
            node.node_tree = new
        except Exception as exc:
            if node.node_tree == new:
                node.node_tree = old
            if not new.users:
                bpy.data.node_groups.remove(new)
            discard_unused(created_actions)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

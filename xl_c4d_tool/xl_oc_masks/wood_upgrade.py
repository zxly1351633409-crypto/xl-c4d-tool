"""Optional F3 operator. No change to asset(5), existing groups or menu."""
import bpy
from .animation_copy import isolate_actions, discard_unused
from .quick_tools import active, index

CONTROL = "木丝噪声耦合"
REV = "xl-wood-opt-145-v1"


def eligible(node):
    return (index(node) == 5 and not node.node_tree.library
            and node.node_tree.get("xl_oc_revision") == "oc2027.1-r5"
            and CONTROL not in node.inputs)


def build(source):
    def single(label):
        node, = [n for n in source.nodes if n.label == label]
        return node.name
    axis, detail = map(single, ("纤维沿 Y", "细纹起伏"))
    group = source.copy()
    try:
        group.name = "XL_OC_木纹"
        if group.asset_data:
            group.asset_clear()
        group.use_fake_user = False
        group["xl_oc_revision"] = REV
        interface = group.interface.new_socket(name=CONTROL, in_out='INPUT', socket_type='NodeSocketFloat')
        interface.min_value, interface.max_value, interface.default_value = 0., 1., 0.
        interface.description = "0 保留原木纹。增大时，年轮噪声也会扰动木丝采样位置"
        axis, detail = group.nodes[axis], group.nodes[detail]
        inp = next(n for n in group.nodes if n.type == 'GROUP_INPUT')
        link, = axis.inputs[0].links
        source_socket = link.from_socket
        wire = group.links.new
        x = min(n.location_absolute.x for n in group.nodes)
        y = min(n.location_absolute.y - n.height for n in group.nodes) - 320
        def make(kind, label, slot):
            n = group.nodes.new('ShaderNode' + kind)
            n.label, n.location = label, (x + slot * 220, y)
            return n
        strength = make('Clamp', '木丝耦合范围', 0)
        wire(inp.outputs[CONTROL], strength.inputs[0])
        scale = make('Math', '木丝采样扰动', 1)
        scale.operation = 'MULTIPLY'
        wire(detail.outputs[0], scale.inputs[0])
        wire(strength.outputs[0], scale.inputs[1])
        add = make('Math', '截面倍率', 2)
        add.operation = 'ADD'
        add.inputs[1].default_value = 1.
        wire(scale.outputs[0], add.inputs[0])
        basis = make('CombineXYZ', '保留纵轴', 3)
        basis.inputs['Y'].default_value = 1.
        for key in ('X','Z'):
            wire(add.outputs[0], basis.inputs[key])
        warp = make('VectorMath', '木丝采样坐标', 4)
        warp.operation = 'MULTIPLY'
        wire(source_socket, warp.inputs[0])
        wire(basis.outputs[0], warp.inputs[1])
        wire(warp.outputs[0], axis.inputs[0])
        return group
    except Exception:
        bpy.data.node_groups.remove(group)
        raise


class XL_OT_wood_optional(bpy.types.Operator):
    bl_idname = 'node.xl_wood_optional'
    bl_label = '木纹：为选中节点添加木丝噪声耦合'
    bl_description = '复制活动木纹组并添加可选控制，默认关闭，保留其他实例'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return eligible(active(context)[1])

    def execute(self, context):
        tree, node = active(context)
        if not eligible(node):
            return {'CANCELLED'}
        old = node.node_tree
        group = None
        created_actions = []
        try:
            group = build(old)
            isolate_actions(old, group, created_actions)
            node.node_tree = group
        except Exception as exc:
            if group:
                node.node_tree = old
                bpy.data.node_groups.remove(group)
            discard_unused(created_actions)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def register():
    bpy.utils.register_class(XL_OT_wood_optional)


def unregister():
    bpy.utils.unregister_class(XL_OT_wood_optional)

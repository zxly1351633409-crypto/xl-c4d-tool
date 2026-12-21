"""Object Field controls for the selected XL node, isolated from sibling nodes."""
import bpy
from bpy.props import StringProperty, BoolProperty
from . import basic_field_migration as field

def _state(context):
    tree = getattr(getattr(context, 'space_data', None), 'edit_tree', None)
    if not tree or tree.bl_idname != 'GeometryNodeTree' or not tree.is_editable:
        return None
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup":
        return None
    group = node.node_tree
    if not group or group.get(field.KEY) != field.NEW_REV or not group.is_editable:
        return None
    try:
        for key, original in (('域类型', 'Object Field'), ('立方域兼容', False), ('C4D无重映射兼容', False)):
            socket = node.inputs[key]
            if socket.is_linked or socket.default_value != original:
                return None
        core, editor = field._editor(group)
        active = core.nodes.get(field.FALLOFF)
        if active is not None:
            if not core.get('xl_object_falloff_v1') or not core.nodes.get('XL Object Field mesh curve'):
                return None
        else:
            old = group.nodes['群组'].inputs['未命名输入 Socket_46']
            if old.is_linked or old.default_value != 'Disable':
                return None
        return tree, node, group, core, editor, active
    except (KeyError, AttributeError, RuntimeError, TypeError):
        return None

def draw_object_field_node(layout, context):
    state = _state(context)
    if state is None:
        return False
    tree, node, group, core, editor, active = state
    enabled = bool(active and active.boolean)
    box = layout.box()
    box.label(text='物体域', icon='NODETREE')
    cmd = box.operator('node.xl_object_field_falloff', text='恢复原物体域' if enabled else '启用物体域衰减', depress=enabled)
    cmd.tree_name, cmd.node_name, cmd.group_name = tree.name, node.name, group.name
    cmd.enable = not enabled
    if enabled:
        for key in ('内部衰减', '柔和衰减'):
            pin = node.inputs[key]
            if not pin.is_linked:
                box.prop(pin, 'default_value', text=key)
    return True

def _signature(node):
    def value(pin):
        v = getattr(pin, 'default_value', None)
        if isinstance(v, bpy.types.ID) or isinstance(v, (str, float, bool, int)) or v is None:
            return v
        return tuple(v)
    return ([(p.identifier, value(p), [(l.from_node.name,l.from_socket.identifier) for l in p.links]) for p in node.inputs],
            [(p.identifier, [(l.to_node.name,l.to_socket.identifier) for l in p.links]) for p in node.outputs])

class NODE_OT_xl_object_field_falloff(bpy.types.Operator):
    bl_idname = 'node.xl_object_field_falloff'
    bl_label = '物体域衰减'
    bl_description = '对所选基础域节点启用内部与柔和衰减，同时写入网格和曲线。再次点击恢复旧输出'
    bl_options = {'REGISTER','UNDO'}
    tree_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    node_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    group_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    enable: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        state = _state(context)
        if state is None:
            return {'CANCELLED'}
        tree, node, group, core, editor, switch = state
        if (tree.name, node.name, group.name) != (self.tree_name, self.node_name, self.group_name):
            return {'CANCELLED'}
        if bool(switch and switch.boolean) == self.enable:
            return {'CANCELLED'}
        created = []
        swapped = False
        try:
            # Preserve local curve edits and the node's external links and input values.
            signature = _signature(node)
            calls = sum(n.bl_idname == 'GeometryNodeGroup' and n.node_tree == core for n in group.nodes)
            independent = (switch is not None and group.get('xl_private_node_falloff') and
                           group.users == 1 and core.users == calls and core.is_editable)
            if independent:
                variant = group
            else:
                variant = field._make_variant(group, editor, created, inherit=False)
                variant['xl_private_node_falloff'] = True
                core, _ = field._editor(variant)
                if switch is None:
                    field._enable_object_falloff(core)
                if not all(edge.is_valid for edge in core.links):
                    raise RuntimeError('基础域内的连接无效')
                node.node_tree = variant
                swapped = True
                if signature != _signature(node):
                    raise RuntimeError('切换前后的参数或连接有变化')
            core.nodes['XL Object Field mesh curve'].boolean = self.enable
            core.nodes[field.FALLOFF].boolean = self.enable
            for graph in (core, variant, tree):
                graph.update_tag()
        except (TypeError, AttributeError, ValueError, RuntimeError, KeyError) as error:
            if swapped:
                node.node_tree = group
            field.release_unused_basic_layers(created)
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

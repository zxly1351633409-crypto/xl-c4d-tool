"""Atomic viewport-only preview preset for the public full scatter asset."""
import json
import bpy
from bpy.props import StringProperty

from ..utils.modifier_inputs import get_modifier_input, has_modifier_input, modifier_input_entry, set_modifier_input
from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
from ..utils.scatter_node_controls import ROOT, preview_changes, render_scope, output_path
from .spline_cloner_presets import animation_control

PROXY = "仅视口代理"
AMOUNT = "仅视口减量"
NAMES = (PROXY, AMOUNT)


def _root_name(name):
    if not isinstance(name, str) or " [" in name:
        return None
    base, sep, suffix = name.rpartition(".")
    return base if sep and suffix.isdecimal() else name


def _group_ok(group):
    return bool(group and _root_name(group.name) == ROOT
                and group.get(GROUP_REVISION_KEY) == expected_group_revision(ROOT))


def _has_group_geometry_output(group):
    return any(link.is_valid and not link.is_muted and not link.from_node.mute
               for node in group.nodes if node.bl_idname == "NodeGroupOutput" and node.is_active_output
               for socket in node.inputs if socket.type == "GEOMETRY" and socket.is_linked
               for link in socket.links)


def _group_ports(group):
    ports = {}
    for item in group.interface.items_tree:
        if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name in ("代理模式", "显示百分比", *NAMES):
            if item.name in ports:
                return None
            ports[item.name] = item
    return ports if len(ports) == 4 else None


def _modifier_path(modifier, identifier):
    entry = modifier_input_entry(modifier, identifier)
    if entry is not None:
        # Boolean and menu entries use their own ordinary entry.type values in
        # Blender 5.3. Only explicit field modes are unsafe to overwrite.
        if (entry.is_property_readonly("value") or getattr(entry, "type", None) in ("ATTRIBUTE", "LAYER")
                or getattr(entry, "use_attribute", False)):
            return None
        return entry.path_from_id("value")
    if not has_modifier_input(modifier, identifier):
        return None
    try:
        if modifier.is_property_readonly(identifier):
            return None
    except (TypeError, ValueError):
        # Blender 5.1 stores geometry-node inputs as ID properties, which are
        # not valid RNA property names for this query.
        pass
    if has_modifier_input(modifier, identifier + "_use_attribute") and get_modifier_input(modifier, identifier + "_use_attribute"):
        return None
    return modifier.path_from_id() + '["' + bpy.utils.escape_identifier(identifier) + '"]'


def _token(owner, target, group, values):
    uid = getattr(owner, "session_uid", None)
    group_uid = getattr(group, "session_uid", None)
    pointer = target.as_pointer() if hasattr(target, "as_pointer") else None
    if type(uid) is not int or type(group_uid) is not int or type(pointer) is not int or pointer <= 0:
        return None
    return json.dumps({"owner": uid, "target": pointer, "group": group_uid,
                       "settings": [values["代理模式"], values["显示百分比"], values[PROXY], values[AMOUNT]]},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def modifier_preview_state(modifier):
    """Return pending changes plus a same-session target token, or None."""
    if (getattr(modifier, "type", None) != "NODES" or not getattr(modifier, "show_render", False) or not getattr(modifier, "show_viewport", False)
            or getattr(modifier.id_data, "hide_render", False)
            or not getattr(getattr(modifier, "id_data", None), "is_editable", False) or modifier.id_data.library is not None):
        return None
    group = getattr(modifier, "node_group", None)
    if not _group_ok(group) or not _has_group_geometry_output(group):
        return None
    ports = _group_ports(group)
    if ports is None:
        return None
    values = {name: get_modifier_input(modifier, port.identifier) for name, port in ports.items()}
    writable, paths = [], {}
    for name, port in ports.items():
        path = _modifier_path(modifier, ports[name].identifier)
        if path is None:
            return None
        paths[path] = name
        if name in NAMES:
            writable.append(name)
    changes = preview_changes(values["代理模式"], values["显示百分比"], values[PROXY], values[AMOUNT], writable)
    if changes is None or animation_control(modifier.id_data, paths):
        return None
    token = _token(modifier.id_data, modifier, group, values)
    return (changes, token) if token is not None else None


def modifier_preview_changes(modifier):
    state = modifier_preview_state(modifier)
    return state[0] if state else None


def node_preview_state(tree, node, owner):
    """Return pending changes plus token for an active, live placed group node."""
    if (not getattr(tree, "is_editable", False) or tree.library is not None or getattr(node, "bl_idname", None) != "GeometryNodeGroup"
            or tree.nodes.active != node or output_path(tree, node) is not True or render_scope(tree, owner) is not True
            or not _group_ok(getattr(node, "node_tree", None)) or not _has_group_geometry_output(node.node_tree)):
        return None
    ports = {name: node.inputs.get(name) for name in ("代理模式", "显示百分比", *NAMES)}
    if any(socket is None or socket.is_linked or not socket.enabled or socket.is_unavailable
           or not hasattr(socket, "default_value") for socket in ports.values()):
        return None
    writable, paths = [], {}
    for name, socket in ports.items():
        socket = ports[name]
        if socket.is_property_readonly("default_value"):
            return None
        paths[socket.path_from_id("default_value")] = name
        if name in NAMES:
            writable.append(name)
    changes = preview_changes(ports["代理模式"].default_value, ports["显示百分比"].default_value,
                              ports[PROXY].default_value, ports[AMOUNT].default_value, writable)
    if changes is None or animation_control(tree, paths):
        return None
    values = {name: socket.default_value for name, socket in ports.items()}
    token = _token(owner, node, node.node_tree, values)
    return (changes, token) if token is not None else None


def node_preview_changes(tree, node, owner):
    state = node_preview_state(tree, node, owner)
    return state[0] if state else None


def _apply(changes, read, write):
    original = [(name, read(name)) for name in changes]
    try:
        if any(value is not False for _, value in original):
            raise RuntimeError("散布开关状态已变化，未改动")
        for name in changes:
            write(name, True)
            if read(name) is not True:
                raise RuntimeError("写入后读回不一致：" + name)
    except Exception as exc:
        failures = []
        for name, value in reversed(original):
            try:
                write(name, value)
            except Exception as rollback:
                failures.append(str(rollback))
        suffix = "；已回滚全部原值" if not failures else "；回滚失败：" + " | ".join(failures)
        raise RuntimeError(str(exc) + suffix) from exc


class OBJECT_OT_xl_scatter_viewport_preview(bpy.types.Operator):
    bl_idname = "object.xl_scatter_viewport_preview"
    bl_label = "仅在视口使用代理和减量"
    bl_description = "只将代理和减量限制在视口，不改变负载上限"
    bl_options = {"REGISTER", "UNDO"}
    modifier_name: StringProperty(options={"HIDDEN"})
    token: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        owner = context.active_object
        modifier = owner.modifiers.get(self.modifier_name) if owner else None
        state = modifier_preview_state(modifier)
        if state is None or state[1] != self.token:
            self.report({"ERROR"}, "散布目标已变化或不可安全修改")
            return {"CANCELLED"}
        changes = state[0]
        if not changes:
            self.report({"INFO"}, "当前已是仅视口预览设置")
            return {"FINISHED"}
        ports = _group_ports(modifier.node_group)
        try:
            _apply(changes, lambda name: get_modifier_input(modifier, ports[name].identifier),
                   lambda name, value: set_modifier_input(modifier, ports[name].identifier, value))
            owner.update_tag()
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "已仅在视口启用：" + "、".join(changes))
        return {"FINISHED"}


class NODE_OT_xl_scatter_viewport_preview(bpy.types.Operator):
    bl_idname = "node.xl_scatter_viewport_preview"
    bl_label = "仅在视口使用代理和减量"
    bl_description = "只将代理和减量限制在视口，不改变负载上限"
    bl_options = {"REGISTER", "UNDO"}
    tree_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    token: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
        node = tree.nodes.get(self.node_name) if tree and tree.name == self.tree_name else None
        state = node_preview_state(tree, node, context.active_object)
        if state is None or state[1] != self.token:
            self.report({"ERROR"}, "散布节点已变化或不可安全修改")
            return {"CANCELLED"}
        changes = state[0]
        if not changes:
            self.report({"INFO"}, "当前已是仅视口预览设置")
            return {"FINISHED"}
        try:
            _apply(changes, lambda name: node.inputs[name].default_value,
                   lambda name, value: setattr(node.inputs[name], "default_value", value))
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "已仅在视口启用：" + "、".join(changes))
        return {"FINISHED"}


classes = (OBJECT_OT_xl_scatter_viewport_preview, NODE_OT_xl_scatter_viewport_preview)


def register():
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

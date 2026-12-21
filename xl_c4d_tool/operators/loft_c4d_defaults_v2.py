"""Explicit default action for repaired public XL_放样 assets only."""
from __future__ import annotations
import re
import bpy
from bpy.props import StringProperty
from ..utils.modifier_library import expected_group_revision
from ..utils.modifier_inputs import get_modifier_input, has_modifier_input, modifier_input_entry, set_modifier_input

REVISION = "20261203-loft-u16-poly4-cuts-v1"
VERIFIED_REVISIONS = {REVISION, "20261203-loft-generic-uv-atlas-v1"}
ROOT_NAME = re.compile(r"XL_放样(?:\.\d+| \[旧版备份\](?: [0-9]+)?)?")
VALUES = (("缩放", 1.0), ("U向分辨率", 16), ("单个|全部", False), ("V向分辨率", 4), ("封顶", False), ("U向闭合", False), ("V向闭合", True), ("平滑着色", False), ("实验放样 UV 兼容", True), ("校验兼容输入", False), ("实验放样 反转全部面", False))
PRESERVED = ("几何数据", "曲线集合", "材质")

def _input(group, name):
    found = [x for x in group.interface.items_tree if getattr(x, "item_type", None) == "SOCKET" and x.in_out == "INPUT" and x.name == name]
    if len(found) != 1:
        raise RuntimeError(f"XL_放样 接口缺少或重名：{name}")
    return found[0]

def is_repaired_public_loft(modifier):
    group = getattr(modifier, "node_group", None)
    if group is None or modifier.type != "NODES" or not ROOT_NAME.fullmatch(group.name):
        return False
    revision = group.get("xl_c4d_tool_asset_revision")
    if not isinstance(revision, str):
        return False
    if revision in VERIFIED_REVISIONS:
        return True
    # Later public revisions can inherit the repaired U16 graph. Use the
    # installed catalog and the graph's existing provenance marker together.
    return bool(revision and revision == expected_group_revision("XL_放样")
                and group.get("r1207_u16_poly4_cuts_scope"))

UNFOLD = '三截面独立展开 UV'
PRIORITY = '优先采用手动 UV 设置'


def initialize_open_loft(obj, modifier, initialize):
    def is_vector_bezier(spline):
        if getattr(spline, "type", None) != "BEZIER":
            return False
        points = getattr(spline, "bezier_points", None)
        if points is None or len(points) != 4:
            return False
        for point in points:
            if (
                getattr(point, "handle_left_type", None) != "VECTOR"
                or getattr(point, "handle_right_type", None) != "VECTOR"
            ):
                return False
        return True

    def is_four_point_poly(spline):
        if getattr(spline, "type", None) != "POLY":
            return False
        points = getattr(spline, "points", None)
        return points is not None and len(points) == 4

    if getattr(obj, "type", None) != "CURVE":
        return False

    modifiers = getattr(obj, "modifiers", None)
    if modifiers is None or len(modifiers) != 1:
        return False
    if modifiers[0] is not modifier and modifiers[0] != modifier:
        return False

    data = getattr(obj, "data", None)
    splines = getattr(data, "splines", None) if data is not None else None
    if splines is None or len(splines) != 5:
        return False

    has_open_spline = False
    for spline in splines:
        if not getattr(spline, "use_cyclic_u", False):
            has_open_spline = True
        if not (is_four_point_poly(spline) or is_vector_bezier(spline)):
            return False

    if not has_open_spline:
        return False

    initialize(modifier)
    return True


def fresh_loft_defaults(modifier):
    # Only called before exposing a brand new modifier. The graph checks
    # evaluated profile count after the user binds a collection.
    apply_c4d_defaults(modifier)
    group = modifier.node_group
    if group.get("xl_loft_priority_2226"):
        for key in ((UNFOLD, PRIORITY, "跟随截面开闭") if group.get("xl_follow_open_4294") else (UNFOLD, PRIORITY)):
            port = _input(group, key)
            set_modifier_input(modifier, port.identifier, True)
            if not get_modifier_input(modifier, port.identifier):
                raise RuntimeError(f"新建放样未能初始化 {key}")


def fresh_loft_node(node):
    # The library defaults and preexisting nodes are never mutated.
    group = node.node_tree
    if not group.get("xl_loft_priority_2226"):
        return
    fresh = (*VALUES, (UNFOLD, True), (PRIORITY, True))
    if group.get("xl_follow_open_4294"):
        fresh += (("跟随截面开闭", True),)
    for key, value in fresh:
        item = _input(group, key)
        port = next((p for p in node.inputs if p.identifier == item.identifier), None)
        if port is None or port.is_linked:
            raise RuntimeError(f"新建放样未找到独立输入 {key}")
        port.default_value = value
        if port.default_value != value:
            raise RuntimeError(f"新建放样参数未生效 {key}")


def _same(left, right):
    return left is right if hasattr(left, "name") or hasattr(right, "name") else left == right

def _uses_field(modifier, identifier):
    entry = modifier_input_entry(modifier, identifier)
    if getattr(entry, "type", None) in ("VALUE", "ATTRIBUTE", "LAYER"):
        # Blender 5.3 retains a literal value even when an attribute or
        # layer supplies the input. Check its active mode before any writes.
        return entry.type != "VALUE"
    if entry is not None and hasattr(entry, "use_attribute"):
        return bool(entry.use_attribute)
    legacy = identifier + "_use_attribute"
    return has_modifier_input(modifier, legacy) and bool(get_modifier_input(modifier, legacy))

def apply_c4d_defaults(modifier):
    if not is_repaired_public_loft(modifier):
        raise RuntimeError("目标不是已修复的公开 XL_放样 修改器")
    targets = [(_input(modifier.node_group, name), value) for name, value in VALUES]
    protected = [(name, _input(modifier.node_group, name)) for name in PRESERVED]
    for item, _value in targets:
        if not has_modifier_input(modifier, item.identifier):
            raise RuntimeError(f"修改器没有可写输入：{item.name}")
        if _uses_field(modifier, item.identifier):
            raise RuntimeError(f"{item.name} 正在使用字段，拒绝覆写")
    from .spline_cloner_presets import animation_control
    paths = {}
    for item, _ in targets:
        entry = modifier_input_entry(modifier, item.identifier)
        if entry is None:
            path = modifier.path_from_id() + '["' + bpy.utils.escape_identifier(item.identifier) + '"]'
        else:
            if entry.is_property_readonly("value"):
                raise RuntimeError(item.name + " 不可写，已保留原设置")
            path = entry.path_from_id("value")
        paths[path] = item.name
    controlled = animation_control(modifier.id_data, paths)
    if controlled:
        raise RuntimeError(controlled + "，已保留全部放样设置")
    original = [(item, get_modifier_input(modifier, item.identifier)) for item, _ in targets]
    bindings = {name: get_modifier_input(modifier, item.identifier) for name, item in protected}
    try:
        for item, value in targets:
            set_modifier_input(modifier, item.identifier, value)
            if not _same(get_modifier_input(modifier, item.identifier), value):
                raise RuntimeError(f"写入后读回不一致：{item.name}")
        for name, item in protected:
            if not _same(bindings[name], get_modifier_input(modifier, item.identifier)):
                raise RuntimeError(f"绑定保护失败：{name}")
    except Exception as exc:
        failures = []
        for item, value in reversed(original):
            try:
                set_modifier_input(modifier, item.identifier, value)
            except Exception as rollback:
                failures.append(str(rollback))
        suffix = "；已回滚全部原值" if not failures else "；回滚失败：" + " | ".join(failures)
        raise RuntimeError(str(exc) + suffix) from exc
    return tuple(name for name, _ in VALUES)

class OBJECT_OT_xl_apply_loft_c4d_defaults(bpy.types.Operator):
    bl_idname = "object.xl_apply_loft_c4d_defaults"
    bl_label = "应用 C4D 放样默认参数"
    bl_options = {"REGISTER", "UNDO"}
    modifier_name: StringProperty(options={"HIDDEN"})
    @classmethod
    def poll(cls, context):
        return bool(context.active_object and any(is_repaired_public_loft(modifier) for modifier in context.active_object.modifiers))
    def execute(self, context):
        modifier = context.active_object.modifiers.get(self.modifier_name)
        try:
            apply_c4d_defaults(modifier)
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "已应用 C4D 放样默认参数")
        return {"FINISHED"}

classes = (OBJECT_OT_xl_apply_loft_c4d_defaults,)
def register():
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)


# R485 adapted for the two Blender editors. Off is an intentional legacy route.
LOFT_UV = "实验放样 UV 兼容"


def loft_path_hint(compat, linked, animated, muted, editable):
    if muted:
        return (("INFO", "放样已停用"),)
    if not editable:
        return (("LOCKED", "放样设置为只读"),)
    if linked:
        return (("LINKED", "放样 UV 兼容由输入控制"),)
    if animated:
        return (("INFO", "放样 UV 兼容由动画或驱动控制"),)
    if compat is False:
        return (("INFO", "旧版放样可能改变拓扑或缺少 UV"),)
    return ()


def _draw_loft_path(layout, owner, item, prop, linked=False, muted=False):
    from .spline_cloner_presets import animation_control
    editable = owner.is_editable and not item.is_property_readonly(prop)
    animated = False
    if not (linked or muted) and editable:
        animated = bool(animation_control(owner, {item.path_from_id(prop): LOFT_UV}))
    if not (linked or muted or animated) and editable:
        layout.prop(item, prop, text=LOFT_UV)
    for icon, text in loft_path_hint(getattr(item, prop), linked, animated, muted, editable):
        layout.label(text=text, icon=icon)


def _loft_path_target(group):
    from ..utils.modifier_library import GROUP_REVISION_KEY
    return bool(group and ROOT_NAME.fullmatch(group.name) and
                group.get(GROUP_REVISION_KEY) == expected_group_revision("XL_放样")
                and group.get("r1207_u16_poly4_cuts_scope"))


def _draw_loft_open_option(layout, owner, item, prop, *, mod=None, node=None):
    """Show the non-animated, editable local option when compatibility is active."""
    from .spline_cloner_presets import animation_control
    label = "跟随截面开闭"
    if not owner.is_editable or not getattr(item, prop):
        return
    if node is not None:
        if node.mute or item.is_linked:
            return
        entry = node.inputs.get(label)
        if not entry or entry.type != "BOOLEAN" or entry.is_linked or not entry.enabled or entry.is_unavailable:
            return
    else:
        if not mod.show_viewport:
            return
        port = mod.node_group.interface.items_tree.get(label)
        uv = mod.node_group.interface.items_tree.get(LOFT_UV)
        if not port or port.socket_type != "NodeSocketBool" or not uv:
            return
        if _uses_field(mod, port.identifier) or _uses_field(mod, uv.identifier):
            return
        entry = modifier_input_entry(mod, port.identifier)
    if entry is None or not hasattr(entry, prop) or entry.is_property_readonly(prop):
        return
    if animation_control(owner, {entry.path_from_id(prop): label, item.path_from_id(prop): LOFT_UV}):
        return
    layout.prop(entry, prop, text=label)


def draw_loft_modifier_path(layout, mod):
    group = getattr(mod, "node_group", None)
    if not _loft_path_target(group):
        return
    inputs = [s for s in group.interface.items_tree if s.item_type == "SOCKET"
              and s.in_out == "INPUT" and s.name == LOFT_UV]
    if len(inputs) != 1 or inputs[0].socket_type != "NodeSocketBool":
        return
    ident = inputs[0].identifier
    entry = modifier_input_entry(mod, ident)
    if entry is not None and hasattr(entry, "value"):
        _draw_loft_path(layout, mod.id_data, entry, "value", _uses_field(mod, ident), not mod.show_viewport)
        _draw_loft_open_option(layout, mod.id_data, entry, "value", mod=mod)
        _draw_loft_validation(layout, mod=mod)
        _draw_native_loft(layout, mod=mod)


def draw_loft_node_path(layout, context):
    from ..utils.modifier_library import GROUP_REVISION_KEY
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or tree.bl_idname != "GeometryNodeTree" or tree.get(GROUP_REVISION_KEY):
        return
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup" or not _loft_path_target(node.node_tree):
        return
    port = node.inputs.get(LOFT_UV)
    if port and port.type == "BOOLEAN" and port.enabled and not port.is_unavailable:
        _draw_loft_path(layout, tree, port, "default_value", port.is_linked, node.mute)
        _draw_loft_open_option(layout, tree, port, "default_value", node=node)
        _draw_loft_validation(layout, node=node)
        _draw_native_loft(layout, node=node)


def _draw_loft_validation(layout, *, mod=None, node=None):
    """A validation fallback can change the mesh, even with UV compatibility on."""
    from .spline_cloner_presets import animation_control
    key = "校验兼容输入"
    if node is not None:
        if node.mute:
            return
        control = node.inputs.get(key)
        if not control or control.type != 'BOOLEAN' or not control.enabled or control.is_unavailable:
            return
        dynamic = control.is_linked
        prop = 'default_value'
    else:
        if not mod.show_viewport:
            return
        port = mod.node_group.interface.items_tree.get(key)
        if not port or port.socket_type != 'NodeSocketBool':
            return
        control = modifier_input_entry(mod, port.identifier)
        if control is None or not hasattr(control, 'value'):
            return
        dynamic = _uses_field(mod, port.identifier)
        prop = 'value'
    if dynamic or animation_control(control.id_data, {control.path_from_id(prop): key}):
        layout.label(text="放样输入校验由连接、字段或动画控制", icon='INFO')
    elif getattr(control, prop):
        if _loft_mixed_closure(mod, node):
            layout.label(text="放样截面有开有闭，请统一开闭状态", icon='ERROR')
        else:
            layout.label(text="已开启放样输入校验", icon='INFO')
        layout.label(text="回退时面数可能变化，UV 可能缺失", icon='INFO')
    elif _loft_mixed_closure(mod, node):
        layout.label(text="放样截面有开有闭，请统一开闭状态", icon='ERROR')


def _loft_mixed_closure(mod, node):
    """Inspect only small literal profile sources without evaluating geometry while drawing."""
    from .spline_cloner_presets import animation_control
    owner = mod.id_data if mod is not None else bpy.context.active_object
    if not owner or owner.mode != 'OBJECT' or not owner.modifiers:
        return False
    first = owner.modifiers[0]
    if first.type != 'NODES' or not first.show_viewport:
        return False
    if mod is None:
        if first.node_group != node.id_data:
            return False
    elif first != mod:
        return False
    values = []
    for name in (LOFT_UV, "曲线集合"):
        if node is not None:
            item = node.inputs.get(name)
            if not item or item.is_linked or not item.enabled or item.is_unavailable:
                return False
            prop = 'default_value'
        else:
            port = mod.node_group.interface.items_tree.get(name)
            if not port or _uses_field(mod, port.identifier):
                return False
            item = modifier_input_entry(mod, port.identifier)
            prop = 'value'
        if item is None or not hasattr(item, prop):
            return False
        if animation_control(item.id_data, {item.path_from_id(prop): name}):
            return False
        values.append(getattr(item, prop))
    enabled, collection = values
    if not enabled:
        return False
    if collection is not None:
        if collection.children or not 1 <= len(collection.objects) <= 64:
            return False
        profiles = collection.objects
    else:
        if node is not None:
            port = next((p for p in node.inputs if p.type == 'GEOMETRY'), None)
            if not port or len(port.links) != 1:
                return False
            link = port.links[0]
            if not link.is_valid or link.is_muted or link.from_node.bl_idname != 'NodeGroupInput':
                return False
            if link.from_socket != next((s for s in link.from_node.outputs if s.type == 'GEOMETRY'), None):
                return False
        profiles = (owner,)
    flags = set()
    budget = 64
    for obj in profiles:
        if obj.type != 'CURVE' or obj.mode != 'OBJECT' or (collection is not None and obj.modifiers):
            return False
        data = obj.data
        if data.animation_data or data.shape_keys or data.bevel_depth or data.extrude or data.bevel_object:
            return False
        budget -= len(data.splines)
        if budget < 0:
            return False
        for spline in data.splines:
            if spline.type not in {'POLY', 'BEZIER'}:
                return False
            flags.add(spline.use_cyclic_u)
    return len(flags) == 2


NATIVE_LOFT_OPTION = "四截面原生拓扑与 UV（实验）"
_NATIVE_LOFT_ON = ("实验放样 UV 兼容", "优先采用手动 UV 设置", "逐截面适配 UV", "V向闭合")
_NATIVE_LOFT_OFF = ("U向闭合", "反转侧面法线", "沿用旧版完整 UV", "实验放样 反转全部面",
                    "启用Profile字段缩放", "启用显式Profile索引排序", "反转集合截面顺序", "平滑着色")


def loft_native_hint(requested, settings, dynamic, muted):
    if muted or requested is False:
        return ""
    if requested is None:
        return "原生拓扑由连线、字段或动画控制"
    unknown = False
    for name in (*_NATIVE_LOFT_ON, *_NATIVE_LOFT_OFF, "缩放"):
        if name in dynamic or name not in settings:
            unknown = True
        elif name == "缩放":
            if not abs(settings[name] - 1.0) <= 1e-6:
                return "请将“缩放”设为 1"
        elif name in _NATIVE_LOFT_ON and not settings[name]:
            return f"请先开启“{name}”"
        elif name in _NATIVE_LOFT_OFF and settings[name]:
            return f"请先关闭“{name}”"
    if unknown:
        return "部分输入受控或缺失，无法确认原生拓扑条件"
    return "仅适用于沿坐标轴平移的四条同形闭合折线"


def _draw_native_loft(layout, *, mod=None, node=None):
    from .spline_cloner_presets import animation_control
    group = node.node_tree if node is not None else mod.node_group
    if not group.get("xl_native_arc_4670"):
        return
    muted = node.mute if node is not None else not mod.show_viewport
    if muted:
        return
    prop = "default_value" if node is not None else "value"
    def control(name):
        if node is not None:
            entry = node.inputs.get(name)
            if not entry or entry.is_linked or not entry.enabled or entry.is_unavailable:
                return None
        else:
            port = group.interface.items_tree.get(name)
            if not port or _uses_field(mod, port.identifier):
                return None
            entry = modifier_input_entry(mod, port.identifier)
        if entry is None or not hasattr(entry, prop):
            return None
        if animation_control(entry.id_data, {entry.path_from_id(prop): name}):
            return None
        return entry
    if group.get("xl_rect_strip") == "Socket_35":
        split = control("矩形分面封盖")
        use_cap = getattr(control("封顶"), prop, None)
        segments = getattr(control("U向分辨率"), prop, None)
        eligible = use_cap is True and segments == 16
        if split is not None and split.id_data.is_editable and not split.is_property_readonly(prop):
            active = getattr(split, prop)
            if active or eligible:
                layout.prop(split, prop, text="矩形分面封盖")
            if active:
                layout.label(text="长边起始，每边四等分，长宽比约 1.5 至 1.83" if eligible else "请开启封顶并将 U 向分辨率设为 16", icon='INFO')
                if eligible:
                    for label in ("起盖起点侧换边", "起盖对侧换边", "末盖起点侧换边", "末盖对侧换边"):
                        item = control(label)
                        if item is not None and item.id_data.is_editable and not item.is_property_readonly(prop):
                            layout.prop(item, prop, text=label)
                        else:
                            layout.label(text=label + "由连线或动画控制", icon='INFO')
        elif eligible:
            layout.label(text="矩形分面封盖由连线或动画控制", icon='INFO')
    if group.get("xl_equal_phong") == "Socket_34":
        equal = control("无盖时按面等权平滑")
        cap = getattr(control("封顶"), prop, None)
        smooth = getattr(control("平滑着色"), prop, None)
        if equal is not None and equal.id_data.is_editable and not equal.is_property_readonly(prop):
            active = getattr(equal, prop)
            if active or (cap is False and smooth is True):
                layout.prop(equal, prop, text="无盖时按面等权平滑")
            if active and cap is not False:
                layout.label(text="等权平滑需关闭封顶" if cap is True else "封顶受控，等权平滑仅用于无盖轮廓", icon='INFO')
            elif active and smooth is not True:
                layout.label(text="等权平滑需开启平滑着色" if smooth is False else "平滑着色受控", icon='INFO')
        elif cap is False and smooth is True:
            layout.label(text="等权平滑由连线或动画控制", icon='INFO')
    if group.get("xl_direct_order"):
        order = control("启用显式Profile索引排序")
        scale = control("启用Profile字段缩放")
        def editable_value(item):
            if item is not None and item.id_data.is_editable and not item.is_property_readonly(prop):
                return getattr(item, prop)
            return None
        indexed, scaled, notes = profile_controls(
            editable_value(order), editable_value(scale), editable_value(control(NATIVE_LOFT_OPTION)), muted)
        if indexed:
            layout.prop(order, prop, text="按截面编号排序")
        if scaled:
            layout.prop(scale, prop, text="按截面属性缩放")
        for text in notes:
            layout.label(text=text, icon="INFO")
    if group.get("xl_raw_fold_cap") == "Socket_33":
        fold = control("折返时采用 C4D 末盖面序")
        locked = fold is None or not fold.id_data.is_editable or fold.is_property_readonly(prop)
        def current(key):
            item = control(key)
            return getattr(item, prop) if item is not None else None
        visible, reason = fold_option_state(
            getattr(fold, prop, None), current("封顶"), current("三截面独立展开 UV"), locked)
        if visible:
            layout.prop(fold, prop, text="折返时采用 C4D 末盖面序")
        if reason:
            layout.label(text=("折返面序" if locked else "") + reason, icon="INFO")
    if group.get("xl_mixed_rails_option") == "Socket_40":
        mixed = control("四截面混合折线保角（实验）")
        if mixed is not None and mixed.id_data.is_editable and not mixed.is_property_readonly(prop):
            layout.prop(mixed, prop, text="混合折线保角")
            if getattr(mixed, prop):
                layout.label(text="四条闭合折线，边数有差异", icon="INFO")
                layout.label(text="U 需大于最大边数")
                checks = (("优先采用手动 UV 设置", True), ("实验放样 UV 兼容", True), ("V向闭合", True),
                          (NATIVE_LOFT_OPTION, False), ("单个|全部", False), ("平滑着色", False),
                          ("校验兼容输入", False), ("反转侧面法线", False), ("实验放样 反转全部面", False),
                          ("反转集合截面顺序", False), ("沿用旧版完整 UV", False),
                          ("启用Profile字段缩放", False), ("启用显式Profile索引排序", False),
                          ("三截面平滑插值（实验）", False))
                for option, required in checks:
                    item = control(option)
                    if item is None:
                        layout.label(text="部分条件受控，请核对输入", icon="INFO")
                        break
                    if getattr(item, prop) != required:
                        if option == "优先采用手动 UV 设置" and item.id_data.is_editable and not item.is_property_readonly(prop):
                            layout.prop(item, prop, text=option)
                        layout.label(text=("请先开启" if required else "请先关闭") + option, icon="INFO")
                        break
                else:
                    def setting(name):
                        value = control(name)
                        return None if value is None else getattr(value, prop)
                    limits = [setting(name) for name in ("缩放","U向分辨率","V向分辨率","封顶","U向闭合")]
                    if None in limits:
                        layout.label(text="部分条件受控，请核对输入", icon="INFO")
                    elif abs(limits[0]-1.0) >= 1e-6:
                        layout.label(text="请将缩放设为 1", icon="INFO")
                    elif limits[1] < 4 or limits[2] < 2:
                        layout.label(text="请将 U 设为至少 4，V 至少 2", icon="INFO")
                    elif limits[3] and not limits[4]:
                        layout.label(text="端盖按轮廓投影，倾斜过大时沿用旧版", icon="INFO")
                    else:
                        item = control("逐截面适配 UV")
                        if item is not None and item.id_data.is_editable and not item.is_property_readonly(prop):
                            layout.prop(item, prop, text="逐截面适配 UV")
    entry = control(NATIVE_LOFT_OPTION)
    if entry is None:
        layout.label(text="原生拓扑由连线、字段或动画控制", icon='INFO')
        return
    if entry.id_data.is_editable and not entry.is_property_readonly(prop):
        layout.prop(entry, prop, text="四截面原生拓扑与 UV")
    if not getattr(entry, prop):
        return
    values = {}
    for name in (*_NATIVE_LOFT_ON, *_NATIVE_LOFT_OFF, "缩放"):
        item = control(name)
        if item is not None:
            values[name] = getattr(item, prop)
    # Keep the first available prerequisite next to the option it unlocks.
    hint = loft_native_hint(True, values, (), False)
    for name in ("优先采用手动 UV 设置", "逐截面适配 UV"):
        if hint == f"请先开启“{name}”":
            prerequisite = control(name)
            if (prerequisite is not None and prerequisite.id_data.is_editable
                    and not prerequisite.is_property_readonly(prop)):
                layout.prop(prerequisite, prop, text=name)
            break
    layout.label(text=hint, icon='INFO')


def fold_option_state(enabled, caps, mixed, controlled):
    if controlled is not False or type(enabled) is not bool:
        return (False, "由连线、字段或动画控制")
    if not enabled:
        if caps is True and mixed is True:
            return (True, "")
        return (False, "")
    if type(caps) is not bool:
        return (True, "封顶受控")
    if not caps:
        return (True, "封顶未开启")
    if type(mixed) is not bool:
        return (True, "三截面独立展开 UV 受控")
    if not mixed:
        return (True, "三截面独立展开 UV 未开启")
    return (True, "三截面折返时末盖与侧面共边同向")


def profile_controls(indexed, scaled, native, muted):
    if muted is not False:
        return (False, False, ())

    def _is_bool(value):
        return type(value) is bool

    notes = []
    indexed_known = _is_bool(indexed)
    scaled_known = _is_bool(scaled)

    if not indexed_known:
        notes.append("截面排序受控")
    if not scaled_known:
        notes.append("截面缩放受控")

    if native is not False:
        indexed_editable = indexed is True
        scaled_editable = scaled is True
        if native is not True:
            notes.append("四截面模式受控")
        elif indexed_editable or scaled_editable:
            notes.append("四截面模式下请关闭截面属性")
        elif indexed_known and scaled_known:
            notes.append("关闭四截面模式可设置截面属性")

    else:
        indexed_editable = indexed_known
        scaled_editable = scaled_known

    if indexed is True:
        notes.append("xl_loft_profile_index 编号 1 到 N")
    if scaled is True:
        notes.append("xl_loft_profile_scale 字段缩放")

    return (indexed_editable, scaled_editable, tuple(notes))

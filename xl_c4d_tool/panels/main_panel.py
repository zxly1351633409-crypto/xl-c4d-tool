import json

import bpy
from ..utils.logger import logger
from ..utils.addon_preferences import get_addon_preferences
from ..utils.icon_manager import icon_value
from ..utils.library_catalog import category_definition, enrich_item, sort_items
from ..utils.modifier_library import grouped_modifier_manifest, load_modifier_manifest


def _basic_remap_controls(layout, modifier, shared):
    """Expose the actual per-modifier enum. Author the curve only on an isolated layer."""
    from ..operators.basic_field_migration import is_current_basic_contour, _editor
    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry
    if not is_current_basic_contour(modifier):
        return
    group = modifier.node_group
    names = ("域类型", "轮廓模式", "曲线", "步数", "C4D无重映射兼容", "C4D完整矩阵控制器兼容（候选）")
    ports = {s.name: s.identifier for s in group.interface.items_tree
             if s.item_type == "SOCKET" and s.in_out == "INPUT" and s.name in names}
    if len(ports) != len(names):
        return
    def value(key):
        return get_modifier_input(modifier, ports[key])
    if value("域类型") == "Object Field":
        from ..operators.basic_field_migration import object_falloff_target
        fields = {s.name: s.identifier for s in group.interface.items_tree
                  if s.item_type == "SOCKET" and s.in_out == "INPUT"}
        box = layout.box()
        def expose(key):
            if key in fields:
                slot = modifier_input_entry(modifier, fields[key])
                if slot is not None:
                    box.prop(slot, "value", text=key)
        expose("立方域兼容")
        if get_modifier_input(modifier, fields.get("立方域兼容", "")):
            for key in ("中心", "半尺寸", "内区比例", "坐标对象"):
                expose(key)
            return
        for key in ("物体形状", "域控制器", "隐藏界面辅助"):
            expose(key)
        if value("C4D无重映射兼容"):
            expose("C4D无重映射兼容")
            return
        target = object_falloff_target(modifier)
        if not target:
            return
        _, switch = target
        if switch is None:
            op = box.operator("object.xl_enable_object_falloff")
            op.owner_name, op.modifier_name, op.group_name = modifier.id_data.name, modifier.name, group.name
        elif shared:
            box.label(text="先独立此基础域轮廓，再调整物体域衰减", icon="INFO")
        else:
            box.prop(switch, "boolean", text="物体域衰减")
            if switch.boolean:
                expose("内部衰减")
                expose("柔和衰减")
                write = target[0].nodes.get("XL Object Field mesh curve")
                if write is not None:
                    box.prop(write, "boolean", text="写入网格和曲线")
                    box.label(text="自定义权重保留已有同名属性", icon="INFO")
        return
    if value("域类型") not in {"Linear Field", "C4D球域"}:
        return
    def show(box, name, label):
        item = modifier_input_entry(modifier, ports[name])
        if item is not None:
            box.prop(item, "value", text=label)
        elif ports[name] in modifier:
            box.prop(modifier, '["' + ports[name] + '"]', text=label)
    box = layout.box()
    if value("域类型") == "Linear Field":
        show(box, "C4D完整矩阵控制器兼容（候选）", "完整矩阵控制器")
        if not value("C4D完整矩阵控制器兼容（候选）"):
            box.label(text="开启后可调整线性域轮廓", icon="INFO")
            return
    if value("C4D无重映射兼容"):
        show(box, "C4D无重映射兼容", "跳过重映射")
        box.label(text="关闭后可调整轮廓", icon="INFO")
        return
    if value("域类型") == "C4D球域":
        from ..operators.basic_field_migration import can_repair_sphere_alias
        control = "球域使用 C4D 范围和钳制"
        item = group.interface.items_tree.get(control)
        if item is not None and item.identifier == group.get("xl_native_sphere_range"):
            ports[control] = item.identifier
            show(box, control, control)
        if can_repair_sphere_alias(modifier):
            action = box.operator("object.xl_repair_sphere_alias", icon="FILE_REFRESH")
            action.owner_name = modifier.id_data.name
            action.modifier_name = modifier.name
            action.group_name = group.name
    show(box, "轮廓模式", "轮廓模式")
    mode = value("轮廓模式")
    if mode == "Quadratic":
        show(box, "曲线", "曲线强度")
    elif mode in {"Step", "Quantize"}:
        show(box, "步数", "步数")
        if value("步数") == 0:
            box.label(text="步数为 0 时按 1 步计算", icon="INFO")
    elif mode == "Curve":
        if value("域类型") == "C4D球域":
            key = "球域使用 C4D 默认轮廓曲线"
            item = group.interface.items_tree.get(key)
            if item is not None and item.identifier == group.get("xl_sphere_default_curve"):
                ports[key] = item.identifier
                show(box, key, key)
                if value(key):
                    return
        if shared:
            box.label(text="编辑前请先独立此基础域轮廓", icon="INFO")
            return
        try:
            _, editor = _editor(group)
        except (RuntimeError, KeyError, AttributeError):
            box.label(text="未找到本层的轮廓曲线", icon="INFO")
            return
        if editor.is_editable:
            box.template_curve_mapping(editor.nodes["可编辑轮廓"], "mapping")


def _extrude_cap_controls(layout, modifier):
    """Keep the original UV selection intact until the user chooses a mapping."""
    group = getattr(modifier, "node_group", None)
    if not group or group.name.split(".", 1)[0] != "XL_挤压" or " [" in group.name:
        return
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry
    if not group.get(GROUP_REVISION_KEY) or group.get(GROUP_REVISION_KEY) != expected_group_revision("XL_挤压"):
        return
    from .extrude_axis_controls import modifier_axis_priority
    modifier_axis_priority(layout, modifier)
    from .extrude_quad_frame import modifier_quad
    modifier_quad(layout, modifier)
    ob = getattr(modifier, "id_data", None)
    if ob and ob.type == "CURVE" and len(ob.data.splines) == 1:
        from ..operators.modifier_library import nested_modifier_target
        single = nested_modifier_target(modifier, True)
        if single and single[2]:
            op = layout.operator("object.xl_nested_extrude", text="XZ 轮廓 · 启用分离封盖与 UV")
            op.owner_name = ob.name
            op.modifier_name = modifier.name
            op.single = True
        return
    if not ob or ob.type != "CURVE" or len(ob.data.splines) != 2:
        return
    if any(sp.type != "POLY" or not sp.use_cyclic_u for sp in ob.data.splines):
        return
    from ..operators.modifier_library import nested_modifier_target
    target = nested_modifier_target(modifier)
    if target:
        if target[2]:
            quad = all(len(s.points)==4 for s in ob.data.splines)
            label = "双四边 · 保持轮廓并启用等比 UV" if quad else "双环 · 保持轮廓并启用封盖 UV"
            op = layout.operator("object.xl_nested_extrude", text=label)
            op.quad = quad
            op.owner_name = ob.name
            op.modifier_name = modifier.name
        else:
            layout.label(text="双环封盖 · 请先将挤出方向设为" + target[1], icon="INFO")
    inputs = {s.name: s.identifier for s in group.interface.items_tree
              if s.item_type == "SOCKET" and s.in_out == "INPUT"}
    key = "使用 C4D 等比封盖 UV"
    if not {key, "实验分离封盖和UV", "起点封盖", "终点封盖", "三角填充", "高级参数"} <= inputs.keys():
        return
    read = lambda name: get_modifier_input(modifier, inputs[name])
    show, pair = _extrude_pair_mode(inputs, read)
    if not show:
        return
    def enabled(name):
        return read(name) in (True, "启用")
    entry = modifier_input_entry(modifier, inputs[key])
    if entry is None:
        return
    if pair:
        uv = modifier_input_entry(modifier, inputs[pair]) if pair in inputs else None
        if uv is None:
            return
    box = layout.box()
    if pair:
        box.prop(uv, "value", text=pair)
        if not _pair_iso_visible(box, read, pair):
            return
    box.prop(entry, "value", text="等比封盖 UV")
    if not enabled(key):
        box.label(text="改变轴向分段可能改变封盖贴图", icon="INFO")


def _pair_controls(axis, steps, tri, both, pair_enabled, depth):
    if not isinstance(axis, str) or axis not in ("X轴", "Y轴", "Z轴"):
        return "skip"
    if type(steps) is not int or steps <= 0:
        return "skip"
    if type(tri) is not bool or type(both) is not bool:
        return "skip"
    if pair_enabled is None:
        return "linked"
    if type(pair_enabled) is not bool:
        return "skip"
    if depth > 0:
        return "fixed" if pair_enabled else "show"
    if steps == 1:
        return "show"
    if not pair_enabled:
        return "show" if tri and both else "enable"
    if axis in ("X轴", "Y轴") and steps > 1:
        return "fixed"
    return "show"

def _pair_iso_visible(box, read, pair):
    tri = read("三角填充") in (True, "启用")
    both = all(read(k) in (True, "启用") for k in ("起点封盖", "终点封盖"))
    result = _pair_controls(read("挤出方向"), read("轴向分段"), tri, both, read(pair), read("挤出距离"))
    # With preserved coordinates the negative plain pair path already projects caps.
    if (result == "show" and not tri and read(pair) is True
            and read("挤出距离") < 0 and read("保持输入轮廓坐标") is True):
        result = "fixed"
    if result == "fixed":
        box.label(text="当前双环贴图固定封盖比例", icon="INFO")
    elif result == "enable":
        box.label(text="当前组合仅支持双环贴图开关", icon="INFO")
    return result == "show"


def _extrude_pair_mode(inputs, read):
    def enabled(name):
        return read(name) in (True, "启用")
    start, end = enabled("起点封盖"), enabled("终点封盖")
    if not (enabled("实验分离封盖和UV") and enabled("高级参数") and (start or end)):
        return False, None
    tri = enabled("三角填充")
    pair = None
    plain = {"挤出距离", "挤出方向", "轮廓细分", "保留分离实例", "实验世界距离补偿",
             "使用生成器坐标", "C4D封盖圆角兼容（实验）", "C4D孔洞封盖倒角兼容（实验）"}
    if plain <= inputs.keys():
        depth = read("挤出距离")
        if (isinstance(depth, (int, float)) and abs(depth) > 1.e-6
                and read("挤出方向") in ("X轴", "Y轴", "Z轴")
                and "轴向分段" in inputs and type(read("轴向分段")) is int and read("轴向分段") >= 1
                and all(read(k) is not None for k in plain)
                and not read("轮廓细分")
                and not any(enabled(k) for k in plain - {"挤出距离", "挤出方向", "轮廓细分"})):
            if not tri:
                pair = "双环非三角封盖 UV"
            elif depth < 0.0:
                pair = "双环负向三角面 UV"
            else:
                return True, None
    if not pair and not (tri and start and end):
        return False, None
    return True, pair


def _extrude_profile(context, count=2):
    """Only infer profile type from a direct, unmodified source curve."""
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or tree.bl_idname != "GeometryNodeTree" or not tree.is_editable:
        return False
    node = tree.nodes.active
    if not node or node.bl_idname != "GeometryNodeGroup" or not node.select or node.mute:
        return False
    group = node.node_tree
    root = "XL_挤压"
    if not group or group.name.split(".", 1)[0] != root:
        return False
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    if not group.get(GROUP_REVISION_KEY) or group.get(GROUP_REVISION_KEY) != expected_group_revision(root):
        return False
    geo = next((p for p in node.inputs if p.type == "GEOMETRY"), None)
    if geo is None or len(geo.links) != 1:
        return False
    edge = geo.links[0]
    source = edge.from_node
    if not edge.is_valid or edge.is_muted or source.mute:
        return False
    if source.type == "GROUP_INPUT":
        ob = context.active_object
        if (not ob or len(ob.modifiers) == 0 or ob.modifiers[0].type != "NODES"
                or ob.modifiers[0].node_group != tree or edge.from_socket != next(
                    (p for p in source.outputs if p.type == "GEOMETRY"), None)):
            return False
    elif source.bl_idname == "GeometryNodeObjectInfo":
        if (edge.from_socket != source.outputs.get("Geometry") or source.inputs["Object"].is_linked
                or source.inputs["As Instance"].is_linked or source.inputs["As Instance"].default_value):
            return False
        ob = source.inputs["Object"].default_value
        if not ob or ob.modifiers:
            return False
    else:
        return False
    if (ob.type != "CURVE" or len(ob.data.splines) != count
            or any(sp.type != "POLY" or not sp.use_cyclic_u for sp in ob.data.splines)):
        return False
    return tree, node, ob


def nested_preset_target(context, layout=None, single=False):
    source = _extrude_profile(context, 1 if single else 2)
    if not source:
        return
    tree, node, ob = source
    from ..operators.modifier_library import nested_profile_axis
    from ..operators.spline_cloner_presets import animation_control
    from ..utils.modifier_library import GROUP_REVISION_KEY
    if tree.get(GROUP_REVISION_KEY):
        return
    keys = ("保持输入轮廓坐标", "实验分离封盖和UV", "双环非三角封盖 UV", "双环负向三角面 UV")
    from ..operators.quad_profile import QUAD_FLAGS, QUAD_CHECK, quad_axis, quad_controls
    quad = not single and all(len(s.points)==4 for s in ob.data.splines)
    checks = []
    if single:
        keys = ("实验分离封盖和UV",)
    elif quad:
        keys = QUAD_FLAGS
        checks = [node.inputs.get(key) for key in QUAD_CHECK]
        if any(not p or p.is_linked for p in checks):
            return
        if not quad_controls(lambda key: node.inputs[key].default_value):
            return
    ports = [node.inputs.get(key) for key in keys]
    if any(not p or p.type != "BOOLEAN" or p.is_linked or p.is_property_readonly("default_value") for p in ports):
        return
    if all(p.default_value for p in ports):
        return
    direction = node.inputs.get("挤出方向")
    if not direction or direction.is_linked:
        return
    transform = None
    geo = next(p for p in node.inputs if p.type == "GEOMETRY")
    src = geo.links[0].from_node
    if ob.data.shape_keys:
        return
    if src.bl_idname == "GeometryNodeObjectInfo" and src.transform_space == "RELATIVE":
        host = context.active_object
        if not host or host == ob or not any(m.type == "NODES" and m.node_group == tree for m in host.modifiers):
            return
        try:
            transform = (host.matrix_world.inverted() @ ob.matrix_world if single else host.matrix_world.to_3x3().inverted() @ ob.matrix_world.to_3x3())
        except ValueError:
            return
    if single:
        from ..operators.modifier_library import xz_profile_supported
        axis = 2 if xz_profile_supported(ob, transform) else None
    else:
        axis = quad_axis(ob, transform) if quad else nested_profile_axis(ob, transform)
    if axis is None:
        return
    expected_direction = ("X轴", "Y轴", "Z轴")[axis]
    if direction.default_value != expected_direction:
        if layout is not None:
            layout.label(text="双环封盖 · 请先将挤出方向设为" + expected_direction, icon="INFO")
        return
    paths = {p.path_from_id("default_value"): p.name for p in ports + [direction] + checks}
    if not animation_control(tree, paths):
        return tree, node, ob, ports


def draw_extrude_node_controls(layout, context):
    from .extrude_axis_controls import node_axis_priority
    priority = node_axis_priority(layout, context)
    from .extrude_quad_frame import node_quad
    quad = node_quad(layout, context)
    return _extrude_surface_controls(layout, context) or priority or quad


def _extrude_surface_controls(layout, context):
    single = nested_preset_target(context, single=True)
    if single:
        tree, node, ob, ports = single
        op = layout.operator("node.xl_nested_extrude", text="XZ 轮廓 · 启用分离封盖与 UV")
        op.tree_name, op.node_name, op.source_name = tree.name, node.name, ob.name
        op.single = True
        return True
    target = _extrude_profile(context)
    if not target:
        return False
    tree, node, ob = target
    eligible = nested_preset_target(context, layout)
    if eligible:
        quad = all(len(s.points)==4 for s in ob.data.splines)
        label = "双四边 · 保持轮廓并启用等比 UV" if quad else "双环 · 沿用修改器封盖与 UV"
        op = layout.operator("node.xl_nested_extrude", text=label)
        op.quad = quad
        op.tree_name, op.node_name, op.source_name = tree.name, node.name, ob.name
    ports = {p.name:p for p in node.inputs}
    key = "使用 C4D 等比封盖 UV"
    expected = (key, "实验分离封盖和UV", "起点封盖", "终点封盖", "三角填充", "高级参数")
    if not all(k in ports for k in expected):
        return False
    if any(ports[k].is_linked for k in expected[1:]):
        return False
    def read(k):
        p = ports[k]
        return None if p.is_linked else p.default_value
    show, pair = _extrude_pair_mode(ports, read)
    if not show or (pair and pair not in ports):
        return bool(eligible)
    box = layout.box()
    box.label(text="双环封盖贴图", icon="GROUP_UVS")
    def expose(k, label):
        p = ports[k]
        if p.is_linked:
            box.label(text=label + "由连线控制", icon="LINKED")
        elif p.enabled and not p.is_unavailable:
            box.prop(p, "default_value", text=label)
    if pair:
        expose(pair, pair)
        if not _pair_iso_visible(box, read, pair):
            return True
    expose(key, "等比封盖 UV")
    if read(key) is False:
        box.label(text="改变轴向分段可能改变封盖贴图", icon="INFO")
    return True


def _scatter_preview_controls(layout, modifier):
    _draw_existing_scatter_controls(layout, modifier)
    group = getattr(modifier, "node_group", None)
    if group and group.get("xl_scatter_extension"):
        from ..scatter_controls import draw
        draw(layout, modifier, group)


def _draw_existing_scatter_controls(layout, modifier):
    """Expose the live proxy controls without changing modifier settings on draw."""
    group = getattr(modifier, "node_group", None)
    if group is None:
        return
    name = group.name.split(" [", 1)[0]
    base, sep, suffix = name.rpartition(".")
    if sep and suffix.isdecimal():
        name = base
    if not name.startswith("XL_散布_") or " [" in group.name:
        return
    from ..utils.scatter_node_controls import DISTRIBUTION_FIELDS, draw_distribution_stack, LOAD_FIELDS, draw_load_notes, SOURCE, draw_preview_notes, draw_proxy_notes
    if name in DISTRIBUTION_FIELDS:
        return draw_distribution_stack(layout, modifier, name)
    if name != "XL_散布_完整系统":
        return
    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry, field_driven
    from ..utils.scatter_node_controls import modifier_status, render_enabled
    keys = ("代理模式", "仅视口代理")
    ports = {item.name: item.identifier for item in group.interface.items_tree
             if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name in keys + SOURCE + LOAD_FIELDS + ("显示百分比", "仅视口减量")}
    if not all(k in ports for k in keys):
        return
    def read(key):
        return None if field_driven(modifier, ports[key]) else get_modifier_input(modifier, ports[key])
    mode, local = (read(k) for k in keys)
    if mode not in ("原始", "点", "线框", "凸壳") or type(local) is not bool:
        return
    box = layout.box()

    def control(key):
        if field_driven(modifier, ports[key]):
            box.label(text=key + " · 由属性控制", icon="LINKED")
            return
        prop = modifier_input_entry(modifier, ports[key])
        if prop is not None:
            from ..utils.scatter_node_controls import ratio_caption
            box.prop(prop, "value", text=ratio_caption(key,prop.value) if key=="显示百分比" else key)
        elif ports[key] in modifier:
            box.prop(modifier, '["%s"]' % bpy.utils.escape_identifier(ports[key]), text=key)

    if all(k in ports for k in SOURCE):
        from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
        if group.get(GROUP_REVISION_KEY) == expected_group_revision(name):
            use_collection = get_modifier_input(modifier, ports["使用集合"])
            from ..scatter_controls import inactive
            for key in SOURCE:
                if inactive(modifier,group,key):continue
                if key == "实例物体" and use_collection:
                    continue
                if key in ("实例集合", "集合种子") and not use_collection:
                    continue
                control(key)
                if key in ("实例物体", "实例集合") and read(key) is None:
                    box.label(text="请选择" + key, icon="INFO")
            box.separator()
    box.label(text="视口与渲染",icon="RESTRICT_VIEW_OFF")
    for key in keys:
        control(key)
    if "显示百分比" in ports:
        control("显示百分比")
        if "仅视口减量" in ports:
            control("仅视口减量")
    from ..operators.scatter_preview_preset import modifier_preview_state
    state = modifier_preview_state(modifier)
    if state and state[0]:
        preset = box.operator("object.xl_scatter_viewport_preview", text="仅在视口使用代理和减量", icon="RESTRICT_VIEW_ON")
        preset.modifier_name = modifier.name
        preset.token = state[1]
    loaded = False
    if all(k in ports for k in LOAD_FIELDS):
        control(LOAD_FIELDS[0])
        if read(LOAD_FIELDS[0]) is True:
            for key in LOAD_FIELDS[1:]:
                control(key)
            values = {key: read(key) for key in LOAD_FIELDS + ("显示百分比",) if key in ports}
            if not render_enabled(modifier):
                values.pop("仅视口限制", None)
            draw_load_notes(box, values)
            loaded = values.get("负载策略") == "限制数量"
    ratio = read("显示百分比") if "显示百分比" in ports else None
    key = "仅视口减量" if "仅视口减量" in ports else None
    preview = read(key) if key else False
    modifier_status(box, modifier)
    if not render_enabled(modifier):
        draw_preview_notes(box, ratio, preview, key, False, loaded)
        return
    draw_proxy_notes(box, mode, local, ratio, preview, bpy.context)
    draw_preview_notes(box, ratio, preview, key, True, loaded)


def _float_input(modifier, name):
    """Read one float input by interface name; None when absent or unreadable."""
    group = getattr(modifier, "node_group", None)
    if group is None:
        return None
    for item in getattr(group.interface, "items_tree", ()) or ():
        if (getattr(item, "item_type", "SOCKET") == "SOCKET"
                and getattr(item, "in_out", "INPUT") == "INPUT"
                and getattr(item, "name", None) == name):
            try:
                from ..utils.modifier_inputs import get_modifier_input
                value = get_modifier_input(modifier, item.identifier, None)
                return None if value is None else float(value)
            except Exception:
                return None
    return None


def _fit_text(fit):
    """One-line digest of the recorded fit inputs (R256)."""
    if not isinstance(fit, dict):
        return "无记录"
    parts = []
    for name in ("轴向", "模式", "结束模式", "起点", "终点", "偏移"):
        value = fit.get(name)
        if value is None:
            continue
        if isinstance(value, float):
            value = round(value, 6)
        parts.append("%s=%s" % (name, value))
    return "、".join(parts) or "无记录"


def _fit_num_text(value):
    """Compact number for the R258 window line."""
    try:
        return ("%.6f" % float(value)).rstrip("0").rstrip(".") or "0"
    except (TypeError, ValueError):
        return "?"


FIT_EVAL_LABELS = {
    # R266: "ordered" is a point-order result, not a claim that the shape is unchanged.
    # R269: when the check could not pair every evaluated point with the snapshot the
    # label below is replaced, so "ordered" never prints the snapshot-consistent sentence
    # for a driven shape change or a whole translation.
    "ordered": "点序与绑定快照一致",
    "reordered": "点序已重排",
    "size_changed": "轨内点数已变化",
    "rail_count_changed": "轨数已变化",
    "foreign_guide": "外来 guide 不判定",
    "evaluated_unavailable": "求值几何不可用",
    "no_snapshot": "无绑定快照",
    "not_bound": "未绑定",
    "unsupported_guide": "guide 不受支持",
    "unsupported_curve": "求值曲线非 POLY，不判定",
    "no_guide": "未指定 guide",
    "no_modifier": "未指定修改器",
}

FIT_EVAL_STATE_TEXT = {
    "prior_frame": "上次检查在第 %s 帧（当前第 %s 帧），求值几何可能已随帧变化，请重新点击",
    "shape_edited": "导轨形态键已变化，请重新检查求值几何",
    "guide_edited": "guide 控制点在上次检查后已改动，请重新点击",
    "stale_binding": "结果已过期（绑定已重做或 guide 已变），请重新点击",
    # R267: the check read either the raw control points or the evaluated geometry; a
    # change of that kind means the stored result describes a different input, even when
    # the frame did not move.
    "runtime_now_driven": "guide 现在是受驱动/修改器几何（上次检查读的是原始控制点），求值几何可能不同，请重新点击",
    "runtime_now_static": "guide 已不再受驱动（上次检查读的是求值几何），当前的求值输入已不同，请重新点击",
    "guide_unreadable": "guide 控制点当前读不到（曲线类型或点数已变），上次结果不代表当前，请重新点击",
}


def _fit_eval_text(row, state=True, frame=None):
    """R260/R261/R266: one persisted per-modifier evaluated-check row, for the panel only.

    R261: the row is stale when it was checked against another binding generation or
    another guide (rename/reuse is covered by the live-name lookup).
    R266: the caller passes fit_eval_row_state() instead of a bool.  A dynamic row
    checked on another frame (prior_frame) and a row whose guide control points were
    edited after the check (guide_edited) are never shown as a current result.  A
    current row names the frame it was checked on and says that a shape change still
    needs an explicit re-check: "ordered" never promises the evaluated shape is
    unchanged.  This function only formats a property; it never evaluates a depsgraph.
    R267: two more states keep the same rule.  guide_runtime_changed switches the wording
    by the direction stored in the row (raw control points vs evaluated geometry) and
    guide_unreadable says the current guide cannot even be read, so the stored numbers
    are not a current result.  Both are drawn as ERROR by the caller, like prior_frame.
    """
    if not isinstance(row, dict):
        return ""
    if isinstance(state, bool):
        state = "current" if state else "stale_binding"
    if state == "prior_frame":
        return "求值检查 %s：%s" % (
            row.get("modifier") or "?",
            FIT_EVAL_STATE_TEXT["prior_frame"] % (row.get("frame"), frame))
    if state == "guide_runtime_changed":
        key = ("runtime_now_static" if row.get("dynamic") else "runtime_now_driven")
        return "求值检查 %s：%s" % (row.get("modifier") or "?",
                                   FIT_EVAL_STATE_TEXT[key])
    if state in ("guide_edited", "shape_edited", "stale_binding", "guide_unreadable"):
        return "求值检查 %s：%s" % (row.get("modifier") or "?",
                                   FIT_EVAL_STATE_TEXT[state])
    status = str(row.get("status") or "?")
    unmatched = row.get("unmatched_tracks") or []
    label = FIT_EVAL_LABELS.get(status, status)
    raw_state = row.get("bind_raw_state") if state == "current" else None
    if status == "ordered" and raw_state in ("changed", "unreadable"):
        label = "控制点与绑定时不同" if raw_state == "changed" else "无法核对绑定时的控制点"
    if status == "ordered" and unmatched and raw_state not in ("changed", "unreadable"):
        label = "点序未重排；求值几何与绑定快照不同"
    bits = []
    source = row.get("source")
    if source == "evaluated_geometry":
        bits.append("求值几何")
    elif source == "control_points":
        bits.append("控制点")
    tracks = row.get("tracks") or []
    if tracks:
        bits.append("%d 轨" % len(tracks))
    points = row.get("points")
    if points:
        bits.append("%d 点" % int(points))
    if row.get("z_min") is not None and row.get("z_max") is not None:
        bits.append("z %s–%s" % (_fit_num_text(row.get("z_min")),
                                 _fit_num_text(row.get("z_max"))))
    reordered = row.get("reordered_tracks") or []
    if reordered:
        bits.append("重排轨 %s" % ",".join(str(int(v)) for v in reordered))
    size = row.get("size_changed_tracks") or []
    if size:
        bits.append("变长轨 %s" % ",".join(str(int(v)) for v in size))
    if unmatched:
        bits.append("未匹配轨 %s" % ",".join(str(int(v)) for v in unmatched))
    suffix = ("（%s）" % "，".join(bits)) if bits else ""
    # R266: a same-frame shape change needs an explicit re-check, and the row says so.
    # R269: a check that could not pair the evaluated points with the snapshot says the
    # geometry differs instead of promising the point order was verified against it.
    if status == "ordered":
        if unmatched:
            # R273: a driven but current row keeps the honest "differs" sentence; the
            # difference is what the driver does, not a fault that asks for a rebind.
            if row.get("dynamic") and state == "current":
                note = (" · 第 %s 帧检查；受驱动帧：求值几何随驱动变化，与绑定快照不同"
                        "属预期；点序判定仅针对当前帧几何" % (row.get("frame"),))
            else:
                note = (" · 第 %s 帧检查；求值几何已改变，请重查或重绑" % (row.get("frame"),)
                        if row.get("dynamic") else " · 求值几何已改变，请重查或重绑")
        else:
            note = (" · 第 %s 帧检查；改形后请重查" % (row.get("frame"),)
                    if row.get("dynamic") else " · 改形后请重查")
    else:
        note = ""
    if status == "ordered" and raw_state in ("changed", "unreadable"):
        note = " · 请检查导轨后重新绑定"
    elif status == "ordered" and unmatched and row.get("dynamic") and state == "current":
        if raw_state == "animated":
            note = " · 控制点带动画，请核对第 %s 帧的形状" % row.get("frame")
        elif raw_state == "same" and row.get("bind_raw_rebased"):
            note = " · 迁移基线：绑定时的原始控制点未知，此后未变"
        elif raw_state != "same":
            note = " · 缺少绑定时的控制点记录，无法确认变化来源"
        else:
            note = " · 第 %s 帧受驱动，原始控制点与绑定时一致" % row.get("frame")
    return "求值检查 %s：%s%s%s" % (row.get("modifier") or "?", label, suffix, note)


def _fit_window_text(effects):
    """R258: the live window and its mapped interval, one line (no evaluation)."""
    mapping = (effects or {}).get("mapping") or {}
    if mapping.get("start") is None or mapping.get("end") is None:
        return "窗口参数不可读"
    bits = ["起点 %s" % _fit_num_text(mapping.get("start")),
            "终点 %s" % _fit_num_text(mapping.get("end")),
            "偏移 %s" % _fit_num_text(mapping.get("offset"))]
    if mapping.get("min") is not None:
        bits.append("映射区间 [%s, %s]" % (_fit_num_text(mapping.get("min")),
                                          _fit_num_text(mapping.get("max"))))
    else:
        bits.append("映射区间不可用（缺绑定时 xlmt_bind_param）")
    return "、".join(bits)


class XlC4dToolPanel(bpy.types.Panel):
    bl_label = "c4d小工具"
    bl_idname = "VIEW3D_PT_xl_c4d_tool"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'c4d小工具'

    def draw(self, context):
        layout = self.layout
        props = getattr(context.scene, "xl_c4d_tool_props", None)

        if not props:
            layout.label(text="属性未初始化", icon='ERROR')
            return

        # Optional node layout dependencies are reported in its own
        # node-editor panel. The modifier browser has no install action.
        mode_items = {'NORMAL': "正常", 'MATERIAL_ID': "材质ID", 'MIST': "雾场", 'LAYER_ID': "物体ID"}
        mode_icons = {'NORMAL': 'VIEW3D', 'MATERIAL_ID': 'MATERIAL', 'MIST': 'MOD_PHYSICS', 'LAYER_ID': 'GROUP'}
        current = props.current_mode
        if current!='NORMAL':
            layout.label(text=f"当前模式: {mode_items.get(current, current)}", icon=mode_icons.get(current, 'QUESTION'))

        row = layout.row(align=True)
        for token, caption in (("MODIFIERS","修改器"), ("EFFECTS","效果"), ("TOOLS","工具")):
            row.prop_enum(props,"active_tab",token,text=caption)

        if props.active_tab == 'MODIFIERS':
            self._draw_modifier_library(layout, context, props)
        elif props.active_tab == 'EFFECTS':
            self._draw_effects(layout, props)
        elif props.active_tab == 'TOOLS':
            self._draw_tools(layout, context, props)

    def _draw_modifier_library(self, layout, context, props):
        prefs = get_addon_preferences(context)
        columns = getattr(prefs, "modifier_columns", 2)

        search = layout.row(align=True)
        search.prop(props, "modifier_search", text="", icon="VIEWZOOM")
        search.operator("preferences.xl_open_addon", text="", icon="PREFERENCES")
        query = props.modifier_search.strip().lower()
        from ..operators import spline_cloner_presets as presets
        from .xl_shelf import shelf, quick, status
        from ..utils.primitives import CONTROLS
        early = bool(query) or props.xl_shelf == 'ALL'
        current_tool = quick(layout, context) if early else None
        filtered = shelf(layout, context, props, columns=columns) if not query else False
        preset_found = presets.quick_add(layout, context, query)
        from .. import crack_plate
        if query and crack_plate.matches(query):
            crack_plate.draw(layout, context, expanded=True)
            preset_found = True
        elif not query and props.xl_shelf == 'MODEL':
            crack_plate.draw(layout, context)
        if query.casefold() in {'倒角','xl_倒角','bevel','xl_bevel'}:
            from .. import xl_bevel
            xl_bevel.button(layout)
            preset_found=True
        if query in {'基础域', '径向', '径向域', '原始坐标', 'xl_基础域'}:
            layout.operator("object.xl_radial_coordinates", text="导入径向原始坐标…", icon="IMPORT")

        if query:
            from ..utils.modifier_library import matching_assets
            entries = list(matching_assets(query))
            if entries or not preset_found:
                if context.mode == 'OBJECT' and any(item['name'] in CONTROLS for item in entries):
                    layout.label(text="参数体在 3D 游标处新建",icon="PIVOT_CURSOR")
                else:
                    status(layout, context, False)
                box = layout.box()
                box.label(text=f"搜索结果 · {len(entries)} 项", icon="VIEWZOOM")
                if not entries:box.label(text="试试工具名或参数名",icon="INFO")
                self._draw_modifier_buttons(box, sort_items([enrich_item(e) for e in entries]), columns)
        elif not filtered:
            groups = grouped_modifier_manifest()
            for key, entries in groups.items():
                path, color, icon = category_definition(key)
                panel_id = "xl_modifier_library_" + key.replace(".", "_")
                header, body = layout.panel(
                    panel_id,
                    default_closed=key not in {"generator.mesh", "generator.spline_primitive"},
                )
                header.scale_y = 1.35
                cat_icon = icon_value(f"__cat_color_{key}")
                if cat_icon:
                    header.label(text=f"{path.replace('/', ' · ')} · {len(entries)}", icon_value=cat_icon)
                else:
                    header.label(text=f"{path.replace('/', ' · ')} · {len(entries)}", icon=icon)
                if body:
                    self._draw_modifier_buttons(body, entries, columns)
                    if key == 'generator.modeling':
                        crack_plate.draw(body, context)

        obj = context.active_object
        if not early:
            current_tool = quick(layout, context)
        if not obj or not obj.modifiers:
            return
        stack_header, stack_body = layout.panel("xl_c4d_modifier_stack", default_closed=False)
        stack_header.label(text="修改器栈", icon="MODIFIER")
        if stack_body:
            if obj is None:
                stack_body.label(text="请选择一个对象", icon="INFO")
            else:
                stack_body.label(text=obj.name, icon="OBJECT_DATA")
                node_modifiers = [m for m in obj.modifiers if m.type == "NODES"]
                if not node_modifiers:
                    stack_body.label(text="尚未添加几何节点修改器")
                from ..operators.basic_field_migration import basic_contour_needs_local_copy

                from ..operators.modifier_library import live_spline_modifiers
                live_xl = live_spline_modifiers(obj)
                for modifier in node_modifiers:
                    group = modifier.node_group
                    row = stack_body.row(align=True)
                    focus = row.operator("object.modifier_set_active", text=modifier.name,
                                         icon="GEOMETRY_NODES", depress=modifier == obj.modifiers.active)
                    focus.modifier = modifier.name
                    if getattr(context.region, "width", 350) / max(1, context.preferences.system.ui_scale) < 258:
                        row = stack_body.row(align=True)
                    row.prop(modifier, "show_viewport", text="", toggle=True)
                    row.prop(modifier, "show_render", text="", toggle=True)
                    up = row.operator("object.modifier_move_up", text="", icon="TRIA_UP")
                    up.modifier = modifier.name
                    down = row.operator("object.modifier_move_down", text="", icon="TRIA_DOWN")
                    down.modifier = modifier.name
                    dup = row.operator("object.xl_duplicate_modifier", text="", icon="DUPLICATE")
                    dup.modifier_name = modifier.name
                    remove = row.operator("object.modifier_remove", text="", icon="X")
                    remove.modifier = modifier.name
                    from ..operators.loft_c4d_defaults_v2 import is_repaired_public_loft
                    if is_repaired_public_loft(modifier):
                        preset = row.operator("object.xl_apply_loft_c4d_defaults", text="", icon="PRESET")
                        preset.modifier_name = modifier.name
                    _extrude_cap_controls(stack_body, modifier)
                    if modifier != current_tool:
                        _scatter_preview_controls(stack_body, modifier)
                    presets.stack_controls(stack_body, modifier)
                    if modifier != current_tool:
                        presets.cloner_handles(stack_body, modifier)
                    from ..operators.loft_c4d_defaults_v2 import draw_loft_modifier_path
                    draw_loft_modifier_path(stack_body, modifier)
                    from ..utils.compat_notes import draw_compat_modifier
                    draw_compat_modifier(stack_body, modifier)
                    shared_contour = basic_contour_needs_local_copy(modifier)
                    _basic_remap_controls(stack_body, modifier, shared_contour)
                    if shared_contour:
                        split = stack_body.operator("object.xl_make_basic_contour_single_user",
                                                    text="独立此基础域轮廓", icon="UNLINKED")
                        split.modifier_name = modifier.name
                    if group is not None and group.name.split(" [")[0] == "XL_样条约束":
                        # R237: one entry per live modifier; the operator no longer
                        # silently takes live[0].  The persisted binding lives on the
                        # shared original mesh, so a multi-modifier object is reported
                        # explicitly instead of showing buttons that overwrite it.
                        mesh = obj.data
                        # R240: run the structural reorder check on the real draw path so
                        # a same-count permutation becomes visible/blocked even when the
                        # rail point count never changed.  It is a no-op for old bindings.
                        from ..operators.spline_binding import (binding_integrity,
                            REV_ACCEPTED, check_reorder, evaluated_report,
                            fit_condition_text, fit_disclosure, fit_drift,
                            fit_eval_display_severity, fit_eval_guide_digest,
                            fit_eval_row_state,
                            get_single_follow, guide_from_modifier, guide_raw_digest,
                            guide_runtime, snapshot_status)
                        try:
                            reorder_rep = check_reorder(obj, preview=True)
                        except Exception:
                            reorder_rep = None
                        rev = mesh.get("xlmt_bind_rev") if mesh is not None else None
                        pts = mesh.get("xlmt_bind_points") if mesh is not None else None
                        mode = (mesh.get("xlmt_bind_section_mode", "snap")
                                if mesh is not None else "snap")
                        reorder_tracks = (str(mesh.get("xlmt_bind_reorder_tracks") or "")
                                          if mesh is not None else "")
                        if reorder_rep and "preview_label" in reorder_rep:
                            reorder_tracks = reorder_rep["preview_label"]
                        previous_status = str(obj.get("xl_spline_bind_status") or "")
                        row_guide = guide_from_modifier(modifier)
                        row_guide_name = getattr(row_guide, "name", None)
                        from ..operators.spline_binding import _bound_guide_matches, _bound_guide_name
                        bound_guide = _bound_guide_name(mesh) if mesh is not None else None
                        foreign_row = bool(bound_guide and row_guide_name
                                           and not _bound_guide_matches(mesh, row_guide))
                        if foreign_row:
                            # R253 (c): a foreign guide row is shown as such; the mesh
                            # binding belongs to another guide and this modifier does
                            # not take part in the reorder decision.
                            stack_body.label(
                                text="外来 guide：%s（本网格绑定属于 %s；不参与点序判定，"
                                     "也不会改写绑定）" % (row_guide_name, bound_guide),
                                icon="INFO")
                        elif rev in REV_ACCEPTED:
                            bind_health, missing_names = binding_integrity(mesh)
                            if bind_health == "incomplete":
                                stack_body.label(
                                    text="绑定数据不完整（%d 项），请重新绑定" % len(missing_names),
                                    icon="ERROR")
                            elif bind_health != "stale_count" and mesh is not None and pts == len(mesh.vertices):
                                stack_body.label(
                                    text="绑定 %s 点 · %s" % (
                                        pts, "截面保持" if mode == "hold" else "站吸附"),
                                    icon="CHECKMARK")
                                if (reorder_rep is not None
                                        and reorder_rep.get("status")
                                        == "guide_dynamic"):
                                    # R255: a driven guide is never evaluated during a
                                    # panel draw.  Say what the binding was captured from
                                    # and offer the explicit evaluated check operator.
                                    eval_row = (reorder_rep.get("guide_evaluated") or {})
                                    eval_info = (eval_row.get(row_guide_name) or {})
                                    rails_source = str(
                                        mesh.get("xlmt_bind_rails_source") or "")
                                    eval_frame = mesh.get("xlmt_bind_eval_frame")
                                    if rails_source == "evaluated_geometry":
                                        stack_body.label(
                                            text="动态导轨已按求值几何绑定"
                                                 "（frame %s）；自动点序判定未参与，"
                                                 "可用下方按钮按求值几何显式核对"
                                                 % eval_frame,
                                            icon="INFO")
                                    else:
                                        stack_body.label(
                                            text="动态导轨求值结果%s，绑定按原始"
                                                 "控制点写入；自动点序判定未参与，请重绑或拆分"
                                                 % (eval_info.get("status")
                                                    or mesh.get("xlmt_bind_eval_status")
                                                    or "不可用"),
                                            icon="ERROR")
                                    eval_btn = stack_body.row(align=True).operator(
                                        "object.xl_check_reorder_evaluated",
                                        text="按求值几何检查点序", icon="VIEWZOOM")
                                    eval_btn.modifier_name = modifier.name
                                if (reorder_rep is not None
                                        and reorder_rep.get("status")
                                        == "rail_count_changed"):
                                    stack_body.label(
                                        text="轨数已变化：图内已回退旧路径，"
                                             "请重新绑定轨道",
                                        icon="ERROR")
                                elif reorder_tracks:
                                    stack_body.label(
                                        text="轨 %s 点序已重排：请重新绑定该轨"
                                             % reorder_tracks,
                                        icon="ERROR")
                                # R249: the contract is that strength 1 returns
                                # station + rotated offset, so any shape-key
                                # deformation is overwritten by design.  Say so in
                                # the panel instead of leaving it to be discovered.
                                key_data = (getattr(mesh, "shape_keys", None)
                                            if mesh is not None else None)
                                key_count = (len(key_data.key_blocks)
                                             if key_data is not None else 0)
                                strength = _float_input(modifier, "强度")
                                if (key_count and strength is not None
                                        and abs(strength - 1.0) <= 1e-6):
                                    stack_body.label(
                                        text="强度 1：%d 个 shape key 的形变按设计被覆盖"
                                             "（输出=站点+旋转偏移）；需保留形变请降低强度"
                                             % key_count,
                                        icon="ERROR")
                                if len(live_xl) == 1:
                                    eff = _last_evaluated_count(context, obj)
                                    if eff.get("status") == "ok" and eff.get("count") != pts:
                                        stack_body.label(
                                            text="上次求值点数 %s ≠ 绑定 %s，"
                                                 "请核对上游修改器后重绑"
                                                 % (eff.get("count"), pts),
                                            icon="ERROR")
                            else:
                                stack_body.label(
                                    text="绑定点数为旧值（%s→%s）：图内门控回退旧路径，请重绑"
                                         % (pts, len(mesh.vertices) if mesh else "?"),
                                    icon="ERROR")
                        elif previous_status in ("bound", "stale_count", "reordered"):
                            stack_body.label(
                                text="网格数据已替换：持久绑定属性已丢失，请重新重绑",
                                icon="ERROR")
                        elif row_guide is not None and guide_runtime(row_guide)["dynamic"]:
                            # R255: bind now reads the evaluated GeometrySet, so a driven
                            # guide can be bound; only the automatic order check stays off.
                            stack_body.label(
                                text="动态导轨将按当前求值几何绑定"
                                     "（自动点序判定需按求值几何显式核对）",
                                icon="ERROR")
                        else:
                            stack_body.label(text="此对象尚未持久绑定", icon="INFO")
                        if (rev in REV_ACCEPTED and mesh is not None
                                and pts == len(mesh.vertices)
                                and snapshot_status(obj).get("status") == "missing"):
                            stack_body.label(
                                text="旧绑定无重排快照：控制点同数量重排不会自动回退；"
                                     "可回填当前导轨为基线",
                                icon="INFO")
                            bf = stack_body.row(align=True).operator(
                                "object.xl_backfill_reorder_snapshot",
                                text="回填快照", icon="FILE_TICK")
                            bf.modifier_name = modifier.name
                        if len(live_xl) == 1:
                            single_follow = get_single_follow(modifier)
                            if single_follow is not None:
                                toggle_row = stack_body.row(align=True)
                                toggle_row.label(
                                    text="单轨绑定跟随（实验）：%s"
                                         % ("开" if single_follow else "关"),
                                    icon="CHECKMARK" if single_follow else "INFO")
                                toggle = toggle_row.operator(
                                    "object.xl_toggle_single_follow",
                                    text="切换", icon="FILE_REFRESH")
                                toggle.modifier_name = modifier.name
                                stack_body.label(
                                    text=("完整范围/零偏移时使用已存绑定站点；非默认起止或偏移"
                                          "始终交给原适配")
                                         if single_follow else
                                         ("单轨默认走原适配；需要绑定跟随时显式开启"
                                          "（多轨始终跟随）"),
                                    icon="INFO")
                            # R258/R259: the R257 measurements as a per-window condition.
                            # 轴向 is never used on the follow branch; 模式 only for a
                            # true sub-range (起点 != 0 or 终点 != 1); 结束模式 only when
                            # the mapped interval leaves [0, 1].  Read interface values
                            # and the mesh's bind-time params only: no evaluation, so the
                            # draw stays cheap and safe.  R259 extends the block to the
                            # two honest edge states: an old binding without the
                            # xl_spline_fit_bind record and a payload without
                            # xlmt_bind_param (判据不可用, never "no effect").
                            try:
                                fit_row = fit_drift(obj, modifier)
                                fit_view = fit_disclosure(fit_row)
                            except Exception:
                                fit_row, fit_view = None, None
                            if fit_view is not None and fit_view.get("visible"):
                                effects = (fit_row or {}).get("effects") or {}
                                if fit_view.get("old_binding"):
                                    stack_body.label(text=fit_view["caveat"], icon="INFO")
                                stack_body.label(
                                    text="%s：%s" % (fit_view["header"],
                                                     _fit_window_text(effects)),
                                    icon="INFO")
                                for row in fit_view.get("rows") or []:
                                    stack_body.label(
                                        text=row["note"],
                                        icon=("ERROR" if row["ignored"] else "INFO"))
                                fit_btn = stack_body.row(align=True).operator(
                                    "object.xl_check_fit_params",
                                    text="检查适配参数", icon="CHECKMARK")
                                fit_btn.modifier_name = modifier.name
                            # R264: the persisted per-modifier evaluated-check row and its button
                            # were drawn only when the object had two or more live XL modifiers, so
                            # the common single-modifier object could neither see the last result
                            # (ordered / stale / non-POLY refusal) nor start the explicit check from
                            # the panel.  Draw the same row and button here; the row is still
                            # written only by the operator, never by this draw.
                            eval_rows = {}
                            try:
                                raw_eval = obj.get("xl_spline_fit_eval_rows")
                                if raw_eval:
                                    parsed_eval = json.loads(raw_eval)
                                    if isinstance(parsed_eval, dict):
                                        eval_rows = parsed_eval
                            except (TypeError, ValueError):
                                eval_rows = {}
                            eval_row = eval_rows.get(modifier.name)
                            if isinstance(eval_row, dict):
                                # R266: frame + raw guide digest join the binding
                                # generation, so a dynamic row checked on another frame
                                # or before a control-point edit is not shown as current.
                                check_frame = int(getattr(context.scene,
                                                          "frame_current", 0) or 0)
                                row_digest = fit_eval_guide_digest(row_guide)
                                row_state = fit_eval_row_state(
                                    eval_row, mesh, row_guide_name, frame=check_frame,
                                    guide_dynamic=(guide_runtime(row_guide)["dynamic"]
                                                   if row_guide is not None else False),
                                    raw_digest=row_digest["digest"], shape_mix=row_digest["shape_mix"],
                                    digest_unreadable=not row_digest["readable"])
                                stack_body.label(
                                    text=_fit_eval_text(eval_row, row_state, check_frame),
                                    icon=fit_eval_display_severity(eval_row, row_state))
                                if (row_state == "current"
                                        and eval_row.get("bind_raw_state") == "legacy"):
                                    rebase_btn = stack_body.row(align=True).operator(
                                        "object.xl_rebaseline_legacy_binding",
                                        text="迁移旧绑定基线（记录当前原始点）",
                                        icon="FILE_TICK")
                                    rebase_btn.modifier_name = modifier.name
                                    stack_body.label(
                                        text="旧绑定没有绑定时原始点记录；迁移只以当前帧为基线，"
                                             "此后编辑可检出，绑定时的历史不可复原",
                                        icon="INFO")
                            eval_btn = stack_body.row(align=True).operator(
                                "object.xl_check_fit_evaluated",
                                text="求值检查 %s" % modifier.name, icon="VIEWZOOM")
                            eval_btn.modifier_name = modifier.name
                            snap = stack_body.row(align=True).operator(
                                "object.xl_rebind_spline_binding",
                                text="重绑（站吸附·默认）", icon="CON_TRACKTO")
                            snap.modifier_name = modifier.name
                            snap.section_mode = "SNAP"
                            snap.single_follow = bool(single_follow)
                            hold = stack_body.row(align=True).operator(
                                "object.xl_rebind_spline_binding",
                                text="重绑（截面保持·实验）", icon="PINNED")
                            hold.modifier_name = modifier.name
                            hold.section_mode = "HOLD"
                            hold.single_follow = bool(single_follow)
                            stack_body.label(
                                text="编辑导轨不会自动重绑；选中 guide 时按当前 guide 切换并重绑",
                                icon="INFO")
                            from ..operators.modifier_library import (
                                binding_redo_available, binding_undo_available)
                            if binding_undo_available(obj):
                                stack_body.row(align=True).operator(
                                    "object.xl_undo_spline_rebind",
                                    text="撤销上次重绑", icon="LOOP_BACK")
                            if binding_redo_available(obj):
                                stack_body.row(align=True).operator(
                                    "object.xl_redo_spline_rebind",
                                    text="重做重绑", icon="FORWARD")
                        elif len(live_xl) > 1:
                            stack_body.label(
                                text="有 %d 个启用的 XL_样条约束：持久绑定按网格共享，"
                                     "逐项重绑会互相覆盖；不提供逐项按钮" % len(live_xl),
                                icon="ERROR")
                            stack_body.operator(
                                "object.xl_split_spline_bindings",
                                text="拆分对象（按修改器隔离绑定）", icon="UNLINKED")
                            # R259: per-modifier window disclosure (read-only) for the
                            # rows whose guide is the bound guide.  One binding snapshot is
                            # shared by the whole mesh, so a foreign row is left to the
                            # existing "外来 guide" line instead of judging this payload
                            # against another guide's geometry.
                            if not foreign_row:
                                try:
                                    row_report = fit_drift(obj, modifier)
                                    row_view = fit_disclosure(row_report)
                                    row_cond = fit_condition_text(row_report)
                                except Exception:
                                    row_view, row_cond = None, None
                                if row_view is not None and row_cond is not None:
                                    text = "逐修改器 %s（%s）：%s" % (
                                        modifier.name, row_cond["branch"], row_cond["line"])
                                    if row_view.get("old_binding"):
                                        text += "；旧绑定无适配快照（只按该窗口判定）"
                                    stack_body.label(text=text, icon="INFO")
                                    row_btn = stack_body.row(align=True).operator(
                                        "object.xl_check_fit_params",
                                        text="检查 %s" % modifier.name, icon="CHECKMARK")
                                    row_btn.modifier_name = modifier.name
                                    eval_rows = {}
                                    try:
                                        raw_eval = obj.get("xl_spline_fit_eval_rows")
                                        if raw_eval:
                                            parsed_eval = json.loads(raw_eval)
                                            if isinstance(parsed_eval, dict):
                                                eval_rows = parsed_eval
                                    except (TypeError, ValueError):
                                        eval_rows = {}
                                    eval_row = eval_rows.get(modifier.name)
                                    if isinstance(eval_row, dict):
                                        # R266: same state predicate as the single-live row.
                                        check_frame = int(getattr(context.scene,
                                                                  "frame_current", 0) or 0)
                                        row_digest = fit_eval_guide_digest(row_guide)
                                        row_state = fit_eval_row_state(
                                            eval_row, mesh, row_guide_name, frame=check_frame,
                                            guide_dynamic=(guide_runtime(row_guide)["dynamic"]
                                                           if row_guide is not None else False),
                                            raw_digest=row_digest["digest"], shape_mix=row_digest["shape_mix"],
                                            digest_unreadable=not row_digest["readable"])
                                        stack_body.label(
                                            text=_fit_eval_text(eval_row, row_state,
                                                                check_frame),
                                            icon=fit_eval_display_severity(eval_row,
                                                                           row_state))
                                    eval_btn = stack_body.row(align=True).operator(
                                        "object.xl_check_fit_evaluated",
                                        text="求值检查 %s" % modifier.name,
                                        icon="VIEWZOOM")
                                    eval_btn.modifier_name = modifier.name
                stack_body.label(text="更多参数见修改器页", icon="INFO")

    @staticmethod
    def _draw_modifier_buttons(layout, entries, columns):
        if not entries:
            layout.label(text="没有匹配的节点组", icon="INFO")
            return
        grid = layout.grid_flow(
            row_major=True, columns=columns, even_columns=True, even_rows=True, align=True,
        )
        for item in entries:
            grid.scale_y = 1.55
            from .xl_shelf import button
            button(grid,item)

    def _draw_effects(self, layout, props):
        # --- 物体ID图效果 (内含集合实例转材质) ---
        box = layout.box()
        row = box.row()
        icon_expand = 'DOWNARROW_HLT' if props.expand_layer_id else 'RIGHTARROW'
        row.prop(props, "expand_layer_id", icon=icon_expand, text="物体ID图效果", emboss=False)

        if props.expand_layer_id:
            col = box.column(align=True)
            col.operator("object.xl_layer_id_setup", text="物体ID图", icon='COLOR')
            col.prop(props, "skip_prefix", text="跳过前缀")
            col.prop(props, "show_object_outline", text="显示物体轮廓")

            # 嵌套子box: 集合实例转材质
            sub_box = col.box()
            sub_row = sub_box.row()
            sub_icon = 'DOWNARROW_HLT' if props.expand_collection_instance else 'RIGHTARROW'
            sub_row.prop(props, "expand_collection_instance", icon=sub_icon, text="集合实例转材质", emboss=False)

            if props.expand_collection_instance:
                sub_col = sub_box.column(align=True)
                sub_col.operator("object.xl_collection_instance_to_material", text="实例→材质平面", icon='NODETREE')
                btn_row = sub_col.row(align=True)
                op = btn_row.operator("object.xl_restore_collection_instances", text="恢复实例", icon='LOOP_BACK')
                op.remove_planes = False
                op2 = btn_row.operator("object.xl_restore_collection_instances", text="恢复+删平面", icon='TRASH')
                op2.remove_planes = True
                sub_col.label(text="选择集合实例后点击转换", icon='INFO')

        # --- 材质ID效果 ---
        box = layout.box()
        row = box.row()
        icon_expand = 'DOWNARROW_HLT' if props.expand_material_id else 'RIGHTARROW'
        row.prop(props, "expand_material_id", icon=icon_expand, text="材质ID效果", emboss=False)

        if props.expand_material_id:
            col = box.column(align=True)
            row_btn = col.row(align=True)
            row_btn.operator("object.xl_material_id_mode", text="材质ID", icon='COLORSET_13_VEC')
            row_btn.operator("object.xl_normal_from_material_id", text="正常", icon='VIEW3D')
            col.prop(props, "show_object_outline", text="显示物体轮廓")

        box = layout.box()
        row = box.row()
        icon_expand = 'DOWNARROW_HLT' if props.expand_mist else 'RIGHTARROW'
        row.prop(props, "expand_mist", icon=icon_expand, text="雾场效果", emboss=False)

        if props.expand_mist:
            col = box.column(align=True)
            row_btn = col.row(align=True)
            row_btn.operator("object.xl_mist_mode", text="雾场", icon='MOD_PHYSICS')
            row_btn.operator("object.xl_normal_from_mist", text="正常", icon='VIEW3D')

            col.separator()
            col.label(text="雾场参数:", icon='SETTINGS')
            col.prop(props, "mist_start", text="起始")
            col.prop(props, "mist_depth", text="深度")
            col.prop(props, "mist_falloff", text="衰减")

    def _draw_tools(self, layout, context, props):
        header, body = layout.panel("xl_tools_modeling", default_closed=False)
        header.label(text="建模与重拓扑", icon="MESH_GRID")
        if body:
            body.operator("object.xlrt_open_dialog", text="四边重拓扑…", icon="MESH_GRID")
            body.operator("mesh.xl_smart_extrude", text="智能挤出", icon="FACESEL")
            row_loop = body.row(align=True)
            op = row_loop.operator("mesh.xl_loop_selection", text="左右循环", icon="LOOP_FORWARDS")
            op.direction = 'A'
            op = row_loop.operator("mesh.xl_loop_selection", text="上下循环", icon="LOOP_FORWARDS")
            op.direction = 'B'
            body.operator("object.xl_separate_and_keep_lines", text="提取样条线", icon="CURVE_DATA")

        header, body = layout.panel("xl_tools_organization", default_closed=False)
        header.label(text="场景整理", icon="OUTLINER_COLLECTION")
        if body:
            grid = body.grid_flow(row_major=True, columns=2, even_columns=True, even_rows=True, align=True)
            grid.operator("object.xl_group_to_empty", icon="EMPTY_AXIS")
            grid.operator("object.xl_ungroup_keep_transform", icon="UNLINKED")
            grid.operator("object.xl_parent_to_active", icon="CON_CHILDOF")
            grid.operator("object.xl_collection_from_selection", icon="NEWFOLDER")
            grid.operator("object.xl_toggle_display_mode", icon="SHADING_WIRE")
            grid.operator("object.xl_align_objects", text="对齐", icon="ALIGN_CENTER")
            grid.operator("object.xl_align_origin", text="原点对齐", icon="OBJECT_ORIGIN")

classes = [
    XlC4dToolPanel,
]


def register():
    for cls in classes:
        # Clean up any stale registrations first
        existing = getattr(bpy.types, cls.bl_idname, None)
        if existing and existing is not cls:
            try:
                bpy.utils.unregister_class(existing)
            except RuntimeError:
                pass
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    logger.info("面板注册完成")


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    logger.info("面板注销完成")

def _last_evaluated_count(context, obj):
    """Read a count from the current view layer without scheduling a rebuild.

    Keep structural reorder checks intact. The explicit evaluated_report()
    still owns the full attribute audit. Never hold evaluated IDs across draws.
    """
    try:
        layer = getattr(context, "view_layer", None)
        graph = getattr(layer, "depsgraph", None)
        if graph is None or obj is None or obj.type != "MESH":
            return {"status": "unavailable"}
        evaluated = obj.evaluated_get(graph)
        if (evaluated is None or evaluated == obj
                or not getattr(evaluated, "is_evaluated", False)
                or getattr(evaluated, "original", None) != obj
                or evaluated.type != "MESH" or evaluated.data is None):
            return {"status": "unavailable"}
        return {"status": "ok", "count": len(evaluated.data.vertices)}
    except (AttributeError, TypeError, ValueError, RuntimeError, ReferenceError, OverflowError):
        return {"status": "unavailable"}

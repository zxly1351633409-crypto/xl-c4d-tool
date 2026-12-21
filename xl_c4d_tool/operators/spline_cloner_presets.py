"""Along-spline cloner recipes. Keep the existing library button and group unchanged."""
import bpy
from bpy.props import EnumProperty, StringProperty
from ..utils.modifier_inputs import get_modifier_input, set_modifier_input, modifier_input_entry, field_driven
from ..utils.modifier_library import ensure_node_group, evaluated_guide_valid, with_scene_selection

ROOT = "XL_克隆_沿样条"
RANGES = {"ALL": ("全程", 0.0, 100.0), "MID": ("中间一半", 25.0, 75.0)}


def selected_pair(context):
    owner = getattr(context, "active_object", None)
    objects = list(getattr(context, "selected_objects", ()) or ())
    if owner is None or owner.type != "MESH" or owner not in objects:
        return None, None, "先选曲线，再按住 Shift 选择克隆用的网格"
    if getattr(context, "mode", "OBJECT") != "OBJECT":
        return None, None, "请在物体模式使用预设"
    if len(objects) != 2:
        return None, None, "只选一条路径和一个网格，网格为活动对象"
    guide = next((o for o in objects if o != owner and o.type == "CURVE"), None)
    if guide is None or not (any(len(s.bezier_points) + len(s.points) >= 2 for s in guide.data.splines)
                             or (not guide.data.splines and evaluated_guide_valid(guide))):
        return None, None, "请选择至少有两个控制点的曲线"
    if not owner.is_editable:
        return None, None, "活动网格为只读"
    return owner, guide, ""


def sockets(group):
    if not group or group.name.split(" [", 1)[0] != ROOT:
        return {}
    return {s.name: s.identifier for s in group.interface.items_tree
            if s.item_type == "SOCKET" and s.in_out == "INPUT"}


def recipe(preset, guide=None):
    _, start, end = RANGES[preset]
    values = {"分布": "数量", "开始": start, "结束": end, "循环": False, "偏移": 0.0}
    if guide is not None:
        values.update({"资产类型": "自身", "样条/曲线": guide,
                       "使用分布物体的克隆": "禁用", "分布类型": "基础",
                       "数量": 5, "对齐": False, "视口模式": "对象", "实例模式": "实例"})
    return values


class OBJECT_OT_xl_spline_cloner_preset(bpy.types.Operator):
    bl_idname = "object.xl_spline_cloner_preset"
    bl_label = "沿样条克隆预设"
    bl_description = "用数量分布，重设范围、偏移和循环。已有修改器保留数量与路径"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(items=[(k, v[0], "") for k, v in RANGES.items()], name="范围")
    modifier_name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        owner = context.active_object
        if not owner or not owner.is_editable or context.mode != "OBJECT":
            return {"CANCELLED"}
        new = not self.modifier_name
        mod = None
        previous = {}
        try:
            if new:
                owner, guide, error = selected_pair(context)
                if error:
                    self.report({"WARNING"}, error)
                    return {"CANCELLED"}
                group = with_scene_selection(context, ensure_node_group, ROOT)
                values = recipe(self.preset, guide)
            else:
                mod = owner.modifiers.get(self.modifier_name)
                if not mod or mod.type != "NODES":
                    return {"CANCELLED"}
                group = mod.node_group
                values = recipe(self.preset)
            ports = sockets(group)
            if not set(values) <= ports.keys():
                self.report({"WARNING"}, "当前节点组缺少预设参数，请检查版本")
                return {"CANCELLED"}
            if new:
                mod = owner.modifiers.new(name=ROOT, type="NODES")
                mod.node_group = group
            else:
                why = modifier_range_control(mod, ports)
                if why:
                    self.report({"WARNING"}, why)
                    return {"CANCELLED"}
                previous = {ports[k]: get_modifier_input(mod, ports[k]) for k in values}
            for name, value in values.items():
                set_modifier_input(mod, ports[name], value)
                if get_modifier_input(mod, ports[name]) != value:
                    raise ValueError("无法应用" + name)
            owner.update_tag()
            return {"FINISHED"}
        except (TypeError, ValueError, RuntimeError, KeyError, OSError, AttributeError) as exc:
            if new and mod is not None:
                owner.modifiers.remove(mod)
            elif previous:
                for key, value in previous.items():
                    set_modifier_input(mod, key, value)
                owner.update_tag()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def buttons(box, name=""):
    row = box.row(align=True)
    for key, (label, start, end) in RANGES.items():
        btn = row.operator("object.xl_spline_cloner_preset", text=label)
        btn.preset = key
        btn.modifier_name = name


def quick_add(layout, context, query):
    owner, guide, message = selected_pair(context)
    if query and query not in ROOT.casefold() and query not in "沿样条克隆预设" and "预设" not in query:
        return
    if not query and (message or context.scene.xl_c4d_tool_props.xl_shelf not in {'HOME','CLONE','ALL'}):
        return
    box = layout.box()
    box.label(text="沿样条克隆 · 新建预设", icon="CURVE_DATA")
    if message:
        box.label(text=message, icon="INFO")
        return True
    box.label(text=owner.name + "  →  " + guide.name)
    buttons(box)
    return True


def stack_controls(layout, modifier):
    ports = sockets(modifier.node_group)
    if not {"样条/曲线", "分布", "数量", "视口模式", *recipe("ALL")} <= ports.keys():
        return
    box = layout.box()
    why = modifier_range_control(modifier, ports)
    if why:
        box.label(text=why, icon="INFO")
    else:
        buttons(box, modifier.name)
    for key in ("样条/曲线", "分布", "数量", "视口模式"):
        entry = modifier_input_entry(modifier, ports[key])
        if entry is None:
            continue
        if key == "数量" and get_modifier_input(modifier, ports["分布"]) != "数量":
            box.label(text="切到数量分布后可调整数量", icon="INFO")
            continue
        if field_driven(modifier, ports[key]):
            box.label(text=key + " · 由属性控制", icon="LINKED")
        else:
            box.prop(entry, "value", text=key)


def node_target(context):
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if tree is not None:
        return tree
    active = getattr(context, "active_object", None)
    modifier = getattr(getattr(active, "modifiers", None), "active", None)
    return getattr(modifier, "node_group", None)


def selected_cloner(tree):
    node = tree.nodes.active
    if node and node.select and node.bl_idname == "GeometryNodeGroup" and sockets(node.node_tree):
        return node
    return None


def _literal_path_error(guide):
    """Do not reset an existing range if its unmodified curve has lost its path."""
    if guide is None or guide.type != 'CURVE' or guide.modifiers or guide.mode != 'OBJECT':
        return ""
    if not any(len(sp.bezier_points) + len(sp.points) >= 2 for sp in guide.data.splines):
        return "路径缺少有效样条，请补足两个控制点"
    return ""


def controlled_port(tree, node):
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    revision = expected_group_revision(ROOT)
    if tree.get(GROUP_REVISION_KEY) or not tree.is_editable:
        return "请在可编辑的自建节点树中切换范围"
    if not revision or node.node_tree.get(GROUP_REVISION_KEY) != revision:
        return "当前节点版本不匹配，保留原设置"
    if node.mute:
        return "请先取消节点静音"
    guide = node.inputs.get("样条/曲线")
    if not guide or not (guide.is_linked or guide.default_value):
        return "请先为当前节点指定路径"
    if not guide.is_linked:
        problem = _literal_path_error(guide.default_value)
        if problem:
            return problem
    paths = {}
    for key in recipe("ALL"):
        port = node.inputs.get(key)
        if not port or not hasattr(port, "default_value") or port.is_property_readonly("default_value"):
            return key + " 无法编辑"
        if port.is_linked:
            return key + " 由连线控制"
        paths[port.path_from_id("default_value")] = key
    return animation_control(tree, paths)


def animation_control(owner, paths):
    animation = owner.animation_data
    if not animation:
        return ""
    for curve in animation.drivers:
        if curve.data_path in paths:
            return paths[curve.data_path] + " 已有驱动"
    actions = [(animation.action, getattr(animation, "action_slot", None))]
    for track in animation.nla_tracks:
        pending = list(track.strips)
        while pending:
            strand = pending.pop()
            actions.append((strand.action, getattr(strand, "action_slot", None)))
            pending.extend(getattr(strand, "strips", ()))
    for action, slot in actions:
        if action is None:
            continue
        for layer in action.layers:
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    if slot is not None and bag.slot_handle != slot.handle:
                        continue
                    for curve in bag.fcurves:
                        if curve.data_path in paths:
                            return paths[curve.data_path] + " 已有动画"
    return ""


def modifier_range_control(modifier, ports):
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    group = modifier.node_group
    revision = expected_group_revision(ROOT)
    if group.name != ROOT or not revision or group.get(GROUP_REVISION_KEY) != revision:
        return "当前修改器版本不匹配，保留原设置"
    guide = ports.get("样条/曲线")
    path_object = get_modifier_input(modifier, guide) if guide else None
    if not path_object:
        return "请先指定路径曲线"
    problem = _literal_path_error(path_object)
    if problem:
        return problem
    paths = {}
    for key in recipe("ALL"):
        if field_driven(modifier, ports[key]):
            return key + " 由属性控制，保留原设置"
        entry = modifier_input_entry(modifier, ports[key])
        if entry is None:
            path = modifier.path_from_id() + '["' + bpy.utils.escape_identifier(ports[key]) + '"]'
        else:
            if entry.is_property_readonly("value"):
                return key + " 无法编辑"
            path = entry.path_from_id("value")
        paths[path] = key
    return animation_control(modifier.id_data, paths)


def node_range_values(node, preset):
    values = recipe(preset)
    sock = node.inputs["分布"]
    values["分布"] = next((v.identifier for v in getattr(sock, "enum_items", ())
                           if v.name == "数量"), "数量")
    return values


class NODE_OT_xl_change_spline_range(bpy.types.Operator):
    bl_idname = "node.xl_change_spline_range"
    bl_label = "切换当前沿样条克隆范围"
    bl_description = "保留当前节点、路径、数量和连线。切到数量分布，清零偏移并关闭循环"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(items=[(k, v[0], "") for k, v in RANGES.items()], name="范围")
    tree_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        tree = node_target(context)
        if not tree or tree.name != self.tree_name or tree.bl_idname != "GeometryNodeTree":
            return {"CANCELLED"}
        node = selected_cloner(tree)
        if not node or node.name != self.node_name:
            return {"CANCELLED"}
        why = controlled_port(tree, node)
        if why:
            self.report({"WARNING"}, why)
            return {"CANCELLED"}
        values = node_range_values(node, self.preset)
        old = {k: node.inputs[k].default_value for k in values}
        label = node.label
        try:
            for key, value in values.items():
                if old[key] != value:
                    node.inputs[key].default_value = value
            if any(node.inputs[k].default_value != v for k, v in values.items()):
                raise ValueError("范围没有完整写入")
            if label in {"沿样条克隆 · " + v[0] for v in RANGES.values()}:
                node.label = "沿样条克隆 · " + RANGES[self.preset][0]
            tree.update_tag()
        except (TypeError, ValueError, RuntimeError, KeyError, AttributeError) as exc:
            for key, value in old.items():
                node.inputs[key].default_value = value
            node.label = label
            tree.update_tag()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def existing_node_buttons(layout, tree):
    node = selected_cloner(tree)
    if not node:
        return
    box = layout.box()
    box.label(text="沿样条克隆 · 当前节点", icon="GEOMETRY_NODES")
    why = controlled_port(tree, node)
    if why:
        box.label(text=why, icon="INFO")
        return
    port = node.inputs["样条/曲线"]
    box.label(text="路径 · " + ("来自连线" if port.is_linked else port.default_value.name))
    row = box.row(align=True)
    for key, (label, start, end) in RANGES.items():
        selected = all(node.inputs[k].default_value == v for k, v in node_range_values(node, key).items())
        op = row.operator("node.xl_change_spline_range", text=label, depress=selected)
        op.preset, op.node_name, op.tree_name = key, node.name, tree.name
    box.label(text="保留数量，偏移归零，关闭循环", icon="INFO")


def node_buttons(layout, context, query):
    tree = node_target(context)
    if not tree or tree.bl_idname != "GeometryNodeTree" or not tree.is_editable:
        return
    existing_node_buttons(layout, tree)
    if query and query not in ROOT.casefold() and query not in "沿样条克隆预设" and "预设" not in query:
        return
    owner, guide, message = selected_pair(context)
    if not query and message:
        return
    box = layout.box()
    box.label(text="沿样条克隆 · 添加节点", icon="GEOMETRY_NODES")
    if message:
        box.label(text=message, icon="INFO")
        return True
    box.label(text="路径 · " + guide.name)
    row = box.row(align=True)
    for key, (label, start, end) in RANGES.items():
        op = row.operator("node.xl_along_spline_preset", text=label)
        op.preset = key
        op.tree_name = tree.name
    box.label(text="放置后连接几何输入和输出", icon="INFO")
    return True


class NODE_OT_xl_along_spline_preset(bpy.types.Operator):
    bl_idname = "node.xl_along_spline_preset"
    bl_label = "添加沿样条克隆节点"
    bl_description = "将绑定所选路径的克隆节点放在编辑器光标处，保留现有连线"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(items=[(k, v[0], "") for k, v in RANGES.items()], name="范围")
    tree_name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        tree = node_target(context)
        if not tree or tree.name != self.tree_name or tree.bl_idname != "GeometryNodeTree" or not tree.is_editable:
            return {"CANCELLED"}
        owner, guide, error = selected_pair(context)
        if error:
            self.report({"WARNING"}, error)
            return {"CANCELLED"}
        if tree.get("xl_c4d_tool_asset_revision"):
            self.report({"WARNING"}, "请在自己的几何节点树中添加预设")
            return {"CANCELLED"}
        node = None
        prior = tree.nodes.active
        selected = [n for n in tree.nodes if n.select]
        try:
            group = with_scene_selection(context, ensure_node_group, ROOT)
            if tree == group or group.contains_tree(tree):
                self.report({"WARNING"}, "不能在克隆节点的依赖组内插入自身")
                return {"CANCELLED"}
            node = tree.nodes.new("GeometryNodeGroup")
            node.node_tree = group
            for key, value in recipe(self.preset, guide).items():
                sock = node.inputs[key]
                if sock.type == "MENU":
                    options = getattr(sock, "enum_items", ())
                    value = next((v.identifier for v in options if v.name == value), value)
                sock.default_value = value
                if sock.default_value != value:
                    raise ValueError("参数未应用：" + key)
            node.label = "沿样条克隆 · " + RANGES[self.preset][0]
            node.location = getattr(context.space_data, "cursor_location", (0.0, 0.0))
            for other in selected:
                other.select = False
            node.select = True
            tree.nodes.active = node
            return {"FINISHED"}
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
            if node is not None:
                tree.nodes.remove(node)
            for other in selected:
                other.select = True
            tree.nodes.active = prior
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


CLONER_CONTROLS = {
    "XL_克隆_放射": (("数量",), ("半径",)),
    "XL_克隆_蜂窝": (("宽度数量", "高度数量"), ("宽度尺寸", "高度尺寸")),
    "XL_克隆_网格": (("X 数量", "Y 数量", "Z 数量"), ("尺寸",)),
    "XL_克隆_线性": (("数量",), ("位置",)),
}


def cloner_handles(layout, modifier):
    group = getattr(modifier, "node_group", None)
    name = getattr(group, "name", "")
    if name not in CLONER_CONTROLS:
        return
    ports = {s.name: s.identifier for s in group.interface.items_tree
             if s.item_type == "SOCKET" and s.in_out == "INPUT"}
    counts, dims = CLONER_CONTROLS[name]
    keys = ("视口模式", "使用数量小工具", "使用尺寸小工具")
    if not all(k in ports for k in keys):
        return
    items = {k: modifier_input_entry(modifier, ports[k])
             for k in (*keys, *counts, *dims, "模式", "使用小工具", "高级参数", "环模式", "环数量", "环点数量", "增加环点") if k in ports}
    if not all(items.get(k) is not None for k in keys):
        return
    box = layout.box()
    box.prop(items["视口模式"], "value", text="视口显示")
    switch = items.get("使用小工具")
    enabled = True
    if switch is not None:
        box.prop(switch, "value", text="视口手柄")
        enabled = switch.value == "启用" or switch.value is True
    row = box.row(align=True)
    row.enabled = enabled and modifier.show_viewport
    row.prop(items["使用数量小工具"], "value", text="数量手柄")
    row.prop(items["使用尺寸小工具"], "value", text="尺寸手柄")
    if not modifier.show_viewport:
        box.label(text="修改器已关闭视口显示", icon="INFO")
    if name == "XL_克隆_放射" and all(items.get(k) is not None for k in ("高级参数", "环模式", "环数量", "环点数量", "增加环点")):
        box.prop(items["高级参数"], "value", text="高级参数")
        if items["高级参数"].value == "启用":
            box.prop(items["环模式"], "value", text="环模式")
            if items["环模式"].value == "启用":
                for key in ("环数量", "环点数量", "增加环点"):
                    box.prop(items[key], "value", text=key)
    for names in (counts, dims):
        row = box.row(align=True)
        for key in names:
            if items.get(key) is not None:
                if field_driven(modifier, ports[key]):
                    row.label(text=key + " · 属性", icon="LINKED")
                else:
                    row.prop(items[key], "value", text=key)


def cloner_handle_hosts(context, tree):
    """Visible, selectable, editable direct modifier owners for the editor tree only."""
    view_layer = getattr(context, "view_layer", None)
    objects = getattr(view_layer, "objects", ())
    hosts = []
    for obj in objects:
        if getattr(obj, "hide_select", False) or not getattr(obj, "is_editable", False):
            continue
        try:
            if not obj.visible_get(view_layer=view_layer):
                continue
        except (AttributeError, RuntimeError):
            continue
        for modifier in getattr(obj, "modifiers", ()):
            if getattr(modifier, "type", None) == "NODES" and getattr(modifier, "node_group", None) == tree and modifier.show_viewport:
                hosts.append((obj, modifier))
    return hosts


def cloner_handle_active_match(context, group):
    obj = getattr(context, "active_object", None)
    modifier = getattr(getattr(obj, "modifiers", None), "active", None)
    return bool(getattr(modifier, "type", None) == "NODES" and modifier.show_viewport and
                getattr(modifier, "node_group", None) == group)


class NODE_OT_xl_locate_cloner_handle_host(bpy.types.Operator):
    """Explicitly select a verified direct host; never changes trees or assets."""
    bl_idname = "node.xl_locate_cloner_handle_host"
    bl_label = "定位手柄宿主"
    bl_description = "选择该节点组的直接修改器宿主，不修改节点树或资产"
    bl_options = {"REGISTER", "UNDO"}

    tree_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    group_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    object_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    modifier_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
        if (tree is None or tree.name != self.tree_name or
                getattr(tree, "bl_idname", None) != "GeometryNodeTree"):
            self.report({"WARNING"}, "当前节点树已改变，未定位手柄宿主")
            return {"CANCELLED"}
        node = getattr(getattr(tree, "nodes", None), "active", None)
        if (node is None or node.name != self.node_name or not node.select or
                getattr(node, "bl_idname", None) != "GeometryNodeGroup"):
            self.report({"WARNING"}, "当前节点选择已改变，未定位手柄宿主")
            return {"CANCELLED"}
        group = getattr(node, "node_tree", None)
        from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
        if (group is None or group.name != self.group_name or group.name not in CLONER_CONTROLS or
                not group.get(GROUP_REVISION_KEY) or group.get(GROUP_REVISION_KEY) != expected_group_revision(group.name)
                or node.mute or context.mode != "OBJECT" or not tree.is_editable):
            self.report({"WARNING"}, "当前克隆节点已改变，未定位手柄宿主")
            return {"CANCELLED"}
        obj = getattr(getattr(context, "view_layer", None), "objects", {}).get(self.object_name)
        modifier = getattr(getattr(obj, "modifiers", None), "get", lambda _name: None)(self.modifier_name)
        if (obj is None or (obj, modifier) not in cloner_handle_hosts(context, tree)):
            self.report({"WARNING"}, "候选宿主已不可用，未改变选择")
            return {"CANCELLED"}
        # Add only this host to the existing selection.  Do not unpin/reassign
        # the editor tree, deselect other objects, or write any group inputs.
        original = context.view_layer.objects.active
        selected = obj.select_get()
        previous = obj.modifiers.active
        try:
            obj.select_set(True)
            context.view_layer.objects.active = obj
            obj.modifiers.active = modifier
            if not obj.select_get() or context.active_object != obj or obj.modifiers.active != modifier:
                raise RuntimeError("Host unavailable")
        except (RuntimeError, TypeError, AttributeError):
            context.view_layer.objects.active = original
            obj.select_set(selected)
            if previous and obj.modifiers.active != previous:
                obj.modifiers.active = previous
            self.report({"WARNING"}, "未能激活候选宿主")
            return {"CANCELLED"}
        # Let Blender rebuild the tool context through the modifier. A
        # directly assigned pinned tree can draw controls without gizmos.
        space, area = context.space_data, context.area
        if space.pin:
            view = context.view_layer
            space.pin = False
            area.tag_redraw()
            def restore_pin():
                try:
                    if (area.spaces.active == space and not space.pin and
                            view.objects.active == obj and obj.modifiers.active == modifier and
                            modifier.node_group == tree and space.node_tree == tree and
                            space.edit_tree == tree and tree.nodes.active == node):
                        space.pin = True
                        area.tag_redraw()
                except (ReferenceError, RuntimeError, AttributeError):
                    pass
                return None
            bpy.app.timers.register(restore_pin, first_interval=0.20)
        self.report({"INFO"}, "已定位手柄宿主  %s / %s" % (obj.name, modifier.name))
        return {"FINISHED"}


def draw_node_cloner(layout, context):
    """Expose the editable sockets on the active group, without changing linked inputs."""
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or tree.bl_idname != "GeometryNodeTree" or tree.get(GROUP_REVISION_KEY):
        return False
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup":
        return False
    group = node.node_tree
    if not group or group.name not in CLONER_CONTROLS:
        return False
    name = group.name
    rev = group.get(GROUP_REVISION_KEY)
    if not rev or rev != expected_group_revision(name):
        return False
    if (context.space_data.pin and not node.mute and tree.is_editable and context.mode == "OBJECT"
            and cloner_handle_active_match(context, tree)):
        owner = context.active_object
        op = layout.operator("node.xl_locate_cloner_handle_host", text="重新连接视口手柄", icon="FILE_REFRESH")
        op.tree_name, op.node_name, op.group_name = tree.name, node.name, group.name
        op.object_name, op.modifier_name = owner.name, owner.modifiers.active.name
    if (not node.mute and tree.is_editable and context.mode == "OBJECT" and
            not cloner_handle_active_match(context, tree)):
        hosts = cloner_handle_hosts(context, tree)
        host_box = layout.box()
        if not hosts:
            host_box.label(text="当前节点树没有可用的视口宿主", icon="INFO")
        else:
            host_box.label(text="定位手柄宿主", icon="INFO")
            for owner, modifier in hosts:
                op = host_box.operator("node.xl_locate_cloner_handle_host",
                                       text=owner.name + " / " + modifier.name,
                                       icon="RESTRICT_SELECT_OFF")
                op.tree_name, op.node_name, op.group_name = tree.name, node.name, group.name
                op.object_name, op.modifier_name = owner.name, modifier.name
    box = layout.box()
    box.label(text=name.rsplit("_", 1)[-1] + "克隆 · 当前节点", icon="GEOMETRY_NODES")
    if node.mute or not tree.is_editable:
        box.label(text="节点已静音" if node.mute else "当前节点树为只读", icon="INFO")
        return True

    def field(parent, key, label=None):
        port = node.inputs.get(key)
        caption = label or key
        if not port or not hasattr(port, "default_value"):
            return None
        if port.is_linked:
            parent.label(text=caption + "由连线控制", icon="LINKED")
            return None
        if not port.enabled or port.is_unavailable or port.is_property_readonly("default_value"):
            parent.label(text=caption + "当前不可用", icon="INFO")
            return None
        parent.prop(port, "default_value", text=caption)
        return port.default_value

    field(box, "视口模式", "视口显示")
    handles = field(box, "使用小工具", "视口手柄")
    if handles is True or handles == "启用":
        field(box, "使用数量小工具", "数量手柄")
        field(box, "使用尺寸小工具", "尺寸手柄")
    elif handles is not None:
        box.label(text="开启视口手柄后可分别设置数量和尺寸手柄", icon="INFO")
    if name == "XL_克隆_放射" and field(box, "高级参数") == "启用":
        if field(box, "环模式") == "启用":
            for key in ("环数量", "环点数量", "增加环点"):
                field(box, key)
    field(box, "模式", "间距模式")
    counts, dimensions = CLONER_CONTROLS[name]
    for key in (*counts, *dimensions):
        field(box, key)
    return True

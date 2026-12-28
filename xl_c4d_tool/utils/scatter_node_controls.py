"""Quick controls for the selected XL scatter node. Keep linked sockets driven."""
import bpy
from .modifier_library import GROUP_REVISION_KEY, expected_group_revision

ROOT = "XL_散布_完整系统"
DISPLAY = ("代理模式", "仅视口代理", "显示百分比", "仅视口减量")
SOURCE = ("使用集合", "实例物体", "实例集合", "集合种子", "密度", "种子")
FIELDS = SOURCE + DISPLAY


VOLUME = "XL_散布_体积分布"
VOLUME_FIELDS = ("使用集合", "实例物体", "实例集合", "集合种子", "密度", "种子", "显示百分比", "仅视口减量")
RANDOM = "XL_散布_随机分布"
LIMIT = "启用数量上限"
RANDOM_FIELDS = ("使用集合", "实例物体", "实例集合", "集合种子", "密度", "种子",
                 "最小距离", LIMIT, "数量", "显示百分比", "仅视口减量")


PLACEMENT = ("实例物体", "对齐法线")
PREVIEW = ("显示百分比", "仅视口限制")
PLACEMENT_FIELDS = {
    "XL_散布_顶点分布": PLACEMENT + PREVIEW,
    "XL_散布_边分布": PLACEMENT + ("按相邻面法线",) + PREVIEW,
    "XL_散布_面分布": PLACEMENT + ("按面积缩放",) + PREVIEW,
}
DISTRIBUTION_FIELDS = {RANDOM: RANDOM_FIELDS, VOLUME: VOLUME_FIELDS, **PLACEMENT_FIELDS}


def preview_changes(mode, ratio, proxy_local, amount_local, writable):
    """Return only the viewport switches a scatter preview preset must enable."""
    modes = ("原始", "点", "线框", "凸壳")
    names = ("仅视口代理", "仅视口减量")
    if type(mode) is not str or mode not in modes:
        return None
    if type(ratio) not in (int, float) or not 0 <= ratio <= 1:
        return None
    if type(proxy_local) is not bool or type(amount_local) is not bool:
        return None
    if type(writable) not in (list, tuple, set, frozenset):
        return None
    if any(type(item) is not str or item not in names for item in writable):
        return None
    needed = []
    if mode != "原始" and not proxy_local:
        needed.append(names[0])
    if ratio < 1 and not amount_local:
        needed.append(names[1])
    return tuple(needed) if all(name in writable for name in needed) else None


def proxy_notes(mode, local, render, ratio, preview, engine):
    if not render:
        return []
    if mode not in ("原始", "点", "线框", "凸壳"):
        return []
    if ratio == 0 and preview is not True:
        if preview is False and local is False and mode != "原始":
            return [("渲染原始实例还需勾选「仅视口代理」", "INFO")]
        return []

    if mode == "原始" or local is True:
        return [("渲染使用原始实例", "RENDER_STILL")]

    if local is None:
        return []

    hint = ("勾选「仅视口代理」可渲染原始实例", "INFO")

    if mode == "凸壳":
        return [("渲染使用凸壳代理", "RENDER_STILL")]

    if mode == "点":
        if isinstance(engine, str) and engine.upper() == "CYCLES":
            return [("点代理可能遮挡渲染画面", "ERROR"), hint]
        return [("渲染使用点代理", "ERROR"), hint]

    if mode == "线框":
        return [("线框代理可能不出现在渲染中", "ERROR"), hint]

    return []

def draw_proxy_notes(box, mode, local, ratio, preview, context):
    engine = getattr(getattr(getattr(context, "scene", None), "render", None), "engine", "")
    for text, icon in proxy_notes(mode, local, True, ratio, preview, engine):
        box.label(text=text, icon=icon)


def preview_notes(ratio, viewport_only, preview_key, render, load_limited):
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)):
        return []
    if not 0.0 <= ratio < 1.0:
        return []
    notes = []
    if ratio > 0.0 and not load_limited:
        notes.append(("抽样可能为空，可调到 100%", "INFO"))
    if not render or viewport_only is None:
        return notes
    if viewport_only is True:
        notes.append(("渲染忽略显示百分比", "INFO"))
    elif viewport_only is False:
        if ratio == 0.0:
            notes.append(("显示为 0%，渲染也没有散布实例", "ERROR"))
            if preview_key:
                notes.append(("勾选「%s」保留渲染数量" % preview_key, "INFO"))
        else:
            notes.append(("显示百分比也会减少渲染实例", "INFO"))
    return notes


def draw_preview_notes(box, ratio, viewport_only, key, render=True, loaded=False):
    for text, icon in preview_notes(ratio, viewport_only, key, render, loaded):
        box.label(text=text, icon=icon)


def _preview_key(name):
    return "仅视口限制" if name in PLACEMENT_FIELDS else "仅视口减量"


def draw_random_stack(layout, modifier):
    return draw_distribution_stack(layout, modifier, RANDOM)


def draw_distribution_stack(layout, modifier, name):
    from .modifier_inputs import get_modifier_input, modifier_input_entry, field_driven
    group = modifier.node_group
    fields = DISTRIBUTION_FIELDS.get(name)
    revision = group.get(GROUP_REVISION_KEY)
    if not fields or not revision or revision != expected_group_revision(name):
        return
    ports = {s.name: s.identifier for s in group.interface.items_tree
             if s.item_type == "SOCKET" and s.in_out == "INPUT"}
    if name == RANDOM and "集合种子" not in ports:
        fields = tuple(k for k in fields if k != "集合种子")
    if not all(k in ports for k in fields):
        return
    box = layout.box()
    def get(key):
        return None if field_driven(modifier, ports[key]) else get_modifier_input(modifier, ports[key])
    mode = get("使用集合") if "使用集合" in fields else False
    from ..scatter_controls import inactive
    for key in fields:
        if inactive(modifier,group,key):continue
        if key == "按相邻面法线" and get("对齐法线") is False:
            continue
        if key == "数量" and get(LIMIT) is False:
            continue
        if key == "实例物体" and mode or key in ("实例集合", "集合种子") and mode is False:
            continue
        if field_driven(modifier, ports[key]):
            box.label(text=key + " · 由属性控制", icon="LINKED")
            continue
        prop = modifier_input_entry(modifier, ports[key])
        if prop is not None:
            box.prop(prop, "value", text=ratio_caption(key,prop.value) if key=="显示百分比" else key)
        elif ports[key] in modifier:
            box.prop(modifier, '["%s"]' % bpy.utils.escape_identifier(ports[key]), text=key)
        if key in ("实例集合", "实例物体") and get(key) is None:
            box.label(text="请选择" + key, icon="INFO")
    if LIMIT in ports and not inactive(modifier,group,LIMIT) and get(LIMIT) and get("数量") == 0:
        box.label(text="数量上限为 0，不生成实例", icon="INFO")
    modifier_status(box, modifier)
    key = _preview_key(name)
    draw_preview_notes(box, get("显示百分比"), get(key), key, render_enabled(modifier))


LOAD_FIELDS = ("启用最大负载", "负载策略", "最大实例数", "仅视口限制")


def draw_load_notes(box, values):
    if values.get("启用最大负载") is not True:
        return
    policy = values.get("负载策略")
    if policy == "超限关闭":
        box.label(text="超过上限时，整组散布都会隐藏", icon="INFO")
    elif policy == "限制数量" and isinstance(values.get("显示百分比"), (float, int)) and 0 < values["显示百分比"] < 1.0:
        box.label(text="先限数量再抽样，少量实例可能全部隐藏", icon="INFO")
    if values.get("仅视口限制") is False:
        box.label(text="数量上限也会影响渲染", icon="INFO")


def ratio_caption(key,value):
    if key=="显示百分比" and type(value) in (float,int):
        return "显示 %g%%" % round(value*100,2)
    return key


def render_scope(tree, owner):
    """Direct use only. A pinned editor, duplicate modifiers or a nested tree can be ambiguous."""
    uses = [m for m in getattr(owner, "modifiers", ()) if m.type == "NODES" and m.node_group == tree]
    if len(uses) != 1:
        return None
    return bool(uses[0].show_render and not getattr(owner, "hide_render", False))


def output_path(tree, source):
    """Return True for a known geometry path, None for conditional nodes, False for a dead end."""
    if not source or source.mute:
        return False
    for socket in source.outputs:
        if socket.type != "GEOMETRY" or not socket.is_linked or not socket.enabled or socket.is_unavailable:
            continue
        for link in socket.links:
            if (link.is_valid and not link.is_muted and link.to_socket.enabled and not link.to_socket.is_unavailable
                    and link.to_node.bl_idname == "NodeGroupOutput" and link.to_node.is_active_output):
                return True
    # Visit links once, including reroutes. Never infer a switch state from the presence of a link.
    downstream = {}
    for link in tree.links:
        if (link.is_valid and not link.is_muted and link.from_socket.enabled and link.to_socket.enabled
                and not link.from_socket.is_unavailable and not link.to_socket.is_unavailable
                and link.from_socket.type == link.to_socket.type == "GEOMETRY"):
            downstream.setdefault(link.from_node, []).append(link.to_node)
    pending = [(source, True)]
    seen = set()
    answer = False
    while pending:
        node, certain = pending.pop()
        if (node, certain) in seen:
            continue
        seen.add((node, certain))
        for target in downstream.get(node, ()):
            if target.bl_idname == "NodeGroupOutput":
                if target.is_active_output:
                    if certain:
                        return True
                    answer = None
            else:
                through = target.bl_idname in {"NodeReroute", "GeometryNodeJoinGeometry",
                                               "GeometryNodeTransform", "GeometryNodeRealizeInstances"}
                pending.append((target, certain and through and not target.mute))
    return answer


def render_enabled(modifier):
    return bool(modifier.show_render and not getattr(modifier.id_data, "hide_render", False))


def modifier_status(box, modifier):
    if not modifier.show_viewport:
        box.label(text="此修改器已在视口隐藏", icon="HIDE_ON")
    if not modifier.show_render:
        box.label(text="此修改器未启用渲染", icon="RESTRICT_RENDER_ON")
    elif getattr(modifier.id_data, "hide_render", False):
        box.label(text="此对象已关闭渲染", icon="RESTRICT_RENDER_ON")


def draw_scatter_controls(layout, context, *, compact=False):
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if tree is None or tree.bl_idname != "GeometryNodeTree" or not tree.is_editable:
        return False
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup":
        return False
    group = node.node_tree
    if group is None:
        return False
    base, sep, suffix = group.name.rpartition(".")
    name = base if sep and suffix.isdecimal() else group.name
    fields = FIELDS if name == ROOT else DISTRIBUTION_FIELDS.get(name)
    if not fields:
        return False
    revision = group.get(GROUP_REVISION_KEY)
    if not revision or revision != expected_group_revision(name):
        return False
    if name in (ROOT, RANDOM) and node.inputs.get("集合种子") is None:
        fields = tuple(k for k in fields if k != "集合种子")
    ports = {s.name: s for s in node.inputs if s.name in fields}
    if not all(key in ports and hasattr(ports[key], "default_value") for key in fields):
        return False
    if name == ROOT and all(node.inputs.get(k) is not None and hasattr(node.inputs[k], "default_value") for k in LOAD_FIELDS):
        fields = fields + LOAD_FIELDS
        ports.update({k: node.inputs[k] for k in LOAD_FIELDS})
    box = layout.box()
    box.label(text=node.label or name.replace("XL_散布_", "散布 · ", 1), icon="GEOMETRY_NODES")
    if node.mute:
        box.label(text="节点已静音，取消静音后可预览", icon="INFO")
        return True
    # A muted link still leaves Socket.is_linked set. Only report render
    # settings for an output with at least one live local connection.
    links = [link for socket in node.outputs if socket.type == "GEOMETRY" and socket.is_linked
             for link in socket.links if link.is_valid]
    active_output = any(not link.is_muted for link in links)
    if not active_output:
        box.label(text="几何输出连线已静音" if links else "连接几何输出以查看结果", icon="INFO")
    route = output_path(tree, node) if active_output else False
    if active_output and route is False:
        box.label(text="尚未连到当前组输出", icon="INFO")
    values = {}
    uses_collection = ports.get("使用集合")
    mode = False
    if uses_collection is not None:
        mode = None if uses_collection.is_linked else bool(uses_collection.default_value)
    # The narrow toolbar opens below its icon. Preserve the render notes
    # by keeping the ordinary, editable density and seed on a single row.
    compact = compact and name == ROOT
    paired = compact and all(
        key in ports and not ports[key].is_linked and ports[key].enabled and not ports[key].is_unavailable
        for key in ("密度", "种子")
    )
    density_row = None
    fields_layout = box.column(align=True) if compact else box
    from ..scatter_controls import inactive
    for key in fields:
        if inactive(node,group,key):continue
        if (key == "实例物体" and mode is True) or (key in ("实例集合", "集合种子") and mode is False):
            continue
        if key == "按相邻面法线" and values.get("对齐法线") is False:
            continue
        if key == "数量" and values.get(LIMIT) is False:
            continue
        if key in LOAD_FIELDS[1:] and values.get(LOAD_FIELDS[0]) is False:
            continue
        if key == "代理模式":
            if not compact:
                fields_layout.label(text="视口与渲染",icon="RESTRICT_VIEW_OFF")
            if compact:
                fields_layout = box.column(align=True)
            else:
                box.separator()
        socket = ports[key]
        if socket.is_linked:
            fields_layout.label(text=key + "由连线控制", icon="LINKED")
            continue
        if not socket.enabled or socket.is_unavailable:
            fields_layout.label(text=key + "当前不可用", icon="INFO")
            continue
        target = fields_layout
        if paired and key in ("密度", "种子"):
            if density_row is None:
                density_row = fields_layout.row(align=True)
            target = density_row
        target.prop(socket, "default_value", text=ratio_caption(key,socket.default_value) if key=="显示百分比" else key)
        values[key] = socket.default_value
        if mode is not None and key in ("实例物体", "实例集合") and socket.default_value is None:
            fields_layout.label(text="请选择" + key, icon="INFO")
    scope = render_scope(tree, context.active_object) if route is True else None
    if name == ROOT and scope is True:
        from ..operators.scatter_preview_preset import node_preview_state
        state = node_preview_state(tree, node, context.active_object)
        if state and state[0]:
            preset = box.operator("node.xl_scatter_viewport_preview", text="仅在视口使用代理和减量", icon="RESTRICT_VIEW_ON")
            preset.tree_name = tree.name
            preset.node_name = node.name
            preset.token = state[1]
    if scope is False and getattr(context.active_object, "hide_render", False):
        box.label(text="当前对象已关闭渲染", icon="RESTRICT_RENDER_ON")
    elif active_output and scope is False:
        box.label(text="当前对象的修改器未启用渲染",icon="RESTRICT_RENDER_ON")
    elif route is not False and scope is None:
        box.label(text="仅显示节点设置，请检查外层渲染",icon="INFO")
    elif scope is True and not compact:
        box.label(text="本节点的渲染设置",icon="NODETREE")
    if scope is not True:
        values.pop("仅视口限制", None)
    draw_load_notes(box, values)
    if values.get(LIMIT) and values.get("数量") == 0:
        box.label(text="数量上限为 0，不生成实例", icon="INFO")
    preview = _preview_key(name)
    ratio = values.get("显示百分比")
    loaded = values.get("启用最大负载") is True and values.get("负载策略") == "限制数量"
    if name == ROOT and scope is True:
        draw_proxy_notes(box, values.get("代理模式"), values.get("仅视口代理"), ratio, values.get(preview), context)
    draw_preview_notes(box, ratio, values.get(preview), preview, render=scope is True, loaded=loaded)
    if group.get("xl_scatter_extension"):
        from ..scatter_controls import draw
        draw(layout, node, group, compact=compact)
    return True

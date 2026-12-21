"""Safe input- and contour-preserving upgrade from known Basic Field v14 and v15."""
import bpy

from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry, set_modifier_input

ROOT = "XL_基础域"
OLD_REVISIONS = {"20261208-basic-sphere-editable-curve-isolated-eval-v14", "20261208-basic-linear-affine-contours-v15"}
LEGACY_V16 = "20261209-basic-linear-raw-clip-v16-candidate"
OLD_REVISIONS.add(LEGACY_V16)
OLD_REVISIONS.add("20261219-basic-preview-mesh-v5435")
OLD_REVISIONS.add("20261219-basic-sector-integer-v5399")
OLD_REVISIONS.add("20261219-basic-torus-full-v5382")
OLD_REVISIONS.add("20261219-basic-named-single-v5360")
OLD_REVISIONS.add("20261219-basic-factor-preserve-v5343")
OLD_REVISIONS.add("20261219-basic-box-isolate-helper-v5314")
OLD_REVISIONS.add("20261219-basic-sphere-range-v5216")
OLD_REVISIONS.add("20261219-basic-radial-start-v5202")
OLD_REVISIONS.add("20261219-basic-radial-end-v5167")
OLD_REVISIONS.add("20261219-basic-default-curve-v5160")
OLD_REVISIONS.add("20261219-basic-sphere-no-remap-v5104")
OLD_REVISIONS.add("20261209-basic-stable-id-alias-v17b")
NEW_REV = "20261219-basic-linear-sanitize-v5527"
KEY = "xl_c4d_tool_asset_revision"
FROM = "xl_basic_contour_migration_source"
LOCAL = "xl_basic_layer_contour_local"
LABELS = {"通用场 · 共用可编辑轮廓", "球域 · 共用可编辑轮廓"}
ROOT_CALLS = ("群组", "C4D矩阵_LinearField既有判定")


def _inputs(group):
    return {i.identifier: (i.name, i.socket_type) for i in group.interface.items_tree
            if i.item_type == "SOCKET" and i.in_out == "INPUT"
            and i.socket_type not in ("NodeSocketGeometry", "NodeSocketVirtual")}


def _editor(group):
    a, b = [group.nodes[k].node_tree for k in ROOT_CALLS]
    if a is None or a != b:
        raise RuntimeError("基础域轮廓的共享核心不完整")
    calls = [n for n in a.nodes if n.label in LABELS and n.bl_idname == "GeometryNodeGroup"]
    if len(calls) != 2 or {n.label for n in calls} != LABELS or calls[0].node_tree != calls[1].node_tree:
        raise RuntimeError("无法确认旧基础域的可编辑轮廓")
    ed = calls[0].node_tree
    if ed is None or ed.nodes.get("可编辑轮廓") is None or ed.nodes["可编辑轮廓"].bl_idname != "ShaderNodeFloatCurve":
        raise RuntimeError("基础域的轮廓编辑器未找到")
    return a, ed


def _make_variant(group, source, created, *, inherit=True):
    if inherit:
        existing = next((g for g in bpy.data.node_groups if g.get(KEY) == NEW_REV and g.get(FROM) == source), None)
        if existing is not None:
            return existing
    core, editor = _editor(group)
    if _inputs(editor) != _inputs(source):
        raise RuntimeError("基础域旧版轮廓接口不匹配")
    root = group.copy()
    created.append(root)
    root.name = ROOT + (" [迁移轮廓]" if inherit else " [本层可编辑轮廓]")
    if root.asset_data is not None:
        root.asset_clear()
    local_core = core.copy()
    created.append(local_core)
    local_curve = source.copy()
    created.append(local_curve)
    for g in (root, local_core, local_curve):
        g.use_fake_user = False
    for k in ROOT_CALLS:
        root.nodes[k].node_tree = local_core
    for node in local_core.nodes:
        if node.label in LABELS and node.bl_idname == "GeometryNodeGroup":
            node.node_tree = local_curve
    lin = [n for n in root.nodes if n.label == "完整矩阵线性 · 共用可编辑轮廓" and n.node_tree == editor]
    if len(lin) != 1:
        raise RuntimeError("新版基础域线性轮廓不完整")
    lin[0].node_tree = local_curve
    if inherit:
        root[FROM] = source
    else:
        if FROM in root:
            del root[FROM]
        root[LOCAL] = True
    return root


def _sphere_alias_once(core):
    """Read the stored gradient on the same domain instead of blending it a second time."""
    if core.get("xl_sphere_normal_alias_once"):
        return
    n, links = core.nodes, core.links
    def src(port):
        link, = port.links
        return link.from_socket
    stores = []
    for index, previous in ((2, ""), (4, ".003"), (9, ".007"), (12, ".011")):
        node = n["Store Named Attribute.%03d" % index]
        prior = src(node.inputs["Geometry"]).node
        if (prior != n["Store Named Attribute" + previous] or
                prior.inputs["Name"].default_value != "Field_Gradient_Falloff" or
                prior.domain != node.domain or src(node.inputs["Name"]).node != n["Switch.039"]):
            raise RuntimeError("基础域权重通道和预期结构不一致")
        stores.append(node)
    sphere = src(n["XL sphere terminal selection scope"].inputs[1])
    if sphere.name != "C4D球域" or sphere.type != "BOOLEAN":
        raise RuntimeError("缺少球域判定")
    blend = src(next(p for p in n["C4D_LayerBlend_ClipModeCompare"].inputs if p.enabled and p.is_linked))
    if blend.node.inputs["Normal"].default_value != 0:
        raise RuntimeError("基础域混合模式顺序已更改")
    frame = n.new("NodeFrame")
    frame.label = "球域 · 普通混合 · 自定义权重只写一次"
    frame.location = (-3900, -8250)
    def add(kind, label, x, y):
        node = n.new(kind)
        node.label = label
        node.parent = frame
        node.location = (x, y)
        return node
    normal = add("FunctionNodeCompare", "普通混合", 0, 0)
    normal.data_type = "INT"
    normal.operation = "EQUAL"
    a, b = [p for p in normal.inputs if p.enabled][:2]
    links.new(blend, a)
    b.default_value = 0
    gate = add("FunctionNodeBooleanMath", "球域普通混合", 200, 0)
    gate.operation = "AND"
    links.new(sphere, gate.inputs[0])
    links.new(normal.outputs[0], gate.inputs[1])
    active = add("FunctionNodeBooleanMath", "仅重映射开启时写入", 405, 185)
    active.operation = "AND"
    links.new(gate.outputs[0], active.inputs[0])
    enabled, = [x for x in n if x.label == "球域 · 重映射未旁路" and x.bl_idname == "FunctionNodeBooleanMath"]
    links.new(enabled.outputs[0], active.inputs[1])
    fixed = add("GeometryNodeInputNamedAttribute", "读取已混合的权重", 200, -180)
    fixed.data_type = "FLOAT"
    fixed.inputs["Name"].default_value = "Field_Gradient_Falloff"
    for i, store in enumerate(stores):
        copy = add("GeometryNodeSwitch", "球域 · 复用同一权重", 410 + i % 2 * 190, -210 * (i // 2))
        copy.input_type = "FLOAT"
        links.new(active.outputs[0], copy.inputs["Switch"])
        links.new(src(store.inputs["Value"]), copy.inputs["False"])
        links.new(fixed.outputs["Attribute"], copy.inputs["True"])
        links.new(copy.outputs[0], store.inputs["Value"])
    core["xl_sphere_normal_alias_once"] = True
    core.update_tag()


def isolate_new_basic_field_layer(group, created):
    """Keep the pending layer's editable curve separate from the factory and all other layers."""
    if group.get(KEY) != NEW_REV:
        return group
    _, editor = _editor(group)
    layer = _make_variant(group, editor, created, inherit=False)
    _sphere_alias_once(_editor(layer)[0])
    return layer


def release_unused_basic_layers(created):
    # Parent roots must be released before the child editors they reference.
    for tree in created:
        if not tree.users:
            bpy.data.node_groups.remove(tree, do_unlink=False)


def _stored(m, key):
    dyn = modifier_input_entry(m, key)
    if dyn is not None:
        return (get_modifier_input(m, key), bool(getattr(dyn, "use_attribute", getattr(dyn, "type", None) == "ATTRIBUTE")),
                getattr(dyn, "attribute_name", ""))
    return (get_modifier_input(m, key), bool(m.get(key + "_use_attribute", False)),
            m.get(key + "_attribute_name", ""))


def _comparable(v):
    if v is None or isinstance(v, (str, float, int, bool, bpy.types.ID)):
        return v
    return tuple(v)


def _write(m, key, state):
    val, use, attr = state
    dst = modifier_input_entry(m, key)
    if val is not None or dst is not None:
        set_modifier_input(m, key, val)
    if dst is not None:
        if hasattr(dst, "use_attribute") and hasattr(dst, "attribute_name"):
            dst.attribute_name = attr
            dst.use_attribute = use
        elif hasattr(dst, "attribute_name") and getattr(dst, "type", None) in {"VALUE", "ATTRIBUTE"}:
            dst.type = "ATTRIBUTE" if use else "VALUE"
            dst.attribute_name = attr
        elif use or attr:
            raise RuntimeError("无法保留基础域属性连接：" + key)
    else:
        if use or attr:
            m[key + "_attribute_name"] = attr
        if use:
            m[key + "_use_attribute"] = True
    observed = _stored(m, key)
    if (_comparable(observed[0]), *observed[1:]) != (_comparable(val), use, attr):
        raise RuntimeError("基础域控件读回不一致：" + key)


def is_current_basic_contour(modifier):
    group = modifier.node_group if modifier and modifier.type == "NODES" else None
    return bool(group and group.name.split(" [")[0] == ROOT and group.get(KEY) == NEW_REV)


def basic_contour_needs_local_copy(modifier):
    """Check the editable subtree's ownership without making changes from draw()."""
    if not is_current_basic_contour(modifier):
        return False
    root = modifier.node_group
    try:
        core, editor = _editor(root)
    except (RuntimeError, KeyError, AttributeError):
        return False
    if not root.get(LOCAL) or root.users != 1:
        return True
    # The same owning graph intentionally calls the core and editor more than
    # once. Compare real ID users against only those intended in-layer links.
    def calls(parent, child):
        return sum(n.bl_idname == "GeometryNodeGroup" and n.node_tree == child for n in parent.nodes)
    return (core.users != calls(root, core) or
            editor.users != calls(root, editor) + calls(core, editor))


def can_repair_sphere_alias(modifier):
    """Recognize old per-layer Basic Field writes, never modify data while drawing."""
    if not is_current_basic_contour(modifier) or not modifier.id_data.is_editable:
        return False
    if not modifier.show_viewport and not modifier.show_render:
        return False
    group = modifier.node_group
    try:
        core, _ = _editor(group)
        if core.get("xl_sphere_normal_alias_once") or not group.is_editable:
            return False
        ids = {name: k for k, (name, _) in _inputs(group).items()}
        def read(key):
            return get_modifier_input(modifier, ids[key])
        name = read("自定义域名称")
        if (read("域类型") != "C4D球域" or read("图层混合模式") != "Normal"
                or read("C4D无重映射兼容") or not name
                or name in {"id", "position", "radius", "Field_Gradient_Falloff",
                            "Field_Hard_Falloff", "Invert_Falloff"}):
            return False
        expected = (("002", "转接点.310"), ("004", "转接点.318"),
                    ("009", "Switch.018"), ("012", "Switch.021"))
        for suffix, source in expected:
            store = core.nodes["Store Named Attribute." + suffix]
            links = store.inputs["Value"].links
            if len(links) != 1 or links[0].from_node.name != source or store.mute:
                return False
    except (KeyError, AttributeError, RuntimeError, TypeError):
        return False
    return True


FALLOFF = "XL Object Field editable falloff"


def object_falloff_target(modifier):
    if not is_current_basic_contour(modifier) or not modifier.id_data.is_editable:
        return None
    if not modifier.show_viewport and not modifier.show_render:
        return None
    group = modifier.node_group
    try:
        core, _ = _editor(group)
        ids = {name: k for k, (name, _) in _inputs(group).items()}
        def read(key):
            return get_modifier_input(modifier, ids[key])
        if (read("域类型") != "Object Field" or read("立方域兼容")
                or read("C4D无重映射兼容") or not group.is_editable or not core.is_editable):
            return None
        switch = core.nodes.get(FALLOFF)
        if switch is not None:
            if switch.bl_idname != "FunctionNodeInputBool" or not core.get("xl_object_falloff_v1"):
                return None
            return core, switch
        old = group.nodes["群组"].inputs["未命名输入 Socket_46"]
        if old.is_linked or old.default_value != "Disable":
            return None
        links = core.nodes["Index Switch.006"].outputs[0].links
        if len(links) != 1 or links[0].to_node != core.nodes["Reroute.261"]:
            return None
    except (AttributeError, TypeError, KeyError, RuntimeError):
        return None
    return core, None


def _enable_object_falloff(core):
    """Opt into the legacy remap only on non-box Object Field. Keep every other branch."""
    n = core.nodes
    link = core.links.new
    old = n["Index Switch.006"].outputs[0]
    tail, = old.links
    dest = tail.to_socket
    field = n["Menu Switch -Field Type"]
    if field.inputs["Object Field"].default_value != 2:
        raise RuntimeError("物体域菜单顺序不匹配")
    box_link, = n["Switch.015"].inputs["Switch"].links
    if box_link.from_socket.name != "Box Compatibility":
        raise RuntimeError("无法确认立方域开关")
    allow, = [v for v in n if v.label == "球域 · 重映射未旁路" and v.bl_idname == "FunctionNodeBooleanMath"]
    frame = n.new("NodeFrame")
    frame.label = "物体域 · 内部衰减和柔和衰减"
    frame.location = (-3800., -9100.)
    def add(kind, label, x, y):
        v = n.new(kind)
        v.label = label
        v.parent = frame
        v.location = (x, y)
        return v
    def boolean(op, name, a, b, x, y):
        v = add("FunctionNodeBooleanMath", name, x, y)
        v.operation = op
        link(a, v.inputs[0])
        if b is not None:
            link(b, v.inputs[1])
        return v.outputs[0]
    local = add("FunctionNodeInputBool", "物体域衰减", 0, -200)
    local.name = FALLOFF
    local.boolean = True
    match = add("FunctionNodeCompare", "仅物体域", 0, 0)
    match.data_type = "INT"
    match.operation = "EQUAL"
    a, b = [p for p in match.inputs if p.enabled][:2]
    link(field.outputs["Output"], a)
    b.default_value = 2
    shape = boolean("NOT", "排除立方域", box_link.from_socket, None, 0, -330)
    object_only = boolean("AND", "物体形状", match.outputs[0], shape, 210, 0)
    enabled = boolean("AND", "使用本层衰减", local.outputs[0], allow.outputs[0], 210, -180)
    on = boolean("AND", "切换前检查", object_only, enabled, 410, 0)
    selector = add("GeometryNodeSwitch", "其他域沿用原设置", 610, 0)
    selector.input_type = "INT"
    link(on, selector.inputs["Switch"])
    link(old, selector.inputs["False"])
    selector.inputs["True"].default_value = 1
    link(selector.outputs[0], dest)
    carriers = add("FunctionNodeInputBool", "写入网格和曲线", 0, -560)
    carriers.name = "XL Object Field mesh curve"
    carriers.boolean = False
    expanded = boolean("AND", "仅对启用的物体域写入", on, carriers.outputs[0], 220, -540)
    for idx, name in enumerate(("Boolean Math.045", "Boolean Math.046")):
        old_out = n[name].outputs[0]
        targets = [edge.to_socket for edge in old_out.links]
        if not targets:
            raise RuntimeError("无法确认载体和遮罩的原始连接")
        extended = boolean("OR", ("网格和曲线", "按域遮罩写入")[idx], old_out, (expanded if idx == 0 else on), 440 + 210 * idx, -540)
        for target in targets:
            link(extended, target)
    guide = add("GeometryNodeSeparateComponents", "只取辅助曲线", 0, -830)
    link(n["Index Switch.008"].outputs[0], guide.inputs[0])
    visible = add("GeometryNodeSwitch", "保留界面辅助", 240, -830)
    visible.input_type = "GEOMETRY"
    link(expanded, visible.inputs["Switch"])
    link(guide.outputs["Curve"], visible.inputs["True"])
    link(visible.outputs[0], n["Join Geometry.001"].inputs["Geometry"])
    alias_safe = n["Boolean Math.011"].outputs[0]
    no_alias = boolean("NOT", "当前几何没有同名属性", n["Named Attribute.022"].outputs["Exists"], None, 0, -1150)
    local_off = boolean("NOT", "原物体域写入方式", on, None, 220, -1150)
    for row, (part, domain, store_name) in enumerate((("Instances", "INSTANCE", "Store Named Attribute.002"),
                                                     ("Point Cloud", "POINT", "Store Named Attribute.004"))):
        y = -1380 - row * 420
        store = n[store_name]
        old_input, = store.inputs["Geometry"].links
        tail, = store.outputs["Geometry"].links
        dest = tail.to_socket
        if store.domain != domain or store.inputs["Name"].links[0].from_node != n["Switch.039"]:
            raise RuntimeError("物体域旧版自定义属性写入结构不匹配")
        stat = add("GeometryNodeAttributeStatistic", "所选元素可用新名称", 0, y)
        stat.data_type = "FLOAT"
        stat.domain = domain
        link(n["Separate Components.001"].outputs[part], stat.inputs["Geometry"])
        link(n["Group Input.035"].outputs["域遮罩"], stat.inputs["Selection"])
        link(no_alias, stat.inputs["Attribute"])
        found = add("FunctionNodeCompare", "至少一个可写元素", 230, y)
        found.data_type = "FLOAT"
        found.operation = "GREATER_THAN"
        left, right = [p for p in found.inputs if p.enabled][:2]
        link(stat.outputs["Max"], left)
        right.default_value = 0.5
        safe = boolean("AND", "保护保留名称", found.outputs[0], alias_safe, 450, y)
        route = boolean("OR", "仅限制本层", local_off, safe, 640, y)
        choose = add("GeometryNodeSwitch", "保留已有属性和类型", 850, y)
        choose.input_type = "GEOMETRY"
        link(route, choose.inputs["Switch"])
        link(old_input.from_socket, choose.inputs["False"])
        link(store.outputs["Geometry"], choose.inputs["True"])
        link(choose.outputs[0], dest)
    core["xl_object_falloff_v1"] = True
    core.update_tag()


def make_basic_contour_local(modifier, *, force=False, repair_alias=False, object_falloff=False):
    """Split just this existing modifier while preserving its complete socket state."""
    if not is_current_basic_contour(modifier):
        raise RuntimeError("仅支持带可编辑轮廓的当前基础域")
    if object_falloff:
        target = object_falloff_target(modifier)
        if not target or target[1] is not None:
            return False
    if repair_alias and not can_repair_sphere_alias(modifier):
        return False
    if not force and not basic_contour_needs_local_copy(modifier):
        return False
    group = modifier.node_group
    _, editor = _editor(group)
    values = {}
    for key in _inputs(group):
        value, by_attr, name = _stored(modifier, key)
        values[key] = (_comparable(value), by_attr, name)
    created = []
    swapped = False
    try:
        variant = _make_variant(group, editor, created, inherit=False)
        if repair_alias:
            _sphere_alias_once(_editor(variant)[0])
        if object_falloff:
            _enable_object_falloff(_editor(variant)[0])
        modifier.node_group = variant
        swapped = True
        for key, state in values.items():
            _write(modifier, key, state)
        modifier.id_data.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        if swapped:
            modifier.node_group = group
            for key, state in values.items():
                _write(modifier, key, state)
        release_unused_basic_layers(created)
        modifier.id_data.update_tag()
        raise
    return True


def upgrade_basic_field_stack(obj, group):
    """Swap the known interface in place so animation and driver paths stay bound."""
    if group.get(KEY) != NEW_REV:
        return False
    candidates = [m for m in obj.modifiers
                  if m.type == "NODES" and m.node_group is not None
                  and m.node_group.name.split(" [")[0] == ROOT and m.node_group.get(KEY) in OLD_REVISIONS
                  and (m.show_viewport or m.show_render)]
    if not candidates:
        return False
    expected = _inputs(group)
    pending = []
    for active in candidates:
        prior_group = active.node_group
        old_inputs = _inputs(prior_group)
        if prior_group.get("xl342_installed"):
            # Its private radial sockets are specific to its source and point order.
            # Keep it in place, never reinterpret one as the new curve switch.
            continue
        if (expected.get("Socket_84") != ("球域使用 C4D 范围和钳制", "NodeSocketBool")
                or old_inputs not in (expected,
                    {k: v for k, v in expected.items() if k != "Socket_84"},
                    {k: v for k, v in expected.items() if k not in ("Socket_83", "Socket_84")})):
            raise RuntimeError("旧基础域输入与新版不兼容")
        _, source = _editor(prior_group)
        # An RNA array from a dynamic input stops belonging to this interface
        # when node_group is assigned. Freeze its values before that assignment.
        settings = {}
        for k in old_inputs:
            v, by_attribute, name = _stored(active, k)
            settings[k] = (_comparable(v), by_attribute, name)
        pending.append((active, prior_group, source, settings))

    if not pending:
        return False
    created_modifiers = []
    created_trees = []
    mutated = []
    try:
        prepared = []
        for active, prior_group, source, settings in pending:
            variant = _make_variant(group, source, created_trees)
            backup = obj.modifiers.new(name=active.name + " · 旧版备份", type="NODES")
            created_modifiers.append(backup)
            backup.show_viewport = backup.show_render = False
            backup.show_in_editmode = active.show_in_editmode
            backup.show_expanded = active.show_expanded
            backup.node_group = prior_group
            for k, value in settings.items():
                _write(backup, k, value)
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(backup), order.index(active))
            prepared.append((active, prior_group, variant, settings))
        # Don't rename or replace the live modifier. Direct keyframes, NLA
        # strips and drivers targeting its RNA path continue to resolve.
        for active, prior_group, variant, settings in prepared:
            mutated.append((active, prior_group, settings))
            active.node_group = variant
            if "Socket_84" not in settings:
                set_modifier_input(active, "Socket_84", False)
            if "Socket_83" not in settings:
                set_modifier_input(active, "Socket_83", False)
            for k, value in settings.items():
                _write(active, k, value)
        obj.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        for active, prior_group, settings in reversed(mutated):
            active.node_group = prior_group
            for k, value in settings.items():
                _write(active, k, value)
        for m in reversed(created_modifiers):
            obj.modifiers.remove(m)
        release_unused_basic_layers(created_trees)
        obj.update_tag()
        raise
    return True

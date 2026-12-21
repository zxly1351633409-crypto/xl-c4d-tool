"""Preserve Formula textures on instances and supply coordinates on point geometry."""

ROOT = "XL_公式域"
FLAG = "启用公式域空间坐标兼容"
LAYERMASK_FLAG = "C4D 图层蒙版兼容（实验）"
# The frozen C4D Formula Field LayerMask reads the preceding layer's weight
# from a named attribute. That name has to be a user input: the stock group has
# no such socket, and the compiled wrapper is the only place the panel can
# offer one without touching the shipped library.
LAYERMASK_BASE = "前层权重属性"
OWNER_OBJECT = "公式域 C4D对象（实验）"
# R1712: the child performs the blend, because it is the only node in common between the INSTANCE
# writer and the three POINT writers.  The outer blend could only reach the INSTANCE writer.
OUTER_BLEND_OWNS_VALUE = False


def _float_switch(core, condition, fallback, chosen, label):
    node = core.nodes.new("GeometryNodeSwitch")
    node.input_type, node.label = "FLOAT", label
    for name, value in (("Switch", condition), ("False", fallback), ("True", chosen)):
        core.links.new(value, node.inputs[name])
    return node.outputs["Output"]


def _linked_input(node, name):
    link, = node.inputs[name].links
    return link.from_socket


def _expression_layer(core, created=None):
    """Keep the source's field remapping and blend operations as a shared helper."""
    layer = core.copy()
    if created is not None:
        created.append(layer)
    layer.name = ROOT + " · 表达式重映射与混合"
    layer.use_fake_user = False
    nodes, links = layer.nodes, layer.links
    raw = layer.interface.new_socket(name="文本公式值", in_out="INPUT", socket_type="NodeSocketFloat")
    incoming = nodes.new("NodeGroupInput")
    output = next(node for node in nodes if node.type == "GROUP_OUTPUT" and node.is_active_output)
    raw_anchor = nodes["Reroute.136"].inputs[0]
    if _linked_input(nodes["Reroute.136"], raw_anchor.name).node.name != "Index Switch.007":
        raise ValueError("Unexpected Formula expression source")
    links.new(incoming.outputs[raw.identifier], raw_anchor)

    def put(value, socket):
        if isinstance(value, (int,float)):
            socket.default_value = value
        else:
            links.new(value, socket)

    def math(operation, left, right):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        put(left, node.inputs[0])
        put(right, node.inputs[1])
        if operation == "COMPARE":
            node.inputs[2].default_value = 0.
        return node.outputs[0]

    def invert(value):
        return math("SUBTRACT", 1., value)

    menu_fields = {}
    blend_value = None
    for node_name, option in (("Menu Switch - Contour Mode", "None"),
                              ("Menu Switch - Layer Blending", "Normal")):
        menu = nodes[node_name]
        field = layer.interface.new_socket(name=node_name, in_out="INPUT", socket_type="NodeSocketFloat")
        value = incoming.outputs[field.identifier]
        for link in list(menu.outputs["Output"].links):
            links.new(value, link.to_socket)
        menu_fields[field.identifier] = core.nodes[node_name].outputs["Output"]
        if node_name == "Menu Switch - Contour Mode":
            contour_input_socket = value
        if option == "None":
            neutral = math("COMPARE", value, menu.inputs[option].default_value)
        else:
            normal = math("COMPARE", value, menu.inputs[option].default_value)
            blend_value = value
    inner_default = core.interface.items_tree["内部衰减"].default_value
    for name, expected in (("最小值",0.),("最大值",100.),("乘数",100.),("内部衰减",inner_default)):
        neutral = math("MULTIPLY", neutral, math("COMPARE", incoming.outputs[name], expected))
    for name in ("柔和衰减", "反转"):
        neutral = math("MULTIPLY", neutral, invert(incoming.outputs[name]))

    # R3461: quantize the formula value (raw -> Reroute.136) before the inner remap/blend so both
    # plain and overlay see rounded top for Step/Quantize, with default range and no inversion.
    _c_menu = nodes["Menu Switch - Contour Mode"]
    _is_step = math("COMPARE", contour_input_socket, _c_menu.inputs["Step"].default_value)
    _is_quant = math("COMPARE", contour_input_socket, _c_menu.inputs["Quantize"].default_value)
    _is_sq = math("MAXIMUM", _is_step, _is_quant)
    _n = incoming.outputs["步数"]
    _n_pos = math("GREATER_THAN", _n, 0.0)
    _range_def = 1.0
    for _name, _expected in (("最小值", 0.0), ("最大值", 100.0), ("乘数", 100.0),
                             ("内部衰减", inner_default)):
        _range_def = math("MULTIPLY", _range_def,
                          math("COMPARE", incoming.outputs[_name], _expected))
    for _name in ("柔和衰减", "反转", "反转公式"):
        _range_def = math("MULTIPLY", _range_def, invert(incoming.outputs[_name]))
    _gate = math("MULTIPLY", math("MULTIPLY", _is_sq, _n_pos), _range_def)
    _gate_b = math("COMPARE", _gate, 0.0)
    _gate_b = invert(_gate_b)
    links.new(math("MULTIPLY", invert(neutral), invert(_gate_b)), nodes["Intercambiar.008"].inputs["Switch"])
    _x = incoming.outputs[raw.identifier]
    _qx = math("DIVIDE", math("FLOOR", math("ADD", math("MULTIPLY", _x, _n), 0.5), 0.0), _n)
    _step_switch = nodes.new("GeometryNodeSwitch")
    _step_switch.input_type = "FLOAT"
    _step_switch.label = "公式域 · Step/Quantize 四舍五入候选"
    links.new(_gate_b, _step_switch.inputs["Switch"])
    links.new(_x, _step_switch.inputs["False"])
    links.new(_qx, _step_switch.inputs["True"])
    links.new(_step_switch.outputs["Output"], raw_anchor)

    # The source maps the lower and upper limits through each other's clamp
    # toggles. Keep those corrected on this private path only.
    for name, toggle in (("Switch.006","钳制最小值"),("Switch.005","钳制最大值"),
                         ("Switch.008","钳制最小值"),("Switch.007","钳制最大值")):
        links.new(incoming.outputs[toggle], nodes[name].inputs["Switch"])
    full_normal = math("MULTIPLY", normal,
                       math("COMPARE", incoming.outputs["图层不透明度"], 100.))
    neutral_hard = math("MULTIPLY", math("MULTIPLY", neutral, full_normal),
                        invert(incoming.outputs["反转公式"]))
    result = nodes["Index Switch"].outputs["Output"]

    # Existing public Clip stays unchanged.  This false-by-default route is
    # only for compiled Formula layers with a preceding Gradient attribute.
    # Frozen C4D Formula FieldList evidence defines LayerMask as
    # base + opacity * min(0, top - base), with the mask layer top-first.
    prior = nodes.new("GeometryNodeInputNamedAttribute")
    prior.data_type = "FLOAT"
    prior.label = "公式域 · 前层权重"
    prior.inputs["Name"].default_value = "Field_Gradient_Falloff"
    # R1712: the preceding layer's weight must be an independent read, not a self-read of the
    # attribute this chain writes.  A child String input carries the panel's 前层权重属性 name; when
    # it is empty the mask stays off exactly as before.  Without this, every blend branch saw the
    # same number on both operands and the nine labels collapsed.
    prior_name = next((it for it in layer.interface.items_tree
                       if getattr(it, "item_type", None) == "SOCKET"
                       and it.in_out == "INPUT" and it.name == LAYERMASK_BASE), None)
    if prior_name is None:
        prior_name = layer.interface.new_socket(name=LAYERMASK_BASE, in_out="INPUT",
                                                socket_type="NodeSocketString")
    # R1716: the child already carried a 前层权重属性 input (Socket_87) before this fix.  Adding a
    # second one with the same name left the call site linked to the old port while prior read the
    # new port's empty default, so the preceding weight measured 0 and every cell sat on 0.0.
    links.new(incoming.outputs[prior_name.identifier], prior.inputs["Name"])
    minimum = math("MINIMUM", prior.outputs["Attribute"], incoming.outputs[raw.identifier])
    opacity = math("DIVIDE", incoming.outputs["图层不透明度"], 100.)
    masked = math("ADD", prior.outputs["Attribute"],
                  math("MULTIPLY", opacity, math("SUBTRACT", minimum, prior.outputs["Attribute"])))
    clip = nodes.new("FunctionNodeCompare")
    clip.data_type, clip.operation = "FLOAT", "EQUAL"
    clip.inputs["A"].default_value = 0.
    links.new(blend_value, clip.inputs["A"])
    clip.inputs["B"].default_value = nodes["Menu Switch - Layer Blending"].inputs["Clip"].default_value
    clip.inputs["Epsilon"].default_value = 0.

    def both(left, right, label):
        node = nodes.new("FunctionNodeBooleanMath")
        node.operation, node.label = "AND", label
        links.new(left, node.inputs[0])
        links.new(right, node.inputs[1])
        return node.outputs["Boolean"]

    # Do not bypass any unobserved Formula transform.  The compatibility
    # equation is limited to the exact frozen contract: a real preceding
    # attribute, neutral contour/range/softness controls, and both inversions
    # disabled.  Everything else stays on the authored Clip branch.
    neutral_gate = nodes.new("FunctionNodeCompare")
    neutral_gate.data_type, neutral_gate.operation = "FLOAT", "EQUAL"
    links.new(neutral, neutral_gate.inputs["A"])
    neutral_gate.inputs["B"].default_value = 1.
    neutral_gate.inputs["Epsilon"].default_value = 0.
    formula_not_inverted = nodes.new("FunctionNodeBooleanMath")
    formula_not_inverted.operation = "NOT"
    links.new(incoming.outputs["反转公式"], formula_not_inverted.inputs[0])
    enabled = both(incoming.outputs[LAYERMASK_FLAG], clip.outputs["Result"], "LayerMask opt-in and Clip")
    enabled = both(enabled, neutral_gate.outputs["Result"], "LayerMask neutral remap only")
    enabled = both(enabled, formula_not_inverted.outputs["Boolean"], "LayerMask no formula inversion")
    native_mask = nodes.new("GeometryNodeSwitch")
    native_mask.input_type = "FLOAT"
    native_mask.label = "公式域 · C4D LayerMask（实验）"
    links.new(enabled, native_mask.inputs["Switch"])
    links.new(result, native_mask.inputs["False"])
    # In neutral, opted-in Clip, distinguish an absent previous layer from a
    # present zero. Use the existing Normal path for the former so opacity
    # and clamping stay identical to standalone expression evaluation.
    normal_id = int(nodes["Menu Switch - Layer Blending"].inputs["Normal"].default_value)
    normal_port = nodes["Index Switch"].inputs[normal_id + 1]
    normal_link, = normal_port.links
    preceding = nodes.new("GeometryNodeSwitch")
    preceding.input_type = "FLOAT"
    preceding.label = "前层不存在时使用本层普通混合"
    links.new(prior.outputs["Exists"], preceding.inputs["Switch"])
    links.new(normal_link.from_socket, preceding.inputs["False"])
    links.new(masked, preceding.inputs["True"])
    links.new(preceding.outputs[0], native_mask.inputs["True"])
    result = native_mask.outputs["Output"]

    # R1699/R1703/R1704: every Named Attribute read of Field_Gradient_Falloff in this child sees
    # the attribute this chain writes, i.e. the un-written 0. There are two kinds of read:
    #   - the Mix A operands: they want the layer's own live weight
    #   - the B-side arithmetic: it is a transform f(...) of the same weight
    # Rebinding both to the live value would make A and B identical. So rebind only the reads that
    # feed a Mix "A" input (directly or through reroutes), leaving the B-side chain to transform
    # the live value through its own existing links.
    _live_value = incoming.outputs[raw.identifier]
    # R1712: A operands and the B-side re-reads take the preceding layer's weight.  Binding them to
    # _live_value put the layer's own number on both operands, so SUBTRACT(own, base) was always 0.
    _prior_value = prior.outputs["Attribute"]
    _rebound = []

    def _feeds_mix_a(named_node):
        stack = list(named_node.outputs["Attribute"].links)
        seen = set()
        while stack:
            link = stack.pop()
            node = link.to_node
            if node.name in seen:
                continue
            seen.add(node.name)
            if node.bl_idname == "ShaderNodeMix" and getattr(node, "data_type", "") == "FLOAT":
                if link.to_socket.name == "A":
                    return True
            for s in node.outputs:
                stack.extend(list(s.links))
        return False

    for _node in nodes:
        if _node.bl_idname != "GeometryNodeInputNamedAttribute":
            continue
        if _node is prior:
            # R1712: prior is the independent preceding-weight read.  Rebinding it would point its
            # own Attribute output at itself, which is exactly the self-reference this fix removes.
            continue
        _nm = _node.inputs.get("Name")
        if _nm is None or _nm.is_linked:
            continue
        if _nm.default_value != "Field_Gradient_Falloff":
            continue
        if not _node.outputs["Attribute"].links:
            continue
        if not _feeds_mix_a(_node):
            continue
        for _link in list(_node.outputs["Attribute"].links):
            links.new(_prior_value, _link.to_socket)
        _rebound.append(_node.name)

    # the B-side chains still read the attribute; point those reads at the same preceding weight,
    # so f() applies to the real base rather than to this layer's own value
    for _node in nodes:
        if _node.bl_idname != "GeometryNodeInputNamedAttribute":
            continue
        if _node is prior:
            continue
        if _node.name in _rebound:
            continue
        for _link in list(_node.outputs["Attribute"].links):
            links.new(_prior_value, _link.to_socket)
        _rebound.append(_node.name)
    # R1712: the child is the only common entry point for the INSTANCE writer and the three POINT
    # writers (R1711 traced all four to Group.006/007/008 混合权重).  A blend installed outside the
    # child could only ever reach the INSTANCE writer, which is why every measured POINT cell sat at
    # the layer's own value.  Keep the blend in the child.
    blend_rebound = _rebound
    for item in list(layer.interface.items_tree):
        if item.item_type == "SOCKET" and item.in_out == "OUTPUT":
            layer.interface.remove(item)
    mixed = layer.interface.new_socket(name="混合权重", in_out="OUTPUT", socket_type="NodeSocketFloat")
    keep = layer.interface.new_socket(name="保留原Hard", in_out="OUTPUT", socket_type="NodeSocketBool")
    links.new(result, output.inputs[mixed.identifier])
    links.new(neutral_hard, output.inputs[keep.identifier])
    visited = {output.name}
    used_inputs = set()
    pending = [result.node, neutral_hard.node]
    while pending:
        node = pending.pop()
        if node.name in visited:
            continue
        visited.add(node.name)
        for socket in node.inputs:
            for link in socket.links:
                if link.from_node.type == "GROUP_INPUT":
                    used_inputs.add(link.from_socket.identifier)
                else:
                    pending.append(link.from_node)
    return layer, raw.identifier, menu_fields, used_inputs


def _wire_call_panel_inputs(core, call, panel_source, nodes, links):
    """R1745: pass the panel's blend mode and opacity into the layer call itself.

    R1744 read Group.005..008 with 图层混合模式 = Normal (a constant) and 图层不透明度
    unlinked, while every other panel parameter was already wired from Group Input.025.
    The writer therefore computed the Normal branch and ignored the panel opacity, and
    the Clip composite divided out an opacity that had never been applied.
    """
    wired = []
    if panel_source is None:
        return wired
    for name in ("图层混合模式", "图层不透明度"):
        port = call.inputs.get(name)
        if port is None or port.is_linked:
            continue
        source = panel_source.outputs.get(name)
        if source is None:
            continue
        try:
            links.new(source, port)
            wired.append(name)
        except Exception as exc:
            import sys as _sys
            print("[xl_c4d_tool] call input skipped", name, repr(exc), file=_sys.stderr)
    return wired


def _expression_b4d(root, created=None):
    """Prevent a second opacity multiply on weights already blended here."""
    calls = [node for node in root.nodes if node.type == "GROUP" and node.node_tree
             and node.node_tree.name.startswith("XL_域_B4D联动输出核心")]
    call, = calls
    copied = call.node_tree.copy()
    if created is not None:
        created.append(copied)
    call.node_tree = copied
    for name, attribute in (("存储已命名属性","Field_Gradient_Falloff"),
                            ("存储已命名属性.001","Field_Hard_Falloff")):
        writer = call.node_tree.nodes[name]
        selection = writer.inputs["Selection"]
        if writer.domain != "INSTANCE" or writer.inputs["Name"].default_value != attribute or selection.is_linked:
            raise ValueError("Unexpected Formula B4D weight writer")
        selection.default_value = False


def _expression_alias(core, writer, selection):
    name = _linked_input(writer, "Name")
    for reserved in ("", "Field_Gradient_Falloff", "Field_Hard_Falloff", "Invert_Falloff"):
        compare = core.nodes.new("FunctionNodeCompare")
        compare.data_type, compare.operation = "STRING", "NOT_EQUAL"
        a, b = (port for port in compare.inputs if port.enabled and port.type == "STRING")
        core.links.new(name, a)
        b.default_value = reserved
        gate = core.nodes.new("FunctionNodeBooleanMath")
        gate.operation = "AND"
        core.links.new(selection, gate.inputs[0])
        core.links.new(compare.outputs["Result"], gate.inputs[1])
        selection = gate.outputs["Boolean"]
    return selection


def _expression_hard(core, writer, hard, keep_hard, selection):
    prior = _linked_input(writer, "Value")
    value = _float_switch(core, keep_hard, hard, prior, "公式域 · Hard 通道")
    core.links.new(value, writer.inputs["Value"])
    core.links.new(selection, writer.inputs["Selection"])


def _existing_expression_writers(core):
    """Return the four physical carriers in the integrated R1193 core.

    This deliberately does not create a second Mesh/Curve split or a second
    publication route.  In the current public core those paths are already
    downstream of the common component join; adding another route would let
    the old texture writers overwrite a compiled formula.
    """
    nodes = core.nodes
    specs = (
        ("Store Named Attribute", "Store Named Attribute.002", "Store Named Attribute.001",
         "INSTANCES", "INSTANCE"),
        ("Store Named Attribute.003", "Store Named Attribute.004", "Store Named Attribute.005",
         "POINTCLOUD", "POINT"),
        ("Store Named Attribute.007", "Store Named Attribute.008", "Store Named Attribute.009",
         "MESH", "POINT"),
        ("Store Named Attribute.010", "Store Named Attribute.011", "Store Named Attribute.012",
         "CURVE", "POINT"),
    )
    for gradient_name, alias_name, hard_name, component, domain in specs:
        gradient, alias, hard = (nodes.get(name) for name in
                                 (gradient_name, alias_name, hard_name))
        if any(node is None or node.bl_idname != "GeometryNodeStoreNamedAttribute"
               for node in (gradient, alias, hard)):
            raise ValueError("Integrated Formula carrier writer missing: " + component)
        if gradient.domain != domain or alias.domain != domain or hard.domain != domain:
            raise ValueError("Unexpected Formula carrier domain: " + component)
        if gradient.inputs["Name"].default_value != "Field_Gradient_Falloff":
            raise ValueError("Unexpected Formula gradient writer: " + component)
        if hard.inputs["Name"].default_value != "Field_Hard_Falloff":
            raise ValueError("Unexpected Formula hard writer: " + component)
        yield gradient, alias, hard, component, domain



def _preserve_existing_alias(core, writer, original_geometry, domain):
    """Bypass the entire Store node on collision to preserve type and value."""
    nodes, links = core.nodes, core.links
    name = _linked_input(writer, "Name")
    lookup = nodes.new("GeometryNodeInputNamedAttribute")
    lookup.data_type = "FLOAT"
    links.new(name, lookup.inputs["Name"])
    stat = nodes.new("GeometryNodeAttributeStatistic")
    stat.data_type, stat.domain = "FLOAT", domain
    links.new(original_geometry, stat.inputs["Geometry"])
    links.new(lookup.outputs["Exists"], stat.inputs["Attribute"])
    gate = nodes.new("GeometryNodeSwitch")
    gate.input_type = "GEOMETRY"
    gate.label = "保留已有同名属性"
    targets = [edge.to_socket for edge in writer.outputs["Geometry"].links]
    links.new(stat.outputs["Max"], gate.inputs["Switch"])
    links.new(_linked_input(writer, "Geometry"), gate.inputs["True"])
    links.new(writer.outputs["Geometry"], gate.inputs["False"])
    for target in targets:
        links.new(gate.outputs["Output"], target)


def build(root, custom_expression, *, created=None, grid_axis=False):
    if root.name != ROOT:
        raise ValueError("Expected Source60 Formula Field")
    # Earlier saved XL projects use the direct Map Range route and have no
    # four-carrier publication branch. Compile their original group in its
    # own layout so that modifier IDs, controls and the reset target survive.
    cores = [node.node_tree for node in root.nodes if node.type == "GROUP" and node.node_tree and node.node_tree.nodes.get("Map Range.017")]
    if len(cores) == 1:
        nodes = cores[0].nodes
        mapping = nodes.get("Map Range.017")
        evaluations = [nodes.get("Evaluate Closure.%03d" % index) for index in range(2, 6)]
        def original_texture_source(node):
            if node is None or node.bl_idname != "NodeEvaluateClosure":
                return None
            port = node.inputs.get("Vector")
            visited = set()
            while port is not None and len(port.links) == 1:
                source = port.links[0].from_node
                if source.bl_idname != "NodeReroute":
                    return source
                if source.name in visited:
                    return None
                visited.add(source.name)
                port = source.inputs[0]
            return None
        if mapping is not None and not nodes.get("Store Named Attribute.012") and all(
            original_texture_source(node) == mapping for node in evaluations
        ):
            from .formula_legacy_layout import build as build_legacy
            return build_legacy(root, custom_expression, created=created, grid_axis=grid_axis)
    result = root.copy()
    if created is not None:
        created.append(result)
    result.name = ROOT + " · spatial candidate"
    result.use_fake_user = False
    def public_socket(tree, name, socket_type):
        item = tree.interface.items_tree.get(name)
        if item is not None:
            if item.in_out != "INPUT" or item.socket_type != socket_type:
                raise ValueError("Formula interface socket conflict: " + name)
            return item
        return tree.interface.new_socket(name=name, in_out="INPUT", socket_type=socket_type)

    flag = public_socket(result, FLAG, "NodeSocketBool")
    flag.default_value = False
    flag.force_non_field = True
    flag.description = "Wave 和 Voronoi 使用元素坐标或实例包围盒，并在网格、曲线发布域属性"
    layermask_flag = public_socket(result, LAYERMASK_FLAG, "NodeSocketBool")
    layermask_flag.default_value = False
    layermask_flag.force_non_field = True
    layermask_flag.description = "仅编译公式的 Clip 使用冻结 C4D Formula Field LayerMask 候选；默认关闭"
    layermask_base = public_socket(result, LAYERMASK_BASE, "NodeSocketString")
    layermask_base.default_value = ""
    layermask_base.force_non_field = True
    layermask_base.description = "前层权重的属性名。开启蒙版且符合兼容条件时，名称为空或属性不存在则使用本层普通混合"
    owner_object = public_socket(result, OWNER_OBJECT, "NodeSocketObject")
    owner_object.description = "可选：将编译公式 px/py/pz 转入 C4D Formula Field 对象局部坐标；为空保留旧坐标"
    calls = [
        node for node in result.nodes
        if node.type == "GROUP" and node.node_tree and node.node_tree.nodes.get("Map Range.017")
    ]
    if len(calls) != 1:
        raise ValueError("Expected one Formula core containing the texture coordinate map")
    call = calls[0]
    core = call.node_tree.copy()
    if created is not None:
        created.append(core)
    core.name = ROOT + " · private spatial core"
    core.use_fake_user = False
    core_flag = public_socket(core, FLAG, "NodeSocketBool")
    core_flag.default_value = False
    core_flag.force_non_field = True
    core_layermask_flag = public_socket(core, LAYERMASK_FLAG, "NodeSocketBool")
    core_layermask_flag.default_value = False
    core_layermask_flag.force_non_field = True
    core_layermask_base = public_socket(core, LAYERMASK_BASE, "NodeSocketString")
    core_layermask_base.default_value = ""
    core_layermask_base.force_non_field = True
    core_layermask_base.description = "前层权重的属性名。开启蒙版且符合兼容条件时，名称为空或属性不存在则使用本层普通混合"
    core_owner_object = public_socket(core, OWNER_OBJECT, "NodeSocketObject")
    # R1647: the layer blend needs its own inputs on the core interface, because a freshly
    # created NodeGroupInput only exposes sockets that exist on that interface.
    core_blend_mode = public_socket(core, "图层混合模式", "NodeSocketMenu")
    core_opacity = public_socket(core, "图层不透明度", "NodeSocketFloat")
    call.node_tree = core
    # The copied root already carries its own Group Input. A second one would
    # leave the original socketless and silently unwired (R1575 measured both
    # LayerMask sockets as linked=false through that second node), so reuse it.
    entry = next((n for n in result.nodes if n.bl_idname == "NodeGroupInput"), None)
    if entry is None:
        entry = result.nodes.new("NodeGroupInput")
    result.links.new(entry.outputs[flag.identifier], call.inputs[core_flag.identifier])
    result.links.new(entry.outputs[layermask_flag.identifier], call.inputs[core_layermask_flag.identifier])
    result.links.new(entry.outputs[layermask_base.identifier], call.inputs[core_layermask_base.identifier])
    result.links.new(entry.outputs[owner_object.identifier], call.inputs[core_owner_object.identifier])

    nodes, links = core.nodes, core.links
    incoming = nodes.new("NodeGroupInput")
    # R1192 owns texture-space routing.  Its Evaluate Closure nodes consume
    # Switch.011 (not Map Range.017 directly), so compilation must leave this
    # route untouched; replacing it would discard the verified texture repair.
    texture_route = nodes.get("Switch.011")
    if texture_route is None or texture_route.bl_idname != "GeometryNodeSwitch":
        raise ValueError("Expected integrated Formula texture coordinate switch")
    for name in ("Evaluate Closure.002", "Evaluate Closure.003",
                 "Evaluate Closure.004", "Evaluate Closure.005"):
        evaluation = nodes.get(name)
        vector = evaluation.inputs.get("Vector") if evaluation else None
        if evaluation is None or evaluation.bl_idname != "NodeEvaluateClosure" or vector is None:
            raise ValueError("Formula texture evaluation missing: " + name)
        if len(vector.links) != 1 or vector.links[0].from_socket != texture_route.outputs["Output"]:
            raise ValueError("Formula texture route is not the integrated R1192 route: " + name)

    # The operator has explicitly selected a custom expression. Use the
    # integrated surface route without changing any control on the stock root.
    publish, = (node for node in nodes if node.label == "Formula1193 publish Mesh Curve only when spatial compat enabled")
    assert publish.bl_idname == "GeometryNodeSwitch" and publish.input_type == "GEOMETRY"
    assert _linked_input(publish, "True").node.bl_idname == "GeometryNodeJoinGeometry"
    for edge in list(publish.inputs["Switch"].links):
        links.remove(edge)
    publish.inputs["Switch"].default_value = True
    from .formula_expression import field

    expression, subfields, uvw, scale = custom_expression
    # R1646: the layer blend gets its own Group Input in the core, and build() wires its
    # sockets from the outer group input just like the other public parameters.
    _pending_blend_wiring = []
    layer, raw_id, menu_fields, used_inputs = _expression_layer(core, created)
    _expression_b4d(result, created)

    def custom(part, component, domain):
        value = field(core, part, component, incoming, expression, subfields, uvw, scale, grid_axis=grid_axis)
        call = nodes.new("GeometryNodeGroup")
        call.node_tree = layer
        for port in call.inputs:
            if port.identifier not in used_inputs:
                continue
            source = menu_fields.get(port.identifier)
            if source is None and port.type != "MENU":
                source = next((s for s in incoming.outputs if s.identifier == port.identifier), None)
            if source is not None:
                links.new(source, port)
        if isinstance(value, float):
            call.inputs[raw_id].default_value = value
        else:
            links.new(value, call.inputs[raw_id])
        capture = nodes.new("GeometryNodeCaptureAttribute")
        capture.domain = domain
        capture.capture_items.new("FLOAT", "公式权重")
        capture.capture_items.new("BOOLEAN", "公式选择")
        links.new(part, capture.inputs["Geometry"])
        links.new(call.outputs["混合权重"], capture.inputs["公式权重"])
        links.new(incoming.outputs["域遮罩"], capture.inputs["公式选择"])
        mixed = capture.outputs["公式权重"]
        hard = nodes.new("ShaderNodeMath")
        hard.operation = "LESS_THAN"
        links.new(mixed, hard.inputs[0])
        hard.inputs[1].default_value = .5
        return capture.outputs["Geometry"], mixed, capture.outputs["公式选择"], hard.outputs[0], call.outputs["保留原Hard"]

    # R1745: the layer calls are the ones the capture reads, so they must see the panel's own
    # blend mode and opacity.  Only unfilled ports are touched.
    _panel_source = incoming
    _wired_call_inputs = []
    for _call in core.nodes:
        if _call.bl_idname != "GeometryNodeGroup" or _call.node_tree is None:
            continue
        if _call.node_tree.name != ROOT + " · 表达式重映射与混合":
            continue
        _wired_call_inputs.extend(_wire_call_panel_inputs(core, _call, _panel_source, nodes, links))

    for gradient, alias, hard_writer, component, domain in _existing_expression_writers(core):
        original_geometry = _linked_input(gradient, "Geometry")
        part, value, selection, hard, keep_hard = custom(original_geometry, component, domain)
        links.new(part, gradient.inputs["Geometry"])
        links.new(value, gradient.inputs["Value"])
        links.new(selection, gradient.inputs["Selection"])
        links.new(value, alias.inputs["Value"])
        links.new(_expression_alias(core, alias, selection), alias.inputs["Selection"])
        if component in {"INSTANCES", "POINTCLOUD"}:
            _preserve_existing_alias(core, alias, original_geometry, domain)
        _expression_hard(core, hard_writer, hard, keep_hard, selection)
    _blend_inputs = []
    _apply_layer_mask(core, incoming, core_layermask_flag, core_layermask_base, nodes, links,
                      blend_owns_value=OUTER_BLEND_OWNS_VALUE,
                      pending_blend_inputs=_blend_inputs)
    # R1656: wire the blend's fresh Group Input, created inside _apply_layer_mask, from the
    # outer group input exactly like the other public parameters.
    for name in _blend_inputs:
        node = nodes.get(name)
        if node is None:
            continue
        for socket in node.outputs:
            try:
                outer = entry.outputs.get(socket.name)
                dst = node.inputs.get(socket.name) if hasattr(node.inputs, "get") else None
                if outer is not None and dst is not None:
                    links.new(outer, dst)
            except Exception as _exc:
                import sys as _sys
                print("[xl_c4d_tool] blend input wiring skipped for", socket.name, repr(_exc),
                      file=_sys.stderr)
    return result, flag.identifier


def _apply_layer_mask(core, incoming, flag_socket, name_socket, nodes, links, *, blend_owns_value=False,
                      pending_blend_inputs=None):
    """Apply the frozen C4D Formula Field LayerMask equation to the point chain.

    C4D composites layers, it does not blend two colours:
        out = base + (opacity / 100) * min(0, top - base)
    base is the front layer's own weight, read from the attribute the user
    names; top is what this formula layer computed.

    The write lands on the POINT channel that reaches the instance cloud, which
    R1565 measured as the only route the instances travel. It is selected only
    when the opt-in is on and the named attribute exists, so the default build
    keeps its published value exactly.
    """
    if pending_blend_inputs is None:
        pending_blend_inputs = []
    # published value: Store Named Attribute (INSTANCE, Field_Gradient_Falloff).
    # That is the only writer on the live path, so the mask belongs here.
    target = None
    for node in nodes:
        if (node.bl_idname == "GeometryNodeStoreNamedAttribute"
                and node.domain == "INSTANCE"
                and not node.inputs["Name"].links
                and node.inputs["Name"].default_value == "Field_Gradient_Falloff"):
            target = node
            break
    if target is None:
        raise ValueError("Formula instance value writer missing for LayerMask")

    top = next((link.from_socket for link in target.inputs["Value"].links), None)
    if top is None:
        raise ValueError("Formula instance value writer is not linked")

    # R1677: `top` here is the Capture Attribute's 公式权重 output, and that capture writes 0 when
    # its selection is off. The blend must see the live formula value instead, which is whatever
    # feeds the capture's 公式权重 input. Walk through a GeometryNodeCaptureAttribute if present.
    def live_value(socket):
        node = socket.node
        if node.bl_idname != "GeometryNodeCaptureAttribute":
            return socket
        item = next((i for i in node.capture_items if i.name == socket.name), None)
        if item is None:
            return socket
        for s in node.inputs:
            if s.name == item.name and s.is_linked:
                return s.links[0].from_socket
        return socket

    top_live = live_value(top)
    import sys as _dbg
    print("[xl_c4d_tool][blend-top] chain=%s -> live=%s.%s" % (
        top.node.name + "." + top.name,
        top_live.node.name, top_live.name), file=_dbg.stderr)

    # R1700: the child now performs the nine-way blend itself (its Mix A operands read the live
    # per-point value), so blending again out here would apply the label twice. The outer insert
    # is disabled; the code below is kept only as a reference of what was tried.
    # R1705: the child publishes only the layer's own compiled value now, so the outer blend owns
    # the label arithmetic exactly as R1639 verified it against all twelve native cells.  Re-enable
    # it; the previous disable existed because the child was blending too, which applied the label
    # twice.
    blender_disabled = not OUTER_BLEND_OWNS_VALUE
    # R1705: resolve the GroupInput that actually carries panel values before the blend, because the
    # blend must read 图层不透明度/图层混合模式 from it.  The private core holds dozens of NodeGroupInput
    # nodes; only one receives the panel, and the earlier choose-by-name fallback in this function ran
    # after the blend, so the blend read defaults and every label measured its alpha=1 value.
    panel_inputs = [node for node in nodes if node.bl_idname == "NodeGroupInput"
                    and node.outputs.get(name_socket.name) is not None]
    source = None
    for node in panel_inputs:
        socket = node.outputs[name_socket.name]
        if any(link.to_node.bl_idname == "GeometryNodeCaptureAttribute"
               for link in socket.links):
            source = node
            break
    if source is None:
        for node in panel_inputs:
            if node.outputs[name_socket.name].links:
                source = node
                break
    if source is None:
        source = next((node for node in nodes if node.bl_idname == "NodeGroupInput"), None)
    if source is None:
        raise ValueError("Formula private core has no Group Input for LayerMask")
    panel_source = source

    try:
        from .layer_blend import insert_layer_blend
        for link in list(target.inputs["Value"].links):
            links.remove(link)
        if not blender_disabled:
            # R1705: feed the blend from `incoming`, the one GroupInput that actually carries panel
            # values.  The previous code created a fresh NodeGroupInput here, whose sockets hold only
            # defaults; the wiring loop that was meant to patch it up could never match an input on a
            # GroupInput node, so alpha stayed at its default 1.0 and every label measured its
            # alpha=1 value regardless of the panel setting.
            blended, _ = insert_layer_blend(
                nodes, links,
                incoming=panel_source,
                top_socket=top_live,
                label_source=panel_source.outputs.get("图层混合模式"),
                alpha_source=panel_source.outputs.get("图层不透明度"),
                base_attr_source=panel_source.outputs.get(LAYERMASK_BASE),
                flag_socket=panel_source.outputs.get(LAYERMASK_FLAG),
            )
            links.new(blended, target.inputs["Value"])
            top = blended
        else:
            # no outer blend: pass the child's own weight straight through
            links.new(top_live, target.inputs["Value"])
            top = top_live
    except Exception as exc:
        import sys as _sys
        print("[xl_c4d_tool] layer blend skipped:", repr(exc), file=_sys.stderr)

    # The private core carries dozens of NodeGroupInput nodes; only one of them
    # receives the panel values (R1584: Group Input.025 feeds Capture Attribute's
    # formula selection and the texture parameters). Reading from any other one
    # yields empty strings and defaults, which is what produced the earlier
    # opacity-35 mismatch while the end points happened to look right.
    base = nodes.new("GeometryNodeInputNamedAttribute")
    base.data_type = "FLOAT"
    base.label = "公式域 · 前层权重"
    links.new(panel_source.outputs[name_socket.identifier], base.inputs["Name"])

    # R1687/R1688: the layer calls (Group.005..008) take 前层权重属性 but nothing fed it inside the
    # core, and the owner tree has no Group Input for it either. Setting the name through the panel
    # therefore never reached Named Attribute.015, Exists stayed false, Switch.042 never left the
    # False branch, and all nine labels read as Normal. Feeding those call ports from this same
    # panel socket takes the name the short way, without touching the shared layer tree.
    if LAYERMASK_BASE in panel_source.outputs:
        name_out = panel_source.outputs[LAYERMASK_BASE]
        for call in nodes:
            if call.bl_idname != "GeometryNodeGroup":
                continue
            port = call.inputs.get(LAYERMASK_BASE)
            if port is None or port.is_linked:
                continue
            try:
                links.new(name_out, port)
            except Exception as exc:
                import sys as _sys
                print("[xl_c4d_tool] layer name input skipped for", call.name, repr(exc),
                      file=_sys.stderr)

    def arithmetic(operation):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        return node

    # alpha = 图层不透明度 / 100, floored so the division below stays finite.
    alpha = arithmetic("DIVIDE")
    opacity_socket = panel_source.outputs.get("图层不透明度")
    if opacity_socket is None:
        raise ValueError("Formula private core Group Input lacks 图层不透明度")
    links.new(opacity_socket, alpha.inputs[0])
    alpha.inputs[1].default_value = 100.
    safe_alpha = arithmetic("MAXIMUM")
    links.new(alpha.outputs[0], safe_alpha.inputs[0])
    safe_alpha.inputs[1].default_value = 1e-6

    # The captured value already has the layer opacity applied (R1587/R1588),
    # so divide it back out to recover the layer's own weight.
    own_weight = arithmetic("DIVIDE")
    links.new(top, own_weight.inputs[0])
    links.new(safe_alpha.outputs[0], own_weight.inputs[1])

    diff = arithmetic("SUBTRACT")
    links.new(own_weight.outputs[0], diff.inputs[0])
    links.new(base.outputs["Attribute"], diff.inputs[1])
    negative_only = arithmetic("MINIMUM")
    links.new(diff.outputs[0], negative_only.inputs[0])
    negative_only.inputs[1].default_value = 0.
    scaled = arithmetic("MULTIPLY")
    links.new(alpha.outputs[0], scaled.inputs[0])
    links.new(negative_only.outputs[0], scaled.inputs[1])
    masked = arithmetic("ADD")
    links.new(base.outputs["Attribute"], masked.inputs[0])
    links.new(scaled.outputs[0], masked.inputs[1])

    gate = nodes.new("FunctionNodeBooleanMath")
    gate.operation = "AND"
    gate.label = "公式域 · LayerMask 门控"
    links.new(panel_source.outputs[flag_socket.identifier], gate.inputs[0])
    links.new(base.outputs["Exists"], gate.inputs[1])

    value = nodes.new("GeometryNodeSwitch")
    value.input_type = "FLOAT"
    value.label = "公式域 · C4D LayerMask（实验）"
    links.new(gate.outputs["Boolean"], value.inputs["Switch"])
    links.new(top, value.inputs["False"])
    links.new(masked.outputs[0], value.inputs["True"])

    # R1793b: when the preceding weight cannot be resolved (empty name, or a name with no such
    # attribute), base["Attribute"] is 0, so masked = 0 + alpha*(0 - 0) = 0.  The gate is false and
    # the Switch takes False, but the code below used to write that gated Switch into the Value
    # socket's place and only OR it into Selection, so the fall-through case published 0 instead of
    # the layer's own compiled weight.  Reproduced on the R1781-accepted save: LowerBase read
    # 0.25/0.575 at 100%/35%, while <empty> and NoSuchAttribute read 0.0 at both.  Keep the default
    # behaviour (no mask, own value) by joining the switch result with the pre-mask socket.
    unmasked = top
    joined = nodes.new("ShaderNodeMix")
    joined.data_type, joined.blend_type = "FLOAT", "MIX"
    joined.label = "公式域 · 无前层时保留本层值"
    links.new(gate.outputs["Boolean"], joined.inputs["Factor"])
    links.new(unmasked, joined.inputs["A"])
    # R2305: the child already composites.  R2304 captured 混合权重 at 0.6075 on the
    # 35% cell (the exact C4D value) while this parent-side masked arithmetic read 0.8,
    # because own_weight divides an already-masked number by alpha again.  Feeding the
    # child's weight into B keeps the gate, the Selection OR and every parameter intact
    # while removing the second composite.  Both branches now carry the child value, so
    # the flag can never substitute a re-derived base for it.
    links.new(unmasked, joined.inputs["B"])

    # R1705: when the outer nine-way blend owns target["Value"], this older negative-only rule must
    # not overwrite it.  Two writers on one socket made R1705.raw measure Min/Subtract/Overlay/Max/Add
    # at the base value: the blend computed the right number, then this mask clipped it back.
    if blend_owns_value:
        # The blend wrote target["Value"] and the authored selection stays exactly as it was; this
        # rule must not touch either socket.  Re-linking a socket to its own source looked harmless
        # but broke the capture's selection in R1709, leaving every cell at the layer's own value.
        return

    for edge in list(target.inputs["Value"].links):
        links.remove(edge)
    links.new(joined.outputs["Result"], target.inputs["Value"])

    # The original per-element selection is already connected. Whether a
    # previous layer exists changes the value, never the write selection.

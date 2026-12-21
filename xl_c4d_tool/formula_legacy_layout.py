"""Preserve Formula textures on instances and supply coordinates on point geometry."""

ROOT = "XL_公式域"
FLAG = "启用公式域空间坐标兼容"
LAYERMASK_FLAG = "C4D 图层蒙版兼容（实验）"
# The frozen C4D Formula Field LayerMask reads the preceding layer's weight
# from a named attribute. That name has to be a user input: the stock group
# has no such socket, and the compiled wrapper is the only place the panel
# can offer one without touching the shipped library.
LAYERMASK_BASE = "前层权重属性"
OWNER_OBJECT = "公式域 C4D对象（实验）"


from .formula_spatial_compat import (
    _float_switch,
    _linked_input,
    _expression_layer,
    _expression_b4d,
    _expression_alias,
    _expression_hard,
)


def _native_selection(core, enabled):
    """Use the same default-expression priority as the saved instance lane."""
    nodes, links = core.nodes, core.links
    default = _linked_input(nodes["Switch.004"], "Switch")
    ratio = _linked_input(nodes["Switch.009"], "Switch")
    manual_time = _linked_input(nodes["TEST_ONLY_Formula_Time0_Switch"], "Switch")
    either = nodes.new("FunctionNodeBooleanMath")
    either.operation = "OR"
    links.new(default, either.inputs[0])
    links.new(ratio, either.inputs[1])
    active = nodes.new("FunctionNodeBooleanMath")
    active.operation, active.label = "AND", "公式域 · 活动原生表达式"
    links.new(enabled, active.inputs[0])
    links.new(either.outputs[0], active.inputs[1])
    return active.outputs[0], ratio, manual_time


def _component_expression(core, geometry, component, ratio, manual_time):
    """Evaluate the frozen helpers against this component's actual point count."""
    nodes, links = core.nodes, core.links
    size = nodes.new("GeometryNodeAttributeDomainSize")
    size.component, size.label = component, "公式域 · 本载体元素数"
    links.new(geometry, size.inputs["Geometry"])
    point_count = size.outputs["Point Count"]
    outputs = []
    for name, output in (("Group", "Socket_5"), ("TEST_ONLY_Formula_Time0_Helper", "Socket_5"),
                         ("Group.001", "Socket_2")):
        template = nodes[name]
        helper = nodes.new("GeometryNodeGroup")
        helper.label, helper.node_tree = "公式域 · 本载体原生表达式", template.node_tree
        for socket in helper.inputs:
            if not socket.enabled:
                continue
            prior = next(port for port in template.inputs if port.identifier == socket.identifier)
            if socket.identifier == "Socket_1":
                links.new(point_count, socket)
            elif prior.is_linked:
                links.new(prior.links[0].from_socket, socket)
            else:
                socket.default_value = prior.default_value
        outputs.append(next(port for port in helper.outputs if port.identifier == output))
    default, timed, ratio_value = outputs
    timed_value = _float_switch(core, manual_time, default, timed, "公式域 · 时间和频率")
    return _float_switch(core, ratio, timed_value, ratio_value, "公式域 · 默认式或索引比例")


def _redirect_value(core, writer, active, expression):
    original = _linked_input(writer, "Value")
    core.links.new(_float_switch(core, active, original, expression, "公式域 · 原生表达式写入"),
                   writer.inputs["Value"])


def publish_mesh_and_curve(core, enabled, active, ratio, manual_time, custom=None):
    """Run the stock point-domain writers for the two bypassed components."""
    nodes, links = core.nodes, core.links
    templates = [nodes.get(f"Store Named Attribute.{suffix}") for suffix in ("003", "004", "005")]
    expected = ("Field_Gradient_Falloff", "", "Field_Hard_Falloff")
    for template, name in zip(templates, expected, strict=True):
        if (template is None or template.bl_idname != "GeometryNodeStoreNamedAttribute"
                or template.domain != "POINT"
                or (name and template.inputs["Name"].default_value != name)):
            raise ValueError("Unexpected Formula POINT publication route")
    output = next(node for node in nodes if node.bl_idname == "NodeGroupOutput" and node.is_active_output)
    endpoint = output.inputs["几何数据"]
    if len(endpoint.links) != 1 or endpoint.links[0].from_node.name != "Store Named Attribute.006":
        raise ValueError("Formula core output does not follow the expected join")
    original = endpoint.links[0].from_socket
    split = nodes.new("GeometryNodeSeparateComponents")
    links.new(original, split.inputs["Geometry"])
    join = nodes.new("GeometryNodeJoinGeometry")
    for component, type_name in (("Mesh", "MESH"), ("Curve", "CURVE")):
        part = split.outputs[component]
        if custom is None:
            expression = _component_expression(core, part, type_name, ratio, manual_time)
        else:
            part, expression, selection, hard, keep_hard = custom(part, type_name, "POINT")
        for template in templates:
            writer = nodes.new("GeometryNodeStoreNamedAttribute")
            writer.domain, writer.data_type = template.domain, template.data_type
            links.new(part, writer.inputs["Geometry"])
            for name in ("Selection", "Name", "Value"):
                source = template.inputs[name]
                if source.links:
                    links.new(source.links[0].from_socket, writer.inputs[name])
                else:
                    writer.inputs[name].default_value = source.default_value
            if template != templates[2]:
                if custom is None:
                    _redirect_value(core, writer, active, expression)
                else:
                    links.new(expression, writer.inputs["Value"])
                    selected = selection if template == templates[0] else _expression_alias(core, writer, selection)
                    links.new(selected, writer.inputs["Selection"])
            elif custom is not None:
                _expression_hard(core, writer, hard, keep_hard, selection)
            part = writer.outputs["Geometry"]
        links.new(part, join.inputs["Geometry"])
    for name in ("Point Cloud", "Instances", "Volume", "Grease Pencil"):
        if name in split.outputs:
            links.new(split.outputs[name], join.inputs["Geometry"])
    route = nodes.new("GeometryNodeSwitch")
    route.input_type = "GEOMETRY"
    route.label = "Formula mesh and curve attribute publication"
    if custom is None:
        links.new(enabled, route.inputs["Switch"])
    else:
        route.inputs["Switch"].default_value = True
    links.new(original, route.inputs["False"])
    links.new(join.outputs["Geometry"], route.inputs["True"])
    links.remove(endpoint.links[0])
    links.new(route.outputs["Output"], endpoint)


def build(root, custom_expression=None, *, created=None, grid_axis=False):
    if root.name != ROOT:
        raise ValueError("Expected Source60 Formula Field")
    result = root.copy()
    if created is not None:
        created.append(result)
    result.name = ROOT + " · spatial candidate"
    result.use_fake_user = False
    flag = result.interface.new_socket(name=FLAG, in_out="INPUT", socket_type="NodeSocketBool")
    flag.default_value = False
    flag.force_non_field = True
    flag.description = "Wave 和 Voronoi 使用元素坐标或实例包围盒，并在网格、曲线发布域属性"
    layermask_flag = result.interface.new_socket(name=LAYERMASK_FLAG, in_out="INPUT", socket_type="NodeSocketBool")
    layermask_flag.default_value = False
    layermask_flag.force_non_field = True
    layermask_flag.description = "仅编译公式的 Clip 使用冻结 C4D Formula Field LayerMask 候选；默认关闭"
    layermask_base = result.interface.new_socket(name=LAYERMASK_BASE, in_out="INPUT", socket_type="NodeSocketString")
    layermask_base.default_value = ""
    layermask_base.force_non_field = True
    layermask_base.description = "前一层 C4D 图层写入的权重属性名；为空时蒙版不启用"
    owner_object = result.interface.new_socket(name=OWNER_OBJECT, in_out="INPUT", socket_type="NodeSocketObject")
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
    core_flag = core.interface.new_socket(name=FLAG, in_out="INPUT", socket_type="NodeSocketBool")
    core_flag.default_value = False
    core_flag.force_non_field = True
    core_layermask_flag = core.interface.new_socket(name=LAYERMASK_FLAG, in_out="INPUT", socket_type="NodeSocketBool")
    core_layermask_flag.default_value = False
    core_layermask_flag.force_non_field = True
    core_layermask_base = core.interface.new_socket(name=LAYERMASK_BASE, in_out="INPUT", socket_type="NodeSocketString")
    core_layermask_base.default_value = ""
    core_layermask_base.force_non_field = True
    core_layermask_base.description = "前一层 C4D 图层写入的权重属性名；为空时蒙版不启用"
    core_owner_object = core.interface.new_socket(name=OWNER_OBJECT, in_out="INPUT", socket_type="NodeSocketObject")
    call.node_tree = core
    entry = result.nodes.new("NodeGroupInput")
    result.links.new(entry.outputs[flag.identifier], call.inputs[core_flag.identifier])
    result.links.new(entry.outputs[layermask_flag.identifier], call.inputs[core_layermask_flag.identifier])
    result.links.new(entry.outputs[layermask_base.identifier], call.inputs[core_layermask_base.identifier])
    result.links.new(entry.outputs[owner_object.identifier], call.inputs[core_owner_object.identifier])

    nodes, links = core.nodes, core.links
    res_notes = []
    time_sources = {}
    bounds = nodes.get("Instance Bounds")
    position = nodes.get("Position")
    mapping = nodes.get("Map Range.017")
    if (bounds is None or bounds.bl_idname != "GeometryNodeInputInstanceBounds"
            or position is None or position.bl_idname != "GeometryNodeInputPosition"
            or mapping is None or mapping.data_type != "FLOAT_VECTOR"):
        raise ValueError("Unexpected Formula texture coordinate map")

    extent = nodes.new("ShaderNodeVectorMath")
    extent.operation = "DISTANCE"
    links.new(bounds.outputs["Min"], extent.inputs[0])
    links.new(bounds.outputs["Max"], extent.inputs[1])
    bounded = nodes.new("ShaderNodeMath")
    bounded.operation = "GREATER_THAN"
    links.new(extent.outputs["Value"], bounded.inputs[0])
    bounded.inputs[1].default_value = 0.
    coords = nodes.new("GeometryNodeSwitch")
    coords.input_type = "VECTOR"
    coords.label = "Formula coordinate outside a nondegenerate instance"
    links.new(bounded.outputs[0], coords.inputs["Switch"])
    links.new(position.outputs["Position"], coords.inputs["False"])
    links.new(mapping.outputs["Vector"], coords.inputs["True"])

    gate = nodes.new("GeometryNodeSwitch")
    gate.input_type = "VECTOR"
    gate.label = "Formula spatial compatibility"
    incoming = nodes.new("NodeGroupInput")
    links.new(incoming.outputs[core_flag.identifier], gate.inputs["Switch"])
    links.new(mapping.outputs["Vector"], gate.inputs["False"])
    links.new(coords.outputs["Output"], gate.inputs["True"])
    def texture_origin(port):
        """Follow reroutes and one switch input back to the coordinate source."""
        seen = set()
        while port is not None and len(port.links) == 1:
            node = port.links[0].from_node
            if node.type == "REROUTE":
                if node.name in seen:
                    return None
                seen.add(node.name)
                port = node.inputs[0]
                continue
            if node.bl_idname == "GeometryNodeSwitch" and getattr(node, "input_type", "") == "VECTOR":
                source = links[0].from_socket
                if getattr(source.node, "bl_idname", "") == "NodeGroupInput" or getattr(
                        source, "hide_value", False):
                    # A field-fed chooser makes this switch a live branch, not
                    # this coordinate's origin. Only a constant value on the
                    # GROUP INPUT socket keeps the "False" branch readable.
                    return None
                fallback = None
                return None
            return node.name
        return None

    for name in ("Evaluate Closure.002", "Evaluate Closure.003", "Evaluate Closure.004", "Evaluate Closure.005"):
        evaluation = nodes.get(name)
        if evaluation is None or evaluation.bl_idname != "NodeEvaluateClosure":
            raise ValueError(f"Formula texture evaluation missing: {name}")
        vector = evaluation.inputs["Vector"]
        if len(vector.links) != 1:
            raise ValueError(f"Formula texture coordinate has unexpected links: {name}")
        origin = texture_origin(vector)
        res_notes.append((name, origin))
        if origin is not None and origin != mapping.name:
            raise ValueError(
                f"Formula texture coordinate no longer originates from Map Range: {name} -> {origin}")
        links.remove(vector.links[0])
        links.new(gate.outputs["Output"], vector)

    # Stock auto-animation adds Offset, but its disabled index has no phase
    # source. Allow manual offset in both texture families on the same opt-in
    # route. Keep the original disabled value for the compatibility-off path.
    offset = incoming.outputs.get("偏移")
    if offset is None:
        raise ValueError("Formula texture manual offset input missing")
    for name in ("Index Switch.011", "Index Switch.012", "Index Switch.015", "Index Switch.016"):
        switch = nodes.get(name)
        manual = next((socket for socket in switch.inputs if socket.identifier == "Item_0"), None) if switch else None
        if manual is None or manual.links:
            raise ValueError(f"Unexpected Formula texture manual offset route: {name}")
        phase = nodes.new("GeometryNodeSwitch")
        phase.input_type = "FLOAT"
        phase.label = "Formula manual texture offset"
        phase.inputs["False"].default_value = manual.default_value
        links.new(incoming.outputs[core_flag.identifier], phase.inputs["Switch"])
        links.new(offset, phase.inputs["True"])
        links.new(phase.outputs["Output"], manual)
    # The fixed Gradient and Hard writers already honor the public mask. The
    # dynamic-name writers bypass it in stock, including the copied Mesh and
    # Curve writers. Keep the old selection when spatial compatibility is off.
    enabled = incoming.outputs[core_flag.identifier]
    masked_alias = nodes.new("GeometryNodeSwitch")
    masked_alias.input_type = "BOOLEAN"
    masked_alias.label = "公式域 · 自定义名称遵循遮罩"
    masked_alias.inputs["False"].default_value = True
    links.new(enabled, masked_alias.inputs["Switch"])
    links.new(incoming.outputs["域遮罩"], masked_alias.inputs["True"])
    for name, domain in (("Store Named Attribute.002", "INSTANCE"),
                         ("Store Named Attribute.004", "POINT")):
        writer = nodes.get(name)
        if (writer is None or writer.bl_idname != "GeometryNodeStoreNamedAttribute"
                or writer.domain != domain or not writer.inputs["Name"].is_linked
                or writer.inputs["Selection"].is_linked
                or not writer.inputs["Selection"].default_value):
            raise ValueError(f"Unexpected Formula custom-name writer: {name}")
        links.new(masked_alias.outputs["Output"], writer.inputs["Selection"])
    # Preserve the measured first-cycle crossfade and repeat it on the
    # existing frame inputs in all three Formula types. Legacy paths keep time.
    def cycle_math(operation, left, right):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        links.new(left, node.inputs[0])
        if isinstance(right, (int, float)):
            node.inputs[1].default_value = right
        else:
            links.new(right, node.inputs[1])
        return node.outputs[0]

    period = incoming.outputs["循环结束帧"]
    active = enabled
    for term in (nodes["Menu Switch.009"].outputs["Output"],
                 nodes["Menu Switch.010"].outputs["Output"],
                 cycle_math("GREATER_THAN", period, 0.)):
        gate = nodes.new("FunctionNodeBooleanMath")
        gate.operation = "AND"
        links.new(active, gate.inputs[0])
        links.new(term, gate.inputs[1])
        active = gate.outputs["Boolean"]

    frame = nodes["Scene Time.004"].outputs["Frame"]
    period_safe = cycle_math("MAXIMUM", period, 1.)
    phase = cycle_math("FLOORED_MODULO", cycle_math("SUBTRACT", frame, 1.), period_safe)
    wrapped_frame = cycle_math("ADD", phase, 1.)
    for source_name, target_name in (("Scene Time.004", "Math.096"),
                                     ("Scene Time.005", "Math.110"),
                                     ("Scene Time.038", "Math.038"),
                                     ("Scene Time.032", "Math.097"),
                                     ("Scene Time.033", "Math.099"),
                                     ("Scene Time.034", "Math.034"),
                                     ("Scene Time.035", "Math.102"),
                                     ("Scene Time.036", "Math.104"),
                                     ("Scene Time.037", "Math.036")):
        source_frame = nodes[source_name].outputs["Frame"]
        target_frame = nodes[target_name].inputs[0]
        old_frame, = target_frame.links
        # The shipped core routes every auto-loop consumer through one shared
        # frame switch (Switch.012) instead of independent Scene Time nodes.
        # Accept either source and record which one was seen.
        if old_frame.from_socket == source_frame:
            source_kind = source_name
        elif (old_frame.from_node.type == "SWITCH"
              and any(link.from_socket.name == "Frame" and link.from_node.bl_idname == "GeometryNodeInputSceneTime"
                      for link in old_frame.from_node.inputs["False"].links)):
            source_kind = "shared:" + old_frame.from_node.name
        else:
            raise ValueError("Unexpected Formula time link: " + target_name
                             + " <- " + old_frame.from_node.name)
        time_sources[target_name] = source_kind
        switch = nodes.new("GeometryNodeSwitch")
        switch.input_type = "FLOAT"
        switch.label = "公式域自动循环帧"
        links.new(active, switch.inputs["Switch"])
        links.new(source_frame, switch.inputs["False"])
        links.new(wrapped_frame, switch.inputs["True"])
        links.remove(old_frame)
        links.new(switch.outputs["Output"], target_frame)

    active, ratio, manual_time = _native_selection(core, enabled)
    custom = None
    if custom_expression is not None:
        from .formula_expression import field

        expression, subfields, uvw, scale = custom_expression
        layer, raw_id, menu_fields, used_inputs = _expression_layer(core)
        _expression_b4d(result)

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

    publish_mesh_and_curve(core, enabled, active, ratio, manual_time, custom)
    result["xl_legacy_coordinate_route"] = str(res_notes)
    result["xl_legacy_time_sources"] = str(time_sources)
    # The frozen cycle crossfade above must not run before the coordinate
    # route is recorded; record it as soon as the coordinates are wired.
    point_gradient = nodes["Store Named Attribute.003"]
    if custom is None:
        point_expression = _component_expression(core, _linked_input(point_gradient, "Geometry"),
                                                 "POINTCLOUD", ratio, manual_time)
        _redirect_value(core, point_gradient, active, point_expression)
        _redirect_value(core, nodes["Store Named Attribute.004"], active, point_expression)
        _redirect_value(core, nodes["Store Named Attribute.002"], active, nodes["Switch.009"].outputs["Output"])
    else:
        for gradient, alias, hard_writer, component, domain in (
            (point_gradient, nodes["Store Named Attribute.004"], nodes["Store Named Attribute.005"], "POINTCLOUD", "POINT"),
            (nodes["Store Named Attribute"], nodes["Store Named Attribute.002"], nodes["Store Named Attribute.001"], "INSTANCES", "INSTANCE"),
        ):
            part, value, selection, hard, keep_hard = custom(_linked_input(gradient, "Geometry"), component, domain)
            links.new(part, gradient.inputs["Geometry"])
            links.new(value, gradient.inputs["Value"])
            links.new(selection, gradient.inputs["Selection"])
            links.new(value, alias.inputs["Value"])
            links.new(_expression_alias(core, alias, selection), alias.inputs["Selection"])
            _expression_hard(core, hard_writer, hard, keep_hard, selection)
    # The instance writer is also the only place the final weight reaches the
    # instance domain under the user's name. The frozen C4D Formula Field
    # LayerMask equation reads the preceding layer there:
    #   out = base + opacity * min(0, top - base)
    # gated by the opt-in flag and by the front-layer attribute existing.
    instance_writer = nodes.get("Store Named Attribute.002")
    if instance_writer is None or instance_writer.domain != "INSTANCE":
        raise ValueError("Unexpected Formula instance writer for LayerMask")
    mask_top = _linked_input(instance_writer, "Value")
    mask_base = nodes.new("GeometryNodeInputNamedAttribute")
    mask_base.data_type = "FLOAT"
    mask_base.label = "公式域 · 前层权重"
    links.new(incoming.outputs[core_layermask_base.identifier], mask_base.inputs["Name"])

    def mask_math(operation):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        return node

    mask_diff = mask_math("SUBTRACT")
    links.new(mask_top, mask_diff.inputs[0])
    links.new(mask_base.outputs["Attribute"], mask_diff.inputs[1])
    mask_min = mask_math("MINIMUM")
    links.new(mask_diff.outputs[0], mask_min.inputs[0])
    mask_min.inputs[1].default_value = 0.
    mask_alpha = mask_math("DIVIDE")
    links.new(incoming.outputs["图层不透明度"], mask_alpha.inputs[0])
    mask_alpha.inputs[1].default_value = 100.
    mask_scaled = mask_math("MULTIPLY")
    links.new(mask_alpha.outputs[0], mask_scaled.inputs[0])
    links.new(mask_min.outputs[0], mask_scaled.inputs[1])
    mask_value = mask_math("ADD")
    links.new(mask_base.outputs["Attribute"], mask_value.inputs[0])
    links.new(mask_scaled.outputs[0], mask_value.inputs[1])
    mask_enabled = nodes.new("FunctionNodeBooleanMath")
    mask_enabled.operation = "AND"
    mask_enabled.label = "公式域 · LayerMask 门控"
    links.new(incoming.outputs[core_layermask_flag.identifier], mask_enabled.inputs[0])
    links.new(mask_base.outputs["Exists"], mask_enabled.inputs[1])
    mask_route = nodes.new("GeometryNodeSwitch")
    mask_route.input_type = "FLOAT"
    mask_route.label = "公式域 · C4D LayerMask（实验）"
    links.new(mask_enabled.outputs["Boolean"], mask_route.inputs["Switch"])
    links.new(mask_top, mask_route.inputs["False"])
    links.new(mask_value.outputs[0], mask_route.inputs["True"])
    links.new(mask_route.outputs["Output"], instance_writer.inputs["Value"])
    return result, flag.identifier

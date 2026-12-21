# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile scalar Formula Field expressions to ordinary Geometry Nodes."""

import math
import re
import uuid

import bpy

VARIABLES = frozenset((
    "id", "count", "t", "d", "f", "px", "py", "pz", "u", "v", "w", "sx", "sy", "sz", "subfields",
))
CONSTANTS = {
    "pi": math.pi, "e": math.e,
    "pi05": math.pi / 2, "pi2": math.tau,
    "piinv": 1 / math.pi, "pi05inv": 2 / math.pi, "pi2inv": 1 / math.tau,
}
BINARY = {
    # C4D evaluates the logical pair left to right before products and comparisons.
    "||": (32, "or"), "or": (32, "or"), "&&": (32, "and"), "and": (32, "and"),
    "|": (7, "bit_or"), "&": (9, "bit_and"),
    "=": (10, "EQUAL"), "==": (10, "EQUAL"), "!=": (10, "NOT_EQUAL"),
    "<": (10, "LESS_THAN"), "<=": (10, "LESS_EQUAL"),
    ">": (10, "GREATER_THAN"), ">=": (10, "GREATER_EQUAL"),
    "<<": (15, "shift_left"), "shl": (15, "shift_left"),
    ">>": (15, "shift_right"), "shr": (15, "shift_right"),
    "+": (20, "ADD"), "-": (20, "SUBTRACT"), "*": (30, "MULTIPLY"),
    "/": (30, "DIVIDE"), "^": (40, "POWER"),
}
FUNCTIONS = {
    "abs": (1, "ABSOLUTE"), "sqrt": (1, "SQRT"), "exp": (1, "EXPONENT"),
    "floor": (1, "FLOOR"), "ceil": (1, "CEIL"), "trunc": (1, "TRUNC"),
    "sin": (1, "SINE"), "cos": (1, "COSINE"), "tan": (1, "TANGENT"),
    "asin": (1, "ARCSINE"), "acos": (1, "ARCCOSINE"), "atan": (1, "ARCTANGENT"),
    "min": (2, "MINIMUM"), "max": (2, "MAXIMUM"), "mod": (2, "FLOORED_MODULO"),
    "sqr": (1, "square"), "pow": (2, "POWER"), "round": (1, "ROUND"),
    "sinh": (1, "SINH"), "cosh": (1, "COSH"), "tanh": (1, "TANH"),
    "log": (1, "natural_log"), "log10": (1, "decimal_log"),
    "clamp": (3, "clamp"), "len": ((2, 3), "length"),
}
COMPARE = frozenset(value[1] for value in BINARY.values() if value[0] == 10)
TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d*)?|\.\d+)([eE][+-]?\d+)?|([A-Za-z_][A-Za-z_0-9]*)|"
                   r"(==|!=|<=|>=|<<|>>|&&|\|\||[+\-*/^(),;?<>=!&|~]))")
SOURCE = "xl_formula_source"
BASE = "xl_formula_source_group"
RESTORE = "xl_formula_restore_group"
SUBFIELDS = "xl_formula_subfields"
UVW = "xl_formula_uvw_attribute"
DEFAULT_UVW = "Clone_UVW"
SCALE = "xl_formula_scale_attribute"
DEFAULT_SCALE = "Clone_Scale"
GRID_AXIS = "xl_formula_native_grid_axis_v1"
CARET_XOR = "xl_formula_caret_xor"
BIT_OPERATIONS = {"bit_and": "AND", "bit_or": "OR", "bit_xor": "XOR", "bit_not": "NOT"}
ROOT = "XL_公式域"
OWNER_OBJECT = "公式域 C4D对象（实验）"
EDITOR_SESSION = "xl_formula_editor_session"
EDITOR_NATIVE_SESSION = "xl_formula_editor_native_session_uid"


def _mark_editor_copy(group, generation):
    group[EDITOR_SESSION] = generation
    group[EDITOR_NATIVE_SESSION] = group.session_uid


def _release_unused(groups):
    # A helper can be referenced by several parents in this edit.
    pending = list(groups)
    while pending:
        retained = []
        for group in pending:
            if group.users or group.use_fake_user:
                retained.append(group)
            else:
                bpy.data.node_groups.remove(group, do_unlink=False)
        if len(retained) == len(pending):
            return
        pending = retained


def _retire_owned_formula_groups(wrapper):
    generation = wrapper.get(EDITOR_SESSION)
    if not isinstance(generation, str) or wrapper.users or wrapper.use_fake_user:
        return
    candidates = []
    seen = set()
    pending = [wrapper]
    while pending:
        group = pending.pop()
        if group.session_uid in seen or group.get(EDITOR_SESSION) != generation:
            continue
        # A manual copy inherits custom properties and has its own native UID.
        if group.get(EDITOR_NATIVE_SESSION) != group.session_uid:
            continue
        seen.add(group.session_uid)
        candidates.append(group)
        pending.extend(node.node_tree for node in group.nodes
                       if node.type == "GROUP" and node.node_tree is not None)
    _release_unused(candidates)


def _caret_xor_default(group):
    """Preserve compiled formulas and use the native default for new edits."""
    if CARET_XOR in group:
        value = group[CARET_XOR]
        return value if type(value) is bool else False
    return SOURCE not in group


def parse(expression, *, caret_xor=False):
    """Parse a bounded arithmetic grammar without executing input as code."""
    operators = {**BINARY, "^": (8, "bit_xor")} if caret_xor else BINARY
    expression = expression.strip()
    if not expression or len(expression) > 512:
        raise ValueError("公式长度应在 1 到 512 字符之间")
    tokens = []
    position = 0
    while position < len(expression):
        match = TOKEN.match(expression, position)
        if match is None:
            raise ValueError(f"无法识别公式第 {position + 1} 字符")
        number, exponent, name, symbol = match.groups()
        if number is not None:
            value = float(number + (exponent or ""))
            if not math.isfinite(value) or abs(value) > 1e30:
                raise ValueError("数值常量超出支持范围")
            tokens.append(value)
        else:
            tokens.append(name.lower() if name else symbol)
        position = match.end()
    if len(tokens) > 160:
        raise ValueError("公式过长，最多支持 160 个记号")

    tokens.append(None)
    cursor = 0

    def peek():
        return tokens[cursor]

    def take():
        nonlocal cursor
        result = peek()
        if result is None:
            raise ValueError("公式尚未结束")
        cursor += 1
        return result

    def expect(symbol):
        if take() != symbol:
            raise ValueError(f"预期 {symbol}")

    def parse_term(min_precedence=0):
        token = take()
        if isinstance(token, float):
            left = token
        elif token == "(":
            left = parse_term()
            expect(")")
        elif token in {"+", "-", "!"}:
            value = parse_term(35)
            left = value if token == "+" else ("SUBTRACT", 0., value) if token == "-" else ("not", value)
        elif token == "~":
            left = ("bit_not", parse_term(45))
        elif token in VARIABLES:
            left = token
        elif token in CONSTANTS:
            left = CONSTANTS[token]
        elif token in FUNCTIONS:
            arity, operation = FUNCTIONS[token]
            allowed = arity if isinstance(arity, tuple) else (arity,)
            expect("(")
            args = [parse_term()]
            while peek() in {";", ","} and len(args) < max(allowed):
                take()
                args.append(parse_term())
            if len(args) not in allowed or peek() in {";", ","}:
                expected = " 或 ".join(map(str, allowed))
                raise ValueError(f"{token} 需要 {expected} 个参数")
            expect(")")
            left = (operation, *args)
        else:
            raise ValueError(f"未知变量、函数或符号 {token}")
        comparison = False
        while peek() in operators and operators[peek()][0] >= min_precedence:
            token = take()
            precedence, operation = operators[token]
            if precedence == 10:
                if comparison:
                    raise ValueError("请分别写出比较并用逻辑运算连接")
                comparison = True
            right = parse_term(precedence + (operation != "POWER"))
            # A logical connector can have bound inside the RHS. Keep the existing
            # rejection for adjacent plain comparisons such as a < b < c.
            if precedence == 10 and isinstance(right, tuple) and right[0] in {"and", "or"}:
                comparison = False
            left = (operation, left, right)
        if min_precedence == 0 and peek() == "?":
            take()
            expect("(")
            yes = parse_term()
            expect(";")
            no = parse_term()
            expect(")")
            left = ("if", left, yes, no)
        return left

    result = parse_term()
    if peek() is not None:
        raise ValueError(f"公式末尾有额外符号 {peek()}")
    return result


def field(core, geometry, component, incoming, expression, subfield_name, uvw_name, scale_name, *, grid_axis=False):
    """Build a numeric field for the actual element domain of this writer."""
    nodes, links = core.nodes, core.links

    def put(value, socket):
        if isinstance(value, float):
            if socket.type == "INT":
                value = int(value)
                if not -(2**31) <= value < 2**31:
                    raise ValueError("位运算常量必须在有符号 32 位整数范围内")
            socket.default_value = value
        else:
            links.new(value, socket)

    def scalar(operation, *values):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        for value, socket in zip(values, node.inputs):
            put(value, socket)
        return node.outputs[0]

    def bit_node(operation, *values):
        node = nodes.new("FunctionNodeBitMath")
        node.operation = operation
        ports = ("A", "Shift") if operation == "SHIFT" else ("A", "B")
        for value, port in zip(values, ports):
            put(value, node.inputs[port])
        return node.outputs["Value"]

    def bit_math(operation, *values):
        if operation in BIT_OPERATIONS:
            return bit_node(BIT_OPERATIONS[operation], *values)
        value, shift = values
        if isinstance(shift, float):
            if not 0 <= int(shift) <= 31:
                raise ValueError("移位常量必须在 0 到 31 之间")
        else:
            shift = scalar("MINIMUM", scalar("MAXIMUM", shift, 0.), 31.)
        if operation == "shift_left":
            return bit_node("SHIFT", value, shift)

        # Blender's Bit Math uses a logical right shift. Complement a
        # negative input before shifting, then restore the sign. Read the
        # sign after integer conversion, so fractions near zero agree
        # with the operand fed to Bit Math.
        amount = -shift if isinstance(shift, float) else scalar("MULTIPLY", shift, -1.)
        logical = bit_node("SHIFT", value, amount)
        arithmetic = bit_node("NOT", bit_node("SHIFT", bit_node("NOT", value), amount))
        sign = bit_node("AND", value, -(2.**31))
        switch = nodes.new("GeometryNodeSwitch")
        switch.input_type = "INT"
        links.new(compare("LESS_THAN", sign, 0.), switch.inputs["Switch"])
        links.new(logical, switch.inputs["False"])
        links.new(arithmetic, switch.inputs["True"])
        return switch.outputs["Output"]

    def compare(operation, left, right):
        node = nodes.new("FunctionNodeCompare")
        node.data_type, node.operation = "FLOAT", operation
        put(left, next(s for s in node.inputs if s.enabled and s.name == "A"))
        put(right, next(s for s in node.inputs if s.enabled and s.name == "B"))
        if operation in {"EQUAL", "NOT_EQUAL"}:
            node.inputs["Epsilon"].default_value = 0.
        return node.outputs["Result"]

    def choose(test, yes, no):
        switch = nodes.new("GeometryNodeSwitch")
        switch.input_type = "FLOAT"
        for port, value in (("Switch", test), ("True", yes), ("False", no)):
            put(value, switch.inputs[port])
        return switch.outputs["Output"]

    variables = {"f": incoming.outputs["默认公式频率"]}
    cache = {}

    def variable(name):
        if name in variables:
            return variables[name]
        if name == "id":
            value = nodes.new("GeometryNodeInputIndex").outputs["Index"]
        elif name == "count":
            size = nodes.new("GeometryNodeAttributeDomainSize")
            size.component = component
            links.new(geometry, size.inputs["Geometry"])
            value = size.outputs["Instance Count" if component == "INSTANCES" else "Point Count"]
        elif name == "t":
            seconds = nodes.new("GeometryNodeInputSceneTime").outputs["Seconds"]
            value = choose(incoming.outputs["默认公式兼容（手动时间候选）"], incoming.outputs["时间秒"], seconds)
        elif name == "d":
            value = scalar("MULTIPLY", variable("t"), incoming.outputs["时间倍率"])
        elif name == "subfields":
            value = 0.
            if subfield_name:
                node = nodes.new("GeometryNodeInputNamedAttribute")
                node.data_type = "FLOAT"
                node.inputs["Name"].default_value = subfield_name
                value = node.outputs["Attribute"]
        elif name in {"u", "v", "w", "sx", "sy", "sz"}:
            keys, attribute_name = (("u", "v", "w"), uvw_name) if name in {"u", "v", "w"} else (
                ("sx", "sy", "sz"), scale_name)
            if attribute_name:
                attribute = nodes.new("GeometryNodeInputNamedAttribute")
                attribute.data_type = "FLOAT_VECTOR"
                attribute.inputs["Name"].default_value = attribute_name
                xyz = nodes.new("ShaderNodeSeparateXYZ")
                vector = attribute.outputs["Attribute"]
                native_grid = (grid_axis and keys[0] == "sx" and component == "INSTANCES"
                               and attribute_name == DEFAULT_SCALE)
                if native_grid:
                    # C4D Formula Field samples the absolute third basis vector.
                    # Its Z axis is Blender Y. Keep the stored signed scale intact.
                    matrix = nodes.new("GeometryNodeInputNamedAttribute")
                    matrix.data_type = "FLOAT4X4"
                    matrix.inputs["Name"].default_value = "instance_transform"
                    direction = nodes.new("FunctionNodeTransformDirection")
                    direction.inputs["Direction"].default_value = (0., 1., 0.)
                    links.new(matrix.outputs["Attribute"], direction.inputs["Transform"])
                    absolute = nodes.new("ShaderNodeVectorMath")
                    absolute.operation = "ABSOLUTE"
                    links.new(direction.outputs[0], absolute.inputs[0])
                    valid = nodes.new("FunctionNodeBooleanMath")
                    valid.operation = "AND"
                    links.new(attribute.outputs["Exists"], valid.inputs[0])
                    links.new(matrix.outputs["Exists"], valid.inputs[1])
                    gate = nodes.new("GeometryNodeSwitch")
                    gate.input_type = "VECTOR"
                    links.new(valid.outputs[0], gate.inputs["Switch"])
                    gate.inputs["False"].default_value = (0., 0., 0.)
                    links.new(absolute.outputs[0], gate.inputs["True"])
                    vector = gate.outputs[0]
                links.new(vector, xyz.inputs["Vector"])
                order = (0, 2, 1) if native_grid else (0, 1, 2)
                variables.update((key, xyz.outputs[index]) for key, index in zip(keys, order))
            else:
                variables.update(dict.fromkeys(keys, 0.))
            return variables[name]
        else:
            position = nodes.new("GeometryNodeInputPosition").outputs["Position"]
            # Evaluated Position is local to the modifier owner. C4D samples
            # are fixed world points, independent of the caller's origin.
            # Convert exactly once before applying the field's inverse.
            owner = nodes.new("GeometryNodeObjectInfo")
            owner.transform_space = "ORIGINAL"
            links.new(incoming.outputs[OWNER_OBJECT], owner.inputs["Object"])
            consumer_info = nodes.new("GeometryNodeObjectInfo")
            consumer_info.transform_space = "ORIGINAL"
            consumer_info.label = "公式域 · 消费者自身矩阵"
            owner_inverse = nodes.new("FunctionNodeInvertMatrix")
            links.new(owner.outputs["Transform"], owner_inverse.inputs["Matrix"])
            host = nodes.new("GeometryNodeSelfObject")
            links.new(host.outputs[0], consumer_info.inputs["Object"])
            to_world = nodes.new("FunctionNodeTransformPoint")
            links.new(position, to_world.inputs["Vector"])
            links.new(consumer_info.outputs["Transform"], to_world.inputs["Transform"])
            project = nodes.new("FunctionNodeTransformPoint")
            links.new(to_world.outputs["Vector"], project.inputs["Vector"])
            links.new(owner_inverse.outputs["Matrix"], project.inputs["Transform"])
            local = nodes.new("GeometryNodeSwitch")
            local.input_type = "VECTOR"
            local.label = "公式域 · C4D对象局部坐标（实验）"
            links.new(owner_inverse.outputs["Invertible"], local.inputs["Switch"])
            links.new(position, local.inputs["False"])
            links.new(project.outputs["Vector"], local.inputs["True"])
            xyz = nodes.new("ShaderNodeSeparateXYZ")
            links.new(local.outputs["Output"], xyz.inputs["Vector"])
            variables.update({"px":scalar("MULTIPLY", xyz.outputs["X"], 100.),
                              "py":scalar("MULTIPLY", xyz.outputs["Z"], 100.),
                              "pz":scalar("MULTIPLY", xyz.outputs["Y"], -100.)})
            return variables[name]
        variables[name] = value
        return value

    def emit(tree):
        if isinstance(tree, float):
            return tree
        if isinstance(tree, str):
            return variable(tree)
        if tree in cache:
            return cache[tree]
        op, *args = tree
        args = [emit(value) for value in args]
        if op in COMPARE:
            result = compare(op, *args)
        elif op in BIT_OPERATIONS or op in {"shift_left", "shift_right"}:
            result = bit_math(op, *args)
        elif op in {"SINE", "COSINE", "TANGENT", "SINH", "COSH", "TANH"}:
            result = scalar(op, scalar("RADIANS", args[0]))
        elif op in {"ARCSINE", "ARCCOSINE", "ARCTANGENT"}:
            result = scalar("DEGREES", scalar(op, args[0]))
        elif op == "square":
            result = scalar("MULTIPLY", args[0], args[0])
        elif op in {"natural_log", "decimal_log"}:
            result = scalar("LOGARITHM", args[0], math.e if op == "natural_log" else 10.)
        elif op == "clamp":
            lower, upper, value = args
            result = scalar("MAXIMUM", lower, scalar("MINIMUM", upper, value))
        elif op == "length":
            vector = nodes.new("ShaderNodeCombineXYZ")
            for value, socket in zip(args, vector.inputs):
                put(value, socket)
            length = nodes.new("ShaderNodeVectorMath")
            length.operation = "LENGTH"
            links.new(vector.outputs["Vector"], length.inputs[0])
            result = length.outputs["Value"]
        elif op == "not":
            result = compare("EQUAL", args[0], 0.)
        elif op == "if":
            result = choose(compare("NOT_EQUAL", args[0], 0.), args[1], args[2])
        elif op in {"and", "or"}:
            operation = "MULTIPLY" if op == "and" else "MAXIMUM"
            result = scalar(operation, *(compare("NOT_EQUAL", value, 0.) for value in args))
        else:
            result = scalar(op, *args)
        cache[tree] = result
        return result

    return emit(expression)


def _source_group(group):
    if group is None:
        return None
    # User-editable ID properties may be strings, numbers, or unrelated IDs.
    # Never let a stale compatibility marker crash a panel poll.
    stored = group.get(BASE)
    if stored is None:
        stored = group.get("xl_compat_original")
    root = group if stored is None else stored
    if not isinstance(root, bpy.types.NodeTree) or root.bl_idname != "GeometryNodeTree":
        return None
    return root if root.name == ROOT else None


def _modifier(context, name=""):
    obj = context.object
    if obj is None:
        return None
    if name:
        mod = obj.modifiers.get(name)
        return mod if mod and mod.type == "NODES" and _source_group(mod.node_group) else None
    mod = obj.modifiers.active
    if mod and mod.type == "NODES" and _source_group(mod.node_group):
        return mod
    candidates = [mod for mod in obj.modifiers if mod.type == "NODES" and _source_group(mod.node_group)]
    return candidates[0] if len(candidates) == 1 else None


def _formula_group_node(context, name="", owner_tree_session=""):
    """Return the selected Formula group node from a Geometry Nodes editor.

    A node-editor operation must never guess from an object's modifier: one
    modifier can own an arbitrary graph containing several Formula nodes.
    Requiring the active node keeps the user action local to that node.
    """
    space = getattr(context, "space_data", None)
    if space is None or space.type != "NODE_EDITOR" or space.tree_type != "GeometryNodeTree":
        return None
    tree = space.edit_tree
    if tree is None or not getattr(tree, "is_editable", True):
        return None
    # A modal dialog can survive a node-editor breadcrumb change.  Node names
    # are unique only within one edit tree, so bind execution to this session.
    if owner_tree_session and str(getattr(tree, "session_uid", "")) != owner_tree_session:
        return None
    node = tree.nodes.get(name) if tree is not None and name else (
        tree.nodes.active if tree is not None else None
    )
    if (node is None or tree.nodes.active != node or not node.select
            or node.bl_idname != "GeometryNodeGroup" or _source_group(node.node_tree) is None):
        return None
    return node


def _socket_default(socket):
    """Copy vector values only; keep ID pointers and menu identifiers intact."""
    try:
        value = socket.default_value
    except AttributeError:
        return None
    if isinstance(value, (str, int, float, bool)) or isinstance(value, bpy.types.ID):
        return value
    try:
        return tuple(value)
    except TypeError:
        return value


def _node_socket_state(node):
    """Snapshot this one node's adjacent bindings, keyed by stable IDs."""
    inputs = []
    for socket in node.inputs:
        sources = tuple(link.from_socket for link in socket.links)
        inputs.append((socket.identifier, sources, None if sources else _socket_default(socket)))
    outputs = [(socket.identifier, tuple(link.to_socket for link in socket.links)) for socket in node.outputs]
    return inputs, outputs


def _restore_links(owner, socket, peers, *, incoming):
    current = tuple(link.from_socket if incoming else link.to_socket for link in socket.links)
    if current == peers:
        return
    for link in tuple(socket.links):
        owner.links.remove(link)
    for peer in peers:
        owner.links.new(peer, socket) if incoming else owner.links.new(socket, peer)


def _restore_group_node_state(node, state, *, allow_missing=False):
    """Restore only the selected node's previous links/defaults."""
    owner = node.id_data
    inputs, outputs = state
    input_map = {socket.identifier: socket for socket in node.inputs}
    output_map = {socket.identifier: socket for socket in node.outputs}
    for identifier, sources, value in inputs:
        target = input_map.get(identifier)
        if target is None:
            if allow_missing:
                continue
            raise ValueError("Formula node interface changed: " + identifier)
        _restore_links(owner, target, sources, incoming=True)
        if not sources:
            try:
                if target.default_value != value:
                    target.default_value = value
            except (AttributeError, TypeError):
                pass
    for identifier, targets in outputs:
        source = output_map.get(identifier)
        if source is None:
            if allow_missing:
                continue
            raise ValueError("Formula node output changed: " + identifier)
        _restore_links(owner, source, targets, incoming=False)


def _replace_group_node_tree(node, tree, state, *, allow_missing=False):
    """Swap only ``node.node_tree`` and restore compatible adjacent links.

    ``build`` copies the source interface, so identifiers must survive.  If a
    Blender update drops a link during reassignment, replay the exact binding;
    if an identifier is absent, fail atomically instead of silently damaging
    a neighboring connection.  Reset may explicitly discard sockets introduced
    by the compiled wrapper because its stored preset never advertised them.
    """
    node.node_tree = tree
    _restore_group_node_state(node, state, allow_missing=allow_missing)


def _restore_group_node_tree(node, old, state):
    """Rollback the assignment and exact adjacent state after a failed swap."""
    node.node_tree = old
    _restore_group_node_state(node, state)


def _compile_transaction(old, source, subfields, uvw, scale, caret_xor, *, grid_axis=False):
    """Build one self-contained Formula wrapper without assigning any user."""
    from .formula_spatial_compat import build

    expression = parse(source, caret_xor=caret_xor)
    original = _source_group(old)
    created = []
    try:
        bindings = (expression, subfields, uvw, scale)
        tree, _ = build(original, bindings, created=created, grid_axis=grid_axis)
        session_uid = uuid.uuid4().hex
        for group in created:
            _mark_editor_copy(group, session_uid)
        tree.name = ROOT + " · 自定义表达式"
        tree[SOURCE], tree[BASE], tree[SUBFIELDS] = source, original, subfields
        tree[UVW] = uvw
        tree[SCALE] = scale
        tree[GRID_AXIS] = bool(grid_axis)
        tree[CARET_XOR] = caret_xor
        clock = _time_variables(expression)
        if clock:
            tree["xl_formula_clock_variables_v1"] = "".join(sorted(set(clock)))
        tree[RESTORE] = old.get(RESTORE) or old
        if tree.asset_data is not None:
            tree.asset_clear()
        return tree, created
    except Exception:
        _release_unused(created)
        raise


class XL_OT_compile_formula_field(bpy.types.Operator):
    bl_idname = "object.xl_compile_formula_field"
    bl_label = "编辑 XL 公式域表达式"
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: bpy.props.StringProperty(options={"HIDDEN"})
    expression: bpy.props.StringProperty(name="公式", default="0.5 + 0.5 * sin((id/count+d)*360*f)")
    subfields_attribute: bpy.props.StringProperty(name="子域权重属性", description="为空时 subfields 为零")
    uvw_attribute: bpy.props.StringProperty(
        name="克隆 UVW 属性", default=DEFAULT_UVW,
        description="读取三维向量属性作为 u、v、w，空名称或缺少属性时为零",
    )
    scale_attribute: bpy.props.StringProperty(
        name="克隆缩放属性", default=DEFAULT_SCALE,
        description="按 C4D XYZ 顺序读取有符号向量作为 sx、sy、sz，空名称或缺少属性时为零",
    )
    grid_axis: bpy.props.BoolProperty(
        name="按 C4D 网格实例读取缩放", default=False,
        description="仅对带有 Clone_Scale 的实例按 C4D 网格公式计算 sx、sy、sz。关闭时读取原有符号缩放，自定义属性不受影响",
    )
    caret_xor: bpy.props.BoolProperty(
        name="将 ^ 解释为位异或", default=True,
        description="新公式默认按位异或，幂运算可用 pow(a;b)。已编译公式保留原设置。",
    )
    reset: bpy.props.BoolProperty(name="恢复预置公式", default=False)

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and any(
            mod.type == "NODES" and _source_group(mod.node_group) for mod in obj.modifiers
        )

    def invoke(self, context, event):
        mod = _modifier(context, self.modifier_name)
        if mod is None:
            self.report({"ERROR"}, "请先选中要编辑的公式域修改器")
            return {"CANCELLED"}
        self.modifier_name = mod.name
        # The editor can remain open while the user changes object, replaces
        # a modifier, or recompiles its tree. Blender invalidates the captured
        # RNA wrapper on removal, even if the replacement reuses its UID.
        self._formula_dialog_target = (context.object, mod, mod.node_group)
        if self.reset:
            return self.execute(context)
        self.expression = mod.node_group.get(SOURCE, self.expression)
        self.subfields_attribute = mod.node_group.get(SUBFIELDS, "")
        self.uvw_attribute = mod.node_group.get(UVW, DEFAULT_UVW)
        self.scale_attribute = mod.node_group.get(SCALE, DEFAULT_SCALE)
        if not self.properties.is_property_set("grid_axis"):
            self.grid_axis = bool(mod.node_group.get(GRID_AXIS, False))
        if not self.properties.is_property_set("caret_xor"):
            self.caret_xor = _caret_xor_default(mod.node_group)
        return context.window_manager.invoke_props_dialog(self, width=500)

    def execute(self, context):
        pending = getattr(self, "_formula_dialog_target", None)
        if pending is None:
            mod = _modifier(context, self.modifier_name)
        else:
            owner, mod, original_tree = pending
            try:
                valid = (owner == context.object and mod.id_data == owner
                         and mod.node_group == original_tree
                         and owner.modifiers.get(mod.name) == mod
                         and _source_group(original_tree) is not None)
            except ReferenceError:
                valid = False
            if not valid:
                self.report({"WARNING"}, "公式编辑目标已改变，请重新打开编辑窗口")
                return {"CANCELLED"}
            self.modifier_name = mod.name
            del self._formula_dialog_target
        if mod is None:
            self.report({"ERROR"}, "请先选中要编辑的公式域修改器")
            return {"CANCELLED"}
        old = mod.node_group
        if self.reset:
            if old.get(RESTORE):
                mod.node_group = old[RESTORE]
                _retire_owned_formula_groups(old)
            return {"FINISHED"}
        caret_xor = self.caret_xor if self.properties.is_property_set("caret_xor") else _caret_xor_default(old)
        created = []
        try:
            tree, created = _compile_transaction(
                old, self.expression, self.subfields_attribute, self.uvw_attribute,
                self.scale_attribute, caret_xor,
                grid_axis=self.grid_axis if self.properties.is_property_set("grid_axis") else bool(old.get(GRID_AXIS, False)),
            )
            mod.node_group = tree
        except Exception as error:
            mod.node_group = old
            _release_unused(created)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        _retire_owned_formula_groups(old)
        return {"FINISHED"}


class XL_OT_compile_formula_group_node(bpy.types.Operator):
    """Compile the active Formula Group node without touching its host modifier."""
    bl_idname = "node.xl_compile_formula_group_node"
    bl_label = "编辑活动 XL 公式节点"
    bl_options = {"REGISTER", "UNDO"}

    node_name: bpy.props.StringProperty(options={"HIDDEN"})
    owner_tree_session: bpy.props.StringProperty(options={"HIDDEN"})
    expression: bpy.props.StringProperty(name="公式", default="0.5 + 0.5 * sin((id/count+d)*360*f)")
    subfields_attribute: bpy.props.StringProperty(name="子域权重属性", description="为空时 subfields 为零")
    uvw_attribute: bpy.props.StringProperty(
        name="克隆 UVW 属性", default=DEFAULT_UVW,
        description="读取三维向量属性作为 u、v、w，空名称或缺少属性时为零",
    )
    scale_attribute: bpy.props.StringProperty(
        name="克隆缩放属性", default=DEFAULT_SCALE,
        description="按 C4D XYZ 顺序读取有符号向量作为 sx、sy、sz，空名称或缺少属性时为零",
    )
    grid_axis: bpy.props.BoolProperty(
        name="按 C4D 网格实例读取缩放", default=False,
        description="仅对带有 Clone_Scale 的实例按 C4D 网格公式计算 sx、sy、sz。关闭时读取原有符号缩放，自定义属性不受影响",
    )
    caret_xor: bpy.props.BoolProperty(
        name="将 ^ 解释为位异或", default=True,
        description="新公式默认按位异或，幂运算可用 pow(a;b)。已编译公式保留原设置。",
    )
    reset: bpy.props.BoolProperty(name="恢复预置公式", default=False)

    @classmethod
    def poll(cls, context):
        return _formula_group_node(context) is not None

    def invoke(self, context, event):
        node = _formula_group_node(context, self.node_name)
        if node is None:
            self.report({"ERROR"}, "请在几何节点编辑器中选中 XL 公式域节点")
            return {"CANCELLED"}
        self.node_name = node.name
        self.owner_tree_session = str(node.id_data.session_uid)
        self._formula_dialog_node = (node, node.node_tree)
        if self.reset:
            return self.execute(context)
        tree = node.node_tree
        self.expression = tree.get(SOURCE, self.expression)
        self.subfields_attribute = tree.get(SUBFIELDS, "")
        self.uvw_attribute = tree.get(UVW, DEFAULT_UVW)
        self.scale_attribute = tree.get(SCALE, DEFAULT_SCALE)
        if not self.properties.is_property_set("grid_axis"):
            self.grid_axis = bool(tree.get(GRID_AXIS, False))
        if not self.properties.is_property_set("caret_xor"):
            self.caret_xor = _caret_xor_default(tree)
        return context.window_manager.invoke_props_dialog(self, width=500)

    def execute(self, context):
        pending = getattr(self, "_formula_dialog_node", None)
        if pending is None:
            node = _formula_group_node(context, self.node_name, self.owner_tree_session)
        else:
            original_node, original_tree = pending
            node = _formula_group_node(context, owner_tree_session=self.owner_tree_session)
            try:
                valid = (node is not None and original_node.id_data == node.id_data
                         and original_node == node and node.node_tree == original_tree)
            except ReferenceError:
                valid = False
            if not valid:
                self.report({"WARNING"}, "公式节点已改变，请重新打开编辑窗口")
                return {"CANCELLED"}
            self.node_name = node.name
            del self._formula_dialog_node
        if node is None:
            self.report({"ERROR"}, "请保持活动 XL 公式域节点被选中")
            return {"CANCELLED"}
        old = node.node_tree
        if self.reset:
            restore = old.get(RESTORE)
            if restore:
                state = _node_socket_state(node)
                try:
                    _replace_group_node_tree(node, restore, state, allow_missing=True)
                except Exception as error:
                    _restore_group_node_tree(node, old, state)
                    self.report({"ERROR"}, str(error))
                    return {"CANCELLED"}
                _retire_owned_formula_groups(old)
            return {"FINISHED"}
        caret_xor = self.caret_xor if self.properties.is_property_set("caret_xor") else _caret_xor_default(old)
        created = []
        state = _node_socket_state(node)
        try:
            tree, created = _compile_transaction(
                old, self.expression, self.subfields_attribute, self.uvw_attribute,
                self.scale_attribute, caret_xor,
                grid_axis=self.grid_axis if self.properties.is_property_set("grid_axis") else bool(old.get(GRID_AXIS, False)),
            )
            _replace_group_node_tree(node, tree, state)
        except Exception as error:
            _restore_group_node_tree(node, old, state)
            _release_unused(created)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        _retire_owned_formula_groups(old)
        return {"FINISHED"}


def formula_clock_hint(uses_t, uses_d, manual, linked, muted):
    if not uses_t and not uses_d:
        return ()
    if muted:
        return ("公式域已在视口停用",)
    if linked:
        lines = ["时间来源由连线决定"]
    elif manual is None:
        lines = ["请检查字段或动画设置"]
    elif manual is True:
        lines = ["时间取手动输入的秒数"]
    else:
        lines = ["时间取场景当前秒数"]
    if uses_d:
        lines.append("d = 秒数 × 时间倍率")
    elif uses_t:
        lines.append("t 不受时间倍率影响")
    return tuple(lines)

def _time_variables(expr):
    if isinstance(expr, tuple):
        return ''.join(_time_variables(term) for term in expr[1:])
    return expr if expr in ('t', 'd') else ''


def _draw_clock_hint(layout, *, modifier=None, node=None):
    from .operators.spline_cloner_presets import animation_control
    from .utils.modifier_inputs import modifier_input_entry

    tree = modifier.node_group if modifier is not None else node.node_tree
    used = tree.get("xl_formula_clock_variables_v1")
    if not used or not tree.get(SOURCE):
        return
    label = "默认公式兼容（手动时间候选）"
    port = tree.interface.items_tree.get(label)
    if not port or port.socket_type != 'NodeSocketBool':
        return
    linked = False
    if node is not None:
        target = node.inputs.get(label)
        if not target or not target.enabled or target.is_unavailable:
            return
        field = 'default_value'
        linked, muted = target.is_linked, node.mute
    else:
        target = modifier_input_entry(modifier, port.identifier)
        if target is None or not hasattr(target, "value"):
            return
        field = 'value'
        muted = not modifier.show_viewport
    manual = None
    if not (muted or linked) and (node is not None or getattr(target, "type", "VALUE") == "VALUE"):
        if not animation_control(target.id_data, {target.path_from_id(field): label}):
            manual = bool(getattr(target, field))
    for line in formula_clock_hint('t' in used, 'd' in used, manual, linked, muted):
        layout.label(text=line, icon='INFO')


def _draw_layermask_status(layout, *, modifier=None, node=None):
    """Report user-set controls only. Attribute presence varies by input geometry."""
    from .formula_spatial_compat import LAYERMASK_FLAG
    from .utils.modifier_inputs import get_modifier_input, modifier_input_entry

    tree = modifier.node_group if modifier is not None else node.node_tree
    ports = tree.interface.items_tree
    if ports.get(LAYERMASK_FLAG) is None:
        return
    dynamic = object()

    def setting(name):
        item = ports.get(name)
        if item is None:
            return dynamic
        if node is not None:
            socket = node.inputs.get(name)
            if socket is None or socket.is_linked:
                return dynamic
            return getattr(socket, "default_value", dynamic)
        entry = modifier_input_entry(modifier, item.identifier)
        if entry is not None:
            return entry.value if getattr(entry, "type", "VALUE") == "VALUE" else dynamic
        if modifier.get(item.identifier + "_use_attribute", False):
            return dynamic
        return get_modifier_input(modifier, item.identifier, getattr(item, "default_value", dynamic))

    requested = setting(LAYERMASK_FLAG)
    if requested is not dynamic and not requested:
        return
    if not tree.get(SOURCE):
        layout.label(text="先编辑并编译公式，再使用图层蒙版", icon="INFO")
        return
    # These values match the compiled expression layer. Opacity remains
    # adjustable and clamp toggles do not disable LayerMask.
    inner = ports.get("内部衰减")
    checks = (("图层混合模式", "Clip"), ("模式", "None"), ("最小值", 0.0),
              ("最大值", 100.0), ("乘数", 100.0),
              ("内部衰减", getattr(inner, "default_value", dynamic)), ("柔和衰减", False),
              ("反转", False), ("反转公式", False))
    unknown = [LAYERMASK_FLAG] if requested is dynamic else []
    blocked = []
    for name, expected in checks:
        value = setting(name)
        if value is dynamic or (isinstance(expected, str) and not isinstance(value, str)):
            unknown.append(name)
        elif value != expected:
            blocked.append((name, expected))
    if blocked:
        layout.label(text="当前按普通图层混合；启用蒙版需调整", icon="INFO")
        for name, expected in blocked:
            label = "关闭" if expected is False else str(expected)
            layout.label(text=name + " → " + label)
    elif unknown:
        layout.label(text="蒙版取决于连接或字段：" + "、".join(unknown), icon="INFO")
    else:
        layout.label(text="有真实前层权重时使用图层蒙版", icon="INFO")


class XL_PT_formula_expression(bpy.types.Panel):
    bl_label = "XL 公式表达式"
    bl_idname = "XL_PT_formula_expression"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "modifier"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return XL_OT_compile_formula_field.poll(context)

    def draw(self, context):
        for mod in context.object.modifiers:
            if mod.type != "NODES" or _source_group(mod.node_group) is None:
                continue
            row = self.layout.row(align=True)
            button = row.operator(XL_OT_compile_formula_field.bl_idname, text=mod.name + " · 编辑公式")
            button.modifier_name = mod.name
            if mod.node_group.get(RESTORE):
                button = row.operator(XL_OT_compile_formula_field.bl_idname, text="恢复预置")
                button.modifier_name = mod.name
                button.reset = True
            _draw_clock_hint(self.layout, modifier=mod)
            _draw_layermask_status(self.layout, modifier=mod)


class XL_PT_formula_expression_node(bpy.types.Panel):
    """Small, conditional Node Editor entry for the active Formula Group node."""
    bl_label = "XL 公式表达式"
    bl_idname = "XL_PT_formula_expression_node"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "XL C4D"

    @classmethod
    def poll(cls, context):
        return _formula_group_node(context) is not None

    def draw(self, context):
        node = _formula_group_node(context)
        assert node is not None
        row = self.layout.row(align=True)
        button = row.operator(XL_OT_compile_formula_group_node.bl_idname, text="编辑活动节点")
        button.node_name = node.name
        if node.node_tree.get(RESTORE):
            button = row.operator(XL_OT_compile_formula_group_node.bl_idname, text="恢复预置")
            button.node_name = node.name
            button.reset = True
        _draw_clock_hint(self.layout, node=node)
        _draw_layermask_status(self.layout, node=node)

def register():
    bpy.utils.register_class(XL_OT_compile_formula_field)
    try:
        bpy.utils.register_class(XL_PT_formula_expression)
        bpy.utils.register_class(XL_OT_compile_formula_group_node)
        bpy.utils.register_class(XL_PT_formula_expression_node)
    except Exception:
        for cls in (XL_PT_formula_expression_node, XL_OT_compile_formula_group_node,
                    XL_PT_formula_expression, XL_OT_compile_formula_field):
            if getattr(cls, "is_registered", False):
                bpy.utils.unregister_class(cls)
        raise

def unregister():
    for cls in (XL_PT_formula_expression_node, XL_OT_compile_formula_group_node,
                XL_PT_formula_expression, XL_OT_compile_formula_field):
        if getattr(cls, "is_registered", False):
            bpy.utils.unregister_class(cls)

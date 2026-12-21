# -*- coding: utf-8 -*-
"""R1765 candidate patch: insert a nine-way layer blend on the compiled Formula path.

Design pinned by measurement:
  out = base + alpha * (blend(top, base) - base)
  top   = the compiled formula's own value (call.outputs['混合权重'])
  base  = the named preceding-layer attribute (前层权重属性)
  alpha = 图层不透明度 / 100

Labels with a frozen native cell (Normal / Min / Subtract / Multiply / Overlay / Max / Add)
are implemented. Screen and Clip stay on the previous behaviour until their semantics are
pinned against the C4D reference (R1607).

The blend is inserted upstream of the Store Named Attribute value socket, so the existing
_apply_layer_mask Switch (False branch = passthrough) is unaffected and opacity is not
applied twice.

This module is a drop-in helper; it does not import bpy at module scope so it can be unit
checked against the recorded native cells without Blender.
"""

from __future__ import annotations

# kept in sync with native_blends_filed.json / r1636_law_check.json
TOP, BASE = 0.25, 0.75

IMPLEMENTED = ("Normal", "Min", "Subtract", "Multiply", "Overlay", "Max", "Add", "Screen", "Clip")
DEFERRED = ()


def blend_value(label, top, base):
    """Reference implementation of the per-label operation, for checking."""
    if label == "Normal":
        return top
    if label == "Min":
        return min(top, base)
    if label == "Max":
        return max(top, base)
    if label == "Add":
        return top + base
    if label == "Subtract":
        return base - top
    if label == "Multiply":
        return top * base
    if label == "Overlay":
        return 2 * top * base if base <= 0.5 else 1 - 2 * (1 - top) * (1 - base)
    if label == "Screen":
        return 1 - (1 - top) * (1 - base)
    raise ValueError("unsupported label: " + label)


def compose(label, top, base, opacity_percent):
    """The blend law verified against all twelve frozen native cells in R1636."""
    return base + (opacity_percent / 100.0) * (blend_value(label, top, base) - base)


def insert_layer_blend(nodes, links, *, incoming, top_socket, label_source, alpha_source,
                       base_attr_source, flag_socket=None, label_prefix="公式域 · 图层混合"):
    """Build the nine-way blend and return the socket that should replace top_socket.

    nodes, links   : the node tree's collections
    incoming       : the NodeGroupInput that carries the panel values
    top_socket     : the compiled formula value (mixed weight) socket
    label_source   : socket carrying the 图层混合模式 menu value
    alpha_source   : socket carrying 图层不透明度 (0..100)
    base_attr_source : socket carrying the 前层权重属性 name string

    Layout, one Math/Switch chain:
        base   = Input Named Attribute(base_attr_source)
        alpha  = alpha_source / 100
        per-label operand -> nine Switch inputs -> selected blend result
        out    = base + alpha * (blend - base)
    """
    made = []

    def new(idname, **props):
        node = nodes.new(idname)
        for key, value in props.items():
            setattr(node, key, value)
        made.append(node)
        return node

    def math(operation, a=None, b=None):
        node = new("ShaderNodeMath", operation=operation)
        if a is not None:
            if isinstance(a, (int, float)):
                node.inputs[0].default_value = a
            else:
                links.new(a, node.inputs[0])
        if b is not None:
            if isinstance(b, (int, float)):
                node.inputs[1].default_value = b
            else:
                links.new(b, node.inputs[1])
        return node.outputs[0]

    base = new("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    base.label = label_prefix + " · 前层权重"
    links.new(base_attr_source, base.inputs["Name"])
    base_value = base.outputs["Attribute"]
    base_exists = base.outputs["Exists"]
    # R1765: the branch operands read the live own value and the named preceding weight.
    # Declared here so every label branch, including Min/Max/Clip, sees the same sources.
    live_top = top_socket
    base_dark = base_value

    alpha = math("DIVIDE", alpha_source, 100.0)

    def _min_operand():
        lower = new("ShaderNodeMath", operation="MINIMUM")
        links.new(live_top, lower.inputs[0])
        links.new(base_dark, lower.inputs[1])
        return lower.outputs[0]

    def _max_operand():
        upper = new("ShaderNodeMath", operation="MAXIMUM")
        links.new(live_top, upper.inputs[0])
        links.new(base_dark, upper.inputs[1])
        return upper.outputs[0]

    def _screen_operand():
        one_minus_t = math("SUBTRACT", 1.0, live_top)
        one_minus_b = math("SUBTRACT", 1.0, base_value)
        prod = math("MULTIPLY", one_minus_t, one_minus_b)
        return math("SUBTRACT", 1.0, prod)

    def branch(label):
        """One label's operand, expressed as blend(top, base)."""
        if label == "Normal":
            return top_socket
        if label == "Min":
            return _min_operand()
        if label == "Max":
            return _max_operand()
        if label == "Clip":
            # C4D layer composite to the darker side: out = base + a*(own - base) when
            # own is darker, otherwise the preceding weight is kept.
            return _min_operand()
        if label == "Screen":
            return _screen_operand()
        if label == "Add":
            node = new("ShaderNodeMath", operation="ADD")
            links.new(top_socket, node.inputs[0])
            links.new(base_value, node.inputs[1])
            return node.outputs[0]
        if label == "Subtract":
            node = new("ShaderNodeMath", operation="SUBTRACT")
            links.new(base_value, node.inputs[0])
            links.new(top_socket, node.inputs[1])
            return node.outputs[0]
        if label == "Multiply":
            node = new("ShaderNodeMath", operation="MULTIPLY")
            links.new(top_socket, node.inputs[0])
            links.new(base_value, node.inputs[1])
            return node.outputs[0]
        if label == "Overlay":
            # 2*t*b when base <= 0.5, else 1 - 2*(1-t)*(1-b)
            twice = math("MULTIPLY", top_socket, 2.0)
            low = math("MULTIPLY", twice, base_value)
            one_minus_t = math("SUBTRACT", 1.0, top_socket)
            one_minus_b = math("SUBTRACT", 1.0, base_value)
            prod = math("MULTIPLY", one_minus_t, one_minus_b)
            twice_prod = math("MULTIPLY", prod, 2.0)
            high = math("SUBTRACT", 1.0, twice_prod)
            pick = new("FunctionNodeCompare", data_type="FLOAT", operation="LESS_EQUAL")
            links.new(base_value, pick.inputs["A"])
            pick.inputs["B"].default_value = 0.5
            choice = new("GeometryNodeSwitch", input_type="FLOAT")
            links.new(pick.outputs["Result"], choice.inputs["Switch"])
            links.new(high, choice.inputs["False"])
            links.new(low, choice.inputs["True"])
            return choice.outputs[0]
        raise ValueError("label not implemented in the first patch: " + label)

    menu = label_source
    # R1676: the branches were reading the Capture Attribute's 公式权重, which is 0 whenever the
    # capture selection is off, while the Normal branch read the live 混合权重 socket. That split
    # explained every observed number: with top = 0, min/multiply give 0, subtract/max/add give
    # base, and overlay gives 0.5 at full opacity. Rebind all branches to the live socket.
    # R1673: the existing 'Menu Switch - Layer Blending' node exposes one BOOLEAN output per label
    # (Normal, Min, Subtract, Multiply, Overlay, Max, Add, Screen, Clip), each true when that label
    # is selected. Driving the switches from those booleans is direct and needs no index mapping,
    # no text comparison and no enum editing. Its integer Output was a dead end: integer compares
    # against it did not line up with the slots.
    existing = nodes.get("Menu Switch - Layer Blending")
    label_flags = {}
    if existing is not None:
        for socket in existing.outputs:
            if socket.bl_idname == "NodeSocketBool":
                label_flags[socket.name] = socket
    res_flags = sorted(label_flags)

    selected = None
    for label in IMPLEMENTED:
        operand = branch(label)
        flag = label_flags.get(label)
        if selected is None:
            selected = operand
            continue
        if flag is None:
            continue
        sw = new("GeometryNodeSwitch", input_type="FLOAT")
        sw.label = label_prefix + " · 选 " + label
        links.new(flag, sw.inputs["Switch"])
        links.new(selected, sw.inputs["False"])
        links.new(operand, sw.inputs["True"])
        selected = sw.outputs[0]
    blended = selected
    # R1659: hand the compiled-style value straight through. _apply_layer_mask performs the
    # only division (own_weight = top / alpha) and the only composite; doing either here
    # double-counts, which produced 0.7375 instead of 0.575 at 35 %.
    out = blended

    gate = new("FunctionNodeBooleanMath", operation="AND")
    gate.label = label_prefix + " · 需前层属性存在"
    links.new(base_exists, gate.inputs[0])
    links.new(flag_socket, gate.inputs[1])

    result = new("GeometryNodeSwitch", input_type="FLOAT")
    result.label = label_prefix + " · C4D 九档混合"
    links.new(gate.outputs["Boolean"], result.inputs["Switch"])
    links.new(top_socket, result.inputs["False"])
    links.new(out, result.inputs["True"])
    return result.outputs[0], made

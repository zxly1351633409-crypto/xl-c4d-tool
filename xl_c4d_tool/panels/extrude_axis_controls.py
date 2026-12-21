"""Properties for the current extrusion only. The ordinary group socket remains available."""
KEY = "仅用轴向分段"
CUTS = "轮廓细分"


def modifier_axis_priority(layout, mod):
    from ..utils.modifier_inputs import modifier_input_entry
    group = mod.node_group
    if not group or not group.get("xl_axis_priority"):
        return
    cut = modifier_input_entry(mod, "Socket_9")
    choice = modifier_input_entry(mod, "Socket_33")
    if cut is None or choice is None or getattr(choice, "use_attribute", False):
        return
    steps = modifier_input_entry(mod, "Socket_22")
    single = group.get("xl_axial_single_cap") and steps is not None and steps.value == 1
    if not single and not getattr(cut, "use_attribute", False) and cut.value == 0 and not choice.value:
        return
    layout.prop(choice, "value", text=KEY)


def node_axis_priority(layout, context):
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or not tree.is_editable:
        return False
    node = tree.nodes.active
    if not node or not node.select or node.mute or node.bl_idname != "GeometryNodeGroup":
        return False
    group = node.node_tree
    if not group or not group.get("xl_axis_priority") or group.name.split(".", 1)[0] != "XL_挤压":
        return False
    cut = node.inputs.get(CUTS)
    choice = node.inputs.get(KEY)
    if not choice or not cut or choice.identifier != "Socket_33" or cut.identifier != "Socket_9":
        return False
    steps = node.inputs.get("轴向分段")
    single = group.get("xl_axial_single_cap") and steps and (steps.is_linked or steps.default_value == 1)
    if choice.is_linked:
        layout.label(text="仅用轴向分段由连线控制", icon="LINKED")
    elif single or cut.is_linked or cut.default_value or choice.default_value:
        layout.prop(choice, "default_value", text=KEY)
    else:
        return False
    return True

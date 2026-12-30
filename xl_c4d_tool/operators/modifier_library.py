"""将 C4D 节点组作为几何节点修改器赋予所选对象。"""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from mathutils import Vector

from ..handlers.boolean_display import TARGET_PREFIXES, update_boolean_operand_display
from ..utils.modifier_library import ensure_node_group
from ..scatter_flow import resolve as resolve_for_creation
from ..utils.modifier_inputs import set_modifier_input


SUPPORTED_OBJECT_TYPES = {"MESH", "CURVE", "FONT", "SURFACE", "POINTCLOUD", "VOLUME"}
DEFAULT_SINGLE_OBJECT_SYMMETRY_OFFSET = 1.0


def xz_profile_supported(obj, transform=None):
    if obj.type != 'CURVE' or len(obj.data.splines) != 1:
        return False
    spline = obj.data.splines[0]
    if spline.type != 'POLY' or not spline.use_cyclic_u or len(spline.points) < 3:
        return False
    points = [p.co.xyz[:] for p in spline.points]
    if transform is not None:
        points = [(transform @ Vector(p))[:] for p in points]
    if not all(abs(y) < 1.e-6 for x, y, z in points):
        return False
    return _profile_ccw([(x, z) for x, _, z in points], 1.e-10) is not None


def _initialize_xz_extrude_uv(obj, modifier, group):
    """Use the split cap mesh for a new convex XZ profile. Keep old stacks and other planes untouched."""
    if len(obj.modifiers) != 1 or not xz_profile_supported(obj):
        return
    item, = (p for p in group.interface.items_tree if p.item_type == 'SOCKET'
             and p.in_out == 'INPUT' and p.name == '实验分离封盖和UV')
    set_modifier_input(modifier, item.identifier, True)


def _fresh_nested_extrude(obj, modifier, group):
    """Opt new, flat, strictly nested POLY pairs into authored coordinates and cap UVs."""
    if obj.type != 'CURVE' or len(obj.modifiers) != 1 or len(obj.data.splines) != 2:
        return
    axis = nested_profile_axis(obj)
    if axis is not None:
        _apply_nested_extrude(modifier, group, axis)


def _profile_cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _profile_ccw(points, tolerance):
    from math import isfinite
    if len(points) < 3:
        return None
    # Starting at the leftmost point bounds the polar sweep to a half turn.
    # A consistent local turn alone would also accept self-crossing stars.
    if any(not (isfinite(p[0]) and isfinite(p[1])) for p in points):
        return None
    start = min(range(len(points)), key=lambda i: (points[i][0], points[i][1]))
    p = points[start:] + points[:start]
    if _profile_cross(p[-1], p[0], p[1]) < 0:
        p = [p[0]] + p[:0:-1]
    if any(_profile_cross(p[i-2], p[i-1], p[i]) <= tolerance for i in range(len(p))):
        return None
    if any(_profile_cross(p[0], p[i-1], p[i]) <= tolerance for i in range(2, len(p))):
        return None
    return p


def _strict_nested_polys(outer, inner):
    """Check two cyclic convex profiles in linear time, in their projected plane."""
    shell, hole = _profile_ccw(outer, 1.e-9), _profile_ccw(inner, 1.e-9)
    if not shell or not hole:
        return False
    # The minimum signed distance to each successive shell edge occurs
    # at a monotonically advancing support vertex of the convex hole.
    j = min(range(len(hole)), key=lambda i: _profile_cross(shell[0], shell[1], hole[i]))
    last = j + len(hole)
    for i, a in enumerate(shell):
        b = shell[(i + 1) % len(shell)]
        gap = _profile_cross(a, b, hole[j % len(hole)])
        while j < last:
            forward = _profile_cross(a, b, hole[(j + 1) % len(hole)])
            if forward > gap:
                break
            j += 1
            gap = forward
        if gap <= 1.e-9:
            return False
    return True


def _simple_concave_pair(outer, inner):
    """Bound the extra work in panel draws. Preserve the convex fast path."""
    from math import isfinite, hypot
    if min(len(outer), len(inner)) < 5 or len(outer) + len(inner) > 64:
        return False
    if any(not all(isfinite(x) for x in p) for r in (outer, inner) for p in r):
        return False
    shell, hole = [[(p[0], p[1]) for p in r] for r in (outer, inner)]
    eps = max(1.e-6, max(abs(x) for r in (shell, hole) for p in r for x in p) * 1.e-6)

    def apart(a, b, c, d):
        def separated(p, q, r, s):
            gap = eps * hypot(q[0]-p[0], q[1]-p[1])
            u, v = _profile_cross(p, q, r), _profile_cross(p, q, s)
            return min(u, v) > gap or max(u, v) < -gap
        # Include the coordinate axes for disjoint collinear edges.
        return (any(max(a[i], b[i]) + eps < min(c[i], d[i]) or
                    max(c[i], d[i]) + eps < min(a[i], b[i]) for i in (0, 1))
                or separated(a, b, c, d) or separated(c, d, a, b))

    def edges(r):
        return list(zip(r, r[1:] + r[:1]))

    for ring in (shell, hole):
        lines = edges(ring)
        turns = []
        for i, (a, b) in enumerate(lines):
            c = ring[i-1]
            cross = _profile_cross(c, a, b)
            scale = max(hypot(b[0]-a[0], b[1]-a[1]), hypot(c[0]-a[0], c[1]-a[1]))
            if abs(cross) <= max(1.e-9, eps * scale):
                return False
            turns.append(cross)
            for j in range(i + 2, len(lines)):
                if i == 0 and j == len(lines) - 1:
                    continue
                if not apart(a, b, *lines[j]):
                    return False
        if ring is shell and not min(turns) < 0 < max(turns):
            return False
    if any(not apart(a, b, c, d) for a, b in edges(shell) for c, d in edges(hole)):
        return False
    # Both loops are simple and do not intersect. One witness suffices.
    x, y = hole[0]
    inside = False
    for a, b in edges(shell):
        if (a[1] > y) != (b[1] > y):
            if x < a[0] + (b[0]-a[0]) * (y-a[1]) / (b[1]-a[1]):
                inside = not inside
    return inside


def nested_profile_axis(obj, transform=None):
    from mathutils import Vector
    splines = obj.data.splines
    if any(s.type != 'POLY' or not s.use_cyclic_u or len(s.points) < 5 for s in splines):
        return
    if len(splines) != 2:
        return
    rings = [[p.co.xyz[:] for p in s.points] for s in splines]
    if transform is not None:
        # Translation cannot affect the plane normal or containment.
        rings = [[(transform @ Vector(pt))[:] for pt in ring] for ring in rings]
    # The fresh modifier has no previously chosen axis. Use the normal of a
    # single common plane, including profiles translated away from the origin.
    coords = list(zip(*(p for ring in rings for p in ring)))
    flat = [i for i, axis_values in enumerate(coords) if max(axis_values)-min(axis_values) < 1.e-6]
    if len(flat) != 1:
        return
    axis = flat[0]
    if axis != 2:
        rings = [[(-p[2], p[1]) if axis == 0 else (p[0], -p[2]) for p in ring] for ring in rings]
    if not _strict_nested_polys(*rings) and not _simple_concave_pair(*rings):
        return
    return axis


_NESTED_FLAGS = ('保持输入轮廓坐标', '实验分离封盖和UV', '双环非三角封盖 UV', '双环负向三角面 UV')


def nested_modifier_target(modifier, single=False):
    """Only an unmodified source profile can establish the contour plane."""
    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry
    from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision
    from .spline_cloner_presets import animation_control
    ob = modifier.id_data
    if (ob.type != 'CURVE' or not ob.is_editable or ob.data.shape_keys
            or not ob.modifiers or ob.modifiers[0] != modifier or modifier.type != 'NODES'):
        return
    group = modifier.node_group
    if not group or group.name.split('.', 1)[0] != "XL_挤压" or " [" in group.name:
        return
    if not group.get(GROUP_REVISION_KEY) or group.get(GROUP_REVISION_KEY) != expected_group_revision("XL_挤压"):
        return
    ids = {s.name: s.identifier for s in group.interface.items_tree
           if s.item_type == 'SOCKET' and s.in_out == 'INPUT'}
    changing = {}
    paths = {}
    from .quad_profile import QUAD_FLAGS, QUAD_CHECK, quad_axis, quad_controls
    quad = not single and len(ob.data.splines)==2 and all(len(s.points)==4 for s in ob.data.splines)
    flags = ('实验分离封盖和UV',) if single else QUAD_FLAGS if quad else _NESTED_FLAGS
    checks = QUAD_CHECK if quad else ()
    for k in (*flags, '挤出方向', *checks):
        if k not in ids:
            return
        entry = modifier_input_entry(modifier, ids[k])
        if entry is None or entry.is_property_readonly('value') or getattr(entry, "use_attribute", False):
            return
        paths[entry.path_from_id('value')] = k
        paths[modifier.path_from_id() + '["' + bpy.utils.escape_identifier(ids[k]) + '"]'] = k
        if k in flags and not entry.value:
            changing[ids[k]] = entry.value
    if not changing or animation_control(ob, paths):
        return
    if quad:
        if not quad_controls(lambda k: get_modifier_input(modifier, ids[k])):
            return
        axis = quad_axis(ob)
    else:
        axis = (2 if xz_profile_supported(ob) else None) if single else nested_profile_axis(ob)
    if axis is None:
        return
    expected = ("X轴", "Y轴", "Z轴")[axis]
    return changing, expected, get_modifier_input(modifier, ids['挤出方向']) == expected


class OBJECT_OT_xl_nested_extrude(bpy.types.Operator):
    bl_idname = "object.xl_nested_extrude"
    quad: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bl_label = "挤压封盖与 UV"
    single: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bl_description = "启用分离封盖和 UV。双四边轮廓保持坐标并启用等比封盖 UV，其他双环启用双环贴图。保留方向、距离、分段、端盖及三角填充选择"
    bl_options = {'REGISTER', 'UNDO'}
    owner_name: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    modifier_name: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        from ..utils.modifier_inputs import get_modifier_input
        ob = context.active_object
        if not ob or ob.name != self.owner_name:
            return {'CANCELLED'}
        mod = ob.modifiers.get(self.modifier_name)
        target = nested_modifier_target(mod, self.single) if mod else None
        if not target or not target[2]:
            return {'CANCELLED'}
        if self.quad != (not self.single and all(len(s.points)==4 for s in ob.data.splines)):
            return {'CANCELLED'}
        previous = target[0]
        try:
            for key in previous:
                set_modifier_input(mod, key, True)
            if not all(get_modifier_input(mod, key) for key in previous):
                raise ValueError("部分封盖选项未生效")
        except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
            for key, value in previous.items():
                set_modifier_input(mod, key, value)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def _apply_nested_extrude(modifier, group, axis):
    if axis != 2:
        direction, = (p for p in group.interface.items_tree if p.item_type == "SOCKET"
                      and p.in_out == "INPUT" and p.name == "挤出方向")
        set_modifier_input(modifier, direction.identifier, ("X轴", "Y轴")[axis])
    ports = {p.name: p.identifier for p in group.interface.items_tree
             if p.item_type == 'SOCKET' and p.in_out == 'INPUT' and p.socket_type == 'NodeSocketBool'}
    for key in _NESTED_FLAGS:
        set_modifier_input(modifier, ports[key], True)


def _loft_from_scale_field(obj):
    """A named curve field alone preserves the input sections of a fresh Loft."""
    if obj.type != "CURVE" or len(obj.modifiers) != 2 or not obj.data.splines:
        return False
    previous = obj.modifiers[0]
    if previous.type != "NODES" or not previous.show_viewport or not previous.show_render:
        return False
    tree = previous.node_group
    if not tree or tree.animation_data:
        return False
    outputs = [n for n in tree.nodes if n.type == "GROUP_OUTPUT" and n.is_active_output]
    if len(outputs) != 1:
        return False

    def upstream(node):
        target = next((p for p in node.inputs if p.type == "GEOMETRY"), None)
        if target is None or len(target.links) != 1:
            return None
        link = target.links[0]
        if not link.is_valid or link.is_muted or link.from_node.mute:
            return None
        return link.from_node

    store = upstream(outputs[0])
    if not store or store.bl_idname != "GeometryNodeStoreNamedAttribute":
        return False
    if store.data_type != "FLOAT" or store.domain != "CURVE":
        return False
    name = store.inputs.get("Name")
    if name is None or name.is_linked or name.default_value != "xl_loft_profile_scale":
        return False
    source = upstream(store)
    return bool(source and source.type == "GROUP_INPUT")


def _loft_from_realized_profiles(obj):
    """Recognize a curve-only source without evaluating or editing the stack."""
    if obj.type != "MESH" or obj.data.vertices or len(obj.modifiers) != 2:
        return False
    previous = obj.modifiers[0]
    if previous.type != "NODES" or not previous.show_viewport or not previous.show_render:
        return False
    tree = previous.node_group
    if not tree or tree.animation_data:
        return False
    outputs = [n for n in tree.nodes if n.type == "GROUP_OUTPUT" and n.is_active_output]
    if len(outputs) != 1:
        return False

    def source(socket, kind):
        if socket is None or len(socket.links) != 1:
            return None
        link = socket.links[0]
        node = link.from_node
        if not link.is_valid or link.is_muted or node.mute or node.bl_idname != kind:
            return None
        return node

    geometry = next((p for p in outputs[0].inputs if p.type == "GEOMETRY"), None)
    realize = source(geometry, "GeometryNodeRealizeInstances")
    if not realize:
        return False
    for name in ("Selection", "Realize All"):
        value = realize.inputs.get(name)
        if value is None or value.is_linked or not value.default_value:
            return False
    info = source(realize.inputs.get("Geometry"), "GeometryNodeCollectionInfo")
    if not info or info.transform_space != "RELATIVE" or any(p.is_linked for p in info.inputs):
        return False
    binding = info.inputs.get("Collection")
    collection = binding.default_value if binding else None
    if not collection:
        return False
    count = 0
    for profile in collection.all_objects:
        if profile.type != "CURVE" or profile.modifiers or not profile.data.splines:
            return False
        for spline in profile.data.splines:
            if not spline.use_cyclic_u:
                return False
            count += 1
    return count in (2, 3, 4)


def _initialize_modifier_defaults(modifier, group):
    """Write interface defaults explicitly after assigning a 5.2 node group.

    Menu inputs are dynamic RNA properties in Blender 5.2.  Relying only on
    ``modifier.node_group = group`` can retain an enum's active item instead
    of the public interface default, especially after a group migration.
    """
    for item in group.interface.items_tree:
        if (
            getattr(item, "item_type", None) != "SOCKET"
            or item.in_out != "INPUT"
            or item.socket_type == "NodeSocketGeometry"
            or not hasattr(item, "default_value")
        ):
            continue
        value = item.default_value
        if value is None:
            continue
        if hasattr(value, "copy") and not isinstance(value, bpy.types.ID):
            value = value.copy()
        set_modifier_input(modifier, item.identifier, value)


def _initialize_displace_uv(modifier, group, obj):
    """Use the actual active UV for a newly created image displacer.

    Existing modifiers are never rewritten.  Without UV, the node group's
    Named Attribute Exists guard continues to select position coordinates.
    """
    if not group.name.startswith("XL_置换") or obj.type != "MESH":
        return
    subdivision = _interface_input(group, "细分级别")
    if (subdivision is not None and len(obj.data.polygons) <= 64
            and len(obj.data.vertices) <= 128):
        set_modifier_input(modifier, subdivision.identifier, 4)
    active_uv = obj.data.uv_layers.active
    item = _interface_input(group, "UV 名称")
    if active_uv is not None and item is not None:
        set_modifier_input(modifier, item.identifier, active_uv.name)


def _spline_constraint_source(group):
    """Return the interface item that receives the constraint guide.

    The 20261203 rewrite feeds Socket_1 (NodeSocketObject) into Object Info and
    reads it as the guide.  An object socket cannot carry a meaningful default,
    so the interface defaults leave it empty and the public entry has to bind
    it; an unbound guide sends every vertex through the zero-span gate unchanged.
    """
    return next(
        (
            item for item in group.interface.items_tree
            if getattr(item, "item_type", None) == "SOCKET"
            and item.in_out == "INPUT"
            and item.identifier == "Socket_1"
        ),
        None,
    )


def _guide_shape_error(guide):
    """Do not detach a valid binding when an unfinished guide is selected."""
    if guide is None:
        return None
    tracks = getattr(getattr(guide, "data", None), "splines", None)
    if not tracks:
        from ..utils.modifier_library import evaluated_guide_valid
        if evaluated_guide_valid(guide, every=True):
            return None
        return "所选导轨没有样条，已保留原绑定"
    for track in tracks:
        points = track.bezier_points if track.type == "BEZIER" else track.points
        if len(points) < 2:
            return "导轨的每段样条至少需要两个控制点，已保留原绑定"
    return None


def _pick_spline_guide(selected, active, target):
    """Pick the guide curve C4D asks for from the current selection.

    C4D takes the deformed object and the guide spline as two separate objects
    and the panel entry receives both through the selection.  Only curves can
    be a guide, and the target itself never becomes its own guide.
    """
    candidates = [
        obj for obj in selected
        if obj.type == "CURVE" and obj != target
    ]
    _spline_bind_trace = (
        f"selected={len(selected)} curve_candidates={len(candidates)}"
    )
    if not candidates:
        _record_bind_trace(target, _spline_bind_trace)
        return None
    candidates.sort(key=lambda obj: (obj != active, obj.name))
    _record_bind_trace(target, _spline_bind_trace + f" picked={candidates[0].name}")
    return candidates[0]


def _spline_constraint_targets(selected, active):
    """Separate deformation targets from the guide selection.

    In mixed selections the selected curves are guides. For a curve-to-curve
    constraint the active curve is the owner and the other curves are guides.
    With no selected active object, one deterministic owner prevents the
    selected curves from becoming mutual dependencies. A lone selected curve
    can still receive an unbound modifier.
    """
    noncurves = [obj for obj in selected if obj.type != "CURVE"]
    if noncurves:
        return noncurves
    if len(selected) > 1:
        return [active if active in selected else min(selected, key=lambda obj: obj.name)]
    return list(selected)


def _bound_object(modifier, identifier):
    entry = getattr(modifier.properties.inputs, identifier, None)
    if entry is None:
        return None
    return getattr(entry, "value", None)


def _record_bind_trace(target, message):
    """Keep one diagnostic line per target object under a custom property.

    The property is only attached to an object this run is already editing, so
    it never lands on user scenes; it makes the selection path observable when
    the panel entry runs headless.
    """
    try:
        target["xl_spline_bind_trace"] = message
    except (AttributeError, TypeError, RuntimeError):
        pass


def _retire_superseded_modifiers(obj, group, keep):
    """Disable older modifiers of the same group that this run replaces.

    ``ensure_node_group`` renames a stale root to ``XL_... [旧版备份]`` and
    appends the current revision, so an object that already carried the older
    modifier ends up evaluating both.  Two live copies of one constraint is not
    a stack the user can reason about, and the older one was only ever kept as
    a fallback.  Their settings stay untouched; only evaluation is switched off
    and the backup remains one click away.
    """
    group_revision = group.get("xl_c4d_tool_asset_revision")
    stem = group.name.split(" [")[0]
    retired = []
    for other in obj.modifiers:
        if other is keep or other.type != "NODES":
            continue
        other_group = getattr(other, "node_group", None)
        if other_group is None:
            continue
        if other_group.name.split(" [")[0] != stem:
            continue
        if other_group is group:
            continue
        other_revision = other_group.get("xl_c4d_tool_asset_revision")
        if group_revision is not None and other_revision == group_revision:
            continue
        if not (other.show_viewport or other.show_render):
            continue
        other.show_viewport = False
        other.show_render = False
        retired.append(other.name)
    return retired


def _inherited_input_value(source_modifier, identifier):
    """Read one interface value off an older copy of the same group."""
    props = getattr(source_modifier, "properties", None)
    entry = None
    if props is not None and hasattr(props, "inputs"):
        entry = getattr(props.inputs, identifier, None)
    try:
        if entry is not None and hasattr(entry, "value"):
            return True, entry.value
        return True, source_modifier.get(identifier)
    except (TypeError, AttributeError, RuntimeError):
        return False, None


def _is_known_wrapped_lathe(group):
    return (
        group.name == "XL_旋转 · 开放轮廓候选"
        and group.get("xl_c4d_tool_asset_revision") == "20261105-lathe-p2-203-res32to64-candidate-v1"
    )


_WRAPPED_LATHE_VERIFIED_INPUTS = {
    "角度", "分辨率", "起点封盖", "终点封盖", "平滑着色", "高级参数",
    "平滑角度", "半径偏移", "高度偏移", "三角填充", "有限轮廓旋转候选",
}


def _lathe_amendment_anchor(obj, group, modifier):
    """Latest enabled superseded rotation, never a same-revision sibling."""
    stem = group.name.split(" [")[0]
    revision = group.get("xl_c4d_tool_asset_revision")
    if not revision:
        return None
    for existing in reversed(list(obj.modifiers)):
        if existing is modifier or existing.type != "NODES":
            continue
        previous_group = existing.node_group
        if (previous_group is None or previous_group is group
            or (previous_group.name.split(" [")[0] != stem and not _is_known_wrapped_lathe(previous_group))
            or previous_group.get("xl_c4d_tool_asset_revision") == revision):
            continue
        if existing.show_viewport or existing.show_render:
            return existing
    return None


def _retain_lathe_position(obj, group, modifier):
    """Put the replacement directly after its backup, before its consumers."""
    anchor = _lathe_amendment_anchor(obj, group, modifier)
    if anchor is None:
        return
    order = list(obj.modifiers)
    old_position = order.index(anchor)
    new_position = order.index(modifier)
    if new_position != old_position + 1:
        obj.modifiers.move(new_position, old_position + 1)
    return anchor


def _carry_over_modifier_inputs(obj, group, modifier, *, strict_named_rotation=False):
    """Keep a replaced modifier's panel settings on the fresh copy.

    Replacing a stale group with the current revision creates a new modifier
    whose interface falls back to the group defaults, which is not the same as
    the settings the user had.  Copy every input whose identifier and socket
    type both exist on the older copy; identifiers survive local renames, so
    this stays correct across label changes.  Geometry is never copied: the
    older modifier's output is not this modifier's input.
    """
    group_revision = group.get("xl_c4d_tool_asset_revision")
    stem = group.name.split(" [")[0]
    source = _lathe_amendment_anchor(obj, group, modifier) if strict_named_rotation else None
    predecessors = () if strict_named_rotation else obj.modifiers
    for other in predecessors:
        if other is modifier or other.type != "NODES":
            continue
        other_group = getattr(other, "node_group", None)
        if other_group is None or other_group.name.split(" [")[0] != stem:
            continue
        if strict_named_rotation and not (other.show_viewport or other.show_render):
            continue
        other_revision = other_group.get("xl_c4d_tool_asset_revision")
        if group_revision is not None and other_revision == group_revision:
            continue
        source = other
        break
    if source is None:
        return []

    source_items = {
        item.identifier: item
        for item in source.node_group.interface.items_tree
        if getattr(item, "item_type", None) == "SOCKET" and item.in_out == "INPUT"
    }
    names = [item.name for item in source_items.values()]
    wrapped_lathe = strict_named_rotation and _is_known_wrapped_lathe(source.node_group)
    carried = []
    for item in group.interface.items_tree:
        if getattr(item, "item_type", None) != "SOCKET" or item.in_out != "INPUT":
            continue
        if item.socket_type in ("NodeSocketGeometry", "NodeSocketVirtual") \
                or item.socket_type.endswith("Geometry"):
            continue
        if wrapped_lathe:
            if item.name not in _WRAPPED_LATHE_VERIFIED_INPUTS or names.count(item.name) != 1:
                continue
            old = next(x for x in source_items.values() if x.name == item.name)
        else:
            old = source_items.get(item.identifier)
        if old is None or old.socket_type != item.socket_type:
            continue
        # Rotation has historical wrapped trees with repeated labels. Copy only
        # a unique exact semantics/ID/type match, never edit the backup itself.
        if strict_named_rotation and (old.name != item.name or names.count(item.name) != 1):
            continue
        readable, value = _inherited_input_value(source, old.identifier)
        if not readable:
            continue
        if value is None and item.socket_type == "NodeSocketObject":
            continue
        try:
            set_modifier_input(modifier, item.identifier, value)
        except (RuntimeError, ValueError, TypeError):
            continue
        carried.append(item.identifier)
    return carried


def _upgrade_spline_field_stack(obj, group):
    """Replace every active older public Spline Field layer at its own position.

    Applying the current revision on an ordinary stack still adds a layer.
    Older layers stay as disabled fallbacks. Do not change their authored
    settings, or retire them until all replacements can be configured.
    """
    stem = "XL_样条域"
    rev = group.get("xl_c4d_tool_asset_revision")
    if not rev or not group.get("xl_main_spline_union"):
        return False

    def public_inputs(tree):
        ports = {}
        for item in tree.interface.items_tree:
            if (getattr(item, "item_type", None) != "SOCKET"
                    or item.in_out != "INPUT"
                    or item.socket_type in ("NodeSocketGeometry", "NodeSocketVirtual")):
                continue
            if item.name in ports:
                raise RuntimeError("样条域接口有重名控件：" + item.name)
            ports[item.name] = item
        return ports

    active = [
        m for m in obj.modifiers
        if m.type == "NODES" and m.node_group is not None and m.node_group != group
        and m.node_group.name.split(" [")[0] == stem
        and m.node_group.get("xl_c4d_tool_asset_revision") != rev
        and (m.show_viewport or m.show_render)
    ]
    if not active:
        return False

    from .spline_field_migration import upgrade_equal_interface
    if upgrade_equal_interface(obj, active, group):
        return True

    target_ports = public_inputs(group)
    required = {"样条/曲线", "图层不透明度", "图层混合模式", "自定义域名称"}
    maps = []
    for previous in active:
        old = public_inputs(previous.node_group)
        if not required <= old.keys():
            raise RuntimeError("旧样条域不是可验证的公开接口")
        unpaired = [
            k for k, p in old.items()
            if k not in target_ports or p.socket_type != target_ports[k].socket_type
        ]
        if unpaired:
            raise RuntimeError("无法保留旧样条域控件：" + "、".join(unpaired))
        maps.append([(p.identifier, target_ports[k].identifier) for k, p in old.items()])

    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry
    created = []
    original = [(m, m.show_viewport, m.show_render) for m in active]
    try:
        for (previous, viewport, render), mapping in zip(original, maps, strict=True):
            replacement = obj.modifiers.new(name=previous.name + " · 新版", type="NODES")
            created.append(replacement)
            replacement.show_viewport = False
            replacement.show_render = False
            replacement.node_group = group
            _initialize_modifier_defaults(replacement, group)
            for old_id, new_id in mapping:
                value = get_modifier_input(previous, old_id)
                if value is not None:
                    set_modifier_input(replacement, new_id, value)
                src = modifier_input_entry(previous, old_id)
                dst = modifier_input_entry(replacement, new_id)
                if src is not None and bool(getattr(src, "use_attribute", False)):
                    if dst is None or not hasattr(dst, "use_attribute") or not hasattr(dst, "attribute_name"):
                        raise RuntimeError("无法保留样条域属性输入：" + old_id)
                    dst.attribute_name = src.attribute_name
                    dst.use_attribute = True
                elif src is None:
                    # Blender 5.3 exposes dynamic entries instead of legacy ID properties.
                    try:
                        legacy_enabled = bool(previous.get(old_id + "_use_attribute", False))
                    except (TypeError, AttributeError, RuntimeError):
                        legacy_enabled = False
                    if not legacy_enabled:
                        continue
                    attribute_name = previous.get(old_id + "_attribute_name", "")
                    if dst is not None:
                        if not hasattr(dst, "use_attribute") or not hasattr(dst, "attribute_name"):
                            raise RuntimeError("无法保留旧属性输入：" + old_id)
                        dst.attribute_name = attribute_name
                        dst.use_attribute = True
                    else:
                        replacement[new_id + "_attribute_name"] = attribute_name
                        replacement[new_id + "_use_attribute"] = True
            if hasattr(previous, "show_expanded"):
                replacement.show_expanded = previous.show_expanded
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(replacement), order.index(previous) + 1)

        for (previous, viewport, render), replacement in zip(original, created, strict=True):
            previous.show_viewport = False
            previous.show_render = False
            replacement.show_viewport = viewport
            replacement.show_render = render
    except (RuntimeError, ValueError, AttributeError, TypeError, KeyError):
        for replacement in reversed(created):
            obj.modifiers.remove(replacement)
        for previous, viewport, render in original:
            previous.show_viewport = viewport
            previous.show_render = render
        raise
    return True


def _initialize_spline_constraint_compatibility(
    modifier, group, selected=(), active=None, obj=None
):
    # New XL panel modifiers should match C4D without changing the stored
    # settings on older modifiers or the defaults of individual group nodes.
    source_item = _spline_constraint_source(group)
    if source_item is not None and obj is not None:
        if _bound_object(modifier, source_item.identifier) is None:
            guide = _pick_spline_guide(selected, active, obj)
            if guide is not None:
                set_modifier_input(modifier, source_item.identifier, guide)
    controls = (("Socket_14", "C4D 直线兼容（试验）"), ("Socket_15", "启用C4D样条首弯兼容"))
    fixed_interface = group.get("xl_c4d_tool_asset_revision") in {
        "20261203-constraint-zero-span-v2",
        "20261208-constraint-inclusive-start-v3",
    }
    for identifier, label in controls:
        if fixed_interface:
            # Socket identifiers survive local renames. A different input can
            # have the original label without controlling the original branch.
            item = next((socket for socket in group.interface.items_tree
                         if socket.item_type == "SOCKET" and socket.in_out == "INPUT"
                         and socket.identifier == identifier), None)
        else:
            item = _interface_input(group, label)
        if item is None or item.socket_type != "NodeSocketBool":
            raise RuntimeError(f"样条约束缺少布尔输入：{label}")
        set_modifier_input(modifier, item.identifier, True)


def supports_geometry_nodes_modifier(obj):
    """Return whether this object can receive a library node group.

    Blender 5.2 adds Geometry Nodes modifiers to collection-instance empties.
    Restrict EMPTY support to real collection instances so an ordinary empty
    is not offered a modifier with no input geometry.
    """
    if obj.type in SUPPORTED_OBJECT_TYPES:
        return True
    return (
        bpy.app.version >= (5, 2, 0)
        and obj.type == "EMPTY"
        and obj.instance_type == "COLLECTION"
        and obj.instance_collection is not None
    )


def _interface_input(group, name):
    return next(
        (
            item for item in group.interface.items_tree
            if getattr(item, "item_type", None) == "SOCKET"
            and item.in_out == "INPUT"
            and item.name == name
        ),
        None,
    )


def _create_symmetry_generator(context, source, group):
    """Create a C4D-style fixed centre with a movable source controller."""
    use_item = _interface_input(group, "使用母体对象")
    object_item = _interface_input(group, "母体对象")
    if use_item is None or object_item is None:
        raise RuntimeError("对称资产缺少 3.5.6 母体对象接口")

    source_world = source.matrix_world.copy()
    mesh = bpy.data.meshes.new(f"{source.name}_对称生成器网格")
    generator = bpy.data.objects.new(f"{source.name}_对称", mesh)
    for collection in source.users_collection:
        collection.objects.link(generator)
        break
    else:
        context.collection.objects.link(generator)
    generator.matrix_world = source_world
    generator.show_in_front = True
    generator["xl_c4d_role"] = "symmetry_generator"
    generator["xl_c4d_source"] = source

    # Do not parent the source to the generator. Object Info already converts
    # it into the modifier object's RELATIVE space; parenting would introduce a
    # dependency cycle (generator geometry -> source -> generator transform)
    # and Blender correctly evaluates that cycle as empty geometry.
    source.display_type = 'WIRE'
    source.show_in_front = True
    # Keep render visibility enabled: Blender's Object Info respects
    # hide_render and would therefore return empty geometry. The viewport uses
    # wire display so the source remains an unobtrusive controller.
    # Ray visibility hides the original from final renders without disabling
    # the datablock that Object Info evaluates.
    for attribute in (
        "visible_camera", "visible_shadow", "visible_diffuse",
        "visible_glossy", "visible_transmission", "visible_volume_scatter",
    ):
        if hasattr(source, attribute):
            setattr(source, attribute, False)
    source["xl_c4d_role"] = "symmetry_source"
    source["xl_c4d_generator"] = generator

    modifier = generator.modifiers.new(name="对称", type="NODES")
    modifier.node_group = group
    _initialize_modifier_defaults(modifier, group)
    set_modifier_input(modifier, use_item.identifier, True)
    set_modifier_input(modifier, object_item.identifier, source)
    modifier.show_viewport = False
    modifier.show_viewport = True
    return generator


def _add_world_location_variable(driver, source, name, transform_type):
    """Add one world-space object-location variable to a scripted driver."""
    variable = driver.variables.new()
    variable.name = name
    variable.type = "TRANSFORMS"
    target = variable.targets[0]
    target.id = source
    target.transform_type = transform_type
    target.transform_space = "WORLD_SPACE"


def _create_single_object_symmetry(source, group):
    """Add fixed-centre symmetry to *source* without creating a controller.

    Geometry Nodes evaluates in object space, while moving the object changes
    its world matrix after the modifier.  The captured inverse basis converts
    later world-space movement back into the object's click-time local axes.
    The node group then moves only the mirrored branches by twice that vector.
    A small initial offset separates both evaluated branches immediately so a
    successful button click is visible before the user moves the object.
    """
    single_item = _interface_input(group, "单物体固定中心")
    movement_item = _interface_input(group, "母体移动量")
    use_item = _interface_input(group, "使用母体对象")
    offset_item = _interface_input(group, "偏移")
    if any(item is None for item in (single_item, movement_item, use_item, offset_item)):
        raise RuntimeError("对称资产缺少 3.5.7 单物体固定中心接口")

    modifier = source.modifiers.new(name="对称", type="NODES")
    modifier.node_group = group
    _initialize_modifier_defaults(modifier, group)
    set_modifier_input(modifier, use_item.identifier, False)
    set_modifier_input(modifier, single_item.identifier, True)
    set_modifier_input(modifier, movement_item.identifier, Vector((0.0, 0.0, 0.0)))
    # Give the click an immediate viewport result. The same value follows the
    # enabled local X/Y/Z axes, while the object-mode movement driver continues
    # to control both branches around the captured fixed centre.
    set_modifier_input(
        modifier,
        offset_item.identifier,
        DEFAULT_SINGLE_OBJECT_SYMMETRY_OFFSET,
    )

    matrix_world = source.matrix_world.copy()
    anchor = matrix_world.translation.copy()
    inverse_basis = matrix_world.to_3x3().inverted_safe()
    source["xl_c4d_role"] = "symmetry_single_object"
    source["xl_c4d_symmetry_anchor"] = list(anchor)
    source["xl_c4d_symmetry_inverse_basis"] = [
        inverse_basis[row][column]
        for row in range(3)
        for column in range(3)
    ]
    source["xl_c4d_symmetry_revision"] = "3.5.7-single-object-fixed-centre"

    entry = getattr(modifier.properties.inputs, movement_item.identifier, None)
    if entry is None or not hasattr(entry, "driver_add"):
        source.modifiers.remove(modifier)
        raise RuntimeError("Blender 当前版本不能驱动对称的三轴母体移动量")

    curves = entry.driver_add("value")
    if hasattr(curves, "driver"):
        curves = [curves]
    else:
        curves = list(curves)
    variable_names = ("wx", "wy", "wz")
    transform_types = ("LOC_X", "LOC_Y", "LOC_Z")
    for axis, curve in enumerate(curves):
        driver = curve.driver
        driver.type = "SCRIPTED"
        for name, transform_type in zip(variable_names, transform_types):
            _add_world_location_variable(driver, source, name, transform_type)
        terms = [
            f"({inverse_basis[axis][component]:.17g})*"
            f"({variable_names[component]}-({anchor[component]:.17g}))"
            for component in range(3)
        ]
        driver.expression = "+".join(terms)

    modifier.show_viewport = False
    modifier.show_viewport = True
    return source


class OBJECT_OT_xl_create_primitive(bpy.types.Operator):
    """Create a new parametric object without editing the active selection."""
    bl_idname = "object.xl_create_primitive"
    bl_label = "新建 XL 参数体"
    bl_description = "在 3D 游标处新建参数体，保留原对象"
    bl_options = {"REGISTER", "UNDO"}

    group_name: StringProperty(name="节点组", options={"HIDDEN", "SKIP_SAVE"})
    tooltip: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, _context, properties):
        return properties.tooltip or cls.bl_description

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            cls.poll_message_set("请切回物体模式新建参数体")
            return False
        collection = context.collection
        if not collection or not collection.is_editable:
            cls.poll_message_set("请选择可编辑的集合")
            return False
        return True

    def execute(self, context):
        from ..utils.primitives import CONTROLS, SPLINE, primitive_name, CIRCLE, known_circle
        name = self.group_name
        if name not in CONTROLS:
            self.report({"WARNING"}, "请从网格参数体或样条参数体中选择")
            return {"CANCELLED"}
        layer = context.view_layer
        target = context.collection
        original, active = tuple(context.selected_objects), layer.objects.active
        location = context.scene.cursor.location.copy()
        title = primitive_name(name)
        curves = name in SPLINE
        pool = bpy.data.curves if curves else bpy.data.meshes
        obj = data = None
        try:
            if name == CIRCLE:
                local = bpy.data.node_groups.get(name)
                if local is not None and not known_circle(local):
                    raise RuntimeError("场景有同名的其他节点组，请将其改名后重试")
            group = resolve_for_creation(name, ensure_node_group=ensure_node_group)
            if group is None or group.bl_idname != 'GeometryNodeTree':
                raise RuntimeError("没有找到对应的几何节点组")
            if name == CIRCLE and not known_circle(group):
                raise RuntimeError("圆形节点接口与本版不符")
            if curves:
                data = pool.new(title, 'CURVE')
                data.dimensions = '3D'
            else:
                data = pool.new(title)
            obj = bpy.data.objects.new(title, data)
            obj.location = location
            target.objects.link(obj)
            mod = obj.modifiers.new(name=title, type='NODES')
            mod.node_group = group
            _initialize_modifier_defaults(mod, group)
            obj.update_tag()
            space = context.space_data
            if getattr(space, 'type', '') == 'VIEW_3D' and space.local_view:
                obj.local_view_set(space, True)
            layer.update()
            if not obj.visible_get(view_layer=layer):
                raise RuntimeError("请先选择可见的集合")
            for old in original:
                old.select_set(False, view_layer=layer)
            obj.select_set(True, view_layer=layer)
            layer.objects.active = obj
            if not obj.select_get(view_layer=layer):
                raise RuntimeError("当前集合不可选，请更换集合")
        except (OSError, RuntimeError, ValueError, TypeError, AttributeError, KeyError, ReferenceError) as exc:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                pool.remove(data)
            for old in original:
                if old.name in layer.objects:
                    old.select_set(True, view_layer=layer)
            layer.objects.active = active
            self.report({"ERROR"}, f"新建{title}失败，{exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已新建 {obj.name}")
        return {"FINISHED"}


class OBJECT_OT_xl_fracture_v2(bpy.types.Operator):
    """Independent mesh result. No settings or data are shared with the two legacy operators."""
    bl_idname = "object.xl_fracture_v2"
    bl_label = "静态切割为独立碎块"
    bl_description = "将活动网格切成独立碎块，保留源对象。可指定点源和内面材质"
    bl_options = {"REGISTER", "UNDO"}

    # The mesh engine checks these two constants. They are not configurable or saved.
    group_name = "XL_精确破碎"
    voronoi_static = True
    voronoi_rebuild: BoolProperty(options={'HIDDEN','SKIP_SAVE'}, default=False)
    voronoi_points: StringProperty(name="点源网格", description="留空时在实体内取样，也可指定另一网格的原始顶点", options={'SKIP_SAVE'})
    voronoi_material: StringProperty(name="内面材质", description="留空时自动使用或新建 XL 破碎内面", options={'SKIP_SAVE'})
    voronoi_count: bpy.props.IntProperty(name="种子数量", min=1, max=64, default=5)
    voronoi_seed: bpy.props.IntProperty(name="随机种子", default=0)
    voronoi_gap: bpy.props.FloatProperty(name="间隙半宽", description="每片向内退让的世界距离，两侧总宽为此值的两倍", min=0, default=0, subtype='DISTANCE')
    voronoi_merge: bpy.props.FloatProperty(name="近点合并距离", description="比较世界距离，0 仅合并完全重合点", min=0, default=0.0007071067811865476, precision=6)
    voronoi_tangent: BoolProperty(name="保留相切微片", description="仅用于双点零间隙凸体，按实测近似调节相切位置", default=True)
    voronoi_hide: BoolProperty(name="隐藏源对象并保留还原信息", default=True)

    @classmethod
    def description(cls, context, properties):
        if properties.voronoi_rebuild:
            return "从保留的源网格重建整批碎块，旧批次隐藏备份"
        return cls.bl_description

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return context.mode == 'OBJECT' and obj is not None and obj.type == 'MESH' and obj.select_get()

    def invoke(self, context, event):
        if self.voronoi_rebuild:
            from ..voronoi import load_settings
            try:
                load_settings(self, context.active_object)
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=390, title="重建独立碎块" if self.voronoi_rebuild else "静态切割为独立碎块")

    def draw(self, context):
        from ..voronoi import draw
        draw(self, context)

    def execute(self, context):
        from ..voronoi import run
        return run(self, context)


class OBJECT_OT_xl_apply_c4d_node_group(bpy.types.Operator):
    bl_idname = "object.xl_apply_c4d_node_group"
    bl_label = "赋予 C4D 节点组"
    bl_description = "把所选节点组作为几何节点修改器添加到所有已选对象"
    bl_options = {"REGISTER", "UNDO"}

    group_name: StringProperty(name="节点组")
    tooltip: StringProperty(options={"HIDDEN"})


    remesh_candidate: BoolProperty(name="环带重构候选", default=False, options={'HIDDEN'})
    remesh_strategy: EnumProperty(name='重构方式', items=[('RING','规则环带','保留环带 UV 参数化'),('TUBE','双壁弯管','识别闭合双壁及端部锐边'),('BRANCH','保形接头','共面冗余点和可证明四边面'),('CURVED','配对曲面','三角面薄壁近似减点'),('OPEN','开放平面','开放三角或共面四边区域；输出可能混合面，密度过低时安全取消')], default='RING')
    remesh_density: bpy.props.FloatProperty(name="目标密度", default=.75, min=.01, max=.9999)
    remesh_order: EnumProperty(name='接头消解顺序', items=[('FORWARD','默认','保留既有顺序'),('REVERSE','反序','尝试不同的非相邻顶点批次，结果可能更好或更差')], default='FORWARD')
    remesh_pair_method: EnumProperty(name='接头配对', items=[('LEGACY','默认','保留既有配对'),('MAX','最大匹配实验','优先尝试更多符合约束的配对，失败自动回退')], default='LEGACY')
    remesh_map_stable: BoolProperty(name='优先映回稳定', description='预筛映回世界空间后仍共面的配对，可能减少可用配对', default=False)
    remesh_direction: EnumProperty(name="环带方向", items=[('AUTO','自动','等长时要求指定'),('A','方向 A','按顶点索引第一环'),('B','方向 B','按顶点索引另一环')], default='AUTO')
    remesh_mode: EnumProperty(name="精度", items=[('STRICT','严格','严格 UV 与表面检查'),('NORMAL','近似','参数化 UV 保持，最近点 UV 允许偏移')], default='STRICT')

    def invoke(self, context, event):
        if self.remesh_candidate:
            return context.window_manager.invoke_props_dialog(self, width=365, title="保形网格重构")
        return self.execute(context)

    def draw(self, context):
        if self.remesh_candidate:
            self.layout.prop(self, "remesh_strategy")
            self.layout.prop(self, "remesh_density")
            if self.remesh_strategy == "BRANCH":
                self.layout.prop(self, "remesh_order")
                self.layout.prop(self, "remesh_pair_method")
                if self.remesh_pair_method == "MAX":
                    self.layout.prop(self, "remesh_map_stable")
            if self.remesh_strategy == "RING":
                self.layout.prop(self, "remesh_direction")
                self.layout.prop(self, "remesh_mode")
        else:
            self.layout.prop(self, "group_name")

    @classmethod
    def description(cls, _context, properties):
        return properties.tooltip or cls.bl_description

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and any(
            supports_geometry_nodes_modifier(obj) for obj in context.selected_objects
        )

    def execute(self, context):
        if self.remesh_candidate:
            import json
            selected = list(context.selected_objects)
            active = context.view_layer.objects.active
            meshes = [o for o in selected if o.type == 'MESH']
            if len(meshes) != 1:
                self.report({'WARNING'}, '请选择一个网格'); return {'CANCELLED'}
            try:
                source = meshes[0]
                if source.modifiers:
                    raise ValueError('源对象含修改器，请先在副本上应用或移除修改器')
                from ..world_space_remesh import run as world_run
                target = max(4, round(len(source.data.polygons)*self.remesh_density))
                if self.remesh_strategy == 'RING':
                    from ..ring_band_operator_v2 import candidate
                    from ..named_attribute_candidate import run as attribute_run
                    obj, evidence = attribute_run(context, source, candidate, target, self.remesh_mode, self.remesh_direction)
                elif self.remesh_strategy == 'TUBE':
                    from ..unordered_tri_tube_candidate_v2 import reduce_unordered_triangle_tube
                    from ..named_attribute_candidate import run as attribute_run
                    obj, evidence = attribute_run(context, source, reduce_unordered_triangle_tube, target)
                elif self.remesh_strategy == 'BRANCH':
                    from ..branch_vertex_candidate_v3 import candidate
                    from ..named_attribute_candidate import run as branch_run
                    try:
                        obj, evidence = branch_run(context, source, candidate, target, self.remesh_order, self.remesh_pair_method, self.remesh_map_stable)
                    except (ValueError, RuntimeError, TypeError) as stable_exc:
                        if self.remesh_pair_method != 'MAX' or not self.remesh_map_stable: raise
                        obj, evidence = branch_run(context, source, candidate, target, self.remesh_order, self.remesh_pair_method, False)
                        evidence['roundtrip_filter_fallback_reason'] = str(stable_exc)
                elif self.remesh_strategy == 'OPEN':
                    from ..open_surface_candidate import candidate
                    from ..named_attribute_candidate import run as attribute_run
                    obj, evidence = attribute_run(context, source, candidate, target, corner_colors_enabled=True, affine_scalars_enabled=True)
                elif self.remesh_strategy == 'CURVED':
                    from ..curved_paired_candidate_v3 import candidate
                    from ..curved_uniform_attributes import run as curved_attribute_run
                    obj, evidence = curved_attribute_run(context, source, candidate, target)
                else:
                    raise ValueError('未知重构方式')
                if self.remesh_strategy == 'BRANCH' and self.remesh_pair_method == 'MAX' and len(obj.data.polygons) != target and not evidence.get('pair_stage', {}).get('matching_fallback_reason'):
                    alternative = None
                    try:
                        alternative, alternate_evidence = branch_run(context, source, candidate, target, self.remesh_order, 'LEGACY', False)
                        if abs(len(alternative.data.polygons)-target) < abs(len(obj.data.polygons)-target):
                            discarded = obj.data
                            bpy.data.objects.remove(obj, do_unlink=True)
                            if discarded.users == 0: bpy.data.meshes.remove(discarded)
                            obj, evidence = alternative, alternate_evidence
                            alternative = None
                            evidence.setdefault('pair_stage', {})['matching_fallback_reason'] = '默认配对经世界空间验证后更接近目标'
                        else:
                            evidence['legacy_comparison_faces'] = len(alternative.data.polygons)
                    except (ValueError, RuntimeError, TypeError) as compare_exc:
                        evidence['legacy_comparison_failure'] = str(compare_exc)
                    finally:
                        if alternative is not None:
                            discarded = alternative.data
                            bpy.data.objects.remove(alternative, do_unlink=True)
                            if discarded.users == 0: bpy.data.meshes.remove(discarded)
                obj['quality_evidence'] = json.dumps(evidence, ensure_ascii=False)
                actual = len(obj.data.polygons)
                ring_note = '；环带近似模式下最近点 UV 可能偏移' if self.remesh_strategy == 'RING' and self.remesh_mode == 'NORMAL' and source.data.uv_layers else ''
                fallback_note = '；最大匹配未采用，已回退默认配对' if self.remesh_strategy == 'BRANCH' and self.remesh_pair_method == 'MAX' and evidence.get('pair_stage', {}).get('matching_fallback_reason') else ''
                if evidence.get('roundtrip_filter_fallback_reason'): fallback_note += '；映回预筛未采用，已回退普通匹配'
                if actual != target:
                    self.report({'WARNING'}, f'重构完成：目标 {target} 面，实际 {actual} 面；受几何及数据保护限制，未精确达到目标{ring_note}{fallback_note}')
                else:
                    self.report({'INFO'}, f'重构完成：{actual} 面{ring_note}{fallback_note}')
                return {'FINISHED'}
            except (ValueError, RuntimeError, TypeError) as exc:
                for item in context.selected_objects: item.select_set(False)
                for item in selected: item.select_set(True)
                context.view_layer.objects.active = active
                reason = str(exc)
                if '点色彩在同一连通区域内不一致' in reason:
                    advice = '当前只支持每个连通区域内同值的点颜色；请保留原网格或使用其他保真方式。'
                elif '面分类在同一连通区域的材质区不一致' in reason:
                    advice = '当前只支持每个连通区域的材质区分类值一致；请检查分类和材质区。'
                elif '曲面面分类不是全局同值' in reason:
                    advice = '曲面模式目前只能无损保留全局同值的面分类；请保留原网格或使用其他保真方式。'
                elif '面角颜色在同一连通区域的材质区内不一致' in reason:
                    advice = '开放面只支持每个连通区域的材质区内色值完全一致的面角颜色；请保留原网格。'
                elif '点域浮点属性在同一连通区域内不一致' in reason:
                    advice = '当前只支持每个连通区域内同值的点域浮点属性；请保留原网格。'
                elif '点域浮点渐变无法证明' in reason or '渐变映射' in reason or '渐变输出顶点' in reason:
                    advice = '请保持单个精确平面和仿射渐变，或保留原网格；变换导致顶点无法精确对应时可使用应用变换的副本。'
                elif '同名属性冲突' in reason:
                    advice = '请检查冲突属性名称后重试。'
                elif '点色彩映射' in reason or '色彩区域' in reason or '属性区域' in reason:
                    advice = '请检查重合或距离过近的顶点；无法唯一对应时请保留原网格。'
                else:
                    advice = '请检查模型和接缝、材质、锐边。' if any(k in reason for k in ('UV','拓扑','修改器','属性','非流形','相交','仅','配对','封闭')) else '可尝试提高目标密度；仍失败时检查模型与边界。'
                self.report({'WARNING'}, f'重构已取消：{reason}。{advice} 原对象和选择已保留。')
                return {'CANCELLED'}
        selected = [obj for obj in context.selected_objects if supports_geometry_nodes_modifier(obj)]
        active = context.view_layer.objects.active
        if self.group_name == 'XL_破碎 2.0' and (not selected or any(o.type != 'MESH' or not o.is_editable for o in selected)):
            self.report({'WARNING'}, '实时破碎仅支持选中的网格对象，请检查类型和可编辑状态')
            return {'CANCELLED'}
        # Resolve Constraint ownership before the first library append alters context.
        spline_constraint = self.group_name == "XL_样条约束"
        targets = _spline_constraint_targets(selected, active) if spline_constraint else selected
        try:
            group = resolve_for_creation(self.group_name, ensure_node_group=ensure_node_group)
        except (OSError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        applied = 0
        muted_constraints = 0
        initialization_failures = []
        unbound_guides = []
        for obj in targets:
            if spline_constraint:
                from .constraint_field_migration import current_revision
                constraint_current = current_revision()
                # R247: this comparison used an undefined module name (GROUP) and raised
                # NameError on every re-run, so the documented "re-running the panel entry
                # is the explicit rebind" contract was unreachable.  Compare against the
                # root name of the node group this entry actually resolved and is applying.
                applied_group_root = group.name.split(" [")[0]
                current_live = [
                    m for m in obj.modifiers
                    if m.type == "NODES" and m.node_group is not None
                    and m.node_group.name.split(" [")[0] == applied_group_root
                    and m.node_group.get("xl_c4d_tool_asset_revision") == constraint_current
                    and (m.show_viewport or m.show_render)
                ]
                if len(current_live) > 1 and obj.type == "MESH":
                    initialization_failures.append(
                        f"{obj.name} 有多个已启用的样条约束，请在目标修改器上点击「重绑样条约束」"
                    )
                    continue
                if current_live and obj.type == "MESH":
                    # Bind and rebind are separate actions.  Editing the guide never
                    # rewrites the persisted binding; running the panel entry again on
                    # an already bound object is the explicit rebind.
                    from .spline_binding import bind_object, snapshot_binding
                    source_item = _spline_constraint_source(group)
                    target_modifier = current_live[0]
                    snapshot_before = snapshot_binding(obj, target_modifier)
                    proposed = _pick_spline_guide(selected, active, obj)
                    reason = _guide_shape_error(proposed)
                    if reason:
                        initialization_failures.append(f"{obj.name}：{reason}")
                        continue
                    if source_item is not None and proposed is not None:
                        set_modifier_input(target_modifier, source_item.identifier, proposed)
                    report = bind_object(obj, target_modifier, group, force=True,
                                         source="panel_rebind")
                    if report.get("status") == "bound":
                        push_binding_undo(obj, snapshot_before,
                                          snapshot_binding(obj, target_modifier),
                                          "panel_rebind")
                    obj["xl_spline_rebind_status"] = str(report.get("status"))
                    applied += 1
                    continue
                from .constraint_field_migration import upgrade_constraint_stack

                try:
                    upgraded = upgrade_constraint_stack(
                        obj, group, _pick_spline_guide(selected, active, obj)
                    )
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded is not None:
                    if not upgraded:
                        muted_constraints += 1
                        continue
                    source_item = _spline_constraint_source(group)
                    if source_item is not None and any(
                        _bound_object(modifier, source_item.identifier) is None for modifier in upgraded
                    ):
                        unbound_guides.append(obj.name)
                    if obj.type == "MESH":
                        from .spline_binding import bind_object
                        for upgraded_modifier in upgraded:
                            bind_object(obj, upgraded_modifier, group,
                                        source="panel_upgrade_bind")
                    applied += 1
                    continue
            if self.group_name == "XL_对称":
                try:
                    _create_single_object_symmetry(obj, group)
                except RuntimeError as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                applied += 1
                continue
            if self.group_name == "XL_样条域":
                try:
                    upgraded = _upgrade_spline_field_stack(obj, group)
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded:
                    applied += 1
                    continue
            if self.group_name == "XL_基础域":
                from .basic_field_migration import upgrade_basic_field_stack

                try:
                    upgraded = upgrade_basic_field_stack(obj, group)
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded:
                    applied += 1
                    continue
            if self.group_name == "XL_挤压":
                from .extrude_v6_migration import upgrade_extrude_stack

                try:
                    upgraded = upgrade_extrude_stack(obj, group)
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded:
                    applied += 1
                    continue
            if self.group_name == "XL_散布_完整系统":
                from .scatter_legacy_migration import upgrade_stack
                try:
                    if upgrade_stack(obj, group):
                        applied += 1
                        continue
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
            if self.group_name == "XL_放样":
                from .loft_v6_migration import upgrade_loft_stack

                try:
                    upgraded = upgrade_loft_stack(obj, group)
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded:
                    applied += 1
                    continue
            if self.group_name == "XL_融化":
                from .melt_v1_migration import upgrade_melt_stack

                try:
                    upgraded = upgrade_melt_stack(obj, group)
                except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                    initialization_failures.append(f"{obj.name}: {exc}")
                    continue
                if upgraded:
                    applied += 1
                    continue
            if self.group_name == "XL_旋转":
                from .lathe_field_migration import COMPATIBLE_SOURCES, KEY as LATHE_REVISION, upgrade_equal_interface

                # Only explicitly recognized old revisions participate. A similarly
                # named artist graph (or a disabled backup) must remain untouched.
                stale_rotations = [
                    m for m in obj.modifiers
                    if m.type == "NODES" and m.node_group is not None and m.node_group != group
                    and m.node_group.get(LATHE_REVISION) in COMPATIBLE_SOURCES
                    and (m.node_group.name.split(" [")[0] == "XL_旋转" or _is_known_wrapped_lathe(m.node_group))
                    and (m.show_viewport or m.show_render)
                ]
                if stale_rotations:
                    try:
                        upgraded = upgrade_equal_interface(obj, stale_rotations, group)
                    except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
                        initialization_failures.append(f"{obj.name}: {exc}")
                        continue
                    if upgraded:
                        applied += 1
                        continue
            modifier = obj.modifiers.new(name=group.name.replace("XL_", "", 1), type="NODES")
            if self.group_name != "XL_基础域":
                modifier.node_group = group
            rotation_display = None
            fresh_basic_trees = []
            try:
                if self.group_name == "XL_基础域":
                    from .basic_field_migration import isolate_new_basic_field_layer
                    modifier.node_group = isolate_new_basic_field_layer(group, fresh_basic_trees)
                _initialize_modifier_defaults(modifier, group)
                if self.group_name == "XL_破碎 2.0":
                    # Bind a single unambiguous source UV on this new modifier only.
                    layers = obj.data.uv_layers
                    uv_name = layers[0].name if len(layers) == 1 else ""
                    if uv_name.strip() and uv_name != "UVMap":
                        uv_input = _interface_input(group, "外表面 UV")
                        if (uv_input is not None and uv_input.socket_type == "NodeSocketString"
                                and uv_input.default_value == "UVMap"):
                            set_modifier_input(modifier, uv_input.identifier, uv_name)
                # Only initialize the new Loft. A realized collection of profiles
                # has the same starting settings as the collection socket.
                if self.group_name == "XL_放样" and (
                        len(obj.modifiers) == 1 or _loft_from_realized_profiles(obj)
                        or _loft_from_scale_field(obj)):
                    from .loft_c4d_defaults_v2 import fresh_loft_defaults
                    if (obj.type == "MESH" and not obj.data.vertices) or (
                            obj.type == "CURVE" and (len(obj.data.splines) in (0, 2, 3) or (
                                len(obj.data.splines) >= 4 and all(
                                    len(s.bezier_points if s.type == "BEZIER" else s.points) >= 3
                                    for s in obj.data.splines
                                )
                            ))
                            and all(s.use_cyclic_u and (
                                s.type == "POLY" or
                                (s.type == "BEZIER"
                                 and all(p.handle_left_type == p.handle_right_type == "VECTOR"
                                         for p in s.bezier_points))
                            ) for s in obj.data.splines)):
                        fresh_loft_defaults(modifier)
                    elif group.get("xl_follow_open_4294"):
                        from .loft_c4d_defaults_v2 import initialize_open_loft
                        initialize_open_loft(obj, modifier, fresh_loft_defaults)
                _initialize_displace_uv(modifier, group, obj)
                if self.group_name == "XL_基础域" and "_xl_radial_import_v1" in obj:
                    from .radial_source_link import attach_to_modifier
                    attach_to_modifier(obj, modifier, fresh_basic_trees)
                if self.group_name == "XL_挤压":
                    _initialize_xz_extrude_uv(obj, modifier, group)
                    _fresh_nested_extrude(obj, modifier, group)
                if self.group_name == "XL_旋转":
                    _carry_over_modifier_inputs(obj, group, modifier, strict_named_rotation=True)
                    backup = _retain_lathe_position(obj, group, modifier)
                    if backup is not None:
                        # The disabled fallback retains the settings of the old
                        # instance; preserve its visibility policy on the replacement.
                        rotation_display = (
                            backup.show_viewport, backup.show_render,
                            backup.show_in_editmode, backup.show_expanded,
                        )
                        if _is_known_wrapped_lathe(backup.node_group):
                            backup.show_viewport = False
                            backup.show_render = False
                if spline_constraint:
                    _carry_over_modifier_inputs(obj, group, modifier)
                    _initialize_spline_constraint_compatibility(
                        modifier, group, selected=selected, active=active, obj=obj
                    )
                    source_item = _spline_constraint_source(group)
                    if (source_item is not None
                            and _bound_object(modifier, source_item.identifier) is None):
                        unbound_guides.append(obj.name)
                _retire_superseded_modifiers(obj, group, modifier)
                if spline_constraint and obj.type == "MESH":
                    from .spline_binding import bind_object
                    bind_report = bind_object(obj, modifier, group,
                                              source="panel_bind")
                    obj["xl_spline_bind_status"] = str(bind_report.get("status"))
                # Blender 5.2 can keep the old evaluated result after dynamic
                # inputs are written; toggling the viewport flag refreshes it.
                modifier.show_viewport = False
                if rotation_display is None:
                    modifier.show_viewport = True
                else:
                    vp, rd, ed, expanded = rotation_display
                    modifier.show_render = rd
                    modifier.show_in_editmode = ed
                    modifier.show_expanded = expanded
                    modifier.show_viewport = vp
            except RuntimeError as exc:
                initialization_failures.append(f"{obj.name}: {exc}")
                obj.modifiers.remove(modifier)
                if fresh_basic_trees:
                    from .basic_field_migration import release_unused_basic_layers
                    release_unused_basic_layers(fresh_basic_trees)
                continue
            applied += 1

        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        # Keep the same object active so it can immediately drive the fixed
        # symmetry centre in Object Mode; no extra controller is created.
        if self.group_name == "XL_对称" and targets:
            context.view_layer.objects.active = targets[-1]
        elif active is not None and active.name in context.view_layer.objects:
            context.view_layer.objects.active = active

        if not applied and not muted_constraints:
            if initialization_failures:
                self.report({"WARNING"}, "修改器初始化失败：" + "；".join(initialization_failures[:2]))
                return {"CANCELLED"}
            self.report(
                {"WARNING"},
                "请选择网格、曲线、文字、曲面、点云、体积或集合实例对象",
            )
            return {"CANCELLED"}

        # Boolean operand display is unrelated to ordinary library groups.
        # Keeping this refresh scoped prevents a boolean-scanner regression
        # from making buttons such as 对称 appear to do nothing.
        if group.name.startswith(TARGET_PREFIXES):
            update_boolean_operand_display()
        if initialization_failures:
            self.report(
                {"WARNING"},
                "部分对象初始化失败：" + "；".join(initialization_failures[:2]),
            )
        if unbound_guides:
            self.report(
                {"INFO"},
                "样条约束已添加，但未选中引导样条："
                + "；".join(unbound_guides[:2])
                + "。选中对象与引导曲线一起执行即可绑定。",
            )
        if muted_constraints:
            self.report({"INFO"}, f"{muted_constraints} 个对象的样条约束保持关闭，启用后可重新绑定")
        if applied:
            if spline_constraint:
                self.report({"INFO"}, f"已为 {applied} 个对象应用或更新样条约束")
            else:
                self.report({"INFO"}, f"已为 {applied} 个对象添加：{group.name}")
        return {"FINISHED"}


class OBJECT_OT_xl_duplicate_modifier(bpy.types.Operator):
    bl_idname = "object.xl_duplicate_modifier"
    bl_label = "复制修改器"
    bl_description = "复制当前修改器并保留所有节点接口参数"
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty()

    def execute(self, context):
        obj = context.active_object
        source = obj.modifiers.get(self.modifier_name) if obj else None
        if source is None:
            return {"CANCELLED"}
        from .basic_field_migration import is_current_basic_contour, make_basic_contour_local

        own_curve = is_current_basic_contour(source)
        before = {m.as_pointer() for m in obj.modifiers} if own_curve else None
        added = None
        try:
            with context.temp_override(object=obj, active_object=obj):
                result = bpy.ops.object.modifier_copy(modifier=source.name)
            if result != {"FINISHED"}:
                return result
            if own_curve:
                copied = [m for m in obj.modifiers if m.as_pointer() not in before]
                if len(copied) != 1:
                    raise RuntimeError("无法确定新复制的基础域修改器")
                added = copied[0]
                make_basic_contour_local(added, force=True)
        except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
            if added is not None:
                obj.modifiers.remove(added)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class OBJECT_OT_xl_enable_object_falloff(bpy.types.Operator):
    bl_idname = "object.xl_enable_object_falloff"
    bl_label = "启用物体域衰减"
    bl_description = "独立当前层并开启内部衰减与柔和衰减。立方域、其他域及跳过重映射时沿用原设置"
    bl_options = {"REGISTER", "UNDO"}
    modifier_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    group_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    owner_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        from .basic_field_migration import make_basic_contour_local
        owner = context.active_object
        if not owner or owner.name != self.owner_name:
            return {"CANCELLED"}
        mod = owner.modifiers.get(self.modifier_name)
        group = getattr(mod, "node_group", None)
        if not group or group.name != self.group_name:
            return {"CANCELLED"}
        try:
            if not make_basic_contour_local(mod, force=True, object_falloff=True):
                return {"CANCELLED"}
        except (RuntimeError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class OBJECT_OT_xl_repair_sphere_alias(bpy.types.Operator):
    bl_idname = "object.xl_repair_sphere_alias"
    bl_label = "修正球域自定义权重"
    bl_description = "在独立副本上修复普通混合时自定义权重重复计算不透明度的问题，保留本层参数、关键帧和曲线"
    bl_options = {"REGISTER", "UNDO"}
    modifier_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    group_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    owner_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        from .basic_field_migration import make_basic_contour_local
        owner = context.active_object
        if not owner or owner.name != self.owner_name:
            return {"CANCELLED"}
        mod = owner.modifiers.get(self.modifier_name)
        group = getattr(mod, "node_group", None)
        if not group or group.name != self.group_name:
            return {"CANCELLED"}
        try:
            if not make_basic_contour_local(mod, force=True, repair_alias=True):
                return {"CANCELLED"}
        except (RuntimeError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class OBJECT_OT_xl_make_basic_contour_single_user(bpy.types.Operator):
    bl_idname = "object.xl_make_basic_contour_single_user"
    bl_label = "独立基础域轮廓"
    bl_description = "保留当前轮廓和修改器参数，让后续轮廓编辑只影响这一层"
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        from .basic_field_migration import make_basic_contour_local

        obj = context.active_object
        target = obj.modifiers.get(self.modifier_name) if obj else None
        try:
            if not make_basic_contour_local(target):
                return {"CANCELLED"}
        except (RuntimeError, ValueError, AttributeError, TypeError, KeyError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PREFERENCES_OT_xl_open_addon(bpy.types.Operator):
    bl_idname = "preferences.xl_open_addon"
    bl_label = "打开插件偏好设置"
    bl_description = "打开 Blender 偏好设置；搜索 xl_c4d_tool 可调整节点浏览器"

    def execute(self, _context):
        bpy.ops.screen.userpref_show("INVOKE_DEFAULT")
        return {"FINISHED"}


class OBJECT_OT_xl_split_spline_bindings(bpy.types.Operator):
    bl_idname = "object.xl_split_spline_bindings"
    bl_label = "拆分对象（按修改器隔离绑定）"
    bl_description = ("同一网格上的启用 XL_样条约束 共享一份持久绑定，逐项重绑会互相覆盖；"
                      "按修改器拆分为各自拥有独立网格和绑定的对象，再分别求值")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from .spline_binding import (bind_object, binding_state, snapshot_binding,
                                     state_digest, restore_binding)

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if len(live) < 2:
            self.report({"ERROR"}, "需要至少两个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        initial_mesh = obj.data
        shared = initial_mesh.users > 1
        original_before = None
        pending = []
        old_stacks = []
        owned_meshes = []
        guides, group_ids = {}, {}
        for modifier in live:
            item = _spline_constraint_source(modifier.node_group)
            group_ids[modifier.name] = item.identifier if item is not None else None
            guides[modifier.name] = (_bound_object(modifier, item.identifier)
                                     if item is not None else None)
        base_name = obj.name
        created = []
        try:
            for modifier in live[1:]:
                duplicate = obj.copy()
                created.append(duplicate)
                mesh = initial_mesh.copy()
                owned_meshes.append(mesh)
                duplicate.data = mesh
                duplicate.name = (base_name + " · " + modifier.name)[:60]
                context.scene.collection.objects.link(duplicate)
                for other in list(duplicate.modifiers):
                    if (other.type == "NODES" and other.node_group is not None
                            and other.node_group.name.split(" [")[0] == "XL_样条约束"
                            and other.name != modifier.name):
                        duplicate.modifiers.remove(other)
                copied = duplicate.modifiers.get(modifier.name)
                if copied is None:
                    raise RuntimeError("拆分副本缺少修改器 %s" % modifier.name)
                split_before = snapshot_binding(duplicate, copied)
                report = bind_object(duplicate, copied, copied.node_group,
                                     guide=guides[modifier.name], force=True,
                                     source="split_operator")
                if report.get("status") != "bound":
                    raise RuntimeError("拆分副本绑定失败：%s" % report.get("status"))
                duplicate["xl_spline_split_from"] = base_name
                duplicate["xl_spline_split_modifier"] = modifier.name
                duplicate["xl_spline_bind_status"] = "bound"
                duplicate["xl_spline_split_digest"] = state_digest(binding_state(duplicate))
                pending.append((duplicate, split_before,
                                snapshot_binding(duplicate, copied), "split_operator"))
            if shared:
                mesh = initial_mesh.copy()
                owned_meshes.append(mesh)
                obj.data = mesh
            first = obj.modifiers.get(live[0].name)
            if first is None:
                raise RuntimeError("原对象缺少保留的修改器 %s" % live[0].name)
            original_before = snapshot_binding(obj, first)
            report = bind_object(obj, first, first.node_group,
                                 guide=guides[live[0].name], force=True,
                                 source="split_operator_original")
            if report.get("status") != "bound":
                raise RuntimeError("原对象绑定失败：%s" % report.get("status"))
            obj["xl_spline_bind_status"] = "bound"
            obj["xl_spline_split_count"] = len(created) + 1
            obj["xl_spline_split_objects"] = ";".join(
                [o.name for o in created] + [obj.name])
            obj["xl_spline_split_digest"] = state_digest(binding_state(obj))
            pending.append((obj, original_before, snapshot_binding(obj, first),
                            "split_operator_original"))
            # No original modifier is removed until every real bind succeeds.
            for target, before, after, label in pending:
                for table in (_BIND_UNDO, _BIND_REDO):
                    saved = list(table[target.session_uid]) if target.session_uid in table else None
                    old_stacks.append((table, target.session_uid, saved))
                push_binding_undo(target, before, after, label)
        except (RuntimeError, ValueError, AttributeError, TypeError, KeyError,
                ReferenceError, IndexError, OverflowError) as exc:
            for table, name, saved in reversed(old_stacks):
                if saved is None:
                    table.pop(name, None)
                else:
                    table[name] = saved
            try:
                if original_before is not None:
                    if shared:
                        # The original mesh has never been written to.
                        for key in list(obj.keys()):
                            if str(key).startswith("xl_spline_"):
                                del obj[key]
                        for key, value in original_before["obj_props"].items():
                            obj[key] = value
                    elif snapshot_binding(obj, first) != original_before:
                        # bind_object leaves modifier inputs untouched in this mode.
                        rep = restore_binding(obj, original_before, restore_guide=False)
                        if rep.get("status") != "restored":
                            raise RuntimeError("无法还原原对象绑定数据")
            finally:
                if shared and obj.data != initial_mesh:
                    obj.data = initial_mesh
                for duplicate in reversed(created):
                    bpy.data.objects.remove(duplicate, do_unlink=True)
                for mesh in owned_meshes:
                    if mesh.users == 0:
                        bpy.data.meshes.remove(mesh)
                if old_stacks:
                    write_undo_summary()
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        for modifier in reversed(live[1:]):
            obj.modifiers.remove(modifier)
        self.report({"INFO"}, "已拆分为 %d 个独立对象并分别绑定" % (len(created) + 1))
        return {"FINISHED"}


def live_spline_modifiers(obj):
    """Enabled XL_样条约束 modifiers of an object, in stack order."""
    if obj is None or obj.type != "MESH":
        return []
    return [m for m in obj.modifiers
            if m.type == "NODES" and m.node_group is not None
            and m.node_group.name.split(" [")[0] == "XL_样条约束"
            and (m.show_viewport or m.show_render)]


# R240 explicit undo stack for the persistent binding write.  Blender's own undo is
# disabled in background mode (bpy.ops.ed.undo() -> "context is incorrect"), so the
# operator that changes the binding records the exact pre/post state itself.  The
# stack is session-local on purpose: it is the immediate action history, not file data.
_BIND_UNDO = {}
_BIND_REDO = {}


UNDO_TEXT = "xl_spline_bind_undo.json"


def _snapshot_summary(snap):
    from .spline_binding import snapshot_digest
    return {"points": snap.get("points"), "mesh": snap.get("mesh_name"),
            "guide": snap.get("guide"), "digest": snapshot_digest(snap)}


def write_undo_summary():
    """Persist a digest-only undo/redo summary in a text datablock.

    The stack itself stays session-local (as in R240), but the summary is saved with the
    .blend so an independent cold-open reviewer can see which explicit rebinds happened,
    without loading any geometry.
    """
    import hashlib
    import json
    from datetime import datetime

    summary = {"schema": "xl-c4d-dsh-r241-undo-summary-v1",
               "at": datetime.now().isoformat(timespec="seconds"),
               "native_undo": ("background bpy.ops.ed.undo() -> context is incorrect; "
                               "the explicit stack is the supported path"),
               "objects": []}
    names = {ob.session_uid: ob.name for ob in bpy.data.objects}
    for uid in sorted(set(_BIND_UNDO) | set(_BIND_REDO)):
        name = names.get(uid)
        if name is None:
            continue
        undo = _BIND_UNDO.get(uid) or []
        redo = _BIND_REDO.get(uid) or []
        summary["objects"].append({
            "object": name, "undo_depth": len(undo), "redo_depth": len(redo),
            "undo": [{"label": e["label"], "before": _snapshot_summary(e["before"]),
                      "after": _snapshot_summary(e["after"])} for e in undo[-4:]],
            "redo": [{"label": e["label"], "before": _snapshot_summary(e["before"]),
                      "after": _snapshot_summary(e["after"])} for e in redo[-4:]],
        })
    blob = json.dumps(summary, ensure_ascii=False, indent=1)
    text = bpy.data.texts.get(UNDO_TEXT)
    if text is None:
        text = bpy.data.texts.new(UNDO_TEXT)
    text.clear()
    text.write(blob)
    scene = getattr(bpy.context, "scene", None)
    if scene is not None:
        scene["xl_spline_undo_objects"] = len(summary["objects"])
        scene["xl_spline_undo_digest"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
    return summary


def _guide_uids(snapshot):
    refs = {}
    for field in ("guide", "owner_guide"):
        name = snapshot.get(field)
        if name:
            target = bpy.data.objects.get(name)
            refs[field] = target.session_uid if target is not None else None
    return refs


def _restore_history(obj, entry, key):
    from .spline_binding import restore_binding
    snap = dict(entry[key])
    # Preserve the bind-time name inside mesh_props as the lookup key for the
    # original raw rail snapshot. Only resolve the two live object references.
    refs = entry["guide_ids"][key]
    if refs:
        live = {ob.session_uid: ob for ob in bpy.data.objects if ob.type == "CURVE"}
        for field, uid in refs.items():
            target = live.get(uid)
            if target is None:
                return {"status": "missing_or_invalid_guide"}
            snap[field] = target.name
    return restore_binding(obj, snap)


def push_binding_undo(obj, before, after, label):
    if obj is None:
        return 0
    _BIND_UNDO.setdefault(obj.session_uid, []).append(
        {"before": before, "after": after, "label": str(label),
         "guide_ids": {"before": _guide_uids(before), "after": _guide_uids(after)}})
    _BIND_REDO.pop(obj.session_uid, None)
    obj["xl_spline_undo_depth"] = len(_BIND_UNDO[obj.session_uid])
    obj["xl_spline_redo_depth"] = 0
    write_undo_summary()
    return len(_BIND_UNDO[obj.session_uid])


def binding_undo_available(obj):
    return bool(obj is not None and _BIND_UNDO.get(obj.session_uid))


def binding_redo_available(obj):
    return bool(obj is not None and _BIND_REDO.get(obj.session_uid))


class OBJECT_OT_xl_undo_spline_rebind(bpy.types.Operator):
    bl_idname = "object.xl_undo_spline_rebind"
    bl_label = "撤销样条重绑"
    bl_description = "恢复上一次显式重绑前的绑定属性、导轨输入和对象状态（会话内显式栈）"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == "MESH"

    def execute(self, context):
        from .spline_binding import restore_binding

        obj = context.active_object
        stack = _BIND_UNDO.get(obj.session_uid) or []
        if not stack:
            self.report({"ERROR"}, "没有可撤销的重绑")
            return {"CANCELLED"}
        entry = stack[-1]
        report = _restore_history(obj, entry, "before")
        if report.get("status") != "restored":
            self.report({"ERROR"}, "撤销失败：%s" % report.get("status"))
            return {"CANCELLED"}
        stack.pop()
        _BIND_REDO.setdefault(obj.session_uid, []).append(entry)
        obj["xl_spline_undo_depth"] = len(stack)
        obj["xl_spline_redo_depth"] = len(_BIND_REDO[obj.session_uid])
        obj["xl_spline_undo_status"] = "restored"
        write_undo_summary()
        self.report({"INFO"}, "已撤销重绑：%s" % entry.get("label"))
        return {"FINISHED"}


class OBJECT_OT_xl_redo_spline_rebind(bpy.types.Operator):
    bl_idname = "object.xl_redo_spline_rebind"
    bl_label = "重做样条重绑"
    bl_description = "重新应用被撤销的那一次显式重绑"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == "MESH"

    def execute(self, context):
        from .spline_binding import restore_binding

        obj = context.active_object
        stack = _BIND_REDO.get(obj.session_uid) or []
        if not stack:
            self.report({"ERROR"}, "没有可重做的重绑")
            return {"CANCELLED"}
        entry = stack[-1]
        report = _restore_history(obj, entry, "after")
        if report.get("status") != "restored":
            self.report({"ERROR"}, "重做失败：%s" % report.get("status"))
            return {"CANCELLED"}
        stack.pop()
        _BIND_UNDO.setdefault(obj.session_uid, []).append(entry)
        obj["xl_spline_undo_depth"] = len(_BIND_UNDO[obj.session_uid])
        obj["xl_spline_redo_depth"] = len(stack)
        obj["xl_spline_redo_status"] = "restored"
        write_undo_summary()
        self.report({"INFO"}, "已重做重绑：%s" % entry.get("label"))
        return {"FINISHED"}


class OBJECT_OT_xl_rebind_spline_binding(bpy.types.Operator):
    bl_idname = "object.xl_rebind_spline_binding"
    bl_label = "重绑样条约束"
    bl_description = ("按当前输入网格和当前导轨显式重写持久绑定属性；"
                      "站吸附为默认，截面保持为显式选项")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(
        name="修改器",
        description="要重绑的 XL_样条约束 修改器名（多修改器对象必须指定）",
    )
    section_mode: EnumProperty(
        name="截面模式",
        items=(("SNAP", "站吸附（默认）", "在轨点落站、截面点挂最近站"),
               ("HOLD", "截面保持", "截面点挂各自垂足，显式实验选项")),
        default="SNAP",
    )
    single_follow: BoolProperty(
        name="单轨使用绑定跟随（实验）",
        description=("R241 FIT96：单轨默认走原适配；勾选后显式重绑会在完整范围、零偏移时"
                     "使用已存绑定站点。多轨不受此开关影响"),
        default=False,
    )

    @classmethod
    def poll(cls, context):
        return (context.active_object is not None
                and context.active_object.type == "MESH")

    def execute(self, context):
        from .spline_binding import SECTION_HOLD, SECTION_SNAP, bind_object

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if not live:
            self.report({"ERROR"}, "没有启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        if self.modifier_name:
            modifier = next((m for m in live if m.name == self.modifier_name), None)
            if modifier is None:
                self.report(
                    {"ERROR"},
                    "找不到启用中的 XL_样条约束 修改器：%s（可用：%s）"
                    % (self.modifier_name, "、".join(m.name for m in live)),
                )
                return {"CANCELLED"}
        elif len(live) == 1:
            modifier = live[0]
        else:
            # Never silently take live[0]: the persisted binding is stored on the
            # shared original mesh, so a multi-modifier object must say which
            # modifier's guide is being bound (or be split into separate objects).
            self.report(
                {"ERROR"},
                "对象有 %d 个启用的 XL_样条约束；持久绑定按网格共享，"
                "请使用逐修改器入口或拆分为独立对象" % len(live),
            )
            return {"CANCELLED"}
        mode = SECTION_HOLD if self.section_mode == "HOLD" else SECTION_SNAP
        from .spline_binding import snapshot_binding
        snapshot_before = snapshot_binding(obj, modifier)
        if snapshot_before.get("unsupported_backup"):
            self.report({"ERROR"}, "绑定属性类型异常，无法保留撤销数据。请先检查网格属性。")
            return {"CANCELLED"}
        source_item = _spline_constraint_source(modifier.node_group)
        proposed = _pick_spline_guide(list(context.selected_objects), obj, obj)
        reason = _guide_shape_error(proposed)
        if reason:
            self.report({"WARNING"}, reason)
            return {"CANCELLED"}
        guide_switched = False
        if source_item is not None and proposed is not None:
            set_modifier_input(modifier, source_item.identifier, proposed)
            guide_switched = True
        report = bind_object(obj, modifier, modifier.node_group, force=True,
                             source="operator_rebind_" + mode, section_mode=mode,
                             single_follow=bool(self.single_follow))
        if report.get("status") != "bound":
            from .spline_binding import restore_binding
            restored = restore_binding(obj, snapshot_before)
            if restored.get("status") != "restored":
                self.report({"ERROR"}, "重绑未完成，无法还原原绑定，请检查导轨和网格属性")
            else:
                self.report({"WARNING"}, "无法绑定所选导轨，已恢复原绑定")
            return {"CANCELLED"}
        obj["xl_spline_bind_status"] = str(report.get("status"))
        obj["xl_spline_rebind_modifier"] = modifier.name
        obj["xl_spline_rebind_section_mode"] = mode
        obj["xl_spline_rebind_guide_switched"] = bool(guide_switched)
        obj["xl_spline_rebind_single_follow"] = bool(self.single_follow)
        obj["xl_spline_single_follow"] = report.get("single_follow_now")
        if len(live) > 1:
            obj["xl_spline_rebind_multi_warning"] = (
                "网格共享绑定；本次重绑会同时影响 %d 个启用的 XL_样条约束" % len(live))
        obj.update_tag()
        if report.get("status") == "bound":
            # Record the exact post state, including the object properties written above;
            # R241 proved that an entry taken before them cannot be reproduced by redo.
            push_binding_undo(obj, snapshot_before,
                              snapshot_binding(obj, modifier),
                              "operator_rebind_" + mode)
        self.report({"INFO"}, "重绑 %s（%s）：%s 点" % (
            modifier.name, mode, report.get("ok")))
        return {"FINISHED"}


class OBJECT_OT_xl_toggle_single_follow(bpy.types.Operator):
    bl_idname = "object.xl_toggle_single_follow"
    bl_label = "切换单轨绑定跟随（实验）"
    bl_description = ("R241 FIT96：单轨在完整范围、零偏移时默认走原适配；开启后才使用已存绑定"
                      "站点。多轨始终跟随，不受此开关影响")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(name="修改器", description="要切换的 XL_样条约束 修改器名")

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == "MESH"

    def execute(self, context):
        from .spline_binding import get_single_follow, set_single_follow

        obj = context.active_object
        live = live_spline_modifiers(obj)
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        current = get_single_follow(modifier)
        if current is None:
            self.report({"ERROR"}, "当前库没有单轨跟随开关，请先使用 R241 库")
            return {"CANCELLED"}
        set_single_follow(modifier, not current)
        now = get_single_follow(modifier)
        obj["xl_spline_single_follow"] = bool(now)
        obj["xl_spline_single_follow_modifier"] = modifier.name
        obj.update_tag()
        self.report({"INFO"}, "单轨绑定跟随：%s" % ("开" if now else "关"))
        return {"FINISHED"}


class OBJECT_OT_xl_backfill_reorder_snapshot(bpy.types.Operator):
    bl_idname = "object.xl_backfill_reorder_snapshot"
    bl_label = "回填重排快照"
    bl_description = ("R242：为 R239 及更早的持久绑定补写导轨控制点快照；仅当导轨结构与"
                      "绑定时一致才写入，绑定载荷不变")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(name="修改器",
                                 description="要回填的 XL_样条约束 修改器名")

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == "MESH"

    def execute(self, context):
        from .spline_binding import backfill_snapshot

        obj = context.active_object
        live = live_spline_modifiers(obj)
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        report = backfill_snapshot(obj)
        obj["xl_spline_backfill_status"] = str(report.get("status"))
        obj["xl_spline_backfill_payload_unchanged"] = bool(report.get("payload_unchanged"))
        obj.update_tag()
        if report.get("status") != "backfilled":
            self.report({"ERROR"}, "未回填：%s" % report.get("status"))
            return {"CANCELLED"}
        self.report({"INFO"}, "已回填 %s 条轨 %s 点；绑定载荷未改" % (
            report.get("tracks"), report.get("points")))
        return {"FINISHED"}


from .spline_cloner_presets import (OBJECT_OT_xl_spline_cloner_preset, NODE_OT_xl_along_spline_preset, NODE_OT_xl_change_spline_range, NODE_OT_xl_locate_cloner_handle_host)


from .node_bind_rails import NODE_OT_xl_bind_spline_rails, NODE_OT_xl_link_guide_space, NODE_OT_xl_repair_guide_space, NODE_OT_xl_relative_guide

from .radial_import import OBJECT_OT_xl_radial_coordinates

from .object_field_node import NODE_OT_xl_object_field_falloff

classes = (
    NODE_OT_xl_object_field_falloff,
    OBJECT_OT_xl_nested_extrude,
    OBJECT_OT_xl_radial_coordinates,
    NODE_OT_xl_bind_spline_rails,
    NODE_OT_xl_link_guide_space,
    NODE_OT_xl_repair_guide_space,
    NODE_OT_xl_relative_guide,
    OBJECT_OT_xl_create_primitive,
    OBJECT_OT_xl_apply_c4d_node_group,
    OBJECT_OT_xl_fracture_v2,
    OBJECT_OT_xl_spline_cloner_preset,
    NODE_OT_xl_along_spline_preset,
    NODE_OT_xl_change_spline_range,
    NODE_OT_xl_locate_cloner_handle_host,
    OBJECT_OT_xl_rebind_spline_binding,
    OBJECT_OT_xl_undo_spline_rebind,
    OBJECT_OT_xl_redo_spline_rebind,
    OBJECT_OT_xl_split_spline_bindings,
    OBJECT_OT_xl_toggle_single_follow,
    OBJECT_OT_xl_backfill_reorder_snapshot,
    OBJECT_OT_xl_duplicate_modifier,
    OBJECT_OT_xl_make_basic_contour_single_user,
    OBJECT_OT_xl_enable_object_falloff,
    OBJECT_OT_xl_repair_sphere_alias,
    PREFERENCES_OT_xl_open_addon,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
"""In-place Spline Field upgrade for a verified stable interface."""
import bpy

from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry, set_modifier_input

KEY = "xl_c4d_tool_asset_revision"
OLD = "20261208-spline-native-editable-radius-v5"
NEW = "20261209-spline-protect-stable-id-alias-v5"
COMPATIBLE_SOURCES = {OLD, "20261209-spline-short-open-direction-v4"}


def _shape(group):
    return {x.identifier: (x.name, x.socket_type) for x in group.interface.items_tree
            if x.item_type == "SOCKET" and x.in_out == "INPUT"
            and x.socket_type not in {"NodeSocketGeometry", "NodeSocketVirtual"}}


def _stored(m, key):
    e = modifier_input_entry(m, key)
    if e is None:
        use = bool(m.get(key + "_use_attribute", False))
        name = m.get(key + "_attribute_name", "")
    else:
        use = bool(getattr(e, "use_attribute", False))
        name = getattr(e, "attribute_name", "")
    value = get_modifier_input(m, key)
    if value is not None and not isinstance(value, (int, float, bool, str, bpy.types.ID)):
        value = tuple(value)
    return value, use, name


def _restore(m, key, data):
    val, use, name = data
    e = modifier_input_entry(m, key)
    if val is not None or e is not None:
        set_modifier_input(m, key, val)
    if e is not None and hasattr(e, "use_attribute") and hasattr(e, "attribute_name"):
        e.attribute_name = name
        e.use_attribute = use
    elif e is None:
        if use or name:
            m[key + "_attribute_name"] = name
        if use:
            m[key + "_use_attribute"] = True
    if _stored(m, key) != data:
        raise RuntimeError("样条域原控件读回不一致：" + key)


_ALONG_CURVE = "沿程衰减曲线"
_MAP_KEYS = (
    "use_clip", "clip_min_x", "clip_min_y", "clip_max_x", "clip_max_y",
    "extend", "tone", "black_level", "white_level",
)


def _mapping(root):
    matches = [
        (n, n.node_tree.nodes.get(_ALONG_CURVE))
        for n in root.nodes
        if getattr(n, "node_tree", None) is not None
        and n.node_tree.nodes.get(_ALONG_CURVE) is not None
    ]
    if len(matches) != 1 or matches[0][1].bl_idname != "ShaderNodeFloatCurve":
        raise RuntimeError("不能识别旧样条域的作者沿程曲线")
    return matches[0]


def _map_state(mapping):
    def plain(value):
        return value if isinstance(value, (str, bool, int, float)) else tuple(value)
    return (
        {k: plain(getattr(mapping, k)) for k in _MAP_KEYS if hasattr(mapping, k)},
        tuple(tuple((tuple(p.location), p.handle_type) for p in c.points) for c in mapping.curves),
    )


def _apply_map(curve_node, state):
    mapping = curve_node.mapping
    settings, curves = state
    if len(curves) != len(mapping.curves) or any(len(row) < 2 for row in curves):
        raise RuntimeError("原曲线的通道数不匹配")
    # Restore authored points first and clip configuration last, since
    # CurveMapping can otherwise constrain insertion to the old clip bounds.
    if "use_clip" in settings:
        mapping.use_clip = False
    for c, points in zip(mapping.curves, curves, strict=True):
        for p in list(c.points)[1:-1]:
            c.points.remove(p)
        c.points[0].location = points[0][0]
        c.points[-1].location = points[-1][0]
        for location, _ in points[1:-1]:
            c.points.new(*location)
        mapping.update()
        for p, (loc, kind) in zip(c.points, points, strict=True):
            p.location = loc
            p.handle_type = kind
    for k in ("x", "y"):
        lo, hi = "clip_min_" + k, "clip_max_" + k
        if lo in settings and hi in settings:
            setattr(mapping, hi, max(settings[hi], getattr(mapping, hi)))
            setattr(mapping, lo, settings[lo])
            setattr(mapping, hi, settings[hi])
    for k in _MAP_KEYS:
        if k in settings and not k.startswith("clip_"):
            setattr(mapping, k, settings[k])
    mapping.update()
    if _map_state(mapping) != state:
        raise RuntimeError("作者沿程曲线未能逐项保留")


def _target_for_layer(group, old, created):
    _, old_curve = _mapping(old)
    _, stock_curve = _mapping(group)
    state = _map_state(old_curve.mapping)
    if state == _map_state(stock_curve.mapping):
        return group
    root = group.copy()
    root.name = "XL_样条域 [保留作者沿程曲线]"
    root.use_fake_user = False
    if root.asset_data is not None:
        root.asset_clear()
    created.append(root)
    local, _ = _mapping(root)
    core = local.node_tree.copy()
    core.use_fake_user = False
    if core.asset_data is not None:
        core.asset_clear()
    created.append(core)
    local.node_tree = core
    _, new_curve = _mapping(root)
    _apply_map(new_curve, state)
    for i, (a, b) in enumerate(zip(old_curve.mapping.curves, new_curve.mapping.curves, strict=True)):
        xs = [j / 64.0 for j in range(65)] + [p[0][0] for p in state[1][i]]
        if any(abs(old_curve.mapping.evaluate(a, x) - new_curve.mapping.evaluate(b, x)) > 2e-7 for x in xs):
            raise RuntimeError("作者沿程曲线迁移后求值不一致")
    core.update_tag()
    root.update_tag()
    return root


def upgrade_equal_interface(obj, candidates, group):
    """Retain the live modifier identity, name, paths, visibility and relative stack order."""
    if group.get(KEY) != NEW or not candidates or any(m.node_group.get(KEY) not in COMPATIBLE_SOURCES for m in candidates):
        return False
    target = _shape(group)
    pending = []
    for m in candidates:
        old = m.node_group
        if _shape(old) != target:
            raise RuntimeError("样条域接口标识不一致，无法原位迁移")
        pending.append((m, old, {k: _stored(m, k) for k in target}))

    backups, applied, created = [], [], []
    try:
        targets = {m: _target_for_layer(group, old, created) for m, old, _ in pending}
        for m, old, settings in pending:
            backup = obj.modifiers.new(name=m.name + " · 旧版备份", type="NODES")
            backups.append(backup)
            backup.show_viewport = backup.show_render = False
            backup.show_in_editmode = m.show_in_editmode
            backup.show_expanded = m.show_expanded
            backup.node_group = old
            for k, v in settings.items():
                _restore(backup, k, v)
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(backup), order.index(m))
        for m, old, settings in pending:
            applied.append((m, old, settings))
            m.node_group = targets[m]
            for k, v in settings.items():
                _restore(m, k, v)
        obj.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        for m, old, settings in reversed(applied):
            m.node_group = old
            for k, v in settings.items():
                _restore(m, k, v)
        for backup in reversed(backups):
            obj.modifiers.remove(backup)
        for t in created:
            if not t.users:
                bpy.data.node_groups.remove(t)
        obj.update_tag()
        raise
    return True

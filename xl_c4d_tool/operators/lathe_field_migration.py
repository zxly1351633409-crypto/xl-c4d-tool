"""In-place Rotation upgrade for a verified stable interface."""
import bpy

from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry, set_modifier_input

KEY = "xl_c4d_tool_asset_revision"
OLD = "20261208-lathe-positive-open-bezier-taper-v14"
NEW = "20261209-lathe-compound-welded-rigid-radial-offset-v23"
OPTIONAL_CAP = "实验四边面封盖"
COMPATIBLE_SOURCES = {OLD, "20261209-lathe-compound-exact-radial-offset-v22", "20261209-lathe-compound-nonrigid-exact-full-v21", "20261209-lathe-compound-rigid-full-recovery-v20", "20261209-lathe-live-quad-caps-private-v19", "20261209-lathe-signed-welded-full-poly-v18", "20261209-lathe-open-bezier-reverse-taper-v17", "20261208-lathe-bezier-cap-station-taper-v16"}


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
        raise RuntimeError("旋转原控件读回不一致：" + key)


def upgrade_equal_interface(obj, candidates, group):
    """Retain the live modifier identity, name, paths, visibility and relative stack order."""
    if group.get(KEY) != NEW or not candidates or any(m.node_group.get(KEY) not in COMPATIBLE_SOURCES for m in candidates):
        return False
    target = _shape(group)
    extra = [k for k, port in target.items() if port == (OPTIONAL_CAP, "NodeSocketBool")]
    if len(extra) != 1:
        raise RuntimeError("旋转独立四边面开关不存在")
    socket, = [t for t in group.interface.items_tree if getattr(t, "identifier", None) == extra[0]]
    if socket.default_value:
        raise RuntimeError("旋转独立四边面开关不能默认开启")
    without_extra = {k: v for k, v in target.items() if k != extra[0]}
    pending = []
    for m in candidates:
        old = m.node_group
        old_shape = _shape(old)
        if old_shape not in (target, without_extra):
            raise RuntimeError("旋转接口标识不一致，无法原位迁移")
        pending.append((m, old, {k: _stored(m, k) for k in old_shape}))

    backups, applied = [], []
    try:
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
            m.node_group = group
            if extra[0] not in settings:
                set_modifier_input(m, extra[0], False)
                if get_modifier_input(m, extra[0]) is not False:
                    raise RuntimeError("旧版旋转工程需要保留原封盖")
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
        obj.update_tag()
        raise
    return True

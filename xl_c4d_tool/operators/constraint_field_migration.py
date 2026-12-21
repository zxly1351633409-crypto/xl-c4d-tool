"""Preserve links, authored controls and animation on the known live-guide upgrade."""
import bpy

from ..utils.modifier_inputs import modifier_input_entry
from .basic_field_migration import _comparable, _inputs, _stored, _write

ROOT = "XL_样条约束"
KEY = "xl_c4d_tool_asset_revision"
OLDER = {"20261214-constraint-bind-r325-v1", "20261208-constraint-inclusive-start-v3", "20261203-constraint-live-guide-v3", "20261203-constraint-zero-span-v2"}
def current_revision():
    from ..utils.modifier_library import expected_group_revision
    value = expected_group_revision(ROOT)
    if not value:
        raise RuntimeError("无法确认样条约束的资源版本")
    return value



def _is_constraint_backup(name):
    _, marker, suffix = name.rpartition(" · 旧版备份")
    return bool(marker and (not suffix or suffix.startswith(".") and suffix[1:].isdigit()))


def upgrade_constraint_stack(obj, group, proposed_guide=None):
    CURRENT = current_revision()
    if group.get(KEY) != CURRENT:
        return None
    known = [
        m for m in obj.modifiers if m.type == "NODES" and m.node_group is not None
        and m.node_group.name.split(" [")[0] == ROOT
        and m.node_group.get(KEY) in OLDER | {CURRENT}
    ]
    eligible = [m for m in known if m.node_group.get(KEY) in OLDER
                and (m.show_viewport or m.show_render)]
    if not eligible and not any(m.node_group.get(KEY) == CURRENT for m in known):
        # Artist-muted pre-upgrade stacks must stay muted. Treating this as a
        # first add creates a new enabled layer and deforms the object.
        # Never select conventional disabled rollback backups here.
        eligible = [m for m in known if not _is_constraint_backup(m.name)]
    if not eligible:
        # A current but deliberately muted layer must not be replaced by a
        # freshly enabled constraint on the next panel invocation.
        if any(t.node_group.get(KEY) == CURRENT and not _is_constraint_backup(t.name)
               and not t.show_viewport and not t.show_render for t in known):
            return ()
        return None
    inputs = _inputs(group)
    source = "Socket_1"
    if inputs.get(source) != ("样条", "NodeSocketObject"):
        raise RuntimeError("新版样条约束缺少已验证的导轨输入")

    # Stage every eligible layer before changing any object state. Modifier
    # identity and input IDs are animation paths, so never append replacements.
    tasks = []
    for m in eligible:
        old = m.node_group
        if _inputs(old) != inputs:
            raise RuntimeError("旧样条约束的已保存接口和新版不匹配")
        original = {}
        internal_only = []
        for k in inputs:
            if (inputs[k][1] == "NodeSocketMatrix" and bpy.app.version >= (5, 3, 0)
                    and modifier_input_entry(m, k) is None):
                internal_only.append(k)
                continue
            try:
                value, use_attribute, name = _stored(m, k)
            except (AttributeError, TypeError, RuntimeError) as exc:
                raise RuntimeError(f"无法读回原输入 {k} {inputs[k]}: {exc}") from exc
            original[k] = (_comparable(value), use_attribute, name)
        current = dict(original)
        if current[source][0] is None and proposed_guide is not None:
            current[source] = (proposed_guide, *current[source][1:])
        tasks.append((m, old, original, current, internal_only))

    backups = []
    swapped = []
    try:
        for m, old, original, _current, internal_only in tasks:
            backup = obj.modifiers.new(name=m.name + " · 旧版备份", type="NODES")
            backups.append(backup)
            backup.show_viewport = backup.show_render = False
            backup.show_in_editmode = m.show_in_editmode
            backup.show_expanded = m.show_expanded
            backup.node_group = old
            if any(modifier_input_entry(backup, k) is not None for k in internal_only):
                raise RuntimeError("旧样条约束存在无法确认的内部矩阵输入")
            for k, value in original.items():
                _write(backup, k, value)
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(backup), order.index(m))
        for m, old, original, current, internal_only in tasks:
            swapped.append((m, old, original))
            m.node_group = group
            if any(modifier_input_entry(m, k) is not None for k in internal_only):
                raise RuntimeError("新版样条约束内部矩阵输入变成了修改器控件")
            for k, value in current.items():
                _write(m, k, value)
        obj.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        for m, old, original in reversed(swapped):
            m.node_group = old
            for k, value in original.items():
                _write(m, k, value)
        for backup in reversed(backups):
            obj.modifiers.remove(backup)
        obj.update_tag()
        raise
    return tuple(eligible)

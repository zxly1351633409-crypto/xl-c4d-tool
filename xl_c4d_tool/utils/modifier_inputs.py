"""Geometry Nodes modifier interface compatibility for Blender 5.1/5.2.

Blender 5.2 moved node-group interface values from modifier ID properties to
``modifier.properties.inputs.<identifier>.value``.  Keep all callers behind
this small adapter so the 5.1 stable file format remains readable.
"""

from __future__ import annotations


_MISSING = object()


def field_driven(modifier, identifier):
    """Check the current RNA mode and the legacy ID-property toggle."""
    item = modifier_input_entry(modifier, identifier)
    if item is not None:
        return (getattr(item, "type", None) in {"ATTRIBUTE", "LAYER"}
                or bool(getattr(item, "use_attribute", False)))
    return bool(modifier.get(identifier + "_use_attribute", False))


def modifier_input_entry(modifier, identifier):
    """Return Blender 5.2's dynamic input entry, or ``None`` on older builds."""
    interface = getattr(modifier, "properties", None)
    inputs = getattr(interface, "inputs", None)
    if inputs is None:
        return None
    try:
        entry = getattr(inputs, identifier)
    except (AttributeError, TypeError):
        return None
    return entry if hasattr(entry, "value") else None


def get_modifier_input(modifier, identifier, default=None):
    """Read a node-group input value on Blender 5.1 or 5.2."""
    entry = modifier_input_entry(modifier, identifier)
    if entry is not None:
        return entry.value
    try:
        return modifier.get(identifier, default)
    except (AttributeError, TypeError, RuntimeError):
        return default


def set_modifier_input(modifier, identifier, value):
    """Set a node-group input value and return the value that was assigned."""
    entry = modifier_input_entry(modifier, identifier)
    if entry is not None:
        # R1505: a MENU socket only accepts the enum identifier, but the public
        # panel shows the label. Accept either and write the identifier.
        if isinstance(value, str):
            try:
                items = getattr(entry, "enum_items", None) or []
                value = next((it.identifier for it in items if it.name == value), value)
            except (AttributeError, TypeError):
                pass
        entry.value = value
        # Dynamic RNA inputs in Blender 5.2 do not always invalidate the owner.
        # Tag after assignment so image/float updates reach evaluated geometry.
        owner = getattr(modifier, "id_data", None)
        if owner is not None and hasattr(owner, "update_tag"):
            owner.update_tag()
        return value
    try:
        modifier[identifier] = value
    except (AttributeError, KeyError, TypeError, RuntimeError) as exc:
        raise RuntimeError(
            f"修改器 {modifier.name!r} 没有可写输入 {identifier!r}"
        ) from exc
    return value


def has_modifier_input(modifier, identifier):
    """Return whether a node-group interface input exists on the modifier."""
    if modifier_input_entry(modifier, identifier) is not None:
        return True
    try:
        return modifier.get(identifier, _MISSING) is not _MISSING
    except (AttributeError, TypeError, RuntimeError):
        return False

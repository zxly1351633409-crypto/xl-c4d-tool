"""Refresh this add-on's image GN inputs after Blender 5.2 UI selection.

The observer never writes parameters or reads image files/pixels. It tags an
owner only when an image signature changes, including image removal.
"""
from __future__ import annotations
import bpy
from bpy.app.handlers import persistent

_INTERVAL = 0.5
_SIGNATURES = {}
_TARGETS = ("XL_置换", "XL_浮雕")
_IN_TICK = False
_TIMER_KEY = "xl_c4d_tool.displace_image_refresh.timer"


def _image_socket(group):
    return next((s for s in group.interface.items_tree
                 if getattr(s, "item_type", None) == "SOCKET"
                 and s.in_out == "INPUT" and s.socket_type == "NodeSocketImage"
                 and s.name == "图像"), None)


def _image_value(modifier, identifier):
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    entry = getattr(inputs, identifier, None) if inputs is not None else None
    return entry.value if entry is not None and hasattr(entry, "value") else modifier.get(identifier)


def _signature(image):
    if image is None:
        return None
    return (image.as_pointer(), image.filepath, image.source, image.has_data,
            tuple(image.size), image.colorspace_settings.name)


def _observe():
    if bpy.app.is_job_running("RENDER"):
        return _INTERVAL
    seen = set()
    dirty_owners = set()
    for obj in bpy.data.objects:
        for modifier in obj.modifiers:
            if modifier.type != "NODES":
                continue
            group = modifier.node_group
            if group is None or not group.name.startswith(_TARGETS):
                continue
            socket = _image_socket(group)
            if socket is None:
                continue
            key = (obj.as_pointer(), modifier.as_pointer(), group.as_pointer())
            seen.add(key)
            try:
                signature = _signature(_image_value(modifier, socket.identifier))
            except (AttributeError, ReferenceError, RuntimeError, TypeError):
                continue
            previous = _SIGNATURES.get(key)
            if key not in _SIGNATURES or signature != previous:
                if signature is not None or previous is not None:
                    dirty_owners.add(obj)
                _SIGNATURES[key] = signature
    for key in set(_SIGNATURES).difference(seen):
        del _SIGNATURES[key]
    _refresh_owners(dirty_owners)
    return _INTERVAL


def _refresh_owners(dirty_owners):
    for obj in dirty_owners:
        obj.update_tag()
    if dirty_owners:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type in {"VIEW_3D", "PROPERTIES", "NODE_EDITOR"}:
                    area.tag_redraw()


def _tick():
    global _IN_TICK
    if _IN_TICK:
        return _INTERVAL
    _IN_TICK = True
    try:
        return _observe()
    finally:
        _IN_TICK = False


@persistent
def _on_load(_unused):
    _SIGNATURES.clear()


def register():
    _SIGNATURES.clear()
    previous = bpy.app.driver_namespace.get(_TIMER_KEY)
    if previous is not None and previous is not _tick and bpy.app.timers.is_registered(previous):
        bpy.app.timers.unregister(previous)
    bpy.app.driver_namespace[_TIMER_KEY] = _tick
    for handler in list(bpy.app.handlers.load_post):
        if handler.__module__ == __name__ and handler.__name__ == "_on_load":
            bpy.app.handlers.load_post.remove(handler)
    bpy.app.handlers.load_post.append(_on_load)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=_INTERVAL, persistent=True)


def unregister():
    for handler in list(bpy.app.handlers.load_post):
        if handler.__module__ == __name__ and handler.__name__ == "_on_load":
            bpy.app.handlers.load_post.remove(handler)
    if bpy.app.driver_namespace.get(_TIMER_KEY) is _tick:
        bpy.app.driver_namespace.pop(_TIMER_KEY, None)
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    _SIGNATURES.clear()

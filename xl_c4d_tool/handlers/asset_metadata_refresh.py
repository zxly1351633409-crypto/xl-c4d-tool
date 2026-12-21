"""One-shot asset metadata migration for old cached public node groups."""

from __future__ import annotations

import bpy
from bpy.app.handlers import persistent

from ..utils.asset_metadata import restore_missing_asset_metadata


LAST_REPORT = None
_PENDING_TIMER = False


def restore_asset_metadata():
    global LAST_REPORT
    LAST_REPORT = restore_missing_asset_metadata()
    return LAST_REPORT


def _data_is_restricted():
    """Add-on enable exposes _RestrictData until Blender returns to its loop."""
    return not hasattr(bpy.data, "node_groups")


def _deferred_restore():
    """Run once on Blender's first normal main-thread timer event."""
    global _PENDING_TIMER, LAST_REPORT
    _PENDING_TIMER = False
    if _data_is_restricted():
        LAST_REPORT = {"status": "deferred", "reason": "restrict_data_pending"}
        return None
    restore_asset_metadata()
    # A timer callback must return None (not the report dict) to unregister.
    return None


def _schedule_deferred_restore():
    global _PENDING_TIMER, LAST_REPORT
    if not bpy.app.timers.is_registered(_deferred_restore):
        bpy.app.timers.register(_deferred_restore, first_interval=0.0)
    _PENDING_TIMER = True
    LAST_REPORT = {"status": "deferred", "reason": "restrict_data"}
    return LAST_REPORT


@persistent
def _on_load(_unused):
    return restore_asset_metadata()


def _remove_own_handlers():
    for handler in list(bpy.app.handlers.load_post):
        if handler is _on_load or (
            getattr(handler, "__module__", None) == __name__ and
            getattr(handler, "__name__", None) == "_on_load"
        ):
            bpy.app.handlers.load_post.remove(handler)


def register():
    _remove_own_handlers()
    bpy.app.handlers.load_post.append(_on_load)
    if _data_is_restricted():
        return _schedule_deferred_restore()
    return restore_asset_metadata()


def unregister():
    global _PENDING_TIMER
    _remove_own_handlers()
    if bpy.app.timers.is_registered(_deferred_restore):
        bpy.app.timers.unregister(_deferred_restore)
    _PENDING_TIMER = False

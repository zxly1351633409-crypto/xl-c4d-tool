"""R240: refresh the structural reorder gate after guide edits.

The binding itself is static, so the same-count permutation check has to run from
Python.  This handler runs after depsgraph updates (throttled) over meshes that carry
the v6 contract and a rail snapshot; check_reorder itself is idempotent and only
writes when a flag changes.  It is deliberately cheap: objects without the v6 rev or
the snapshot are skipped after two ID-property reads.
"""
from __future__ import annotations

import time

import bpy

_THROTTLE_S = 0.4
_LAST = 0.0
_BUSY = False
_STATS = {"calls": 0, "objects": 0, "changed": 0, "errors": []}


def _handler(_scene, _depsgraph):
    global _LAST, _BUSY
    if _BUSY:
        return
    now = time.monotonic()
    if now - _LAST < _THROTTLE_S:
        return
    _LAST = now
    _BUSY = True
    try:
        from ..operators import spline_binding as sb
        _STATS["calls"] += 1
        for obj in bpy.data.objects:
            if obj.type != "MESH" or obj.data is None:
                continue
            mesh = obj.data
            try:
                if mesh.get("xlmt_bind_rev") not in sb.REV_ACCEPTED:
                    continue
                if not mesh.get(sb.RAILS_PROP):
                    continue
                report = sb.check_reorder(obj)
                _STATS["objects"] += 1
                if report.get("changed"):
                    _STATS["changed"] += 1
            except Exception as exc:  # noqa: BLE001 - one bad object must not stop the rest
                if len(_STATS["errors"]) < 8:
                    _STATS["errors"].append("%s: %s: %s"
                                            % (getattr(obj, "name", "?"),
                                               type(exc).__name__, exc))
    finally:
        _BUSY = False


def register():
    if _handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_handler)


def unregister():
    if _handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_handler)


def stats():
    return {"calls": _STATS["calls"], "objects": _STATS["objects"],
            "changed": _STATS["changed"], "errors": list(_STATS["errors"]),
            "registered": _handler in bpy.app.handlers.depsgraph_update_post}


def reset_stats():
    _STATS["calls"] = 0
    _STATS["objects"] = 0
    _STATS["changed"] = 0
    _STATS["errors"].clear()

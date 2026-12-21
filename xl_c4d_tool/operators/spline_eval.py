"""R255: explicit evaluated-guide order check operator.

The XL graph samples the guide through Object Info, i.e. the evaluated object (modifiers
and drivers included).  Reading that geometry back is only safe outside a panel draw and
outside the depsgraph update handler, so the comparison lives in this explicit operator
and not in check_reorder()'s default path.  The panel shows the button for a bound guide
that carries modifiers/drivers; the automatic path keeps the R254 guide_dynamic
disclosure and writes nothing.
"""
from __future__ import annotations

import json

import bpy
from bpy.props import StringProperty


class OBJECT_OT_xl_check_reorder_evaluated(bpy.types.Operator):
    bl_idname = "object.xl_check_reorder_evaluated"
    bl_label = "按求值几何检查点序"
    bl_description = ("R255：在算子内显式读取导轨的求值几何（GeometrySet 曲线）并与绑定"
                      "快照比较；面板绘制与依赖图更新处理器不做求值")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(
        name="修改器",
        description="要核对的 XL_样条约束 修改器名",
    )

    @classmethod
    def poll(cls, context):
        return (context.active_object is not None
                and context.active_object.type == "MESH")

    def execute(self, context):
        from .spline_binding import check_reorder_evaluated

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if not live:
            self.report({"ERROR"}, "没有启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        report = check_reorder_evaluated(obj)
        obj["xl_spline_eval_check_status"] = str(report.get("status"))
        obj["xl_spline_eval_check_flagged"] = int(report.get("flagged_points") or 0)
        obj["xl_spline_eval_check_guide"] = str(report.get("guide") or "")
        obj["xl_spline_eval_check_evaluated"] = bool(report.get("guide_evaluated"))
        obj.update_tag()
        if report.get("status") not in ("ordered", "reordered", "rail_count_changed"):
            self.report({"ERROR"}, "按求值几何检查未完成：%s" % report.get("status"))
            return {"CANCELLED"}
        self.report({"INFO"}, "按求值几何检查：%s，标记 %s 点" % (
            report.get("status"), report.get("flagged_points")))
        return {"FINISHED"}


class OBJECT_OT_xl_check_fit_evaluated(bpy.types.Operator):
    bl_idname = "object.xl_check_fit_evaluated"
    bl_label = "按求值几何检查绑定"
    bl_description = ("R260：在算子内显式读取该修改器的 guide 求值几何，与绑定快照按轨比较；"
                      "多 live 时逐个修改器记录。绑定 guide 才判定，外来 guide 只报不判。"
                      "面板绘制不调用本检查")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(
        name="修改器",
        description="要核对的 XL_样条约束 修改器名",
    )

    @classmethod
    def poll(cls, context):
        return (context.active_object is not None
                and context.active_object.type == "MESH")

    def execute(self, context):
        from .spline_binding import FIT_EVAL_ROW_SCHEMA, fit_eval_check, prune_fit_eval_rows

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if not live:
            self.report({"ERROR"}, "没有启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        report = fit_eval_check(obj, modifier)
        tracks = report.get("tracks") or []
        reordered = report.get("reordered_tracks") or []
        size = report.get("size_changed_tracks") or []
        obj["xl_spline_fit_eval_status"] = str(report.get("status") or "")
        obj["xl_spline_fit_eval_modifier"] = str(report.get("modifier") or "")
        obj["xl_spline_fit_eval_guide"] = str(report.get("guide") or "")
        obj["xl_spline_fit_eval_source"] = str(report.get("source") or "")
        obj["xl_spline_fit_eval_eval_status"] = str(report.get("eval_status") or "")
        obj["xl_spline_fit_eval_evaluated"] = bool(report.get("evaluated"))
        obj["xl_spline_fit_eval_foreign"] = bool(report.get("foreign"))
        obj["xl_spline_fit_eval_dynamic"] = bool(report.get("dynamic"))
        obj["xl_spline_fit_eval_tracks"] = ",".join(str(int(v)) for v in tracks)
        obj["xl_spline_fit_eval_points"] = int(report.get("points") or 0)
        unmatched = report.get("unmatched_tracks") or []
        obj["xl_spline_fit_eval_reordered"] = ",".join(str(int(v)) for v in reordered)
        obj["xl_spline_fit_eval_size"] = ",".join(str(int(v)) for v in size)
        obj["xl_spline_fit_eval_unmatched"] = ",".join(str(int(v)) for v in unmatched)
        obj["xl_spline_fit_eval_geometry_matched"] = bool(
            report.get("geometry_matched", True))
        obj["xl_spline_fit_eval_z_min"] = (
            float(report["z_min"]) if report.get("z_min") is not None else 0.0)
        obj["xl_spline_fit_eval_z_max"] = (
            float(report["z_max"]) if report.get("z_max") is not None else 0.0)
        obj["xl_spline_fit_eval_frame"] = int(report.get("frame") or 0)
        obj["xl_spline_fit_eval_bind_gen"] = int(report.get("bind_gen") or 0)
        obj["xl_spline_fit_eval_schema"] = str(report.get("schema") or "")
        rows = {}
        try:
            raw_rows = obj.get("xl_spline_fit_eval_rows")
            if raw_rows:
                parsed = json.loads(raw_rows)
                if isinstance(parsed, dict):
                    rows = parsed
        except (TypeError, ValueError):
            rows = {}
        # R261: a rename or delete must not leave the old row behind; the next explicit
        # check prunes every key that is no longer a live XL modifier of this object.
        rows = prune_fit_eval_rows(rows, [m.name for m in live])
        if report.get("modifier"):
            rows[str(report["modifier"])] = {
                "schema": report.get("schema"),
                "row_schema": FIT_EVAL_ROW_SCHEMA,
                "object": report.get("object") or obj.name,
                "bind_gen": int(report.get("bind_gen") or 0),
                "modifier": report.get("modifier"),
                "status": report.get("status"),
                "guide": report.get("guide"),
                "bound_guide": report.get("bound_guide"),
                "source": report.get("source"),
                "eval_status": report.get("eval_status"),
                "evaluated": bool(report.get("evaluated")),
                "foreign": bool(report.get("foreign")),
                "dynamic": bool(report.get("dynamic")),
                "tracks": [int(v) for v in tracks],
                "points": int(report.get("points") or 0),
                "reordered_tracks": [int(v) for v in reordered],
                "size_changed_tracks": [int(v) for v in size],
                # R269: ordered is only the point-order verdict; these two fields say
                # whether every evaluated point could actually be paired with the bind
                # snapshot (a driven shape change / whole translation sets them False).
                "unmatched_tracks": [int(v) for v in unmatched],
                "geometry_matched": bool(report.get("geometry_matched", True)),
                "z_min": report.get("z_min"),
                "z_max": report.get("z_max"),
                "frame": int(report.get("frame") or 0),
                # R266: the row is a record of this check (binding generation, frame and
                # the raw guide digest it saw), not a live geometry guarantee.
                "raw_digest": report.get("raw_digest"),
                "shape_mix": report.get("shape_mix", ""),
                # R278: fit_eval_check() computed these but the row dropped them, so the
                # panel could never show "控制点与绑定时不同"/unreadable or the legacy
                # note.  Persist them verbatim; old rows simply lack the keys.
                "bind_raw_state": report.get("bind_raw_state"),
                "bind_raw_rebased": bool(report.get("bind_raw_rebased")),
                # R278: the vertex count this check ran on.  A later split/join makes
                # the row describe another vertex set; old rows keep R266 behaviour.
                "mesh_vertices": int(report.get("mesh_vertices") or 0),
            }
            try:
                obj["xl_spline_fit_eval_rows"] = json.dumps(
                    rows, sort_keys=True, separators=(",", ":"))
            except (TypeError, ValueError):
                pass
        obj.update_tag()
        if report.get("status") == "foreign_guide":
            self.report({"INFO"}, "外来 guide：%s；不判定（本网格绑定属于 %s）" % (
                report.get("guide"), report.get("bound_guide")))
            return {"FINISHED"}
        if report.get("status") in ("ordered", "reordered", "size_changed",
                                    "rail_count_changed"):
            self.report({"INFO"}, "求值检查：%s；%d 轨 %d 点；重排轨 %s；未匹配轨 %s" % (
                report.get("status"), len(tracks), int(report.get("points") or 0),
                ",".join(str(v) for v in reordered) or "无",
                ",".join(str(v) for v in unmatched) or "无"))
            return {"FINISHED"}
        self.report({"ERROR"}, "求值检查未完成：%s" % report.get("status"))
        return {"CANCELLED"}


class OBJECT_OT_xl_check_fit_params(bpy.types.Operator):
    bl_idname = "object.xl_check_fit_params"
    bl_label = "检查适配参数"
    bl_description = ("R258/R259：按实测判据判定当前走适配还是跟随，并给出该窗口的条件："
                      "跟随档永远不使用轴向；模式仅在真子范围（起点≠0 或 终点≠1）仍参与；"
                      "结束模式仅在映射区间离开 [0,1] 时仍参与，否则本窗口无几何作用；"
                      "旧绑定无适配快照只按该窗口判定；缺 xlmt_bind_param 时写判据不可用")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(
        name="修改器",
        description="要核对的 XL_样条约束 修改器名",
    )

    @classmethod
    def poll(cls, context):
        return (context.active_object is not None
                and context.active_object.type == "MESH")

    def execute(self, context):
        from .spline_binding import fit_drift

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if not live:
            self.report({"ERROR"}, "没有启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        report = fit_drift(obj, modifier)
        effects = report.get("effects") or {}
        mapping = effects.get("mapping") or {}
        notes = report.get("notes") or {}
        axis = (effects.get("axis") or {}).get("participates")
        mode = (effects.get("mode") or {}).get("participates")
        end_mode = (effects.get("end_mode") or {}).get("participates")
        obj["xl_spline_fit_check_status"] = str(report.get("status"))
        obj["xl_spline_fit_check_modifier"] = str(report.get("modifier") or "")
        obj["xl_spline_fit_check_bind"] = ("present" if report.get("bind_present")
                                           else "missing")
        obj["xl_spline_fit_check_branch"] = str(report.get("branch") or "")
        obj["xl_spline_fit_check_guide"] = str(report.get("guide") or "")
        obj["xl_spline_fit_check_drifted"] = ",".join(report.get("drifted") or [])
        obj["xl_spline_fit_check_ignored"] = ",".join(report.get("ignored") or [])
        obj["xl_spline_fit_check_used"] = ",".join(report.get("used") or [])
        obj["xl_spline_fit_check_rails"] = int(report.get("rails") or 0)
        obj["xl_spline_fit_check_schema"] = str(report.get("schema") or "")
        obj["xl_spline_fit_check_map_source"] = str(mapping.get("source") or "")
        obj["xl_spline_fit_check_map_min"] = (
            float(mapping.get("min")) if mapping.get("min") is not None else 0.0)
        obj["xl_spline_fit_check_map_max"] = (
            float(mapping.get("max")) if mapping.get("max") is not None else 0.0)
        obj["xl_spline_fit_check_axis"] = "participates" if axis else "unused"
        obj["xl_spline_fit_check_mode"] = ("participates" if mode
                                           else "window_inactive")
        obj["xl_spline_fit_check_end_mode"] = (
            "participates" if end_mode
            else ("mapping_unavailable" if mapping.get("min") is None
                  else "no_geometry"))
        note_list = [notes.get(name) for name in ("轴向", "模式", "结束模式")
                     if notes.get(name)]
        obj["xl_spline_fit_check_notes"] = "；".join(note_list)
        obj.update_tag()
        if report.get("status") not in ("ok", "drift", "no_bind_snapshot"):
            self.report({"ERROR"}, "检查适配参数未完成：%s" % report.get("status"))
            return {"CANCELLED"}
        self.report({"INFO"}, "当前档=%s；已改参数=%s；本窗口：%s" % (
            report.get("branch"),
            "、".join(report.get("drifted") or []) or "无",
            "；".join(note_list) or "无"))
        return {"FINISHED"}


class OBJECT_OT_xl_rebaseline_legacy_binding(bpy.types.Operator):
    bl_idname = "object.xl_rebaseline_legacy_binding"
    bl_label = "迁移旧绑定基线"
    bl_description = ("R278：旧版驱动绑定缺少绑定时原始点记录，无法自动确认变化来源。"
                      "仅在明确点击时把当前帧的原始控制点记为基线，并记录原始绑定点未知；"
                      "不会自动运行，也不改其它导轨/快照")
    bl_options = {"REGISTER", "UNDO"}

    modifier_name: StringProperty(
        name="修改器",
        description="要迁移的 XL_样条约束 修改器名",
    )

    @classmethod
    def poll(cls, context):
        return (context.active_object is not None
                and context.active_object.type == "MESH")

    def execute(self, context):
        from .spline_binding import guide_from_modifier, rebaseline_legacy_snapshot

        obj = context.active_object
        live = live_spline_modifiers(obj)
        if not live:
            self.report({"ERROR"}, "没有启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        modifier = next((m for m in live if m.name == self.modifier_name), None)
        if modifier is None:
            modifier = live[0] if len(live) == 1 else None
        if modifier is None:
            self.report({"ERROR"}, "请指定一个启用的 XL_样条约束 修改器")
            return {"CANCELLED"}
        guide = guide_from_modifier(modifier)
        frame = int(getattr(context.scene, "frame_current", 0) or 0)
        report = rebaseline_legacy_snapshot(obj.data, guide, frame=frame)
        obj["xl_spline_legacy_rebase_status"] = str(report.get("status") or "")
        obj["xl_spline_legacy_rebase_digest"] = str(report.get("digest") or "")
        obj["xl_spline_legacy_rebase_frame"] = int(report.get("frame") or 0)
        obj.update_tag()
        if report.get("status") == "rebased":
            self.report({"INFO"}, "已迁移旧绑定基线（第 %d 帧原始点）；请重新求值检查" % frame)
            return {"FINISHED"}
        if report.get("status") == "already_rebased":
            self.report({"INFO"}, "该绑定已经是迁移后的基线")
            return {"FINISHED"}
        self.report({"ERROR"}, "迁移未完成：%s" % report.get("status"))
        return {"CANCELLED"}


def live_spline_modifiers(obj):
    from .modifier_library import live_spline_modifiers as f
    return f(obj)


classes = (OBJECT_OT_xl_check_reorder_evaluated, OBJECT_OT_xl_check_fit_evaluated,
           OBJECT_OT_xl_rebaseline_legacy_binding, OBJECT_OT_xl_check_fit_params)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

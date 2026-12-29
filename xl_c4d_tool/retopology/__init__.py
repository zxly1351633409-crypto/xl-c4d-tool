"""XL 四边重拓扑：QRemeshify/QuadWild 的中文安全封装。"""

from __future__ import annotations

import math
import json
import tempfile
import time
import os
from pathlib import Path

import bmesh
import bpy
import mathutils

from .vendor_qremeshify.lib import Quadwild, QWException
from .vendor_qremeshify.util import bisect, exporter, importer


bl_info = {
    "name": "XL 四边重拓扑",
    "description": "基于 QuadWild/QuadPatches 的离线四边面重拓扑",
    "author": "XL C4D Replication Project; QRemeshify by ksami",
    "version": (0, 1, 0),
    "blender": (5, 2, 0),
    "location": "3D 视图 > 侧栏 > C4D工具 > XL 四边重拓扑",
    "category": "Mesh",
}


def _quality_preset_update(self, _context):
    values = {
        "PREVIEW": (True, False, True, 1.8, 25),
        "BALANCED": (True, True, True, 1.0, 90),
        "DETAIL": (True, True, True, 0.55, 240),
    }.get(self.quality_preset)
    if values is None:
        return
    self.preprocess, self.smoothing, self.detect_sharp, self.density, self.solver_time = values


class XLRT_Properties(bpy.types.PropertyGroup):
    quality_preset: bpy.props.EnumProperty(
        name="质量预设",
        description="按用途设置面尺寸、平滑与求解时间；选自定义可逐项调整",
        items=(
            ("PREVIEW", "快速预览", "更大的四边面与短时求解，先检查流向"),
            ("BALANCED", "均衡", "适合大多数模型的质量与速度平衡"),
            ("DETAIL", "细节优先", "保留更多曲面细节，耗时与面数更高"),
            ("CUSTOM", "自定义", "保留下面的手动参数"),
        ),
        default="BALANCED",
        update=_quality_preset_update,
    )
    preprocess: bpy.props.BoolProperty(
        name="预处理",
        description="先处理输入网格；预处理下特征引导是否保留取决于求解器，请对照检查",
        default=True,
    )
    smoothing: bpy.props.BoolProperty(
        name="结果平滑",
        description="四边化后执行表面平滑与回投影",
        default=True,
    )
    detect_sharp: bpy.props.BoolProperty(
        name="保留锐边",
        description="识别角度、边界、缝合边、材质边界和雕刻面组边界",
        default=True,
    )
    sharp_angle: bpy.props.FloatProperty(
        name="锐边角度",
        description="超过该夹角的边作为重拓扑方向约束",
        subtype="ANGLE",
        default=math.radians(35.0),
        min=0.0,
        max=math.pi,
    )
    density: bpy.props.FloatProperty(
        name="面尺寸倍率",
        description="1 为均衡；大于 1 面更大更少，小于 1 面更小更多",
        default=1.0,
        min=0.05,
        max=10.0,
        soft_min=0.25,
        soft_max=4.0,
    )
    density_mode: bpy.props.EnumProperty(
        name="密度方式",
        description="倍率沿用原行为；目标面数最多四次求解并返回最接近结果，不保证精确",
        items=(("SCALE", "面尺寸倍率", "沿用原求解行为"), ("TARGET", "近似目标面数", "最多四次求解，返回尝试过的最接近结果")),
        default="SCALE",
    )
    target_faces: bpy.props.IntProperty(
        name="近似目标面数",
        description="最多四次有界反馈，返回最接近结果；不保证精确",
        default=1000,
        min=4,
        max=1000000,
    )
    apply_modifiers: bpy.props.BoolProperty(
        name="包含当前修改器",
        description="以视口中修改器计算后的形体作为重拓扑输入；原修改器不会被应用或删除",
        default=True,
    )
    symmetry_x: bpy.props.BoolProperty(name="X", description="只计算X轴正侧并添加镜像", default=False)
    symmetry_y: bpy.props.BoolProperty(name="Y", description="只计算Y轴正侧并添加镜像", default=False)
    symmetry_z: bpy.props.BoolProperty(name="Z", description="只计算Z轴正侧并添加镜像", default=False)
    hide_original: bpy.props.BoolProperty(
        name="隐藏原物体",
        description="成功生成后隐藏原始对象；原网格不会被删除",
        default=True,
    )
    use_cache: bpy.props.BoolProperty(
        name="仅重算四边化",
        description="复用同名对象上次的方向场和路径缓存；修改网格后请关闭",
        default=False,
    )
    output_suffix: bpy.props.StringProperty(
        name="输出后缀",
        description="生成对象名称后缀",
        default="四边重拓扑",
    )
    solver_time: bpy.props.IntProperty(
        name="求解时限",
        description="整数优化的最大时间；低模通常远低于此值（QRemeshify 默认 200）",
        default=200,
        min=5,
        max=3600,
        subtype="TIME",
    )
    transfer_mode: bpy.props.EnumProperty(
        name="输出属性",
        description="默认仅生成几何。其他模式按分区匹配材质并近似重投已有 UV，归属不明时取消",
        items=(
            ("GEOMETRY", "几何优先（旧行为）", "重建网格；UV 和逐面材质不保留"),
            ("CHART", "按分区保留材质与 UV（近似）", "以全部 UV 缝和材质边界引导，逐角近似插值，边界不匹配时取消"),
            ("REFINE", "源面约束（细节保护）", "以原边为引导，保护 UV 折叠线和高曲率细节，通常会增面"),
            ("PARTS", "相交部件隔离（保留原接触）", "仅重构唯一主件，保留原有交叠和独立部件，不焊接"),
            ("POLISH", "分区保形与边流优化", "锁定缝线与材质边界，改善局部面角和体积后重新验证"),
        ),
        default="GEOMETRY",
    )
    chart_distance: bpy.props.FloatProperty(
        name="分区投射上限", description="求解坐标中的采样距离和边界弦偏差上限，薄壁应小于层间距",
        default=0.02, min=0.000003, max=1000.0, precision=6,
    )
    transfer_distance: bpy.props.FloatProperty(
        name="来源距离上限",
        description="重拓扑计算坐标中的最大投射距离",
        default=0.001,
        min=0.00000001,
        max=1000.0,
        precision=6,
    )
    show_advanced: bpy.props.BoolProperty(
        name="高级设置",
        description="显示缓存、求解时限和输出命名",
        default=False,
    )


def _safe_mesh_name(name: str) -> str:
    clean = "".join("_" if c in "\\/:*?<>|" else c for c in name).strip()
    return clean or "XL_Retopology"


def _count_faces(mesh: bpy.types.Mesh) -> dict[str, int]:
    counts = {"tri": 0, "quad": 0, "ngon": 0}
    for poly in mesh.polygons:
        size = len(poly.vertices)
        if size == 3:
            counts["tri"] += 1
        elif size == 4:
            counts["quad"] += 1
        else:
            counts["ngon"] += 1
    return counts


class XLRT_OT_quad_remesh(bpy.types.Operator):
    """将活动网格离线重拓扑为以四边面为主的新对象"""

    bl_idname = "object.xl_quad_remesh"
    bl_label = "生成四边重拓扑"
    bl_description = "运行 QuadWild/QuadPatches；原物体始终保留"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and context.mode == "OBJECT"

    def execute(self, context):
        return self._solve(context)

    def _solve(self, context, *, part_input=False):
        props = context.scene.xlrt_props
        obj = context.active_object
        if obj is None or obj.type != "MESH" or not obj.data.polygons:
            self.report({"ERROR"}, "请选择一个包含面的网格对象")
            return {"CANCELLED"}

        if props.transfer_mode == "PARTS":
            from . import parts
            return parts.run(self,context)
        if props.transfer_mode not in {"GEOMETRY", "CHART", "REFINE", "POLISH"}:
            self.report({"ERROR"}, "输出模式无效，已取消")
            return {"CANCELLED"}
        refined = props.transfer_mode == "REFINE"
        polish = props.transfer_mode == "POLISH"
        chart = props.transfer_mode in {"CHART","REFINE","POLISH"}
        if refined or polish:
            from . import refine
        if chart and (props.use_cache or props.symmetry_x or props.symmetry_y or props.symmetry_z):
            self.report({"ERROR"}, "分区投射需要关闭缓存和对称")
            return {"CANCELLED"}
        if chart:
            from . import charts
        sharp_degrees = math.degrees(props.sharp_angle)
        mesh_path = os.path.join(bpy.app.tempdir, f"XL_{_safe_mesh_name(obj.name)}.obj")
        final_obj = final_mesh = workspace = None
        selected_before = list(context.selected_objects)
        was_hidden = obj.hide_get()
        success = False
        smooth = props.smoothing and not chart
        guide = props.detect_sharp or chart
        bm = None
        evaluated_obj = None
        try:
            if chart:
                workspace = tempfile.TemporaryDirectory(prefix="xlchart_", dir=bpy.app.tempdir)
                mesh_path = os.path.join(workspace.name, "chart.obj")
            engine = Quadwild(mesh_path)
            if not props.use_cache:
                if props.apply_modifiers:
                    depsgraph = context.evaluated_depsgraph_get()
                    evaluated_obj = obj.evaluated_get(depsgraph)
                    evaluated_mesh = (evaluated_obj.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
                                      if chart else evaluated_obj.to_mesh())
                    transform_obj = evaluated_obj
                else:
                    evaluated_mesh = obj.data
                    transform_obj = obj
                bm = bmesh.new()
                bm.from_mesh(evaluated_mesh)

                if transform_obj.rotation_mode == "QUATERNION":
                    rot = transform_obj.rotation_quaternion
                else:
                    rot = transform_obj.rotation_euler
                matrix = mathutils.Matrix.LocRotScale(None, rot, transform_obj.scale)
                if chart:
                    matrix = transform_obj.matrix_world.to_3x3().to_4x4()
                    location = transform_obj.matrix_world.translation.copy()
                    if matrix.determinant() <= 0:
                        raise ValueError("分区模式不支持负向或退化变换")
                    slots = [s.material for s in transform_obj.material_slots]
                    if any(m is None for m in slots) or any(f.material_index >= max(1,len(slots)) for f in evaluated_mesh.polygons):
                        raise ValueError("空槽或无效材质索引")
                    source_positions = [matrix @ v.co for v in evaluated_mesh.vertices]
                    info = charts.boundaries(evaluated_mesh)
                    source_tree = charts.preflight(evaluated_mesh, source_positions, info)
                    bm.verts.index_update()
                    features = charts.pin_ends(info, source_positions)
                    if refined:
                        bm.normal_update()
                        refinement = refine.augment(evaluated_mesh,features,info)
                    for edge in bm.edges:
                        if charts.edge_key(*(v.index for v in edge.verts)) in features:
                            edge.smooth = False
                bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
                if chart:
                    bm.normal_update()

                if props.symmetry_x or props.symmetry_y or props.symmetry_z:
                    bisect.bisect_on_axes(bm, props.symmetry_x, props.symmetry_y, props.symmetry_z)

                if props.detect_sharp:
                    face_sets = bm.faces.layers.int.get(".sculpt_face_set")
                    bm.edges.ensure_lookup_table()
                    for edge in bm.edges:
                        angle_sharp = math.degrees(edge.calc_face_angle(0.0)) > sharp_degrees
                        material_boundary = (
                            len(edge.link_faces) > 1
                            and edge.link_faces[0].material_index != edge.link_faces[1].material_index
                        )
                        face_set_boundary = (
                            face_sets is not None
                            and len(edge.link_faces) > 1
                            and edge.link_faces[0][face_sets] != edge.link_faces[1][face_sets]
                        )
                        if angle_sharp or edge.is_boundary or edge.seam or material_boundary or face_set_boundary:
                            edge.smooth = False

                # 注意：随包的 QuadWild 构建要求输入为纯三角网格，即使开启预处理，
                # remeshAndField 也需要先三角化，否则会报 "remeshAndField failed"。
                bmesh.ops.triangulate(bm, faces=list(bm.faces), quad_method="SHORT_EDGE", ngon_method="BEAUTY")
                bm.verts.index_update()
                bm.edges.index_update()
                bm.faces.index_update()
                bm.normal_update()
                exporter.export_mesh(bm, mesh_path)
                if guide:
                    exporter.export_sharp_features(bm, engine.sharp_path, sharp_degrees)

                engine.remeshAndField(props.preprocess and not chart, guide, sharp_degrees)
                if not engine.trace():
                    raise QWException("方向场路径追踪失败")

            def solve(scale):
                if chart and os.path.isfile(final_path):
                    os.remove(final_path)
                result_code = engine.quadrangulate(
                smooth,
                scale,
                0,
                0.005,
                "LEASTSQUARES",
                props.solver_time,
                0.0,
                0.4,
                True,
                True,
                True,
                0.9,
                True,
                0.1,
                True,
                False,
                False,
                True,
                True,
                "SIMPLE",
                "DEFAULT",
                [3.0, 5.0, 10.0, 20.0, 30.0, 60.0, 90.0, 120.0],
                [0.005, 0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30],
            )

                if result_code < 0:
                    raise QWException(f"四边化求解返回错误码 {result_code}")
            final_path = engine.output_smoothed_path if smooth else engine.output_path
            used_scale = float(props.density)
            baseline_faces = 0
            attempts = []
            rejected = []
            if chart:
                def project_candidate(mesh):
                    for mat in slots:
                        mesh.materials.append(mat.original)
                    return charts.transport(evaluated_mesh, mesh, source_positions,
                                            props.chart_distance, info, source_tree)

            if props.density_mode == "TARGET":
                trial_meshes = []
                try:
                    low, high = 0.05, 10.0
                    scale = max(low, min(high, float(props.density)))
                    for _ in range(4):
                        solve(scale)
                        mesh_trial = importer.import_mesh(final_path)
                        trial_meshes.append(mesh_trial)
                        count = len(mesh_trial.polygons)
                        if count <= 0:
                            raise QWException("校正结果没有面")
                        attempts.append((float(scale), count))
                        if len(attempts) == 1:
                            baseline_faces = count
                        if count == props.target_faces:
                            break
                        if count < props.target_faces:
                            high = min(high, scale)
                        else:
                            low = max(low, scale)
                        if count < props.target_faces and not any(n > props.target_faces for _, n in attempts):
                            next_scale = max(low, scale / 2.0)
                        elif count > props.target_faces and not any(n < props.target_faces for _, n in attempts):
                            next_scale = min(high, scale * 2.0)
                        else:
                            next_scale = math.exp((math.log(low) + math.log(high)) / 2.0)
                        if any(abs(math.log(next_scale / previous)) < 1e-10 for previous, _ in attempts):
                            break
                        scale = next_scale
                    # Counts alone cannot establish that a result preserves UV islands.
                    # Try only the existing solves, without increasing the four-solve budget.
                    ranked = sorted(range(len(attempts)), key=lambda i: abs(attempts[i][1] - props.target_faces))
                    if chart:
                        started = time.perf_counter()
                    for best in ranked:
                        if chart:
                            try:
                                report = project_candidate(trial_meshes[best])
                            except ValueError as exc:
                                rejected.append(dict(attempt=best+1, faces=attempts[best][1], reason=str(exc)))
                                continue
                        used_scale = attempts[best][0]
                        final_mesh = trial_meshes[best]
                        break
                    if final_mesh is None:
                        raise ValueError(f"所有候选的分区检查均失败，原件已保留。{rejected[0]['reason']}")
                finally:
                    for mesh_trial in trial_meshes:
                        if mesh_trial is not final_mesh:
                            bpy.data.meshes.remove(mesh_trial)
            else:
                solve(used_scale)
                final_mesh = importer.import_mesh(final_path)
                if chart:
                    started = time.perf_counter()
                    report = project_candidate(final_mesh)
            if chart:
                # The temporary PARTS solve must keep its exact belt anchors.
                # Its local repair runs once, after the protected strip is rebuilt.
                if polish or (refined and not part_input):
                    better, validated, log = refine.improve(
                        evaluated_mesh, final_mesh, source_positions, props.chart_distance, info,
                        source_tree, adjust_volume=polish, repair_guard=set() if refined else None)
                    if better is not final_mesh:
                        bpy.data.meshes.remove(final_mesh)
                        final_mesh = better
                        report = validated
                    report["shape"] = log
                if refined:
                    report["refine"] = refinement
                report["mode"] = props.transfer_mode
                report["rejected"] = rejected
                report["transfer_seconds"] = time.perf_counter() - started
            final_mesh.name = f"{obj.data.name}_{props.output_suffix}"
            if smooth:
                for polygon in final_mesh.polygons:
                    polygon.use_smooth = True
            final_obj = bpy.data.objects.new(f"{obj.name}_{props.output_suffix}", final_mesh)
            target_collections = list(obj.users_collection) or [context.collection]
            for collection in target_collections:
                collection.objects.link(final_obj)
            final_obj.location = location if chart else obj.location
            if chart:
                final_obj["xl_chart_transfer"] = json.dumps(report, ensure_ascii=False)
            if props.density_mode == "TARGET":
                final_obj["xl_target_faces_requested"] = props.target_faces
                final_obj["xl_target_baseline_faces"] = baseline_faces
                final_obj["xl_target_used_scale"] = used_scale
                final_obj["xl_target_result_faces"] = len(final_mesh.polygons)
                final_obj["xl_target_attempts"] = json.dumps(attempts)
                final_obj["xl_target_relative_error"] = abs(len(final_mesh.polygons) - props.target_faces) / props.target_faces

            for slot in (() if chart else obj.material_slots):
                if slot.material is not None:
                    final_mesh.materials.append(slot.material)

            if props.symmetry_x or props.symmetry_y or props.symmetry_z:
                mirror = final_obj.modifiers.new("重拓扑对称", "MIRROR")
                mirror.use_axis[0] = props.symmetry_x
                mirror.use_axis[1] = props.symmetry_y
                mirror.use_axis[2] = props.symmetry_z
                mirror.use_clip = True
                mirror.merge_threshold = 0.001

            for selected in list(context.selected_objects):
                selected.select_set(False)
            final_obj.select_set(True)
            context.view_layer.objects.active = final_obj
            if props.hide_original:
                obj.hide_set(True)

            if part_input:
                success = True
                return {"FINISHED"}
            counts = _count_faces(final_mesh)
            if props.density_mode == "TARGET":
                self.report({"WARNING"}, f"目标 {props.target_faces} 面，最佳尝试 {len(final_mesh.polygons)} 面，偏差 {100 * abs(len(final_mesh.polygons) - props.target_faces) / props.target_faces:.1f}%")
            if chart:
                if rejected:
                    self.report({"WARNING"}, f"{len(rejected)} 个更接近目标的结果未通过分区检查，已选用其余合格结果")
                if report.get("shape", {}).get("skipped") and (polish or report["shape"]["skipped"]!="no improvement"):
                    self.report({"WARNING"}, "修形未达标，已保留通过检查的分区结果")
                if report['existing_degenerate_uv_triangles']:
                    self.report({"WARNING"}, "原有压扁的 UV 区域仍然存在，请检查贴图")
                self.report({"WARNING"}, f"匹配 {report['regions']} 个分区，{report['uv_layers']} 层 UV，{len(slots)} 个材质槽。已有 UV 为近似插值")
            if props.transfer_mode == "GEOMETRY":
                self.report({"WARNING"}, "几何优先：未恢复 UV 与逐面材质，请使用原对象或自行检查属性")
            self.report(
                {"INFO"},
                f"完成：{len(final_mesh.vertices)}点 / {len(final_mesh.polygons)}面，"
                f"四边面 {counts['quad']}，三角面 {counts['tri']}，N边面 {counts['ngon']}",
            )
            success = True
            return {"FINISHED"}
        except Exception as exc:
            if not chart and not isinstance(exc, (QWException, OSError, RuntimeError, ValueError)):
                raise
            self.report({"ERROR"}, f"四边重拓扑失败：{exc}")
            return {"CANCELLED"}
        finally:
            if not success:
                if final_obj is not None:
                    bpy.data.objects.remove(final_obj, do_unlink=True)
                    obj.hide_set(was_hidden)
                    for old in selected_before:
                        old.select_set(True)
                    context.view_layer.objects.active = obj
                if final_mesh is not None and not final_mesh.users:
                    bpy.data.meshes.remove(final_mesh)
            if workspace is not None:
                try:
                    workspace.cleanup()
                except OSError:
                    self.report({"WARNING"}, "临时文件被占用，未能清理本次分区缓存")
            if bm is not None:
                bm.free()
            if evaluated_obj is not None:
                evaluated_obj.to_mesh_clear()


def _draw_retopology_settings(layout, props):
    layout.use_property_split = True
    layout.use_property_decorate = False

    general = layout.box()
    general.label(text="① 质量与输入", icon="MESH_GRID")
    general.prop(props, "quality_preset")
    general.prop(props, "apply_modifiers")
    processing = general.column()
    processing.enabled = props.transfer_mode not in {"CHART","REFINE","POLISH","PARTS"}
    processing.prop(props, "preprocess")
    processing.prop(props, "smoothing")
    general.prop(props, "density_mode")
    general.prop(props, "density")
    if props.density_mode == "TARGET":
        general.prop(props, "target_faces")
        general.label(text="最多四次求解，取通过检查的最接近值", icon="INFO")
    general.label(text="倍率越小，四边面越密；建议先用“快速预览”检查流向", icon="INFO")

    sharp = layout.box()
    sharp.label(text="② 特征与对称", icon="MOD_EDGESPLIT")
    sharp.prop(props, "detect_sharp")
    if props.detect_sharp:
        sharp.prop(props, "sharp_angle")
    row = sharp.row(align=True)
    row.enabled = props.transfer_mode == "GEOMETRY" or any((props.symmetry_x,props.symmetry_y,props.symmetry_z))
    row.prop(props, "symmetry_x", toggle=True)
    row.prop(props, "symmetry_y", toggle=True)
    row.prop(props, "symmetry_z", toggle=True)

    output = layout.box()
    output.label(text="③ 输出", icon="OUTPUT")
    output.prop(props, "hide_original")
    output.prop(props, "transfer_mode")
    if props.transfer_mode in {"CHART","REFINE","POLISH","PARTS"}:
        if props.transfer_mode == "PARTS":
            output.label(text="仅重构主件，保留原交叠，交界可能有三角面", icon="ERROR")
            output.label(text="目标面数仅作用于保护接触面前的主件")
        if props.transfer_mode == "REFINE":
            output.label(text="原边参与引导，通常会增加面数", icon="INFO")
        if props.transfer_mode == "POLISH":
            output.label(text="修形未通过时保留已验证的分区结果", icon="INFO")
        output.prop(props, "chart_distance")
        output.label(text="分区模式自动沿缝引导，跳过预处理和平滑", icon="INFO")
        output.label(text="已有 UV 近似重投，跨区或薄壁歧义时取消")
    else:
        output.label(text="几何优先不保留 UV 和逐面材质", icon="ERROR")
    output.prop(props, "show_advanced", toggle=True)
    if props.show_advanced:
        output.prop(props, "output_suffix")
        cache = output.row()
        cache.enabled = props.transfer_mode == "GEOMETRY" or props.use_cache
        cache.prop(props, "use_cache")
        output.prop(props, "solver_time")
        output.label(text="仅重算四边化只适用于源网格未改变的再次求解", icon="INFO")
    layout.label(text="一次性工具；生成新对象，不删除原网格", icon="INFO")


class XLRT_OT_open_dialog(bpy.types.Operator):
    """打开四边重拓扑设置，确认后开始求解"""

    bl_idname = "object.xlrt_open_dialog"
    bl_label = "XL 四边重拓扑"
    bl_description = "打开四边重拓扑设置；确认后运行 QuadWild/QuadPatches"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return XLRT_OT_quad_remesh.poll(context)

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(
            self,
            width=440,
            title="XL 四边重拓扑",
            confirm_text="开始重拓扑",
        )

    def draw(self, context):
        _draw_retopology_settings(self.layout, context.scene.xlrt_props)

    def execute(self, _context):
        try:
            return bpy.ops.object.xl_quad_remesh()
        except RuntimeError as exc:
            # Blender turns a child operator's ERROR report into a Python
            # exception. Re-report its message without a second traceback.
            reason = str(exc).strip().removeprefix("Error: ").strip()
            if not reason or "\n" in reason:
                raise
            self.report({"ERROR"}, reason)
            return {"CANCELLED"}


class XLRT_PT_main(bpy.types.Panel):
    bl_idname = "XLRT_PT_main"
    bl_label = "XL 四边重拓扑"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "C4D工具"
    bl_context = "objectmode"

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == "MESH"

    def draw(self, context):
        layout = self.layout
        props = context.scene.xlrt_props
        _draw_retopology_settings(layout, props)
        layout.operator(XLRT_OT_quad_remesh.bl_idname, icon="MESH_GRID")


CLASSES = (XLRT_Properties, XLRT_OT_quad_remesh, XLRT_OT_open_dialog)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.xlrt_props = bpy.props.PointerProperty(type=XLRT_Properties)


def unregister():
    if hasattr(bpy.types.Scene, "xlrt_props"):
        del bpy.types.Scene.xlrt_props
    for cls in reversed(CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)








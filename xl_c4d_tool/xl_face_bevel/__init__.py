"""Static face bevel. Work on a mesh copy so that existing geometry stays editable."""

import math
import bpy
from mathutils import Vector
from .geometry import make_polygon_mesh
from .intersections import find_nonadjacent_intersections
from .messages import describe_error


def _bounds(item, depsgraph):
    """A conservative world-space box. Visible neighbours may have modifiers."""
    evaluated = item.evaluated_get(depsgraph)
    if not evaluated.data or not evaluated.data.vertices:
        return None
    corners = [evaluated.matrix_world @ Vector(c) for c in evaluated.bound_box]
    if not all(math.isfinite(v) for c in corners for v in c):
        raise ValueError("可见网格的包围盒无效，无法安全摆放")
    return [(min(c[i] for c in corners), max(c[i] for c in corners)) for i in range(3)]


def _place_beside(ctx, source, result):
    graph = ctx.evaluated_depsgraph_get()
    sb, rb = _bounds(source, graph), _bounds(result, graph)
    if sb is None or rb is None:
        raise ValueError("无法计算包围盒")
    width = rb[0][1] - rb[0][0]
    # A vertical planar mesh can be valid and have no X extent.
    span = max(width, sb[0][1] - sb[0][0])
    if span == 0:
        span = max(hi - lo for lo, hi in rb[1:])
    gap = max(0.05, 0.2 * span)
    if not math.isfinite(gap + width) or width < 0:
        raise ValueError("结果的宽度无效，请检查物体缩放")
    intervals = []
    for other in ctx.view_layer.objects:
        if other == result or other.type != "MESH" or not other.visible_get(view_layer=ctx.view_layer):
            continue
        bounds = _bounds(other, graph)
        if bounds is None:
            continue
        if all(rb[i][0] <= bounds[i][1] and rb[i][1] >= bounds[i][0] for i in (1, 2)):
            intervals.append(bounds[0])
    # Walk the occupied intervals once, starting just to the right of the source.
    x = sb[0][1] + gap
    for left, right in sorted(intervals):
        if x + width <= left - gap:
            break
        if x < right + gap and x + width > left - gap:
            x = right + gap
    result.location.x += x - rb[0][0]
    ctx.view_layer.update()
    placed = _bounds(result, graph)
    tolerance = max(1e-7, width * 1e-6)
    if placed is None or placed[0][0] < sb[0][1] + gap * 0.5:
        raise ValueError("坐标精度不足，无法安全并排摆放")
    low, high = placed[0]
    if any(
        (low < b and high > a) or (low < b + gap - tolerance and high > a - gap + tolerance)
        for a, b in intervals
    ):
        raise ValueError("坐标精度不足，无法安全并排摆放")


def _bevel(source, settings):
    me = source.data
    if source.modifiers:
        raise ValueError("请使用无修改器的物体")
    if source.matrix_world.to_3x3().determinant() == 0:
        raise ValueError("物体缩放为零，无法生成有效网格")
    if me.shape_keys:
        raise ValueError("暂不支持带形态键的网格")
    if not me.polygons:
        raise ValueError("源网格没有面")
    if settings.width == 0 and settings.depth == 0:
        raise ValueError("偏移和挤出不能同时为零")
    if not all(math.isfinite(x) for row in source.matrix_world for x in row):
        raise ValueError("源物体变换包含非有限数值")
    mask = None
    temp = None
    try:
        if settings.region == "SELECTED":
            flags = [f.select and not f.hide for f in me.polygons]
            if not any(flags):
                raise ValueError("请在编辑模式选中可见面，再切回物体模式")
            temp = me.copy()
            a = temp.attributes.new("__xl_temp_face_selection", "BOOLEAN", "FACE")
            mask = a.name
            for item, flag in zip(a.data, flags):
                item.value = flag
        elif settings.region == "ATTRIBUTE":
            mask = settings.mask_name
            a = me.attributes.get(mask) if mask else None
            if a is None or a.domain != "FACE" or a.data_type != "BOOLEAN":
                raise ValueError("请选择面域的布尔属性")
            if not any(item.value for item in a.data):
                raise ValueError("属性中没有选中的面")
        mesh = make_polygon_mesh(
            temp if temp is not None else me,
            settings.width,
            settings.depth,
            mask,
            limit=True,
            subdivisions=settings.subdivisions,
            reject_degenerate=True,
            reject_concave_uv=True,
            native_uv=False,
        )
    finally:
        if temp is not None:
            bpy.data.meshes.remove(temp)
    try:
        if len(mesh.materials) != len(source.material_slots):
            raise ValueError("材质槽数量不一致，无法安全复制")
        for index, slot in enumerate(source.material_slots):
            if slot.link == "OBJECT":
                mesh.materials[index] = slot.material
        if settings.region == "SELECTED" and mesh.attributes.get(mask) is not None:
            mesh.attributes.remove(mesh.attributes[mask])
        if len(mesh.polygons) == len(me.polygons):
            raise ValueError("没有可倒角的区域边界，请改选局部面")
        if find_nonadjacent_intersections(mesh, stop_after_first=True):
            raise ValueError("结果出现相交，请减小偏移或挤出，或缩小选区")
        return mesh
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise


class XL_OT_polygon_bevel_static(bpy.types.Operator):
    bl_idname = "object.xl_polygon_bevel_static"
    bl_label = "面倒角"
    bl_description = "沿面区域的边界倒角，保留源物体，生成独立网格。偏移和挤出使用局部单位"
    bl_options = {"REGISTER", "UNDO"}

    region: bpy.props.EnumProperty(
        name="范围",
        items=[
            ("ALL", "全部", "对所有面按连续区域处理"),
            ("SELECTED", "选中面", "使用上次退出编辑模式时选中的可见面"),
            ("ATTRIBUTE", "属性", "使用面域布尔属性指定面"),
        ],
        default="ALL",
        options={"SKIP_SAVE"},
    )
    mask_name: bpy.props.StringProperty(name="面布尔属性", options={"SKIP_SAVE"})
    width: bpy.props.FloatProperty(name="偏移", default=0.12, min=0, subtype="DISTANCE")
    depth: bpy.props.FloatProperty(name="挤出", default=0.2, subtype="DISTANCE")
    subdivisions: bpy.props.IntProperty(name="细分", default=0, min=0, max=4)
    in_place: bpy.props.BoolProperty(
        name="原位生成",
        default=False,
        options={"SKIP_SAVE"},
        description="与源物体重叠放置。关闭时在世界 X 轴右侧寻找空位",
    )

    @classmethod
    def poll(cls, ctx):
        source = ctx.active_object
        return bool(
            ctx.mode == "OBJECT"
            and source
            and source.type == "MESH"
            and source.select_get()
            and source.visible_get()
        )

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self, width=340)

    def draw(self, ctx):
        layout = self.layout
        layout.row(align=True).prop(self, "region", expand=True)
        if self.region == "ATTRIBUTE":
            layout.prop_search(
                self, "mask_name", ctx.active_object.data, "attributes", text="面布尔属性"
            )
        col = layout.column(align=True)
        for prop in ("width", "depth", "subdivisions"):
            col.prop(self, prop)
        layout.prop(self, "in_place")
        msg = "原物体保留在同一位置" if self.in_place else "在右侧生成独立网格，保留原物体"
        layout.label(text=msg, icon="INFO")

    def execute(self, ctx):
        source = ctx.active_object
        selected = list(ctx.selected_objects)
        mesh = obj = None
        try:
            ctx.view_layer.update()
            world = source.matrix_world.copy()
            mesh = _bevel(source, self)
            obj = bpy.data.objects.new(source.name + "_XL_面倒角", mesh)
            ctx.collection.objects.link(obj)
            obj.matrix_world = world
            ctx.view_layer.update()
            if any(
                not math.isfinite(obj.matrix_world[i][j])
                or abs(world[i][j] - obj.matrix_world[i][j]) > 1e-6 * max(1, abs(world[i][j]))
                for i in range(4)
                for j in range(4)
            ):
                raise ValueError("物体变换含剪切，无法无损复制")
            if not self.in_place:
                _place_beside(ctx, source, obj)
            if not obj.visible_get(view_layer=ctx.view_layer):
                raise ValueError("当前集合不可见，请切换到可见集合")
            for item in selected:
                item.select_set(False)
            obj.select_set(True)
            ctx.view_layer.objects.active = obj
            if not obj.select_get() or ctx.active_object != obj:
                raise ValueError("无法选中新网格，请检查当前集合的选择限制")
        except Exception as exc:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            if mesh is not None and not mesh.users:
                bpy.data.meshes.remove(mesh)
            for item in selected:
                if not item.select_get():
                    item.select_set(True)
            ctx.view_layer.objects.active = source
            self.report({"ERROR"}, describe_error(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def button(layout):
    row = layout.row(align=True)
    row.operator_context = "INVOKE_DEFAULT"
    row.operator(XL_OT_polygon_bevel_static.bl_idname, text="面倒角", icon="FACESEL")


def register():
    try:
        bpy.ops.object.xl_polygon_bevel_static.get_rna_type()
    except (AttributeError, KeyError):
        bpy.utils.register_class(XL_OT_polygon_bevel_static)
    else:
        raise RuntimeError("面倒角入口已存在，未覆盖")


def unregister():
    if XL_OT_polygon_bevel_static.is_registered:
        bpy.utils.unregister_class(XL_OT_polygon_bevel_static)

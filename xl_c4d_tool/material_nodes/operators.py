"""【操作符：材质节点助手 — 添加各类OC/C4D节点组】
所有节点位于着色器编辑器，点击后跟随鼠标，左键放下。"""
import bpy
from .dirt import create_oc_dirt_noise_group
from .curvature import create_oc_curvature_group
from .color_correction import create_oc_color_correction_group
from .falloff import create_oc_falloff_group
from .gaussian import create_oc_gaussian_spectrum_group
from .c4d_gradient import create_c4d_gradient_group
from .rgbspectrum import create_oc_rgbspectrum_group
from .cloud_layer import create_c4d_cloud_layer_group


def _cursor_location(context):
    space = getattr(context, "space_data", None)
    return getattr(space, "cursor_location", (0, 0))


class _ShaderNodePlacementMixin:
    """Use the same modal placement contract as the native-node browser.

    The editor's ``edit_tree`` is deliberate: it keeps placement inside a
    nested shader group instead of accidentally adding to the material root.
    """

    _node = None
    _tree = None
    _window_region = None
    _previous_selection = None
    _previous_active = None
    _created_groups = None

    def _move_to_mouse(self, event):
        if self._node is None or self._window_region is None:
            return
        x = event.mouse_x - self._window_region.x
        y = event.mouse_y - self._window_region.y
        self._node.location = self._window_region.view2d.region_to_view(x, y)

    def _start_placement(
        self, context, event, node, tree, previous_selection=None, previous_active=None
    ):
        self._window_region = next(
            (region for region in context.area.regions if region.type == "WINDOW"),
            None,
        )
        if self._window_region is None:
            tree.nodes.remove(node)
            return {"CANCELLED"}
        self._tree = tree
        self._node = node
        # Callers capture these before ``nodes.new`` because Blender may mark
        # a new node selected immediately.  The fallback protects future uses.
        self._previous_selection = (
            tuple(other for other in tree.nodes if other.select)
            if previous_selection is None else previous_selection
        )
        self._previous_active = (
            tree.nodes.active if previous_active is None else previous_active
        )
        for other in tree.nodes:
            other.select = False
        node.select = True
        tree.nodes.active = node
        self._move_to_mouse(event)
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        context.area.header_text_set("移动鼠标定位 · 左键放下 · 右键/Esc 取消")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self._move_to_mouse(event)
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            self._confirm_placement()
            self._finish_placement(context)
            return {"FINISHED"}
        if event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            if self._tree is not None and self._node is not None:
                try:
                    self._tree.nodes.remove(self._node)
                except (ReferenceError, RuntimeError):
                    pass
            self._restore_selection()
            self._cleanup_created_groups()
            self._cancel_placement()
            self._finish_placement(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _confirm_placement(self):
        """Hook for operators that must make links only after a real drop."""

    def _cancel_placement(self):
        """Hook for operators with setup that only belongs to a confirmed drop."""

    def _track_new_groups(self, groups_before):
        self._created_groups = [
            group for group in bpy.data.node_groups
            if group.as_pointer() not in groups_before
        ]

    def _cleanup_created_groups(self):
        pending = list(self._created_groups or ())
        while pending:
            removed = False
            for group in tuple(pending):
                try:
                    if group.users == 0:
                        bpy.data.node_groups.remove(group)
                        pending.remove(group)
                        removed = True
                except (ReferenceError, RuntimeError):
                    pending.remove(group)
            if not removed:
                break

    def _restore_selection(self):
        if self._tree is None:
            return
        try:
            for other in self._tree.nodes:
                other.select = False
            for other in self._previous_selection or ():
                if other.id_data == self._tree:
                    other.select = True
            if self._previous_active is not None and self._previous_active.id_data == self._tree:
                self._tree.nodes.active = self._previous_active
        except (ReferenceError, RuntimeError):
            pass

    def _finish_placement(self, context):
        try:
            context.window.cursor_modal_restore()
            context.area.header_text_set(None)
            context.area.tag_redraw()
        except (ReferenceError, RuntimeError):
            pass
        self._node = None
        self._tree = None
        self._window_region = None
        self._previous_selection = None
        self._previous_active = None
        self._created_groups = None


def _invoke_group_placement(operator, context, event, create_group, width=None):
    """Build a shader-group node in the displayed tree, then start modal drop."""
    mat = context.object.active_material if context.object else None
    if mat is None:
        operator.report({"WARNING"}, "请先选择带有材质的物体")
        return {"CANCELLED"}
    mat.use_nodes = True
    tree = getattr(context.space_data, "edit_tree", None)
    if tree is None or tree.bl_idname != "ShaderNodeTree":
        operator.report({"WARNING"}, "请先打开可编辑的着色器节点树")
        return {"CANCELLED"}
    groups_before = {group.as_pointer() for group in bpy.data.node_groups}
    previous_selection = tuple(other for other in tree.nodes if other.select)
    previous_active = tree.nodes.active
    try:
        node = tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_group()
        if width is not None:
            node.width = width
        try:
            node.node_tree.color_tag = "TEXTURE"
        except Exception:
            pass
    except Exception as exc:
        if "node" in locals():
            tree.nodes.remove(node)
        operator.report({"ERROR"}, f"创建材质节点失败：{exc}")
        return {"CANCELLED"}
    operator._track_new_groups(groups_before)
    return operator._start_placement(
        context, event, node, tree, previous_selection, previous_active
    )


class NODE_OT_xl_add_oc_dirt(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_污渍】在光标位置添加Octane风格污垢/脏旧噪声节点组"""
    bl_idname = "node.xl_add_oc_dirt"
    bl_label = "OC_污渍"
    bl_description = "添加OC_污渍节点组（脏旧/磨损效果）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_dirt_noise_group)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_dirt_noise_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_oc_curvature(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_曲率】在光标位置添加基于法线方向的凹面/凸面曲率节点组"""
    bl_idname = "node.xl_add_oc_curvature"
    bl_label = "OC_曲率"
    bl_description = "添加OC_曲率节点组（凹面/凸面检测）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_curvature_group, 240)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_curvature_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 240
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_oc_color_correction(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_颜色校正】调节亮度/对比度/色相/饱和度/伽马/曝光"""
    bl_idname = "node.xl_add_oc_color_correction"
    bl_label = "OC_颜色校正"
    bl_description = "添加OC_颜色校正节点组（亮度/对比度/色相/饱和度）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_color_correction_group, 220)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_color_correction_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 220
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_oc_falloff(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_衰减】法线与视角/自定义方向的衰减效果"""
    bl_idname = "node.xl_add_oc_falloff"
    bl_label = "OC_衰减"
    bl_description = "添加OC_衰减节点组（法线/视角方向衰减）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_falloff_group, 220)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_falloff_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 220
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_oc_gaussian_spectrum(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_高斯光谱】基于波长的高斯分布光谱颜色生成器"""
    bl_idname = "node.xl_add_oc_gaussian_spectrum"
    bl_label = "OC_高斯光谱"
    bl_description = "添加OC_高斯光谱节点组（波长→颜色）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_gaussian_spectrum_group, 240)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_gaussian_spectrum_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 240
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_c4d_gradient(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：C4D_渐变】11种渐变投影类型+可编辑颜色渐变"""
    bl_idname = "node.xl_add_c4d_gradient"
    bl_label = "C4D_渐变"
    bl_description = "添加C4D_渐变节点组（2D/3D/圆柱等11种投影）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_c4d_gradient_group, 200)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_c4d_gradient_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 200
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_oc_rgbspectrum(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：OC_RGB光谱】输出纯RGB颜色到材质通道"""
    bl_idname = "node.xl_add_oc_rgbspectrum"
    bl_label = "OC_RGB光谱"
    bl_description = "添加OC_RGB光谱节点组（纯色输出）"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _invoke_group_placement(self, context, event, create_oc_rgbspectrum_group, 180)

    def execute(self, context):
        mat = context.object.active_material
        if not mat:
            self.report({"WARNING"}, "请先选择带有材质的物体")
            return {"CANCELLED"}
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeGroup")
        node.node_tree = create_oc_rgbspectrum_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = context.space_data.cursor_location
        node.width = 180
        node.select = True
        mat.node_tree.nodes.active = node
        return {'FINISHED'}


class NODE_OT_xl_add_c4d_cloud_layer(_ShaderNodePlacementMixin, bpy.types.Operator):
    """【操作符：C4D_云层材质】创建可用于平面的透明程序化云层材质节点组"""
    bl_idname = "node.xl_add_c4d_cloud_layer"
    bl_label = "C4D_云层材质"
    bl_description = "添加C4D_云层材质节点组（平面云层/透明遮罩/可受灯光影响）"
    bl_options = {'REGISTER', 'UNDO'}

    _cloud_material = None
    _cloud_object = None
    _cloud_material_created = False

    def invoke(self, context, event):
        obj = context.object
        if obj is None or not hasattr(obj.data, "materials"):
            self.report({"WARNING"}, "请选择可添加材质的物体")
            return {"CANCELLED"}
        mat = obj.active_material
        if mat is None:
            mat = bpy.data.materials.new("C4D_云层材质")
            obj.data.materials.append(mat)
            obj.active_material = mat
            self._cloud_material_created = True
        mat.use_nodes = True
        try:
            mat.blend_method = "BLEND"
        except Exception:
            pass
        try:
            mat.show_transparent_back = True
        except Exception:
            pass
        tree = getattr(context.space_data, "edit_tree", None)
        if tree is None or tree.bl_idname != "ShaderNodeTree":
            self.report({"WARNING"}, "请先打开可编辑的着色器节点树")
            return {"CANCELLED"}
        groups_before = {group.as_pointer() for group in bpy.data.node_groups}
        previous_selection = tuple(other for other in tree.nodes if other.select)
        previous_active = tree.nodes.active
        try:
            node = tree.nodes.new("ShaderNodeGroup")
            node.node_tree = create_c4d_cloud_layer_group()
            node.node_tree.color_tag = "TEXTURE"
            node.width = 260
        except Exception as exc:
            if "node" in locals():
                tree.nodes.remove(node)
            self.report({"ERROR"}, f"创建云层材质失败：{exc}")
            return {"CANCELLED"}
        self._cloud_material = mat
        self._cloud_object = obj
        self._track_new_groups(groups_before)
        return self._start_placement(
            context, event, node, tree, previous_selection, previous_active
        )

    def _confirm_placement(self):
        # Link only after a left-click drop.  Esc/right-click therefore never
        # replaces a user's existing Material Output connection.
        if self._tree is None or self._node is None:
            return
        nodes, links = self._tree.nodes, self._tree.links
        output = next((n for n in nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
        if output is None:
            output = nodes.new("ShaderNodeOutputMaterial")
            output.location = (self._node.location.x + 420, self._node.location.y)
        surface = output.inputs.get("Surface")
        shader = self._node.outputs.get("云层材质")
        if surface is not None and shader is not None:
            for link in list(surface.links):
                links.remove(link)
            links.new(shader, surface)

    def _cancel_placement(self):
        if not self._cloud_material_created or self._cloud_material is None:
            return
        try:
            if self._cloud_object is not None:
                self._cloud_object.data.materials.remove(self._cloud_material)
            if self._cloud_material.users == 0:
                bpy.data.materials.remove(self._cloud_material)
        except (ReferenceError, RuntimeError):
            pass

    def _finish_placement(self, context):
        super()._finish_placement(context)
        self._cloud_material = None
        self._cloud_object = None
        self._cloud_material_created = False

    def execute(self, context):
        obj = context.object
        if obj is None:
            self.report({"WARNING"}, "请先选择一个物体")
            return {"CANCELLED"}
        if not hasattr(obj.data, "materials"):
            self.report({"WARNING"}, "请选择可添加材质的物体")
            return {"CANCELLED"}

        mat = obj.active_material
        if mat is None:
            mat = bpy.data.materials.new("C4D_云层材质")
            obj.data.materials.append(mat)
            obj.active_material = mat
        mat.use_nodes = True
        try:
            mat.blend_method = "BLEND"
        except Exception:
            pass
        try:
            mat.show_transparent_back = True
        except Exception:
            pass

        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        node = nodes.new("ShaderNodeGroup")
        node.node_tree = create_c4d_cloud_layer_group()
        try:
            node.node_tree.color_tag = 'TEXTURE'
        except Exception:
            pass
        node.location = _cursor_location(context)
        node.width = 260
        node.select = True
        nodes.active = node

        output = next((n for n in nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
        if output is None:
            output = nodes.new("ShaderNodeOutputMaterial")
            output.location = (node.location.x + 420, node.location.y)
        surface = output.inputs.get("Surface")
        shader = node.outputs.get("云层材质")
        if surface is not None and shader is not None:
            for link in list(surface.links):
                links.remove(link)
            links.new(shader, surface)

        self.report({"INFO"}, "已创建 C4D_云层材质")
        return {'FINISHED'}


classes = (
    NODE_OT_xl_add_oc_dirt,
    NODE_OT_xl_add_oc_curvature,
    NODE_OT_xl_add_oc_color_correction,
    NODE_OT_xl_add_oc_falloff,
    NODE_OT_xl_add_oc_gaussian_spectrum,
    NODE_OT_xl_add_c4d_gradient,
    NODE_OT_xl_add_oc_rgbspectrum,
    NODE_OT_xl_add_c4d_cloud_layer,
)

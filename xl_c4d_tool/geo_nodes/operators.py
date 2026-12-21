"""在几何节点编辑器中以 C4D 式“拿起后放下”方式添加项目节点组。"""

from __future__ import annotations

import bpy
from bpy.props import StringProperty

from ..utils.library_catalog import category_definition, classify_group
from ..utils.modifier_library import ensure_node_group, with_scene_selection
from ..formula_candidate import resolve as resolve_for_creation


import colorsys

# 几何节点树 color_tag 实际可用的取值（子集）-> 对应主题色属性名。
# color_tag 决定“节点头部/标签底色”（展开时标签名那条），用 Blender 固定主题色板。
# 注意：几何节点树不接受 SHADER/DISTORT/FILTER/GROUP 等，仅以下有效。
_VALID_TAG_THEME = {
    "COLOR": "color_node",
    "CONVERTER": "converter_node",
    "GEOMETRY": "geometry_node",
    "INPUT": "input_node",
    "TEXTURE": "texture_node",
    "VECTOR": "vector_node",
    "ATTRIBUTE": "attribute_node",
    "OUTPUT": "output_node",
}


def _nearest_color_tag(rgb):
    """按色相把分类库色匹配到最接近的有效 color_tag，使节点头部色与库标签色一致。"""
    try:
        import bpy
        ne = bpy.context.preferences.themes[0].node_editor
    except Exception:
        return "NONE"
    h, s, _v = colorsys.rgb_to_hsv(*rgb[:3])
    if s < 0.12:  # 近灰色 -> 默认头色
        return "NONE"
    best, best_d = "NONE", 9.0
    for tag, attr in _VALID_TAG_THEME.items():
        try:
            th = colorsys.rgb_to_hsv(*[c for c in getattr(ne, attr)[:3]])[0]
        except Exception:
            continue
        dh = abs(h - th)
        dh = min(dh, 1.0 - dh)  # 色相环形距离
        if dh < best_d:
            best_d, best = dh, tag
    return best


def apply_group_header_color(node) -> bool:
    """只设置节点组的“头部色标签(color_tag)”，使其与该组在修改器库里的分类标签色一致；
    不再给节点主体(node.color)上色。返回是否成功设置。
    """
    tree = getattr(node, "node_tree", None)
    if node.bl_idname != "GeometryNodeGroup" or tree is None:
        return False
    name = tree.name
    if not (name.startswith("XL_") or name.startswith("C4D_")):
        return False
    key = classify_group(name)
    _path, lib_color, _icon = category_definition(key)
    tag = _nearest_color_tag(lib_color)
    try:
        if hasattr(tree, "color_tag"):
            tree.color_tag = tag
    except Exception:
        pass
    # 只改头部(color_tag)，不给节点主体上色（用户要求）
    try:
        node.use_custom_color = False
    except Exception:
        pass
    node["_xl_category_key"] = key
    return True


class NODE_OT_xl_unify_group_colors(bpy.types.Operator):
    bl_idname = "node.xl_unify_group_colors"
    bl_label = "统一节点表头颜色"
    bl_description = "按分类重新给本工程所有 XL/C4D 节点组实例的表头上色，修复历史不一致"
    bl_options = {"REGISTER", "UNDO"}

    all_trees: bpy.props.BoolProperty(
        name="处理全部节点树",
        description="勾选则处理整个文件的所有几何节点树；否则仅当前编辑的树",
        default=True,
    )

    def execute(self, context):
        trees = []
        if self.all_trees:
            trees = [t for t in bpy.data.node_groups if t.bl_idname == "GeometryNodeTree"]
        else:
            tree = getattr(context.space_data, "edit_tree", None)
            if tree is not None:
                trees = [tree]
        count = 0
        for tree in trees:
            for node in tree.nodes:
                if apply_group_header_color(node):
                    count += 1
        self.report({"INFO"}, f"已统一 {count} 个节点组表头颜色")
        return {"FINISHED"}


class NODE_OT_xl_place_asset_group(bpy.types.Operator):
    bl_idname = "node.xl_place_asset_group"
    bl_label = "放置 C4D 节点组"
    bl_description = "节点会跟随鼠标；左键放下，右键或 Esc 取消"
    bl_options = {"REGISTER", "UNDO", "BLOCKING"}

    group_name: StringProperty(name="节点组")
    tooltip: StringProperty(options={"HIDDEN"})
    _node = None
    _tree = None
    _window_region = None
    _previous_selection = None
    _previous_active = None
    _pre_import_groups = None
    _changed_preexisting = None
    _imported_groups = None
    _cleanup_retained = None

    @classmethod
    def description(cls, _context, properties):
        return properties.tooltip or cls.bl_description

    @classmethod
    def poll(cls, context):
        space = getattr(context, "space_data", None)
        return bool(
            context.area and context.area.type == "NODE_EDITOR"
            and space and space.tree_type == "GeometryNodeTree"
            and space.edit_tree and space.edit_tree.is_editable
        )

    def _move_to_mouse(self, context, event):
        if self._node is None or self._window_region is None:
            return
        region_x = event.mouse_x - self._window_region.x
        region_y = event.mouse_y - self._window_region.y
        self._node.location = self._window_region.view2d.region_to_view(
            region_x, region_y
        )

    def _snapshot_groups_before_import(self):
        """Keep only the small amount of pre-invoke state cancellation mutates.

        ``ensure_node_group`` can append a root and dependencies, or rename a
        stale local root before appending a new revision.  A modal cancel must
        not turn that temporary append into a file-level cache.  We therefore
        retain identity, name, and header state for existing groups only; no
        existing or linked group is ever a deletion candidate.
        """
        self._pre_import_groups = {
            group.as_pointer(): (group, group.name, getattr(group, "color_tag", None))
            for group in bpy.data.node_groups
        }
        self._imported_groups = ()
        self._changed_preexisting = {}
        self._cleanup_retained = ()

    def _record_imported_groups(self):
        before = self._pre_import_groups or {}
        self._imported_groups = tuple(
            group for group in bpy.data.node_groups
            if group.as_pointer() not in before
        )
        for pointer, (group, old_name, old_color) in before.items():
            try:
                now_color = getattr(group, "color_tag", None)
                if group.name != old_name or now_color != old_color:
                    self._changed_preexisting[pointer] = (
                        group, old_name, old_color, group.name, now_color
                    )
            except ReferenceError:
                pass

    def _record_preexisting_change(self, group):
        """Record only this invoke's visible mutation of an existing root."""
        if group is None or group.as_pointer() not in (self._pre_import_groups or {}):
            return
        old_group, old_name, old_color = self._pre_import_groups[group.as_pointer()]
        self._changed_preexisting[group.as_pointer()] = (
            old_group, old_name, old_color, group.name, getattr(group, "color_tag", None)
        )

    def _restore_pre_import_groups(self):
        """Best-effort restoration for existing names and header colors.

        A stale group may have been renamed to ``[旧版备份]`` by
        ``ensure_node_group``.  Restore it only after new same-name roots were
        safely removed; if a new root gained an external user, retaining that
        data is safer than renaming either datablock underneath its user.
        """
        for group, original_name, original_color_tag, changed_name, changed_color_tag in (getattr(self, "_changed_preexisting", None) or {}).values():
            try:
                if (
                    original_color_tag is not None
                    and hasattr(group, "color_tag")
                    and getattr(group, "color_tag", None) == changed_color_tag
                ):
                    group.color_tag = original_color_tag
                incumbent = bpy.data.node_groups.get(original_name)
                if group.name == changed_name and (incumbent is None or incumbent == group):
                    group.name = original_name
            except (ReferenceError, RuntimeError, AttributeError):
                pass

    def _cleanup_imported_groups(self):
        """Remove only cancellable, newly appended node groups.

        The deletion gate is zero *real* users.  A fake user alone is not a
        live external consumer of an append made by this invocation, so it is
        cleared immediately before removing that new group.  Real modifier or
        node-tree users protect the group; root-first removal then releases
        ordinary imported dependency chains.  Linked groups and cycles remain
        conservatively retained.  No orphan purge or unlinking removal is used.
        """
        pending = list(self._imported_groups or ())
        retained = []
        progress = True
        while pending and progress:
            progress = False
            next_pending = []
            for group in pending:
                try:
                    real_users = group.users - (1 if group.use_fake_user else 0)
                    if group.library is not None or real_users != 0:
                        next_pending.append(group)
                        continue
                    had_fake_user = group.use_fake_user
                    if had_fake_user:
                        group.use_fake_user = False
                    try:
                        bpy.data.node_groups.remove(group, do_unlink=False)
                    except (RuntimeError, AttributeError):
                        if had_fake_user:
                            group.use_fake_user = True
                        raise
                    progress = True
                except (ReferenceError, RuntimeError, AttributeError):
                    # A group removed by an earlier dependency step is already
                    # clean; any other failure is retained rather than forced.
                    try:
                        if group.name in bpy.data.node_groups:
                            next_pending.append(group)
                    except ReferenceError:
                        pass
            pending = next_pending
        for group in pending:
            try:
                retained.append(group.name)
            except ReferenceError:
                pass
        self._cleanup_retained = tuple(retained)
        self._restore_pre_import_groups()
        return self._cleanup_retained

    def _rollback(self, context):
        if getattr(self, "_tree", None) is not None and getattr(self, "_node", None) is not None:
            try:
                self._tree.nodes.remove(self._node)
            except (ReferenceError, RuntimeError):
                pass
        retained = self._cleanup_imported_groups()
        self._restore_selection()
        self._finish(context)
        return retained

    def _insert_group(self, group):
        self._node = self._tree.nodes.new("GeometryNodeGroup")
        self._node.node_tree = group
        if self.group_name == "XL_放样":
            from ..operators.loft_c4d_defaults_v2 import fresh_loft_node
            fresh_loft_node(self._node)
        elif self.group_name == "XL_样条约束":
            # Initialize only this fresh XL placement. Keep the group interface
            # and every existing node instance at its saved values.
            if group.get("xl_c4d_tool_asset_revision") == "20261214-constraint-negative-fit-v953":
                for key in ("C4D 直线兼容（试验）", "启用C4D样条首弯兼容"):
                    items = [s for s in group.interface.items_tree
                             if s.item_type == "SOCKET" and s.in_out == "INPUT" and s.name == key]
                    if len(items) != 1 or items[0].socket_type != "NodeSocketBool":
                        raise RuntimeError(f"样条约束兼容输入不唯一或类型错误 · {key}")
                    port = next((s for s in self._node.inputs if s.identifier == items[0].identifier), None)
                    if port is None or port.is_linked or port.type != "BOOLEAN":
                        raise RuntimeError(f"新建样条约束缺少独立输入 · {key}")
                    port.default_value = True
        self._node.label = group.name.replace("XL_", "", 1)
        apply_group_header_color(self._node)
        self._record_preexisting_change(group)
        self._node.width = max(180.0, self._node.width)
        self._node.select = True
        self._tree.nodes.active = self._node

    def _commit_field(self, context):
        if self.group_name == "XL_挤压":
            # Match modifier creation when the sole possible input is the active curve.
            # A populated, detached or shared host keeps its original placement defaults.
            from ..operators.modifier_library import xz_profile_supported
            owner = context.active_object
            tree = self._tree
            if owner is None or len(owner.modifiers) != 1:
                return
            modifier = owner.modifiers[0]
            if modifier.type != "NODES" or modifier.node_group != tree or not xz_profile_supported(owner):
                return
            if sorted(n.bl_idname for n in tree.nodes if n != self._node) != ["NodeGroupInput", "NodeGroupOutput"]:
                return
            if any(link.from_node.type != "GROUP_INPUT" or link.to_node.type != "GROUP_OUTPUT" for link in tree.links):
                return
            if tree.users > 1 and any(other != owner and any(
                    m.type == "NODES" and m.node_group == tree for m in other.modifiers)
                    for other in bpy.data.objects):
                return
            port = self._node.inputs.get("实验分离封盖和UV")
            if port is not None and port.type == "BOOLEAN" and not port.is_linked:
                port.default_value = True
            return
        if self.group_name == "XL_基础域":
            from ..operators.radial_source_link import attach_to_placed_node
            status = attach_to_placed_node(context.active_object, self._tree, self._node)
            if status == "stale":
                self.report({"WARNING"}, "原始径向坐标与当前对象不匹配，使用当前几何位置")

    def execute(self, context):
        # Scripted placement uses the editor cursor; clicked UI stays modal.
        self._snapshot_groups_before_import()
        self._tree = context.space_data.edit_tree
        self._previous_selection = tuple(n for n in self._tree.nodes if n.select)
        self._previous_active = self._tree.nodes.active
        try:
            group = with_scene_selection(context, resolve_for_creation, self.group_name,
                                         ensure_node_group=ensure_node_group)
            self._record_imported_groups()
            for n in self._tree.nodes:
                n.select = False
            self._insert_group(group)
            self._node.location = context.space_data.cursor_location
            self._commit_field(context)
        except (OSError, RuntimeError, ReferenceError, AttributeError, TypeError) as exc:
            self._record_imported_groups()
            self._rollback(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self._finish(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        self._snapshot_groups_before_import()
        try:
            group = with_scene_selection(context, resolve_for_creation, self.group_name,
                                         ensure_node_group=ensure_node_group)
        except (OSError, RuntimeError) as exc:
            self._record_imported_groups()
            self._rollback(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self._record_imported_groups()
        self._tree = context.space_data.edit_tree
        self._previous_selection = tuple(other for other in self._tree.nodes if other.select)
        self._previous_active = self._tree.nodes.active
        self._window_region = next((region for region in context.area.regions if region.type == "WINDOW"), None)
        if self._window_region is None:
            self._rollback(context)
            return {"CANCELLED"}
        try:
            for other in self._tree.nodes:
                other.select = False
            self._insert_group(group)
            self._move_to_mouse(context, event)
            context.window.cursor_modal_set("CROSSHAIR")
            context.window_manager.modal_handler_add(self)
            context.area.header_text_set("移动鼠标定位 · 左键放下 · 右键/Esc 取消")
        except (ReferenceError, RuntimeError, AttributeError, TypeError):
            self._rollback(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self._move_to_mouse(context, event)
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            try:
                self._commit_field(context)
            except (RuntimeError, ReferenceError, AttributeError, TypeError, ValueError) as exc:
                self._rollback(context)
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            self._finish(context)
            return {"FINISHED"}
        if event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            retained = self._rollback(context)
            if retained:
                self.report({"INFO"}, "取消保留仍有使用者的导入组：" + "、".join(retained))
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _finish(self, context):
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
        self._pre_import_groups = None
        self._changed_preexisting = None
        self._imported_groups = None

    def _restore_selection(self):
        if self._tree is None:
            return
        try:
            for other in self._tree.nodes:
                other.select = False
            for other in self._previous_selection or ():
                if other.id_data == self._tree:
                    other.select = True
            if self._previous_active is None:
                self._tree.nodes.active = None
            elif self._previous_active.id_data == self._tree:
                self._tree.nodes.active = self._previous_active
        except (ReferenceError, RuntimeError, TypeError):
            pass


class NODE_OT_xl_nested_extrude(bpy.types.Operator):
    bl_idname = "node.xl_nested_extrude"
    quad: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bl_label = "挤压封盖预设"
    single: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bl_description = "启用分离封盖和 UV。双四边轮廓保持坐标并启用等比封盖 UV，其他双环启用双环贴图。保留方向、距离、分段、端盖与三角填充选择"
    bl_options = {"REGISTER", "UNDO"}
    tree_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    source_name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        from ..panels.main_panel import nested_preset_target
        target = nested_preset_target(context, single=self.single)
        if not target:
            return {"CANCELLED"}
        tree, node, ob, ports = target
        if (tree.name, node.name, ob.name) != (self.tree_name, self.node_name, self.source_name):
            return {"CANCELLED"}
        if self.quad != (not self.single and all(len(s.points)==4 for s in ob.data.splines)):
            return {"CANCELLED"}
        old = [p.default_value for p in ports]
        try:
            for p in ports:
                p.default_value = True
            if not all(p.default_value for p in ports):
                raise ValueError("封盖预设未完整写入")
            tree.update_tag()
        except (AttributeError, ValueError, RuntimeError, TypeError) as exc:
            for p, v in zip(ports, old):
                p.default_value = v
            tree.update_tag()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


from .loft_revision import NODE_OT_xl_loft_revision
classes = (NODE_OT_xl_loft_revision, NODE_OT_xl_place_asset_group, NODE_OT_xl_unify_group_colors, NODE_OT_xl_nested_extrude)


def register():
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

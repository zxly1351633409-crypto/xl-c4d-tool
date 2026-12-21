"""几何节点助手：分类、搜索、彩色专属图标与鼠标放置。"""

from __future__ import annotations

import bpy

from ..utils.icon_manager import icon_value
from ..utils.library_catalog import category_definition
from ..utils.modifier_library import grouped_modifier_manifest, load_modifier_manifest


def _draw_button(layout, item):
    layout.operator_context = "INVOKE_DEFAULT"
    layout.scale_y = 1.55
    from ..panels.xl_shelf import button
    button(layout,item,node=True)


class NODE_PT_xl_geo_assistant(bpy.types.Panel):
    bl_label = "C4D 几何节点助手"
    bl_idname = "NODE_PT_xl_geo_assistant"
    bl_description = "项目节点组：分类浏览、搜索、鼠标跟随放置"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "c4d小工具"

    @classmethod
    def poll(cls, context):
        return getattr(context.space_data, "tree_type", None) == "GeometryNodeTree"

    def draw(self, context):
        layout = self.layout
        props = context.scene.xl_c4d_tool_props

        search = layout.row(align=True)
        search.prop(props, "modifier_search", text="", icon="VIEWZOOM")
        if not props.modifier_search.strip():
            search.label(text=f"{len(load_modifier_manifest())} 项",icon="NODETREE")
        query = props.modifier_search.strip().casefold()
        from ..operators.spline_cloner_presets import node_buttons
        from ..panels.xl_shelf import shelf, quick, status
        filtered = shelf(layout,context,props,node=True) if not query else False
        if query:status(layout,context,True)
        preset_found = node_buttons(layout, context, query)
        quick(layout,context,node=True)
        from ..utils.scatter_node_controls import draw_scatter_controls
        draw_scatter_controls(layout, context)
        from ..panels.main_panel import draw_extrude_node_controls
        draw_extrude_node_controls(layout, context)
        from ..operators.spline_cloner_presets import draw_node_cloner
        draw_node_cloner(layout, context)
        from ..operators.loft_c4d_defaults_v2 import draw_loft_node_path
        draw_loft_node_path(layout, context)
        from ..utils.compat_notes import draw_compat_node
        draw_compat_node(layout, context)
        from ..operators.node_bind_rails import draw_binding
        draw_binding(layout, context)
        if filtered:
            return
        if query:
            from ..utils.modifier_library import matching_assets
            items = list(matching_assets(query))
            if preset_found and not items:
                return
            box = layout.box()
            box.label(text=f"搜索结果 · {len(items)}", icon="VIEWZOOM")
            grid = box.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            if not items:box.label(text="试试工具名或参数名",icon="INFO")
            for item in items:
                _draw_button(grid, item)
            return

        for key, items in grouped_modifier_manifest().items():
            path, color, icon = category_definition(key)
            panel_id = "xl_geo_" + key.replace(".", "_")
            header, body = layout.panel(panel_id, default_closed=key not in {"generator.mesh", "generator.spline_primitive"})
            header.scale_y = 1.35
            cat_icon = icon_value(f"__cat_color_{key}")
            if cat_icon:
                header.label(text=f"{path.replace('/', ' · ')} · {len(items)}", icon_value=cat_icon)
            else:
                header.label(text=f"{path.replace('/', ' · ')} · {len(items)}", icon=icon)
            if body:
                grid = body.grid_flow(row_major=True, columns=2, even_columns=True, even_rows=True, align=True)
                for item in items:
                    _draw_button(grid, item)

        layout.label(text="左键按钮后移动鼠标；在画布左键放下", icon="MOUSE_LMB")
        layout.separator()
        layout.operator("node.xl_unify_group_colors", text="统一节点表头颜色", icon="COLOR")


classes = (NODE_PT_xl_geo_assistant,)


def register():
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

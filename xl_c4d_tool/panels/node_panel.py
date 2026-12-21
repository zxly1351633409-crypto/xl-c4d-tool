"""彩色、可折叠、可搜索的原生节点助手。"""

from __future__ import annotations

import bpy
from bpy.props import StringProperty
from bpy.types import Panel

from ..utils.addon_preferences import get_addon_preferences
from ..utils.icon_manager import native_category_icon
from ..utils.node_discovery import (
    get_category_color_prop_name,
    get_complete_node_data,
    resolve_tree_type,
)


def _ids(value):
    return [item for item in (value or "").split("|") if item]


def _catalog(context):
    return get_complete_node_data(context).get(resolve_tree_type(context), {})


def _lookup(catalog):
    result = {}
    for category, payload in catalog.items():
        for node_id, label in payload.get("nodes", []):
            result[node_id] = (label, category)
    return result


def _draw_color_header(header, prefs, category, count):
    header.scale_y = 1.35
    cat_icon = native_category_icon(category, button=False)
    if cat_icon:
        header.label(text=f"{category} · {count}", icon_value=cat_icon)
    else:
        header.label(text=f"{category} · {count}", icon="NODETREE")


def _draw_node_button(layout, node_id, label, category, favorites):
    row = layout.row(align=True)
    row.scale_y = 1.5
    btn_icon = native_category_icon(category, button=True)
    if btn_icon:
        op = row.operator("node.xl_add_catalog_node", text=label, icon_value=btn_icon)
    else:
        op = row.operator("node.xl_add_catalog_node", text=label, icon="NODE")
    op.node_type = node_id
    op.category = category
    star = row.operator(
        "node.xl_toggle_favorite", text="",
        icon="SOLO_ON" if node_id in favorites else "SOLO_OFF",
        depress=node_id in favorites,
    )
    star.node_type = node_id


def _draw_nodes(layout, nodes, favorites, columns, category="其他"):
    grid = layout.grid_flow(row_major=True, columns=columns, even_columns=True, even_rows=True, align=True)
    for node_id, label in nodes:
        _draw_node_button(grid, node_id, label, category, favorites)


def _draw_active_tools(layout, context, *, compact=False):
    from ..operators.object_field_node import draw_object_field_node
    has_field = draw_object_field_node(layout, context)
    from ..utils.scatter_node_controls import draw_scatter_controls
    has_scatter = draw_scatter_controls(layout, context, compact=compact)
    from .main_panel import draw_extrude_node_controls
    has_extrude = draw_extrude_node_controls(layout, context)
    from ..operators.node_bind_rails import draw_binding
    has_binding = draw_binding(layout, context)
    from ..operators import spline_cloner_presets as presets
    has_cloner = presets.draw_node_cloner(layout, context)
    from ..operators.loft_c4d_defaults_v2 import draw_loft_node_path
    from ..geo_nodes.loft_revision import draw_revision
    draw_revision(layout, context)
    draw_loft_node_path(layout, context)
    from ..utils.compat_notes import draw_compat_node
    has_compat = draw_compat_node(layout, context)
    presets.node_buttons(layout, context, context.window_manager.xl_node_search_query.strip().casefold())
    return any((has_field, has_extrude, has_scatter, has_binding, has_cloner, has_compat))


def draw_browser(layout, context, *, popover=False):
    active = False if popover else _draw_active_tools(layout, context)
    prefs = get_addon_preferences(context)
    catalog = _catalog(context)
    if prefs is None or not catalog:
        if not active:
            layout.label(text="当前编辑器没有可用节点", icon="INFO")
        return
    search = layout.row(align=True)
    search.prop(context.window_manager, "xl_node_search_query", text="", icon="VIEWZOOM")
    search.operator("preferences.xl_open_addon", text="", icon="PREFERENCES")
    lookup = _lookup(catalog)
    favorites = set(_ids(prefs.node_favorites))
    query = context.window_manager.xl_node_search_query.strip().casefold()
    if query:
        nodes = [
            (node_id, label) for node_id, (label, category) in lookup.items()
            if query in node_id.casefold() or query in label.casefold() or query in category.casefold()
        ]
        nodes.sort(key=lambda item: item[0].casefold())
        nodes = nodes[:prefs.node_max_search_results]
        # Use the geometry assistant's original placement path for XL hits.
        # Normal native results retain their own favorites and search budget.
        tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
        assets = []
        if (tree and tree.bl_idname == "GeometryNodeTree" and tree.is_editable
                and getattr(context.space_data, "tree_type", None) == "GeometryNodeTree"):
            from ..utils.modifier_library import matching_assets
            assets = list(matching_assets(query))
        if assets:
            from ..geo_nodes.panel import _draw_button
            group = layout.box()
            group.label(text=f"XL 节点组 · {len(assets)}", icon="GEOMETRY_NODES")
            grid = group.grid_flow(row_major=True, columns=1 if len(assets)==1 else 2,
                                   even_columns=True, align=True)
            for item in assets[:prefs.node_max_search_results]:
                _draw_button(grid, item)
        if nodes or not assets:
            box = layout.box()
            heading = "原生节点" if assets else "搜索结果"
            box.label(text=f"{heading} · {len(nodes)}", icon="VIEWZOOM")
            _draw_nodes(box, nodes, favorites, prefs.node_columns, "搜索")
        return

    if popover:
        # Region panels are unavailable inside popovers. Keep the compact
        # view short and use Blender's own category browser for all entries.
        layout.menu("NODE_MT_add", text="浏览原生节点", icon="NODETREE")
        for label, ids in (("收藏", prefs.node_favorites), ("最近", prefs.node_recent)):
            items = [(key, lookup[key][0]) for key in _ids(ids) if key in lookup]
            if items:
                layout.label(text=label)
                _draw_nodes(layout, items[:4], favorites, 2, label)
        return

    for special, ids, icon, closed in (
        ("收藏", _ids(prefs.node_favorites), "SOLO_ON", False),
        ("最近", _ids(prefs.node_recent), "RECOVER_LAST", True),
    ):
        nodes = [(node_id, lookup[node_id][0]) for node_id in ids if node_id in lookup]
        if not nodes:
            continue
        header, body = layout.panel("xl_native_" + special, default_closed=closed)
        header.label(text=f"{special} · {len(nodes)}", icon=icon)
        if body:
            _draw_nodes(body, nodes, favorites, prefs.node_columns, special)

    for index, (category, payload) in enumerate(catalog.items()):
        nodes = payload.get("nodes", [])
        panel_id = f"xl_native_category_{index}_{resolve_tree_type(context)}"
        header, body = layout.panel(panel_id, default_closed=category not in {"输入", "几何"})
        _draw_color_header(header, prefs, category, len(nodes))
        if body:
            _draw_nodes(body, nodes, favorites, prefs.node_columns, category)


class XlNodeToolsNPanel(Panel):
    bl_label = "快捷节点"
    bl_idname = "NODE_EDITOR_PT_xl_node_tools_npanel"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "快捷节点"

    @classmethod
    def poll(cls, context):
        prefs = get_addon_preferences(context)
        return bool(prefs and prefs.node_show_in_n_panel and resolve_tree_type(context))

    def draw(self, context):
        draw_browser(self.layout, context)


class XlNodeQuickPopover(Panel):
    bl_idname = "NODE_EDITOR_PT_xl_quick_popover"
    bl_label = "快捷节点"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "HEADER"
    bl_ui_units_x = 17

    def draw(self, context):
        draw_browser(self.layout, context, popover=True)


class XlNodeToolsPopover(Panel):
    bl_idname = "NODE_EDITOR_PT_xl_active_tools"
    bl_label = "当前节点设置"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "HEADER"
    bl_ui_units_x = 17

    def draw(self, context):
        if not _draw_active_tools(self.layout, context, compact=True):
            self.layout.label(text="选择 XL 节点组可查看设置", icon="INFO")


class XlNodeToolsTPanel(Panel):
    """Standalone T-toolbar panel; deliberately does not inherit HIDE_BACK."""

    bl_label = "快捷节点浏览器"
    bl_idname = "NODE_EDITOR_PT_xl_node_tools_toolbar"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "TOOLS"

    @classmethod
    def poll(cls, context):
        prefs = get_addon_preferences(context)
        return bool(prefs and prefs.node_show_in_t_panel and resolve_tree_type(context))

    def draw(self, context):
        ui_scale = context.preferences.system.ui_scale
        if context.region.width < 204 * ui_scale:
            col = self.layout.column(align=True)
            col.scale_y = 1.45
            col.popover(panel=XlNodeQuickPopover.bl_idname, text="", icon="VIEWZOOM")
            if resolve_tree_type(context) == "GeometryNodeTree":
                col.popover(panel=XlNodeToolsPopover.bl_idname, text="", icon="PREFERENCES")
            return
        draw_browser(self.layout, context)


def add_auto_show_button(self, context):
    if getattr(context.space_data, "type", None) != "NODE_EDITOR":
        return
    prefs = get_addon_preferences(context)
    if prefs is None:
        return
    op = self.layout.operator("node.xl_auto_show_toolbar", text="", icon="MENU_PANEL", depress=prefs.auto_show_toolbar)
    op.enable = not prefs.auto_show_toolbar


classes = (XlNodeToolsNPanel, XlNodeQuickPopover, XlNodeToolsPopover, XlNodeToolsTPanel)


def register():
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.WindowManager.xl_node_search_query = StringProperty(name="节点搜索", default="")
    bpy.types.NODE_HT_header.append(add_auto_show_button)


def unregister():
    try:
        bpy.types.NODE_HT_header.remove(add_auto_show_button)
    except (ValueError, RuntimeError):
        pass
    if hasattr(bpy.types.WindowManager, "xl_node_search_query"):
        del bpy.types.WindowManager.xl_node_search_query
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

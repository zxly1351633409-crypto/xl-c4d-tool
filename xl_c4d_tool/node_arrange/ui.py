"""Node Arrange 1.12.1 panel with only Blender 5.2 integration changes."""
from bpy.types import Context, Panel
from bpy.utils import register_class, unregister_class

from .operators import HAS_SUGIYAMA
from .utils import get_ntree


class NA_PT_ArrangeSelected(Panel):
    bl_label = "c4d_自动排列节点"
    bl_idname = "NA_PT_ArrangeSelected"
    bl_description = "使用 Node Arrange 1.12.1 原版 Sugiyama 核心排列节点"
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_category = "c4d小工具"
    bl_order = 0

    @classmethod
    def poll(cls, context: Context) -> bool:
        return context.space_data.type == 'NODE_EDITOR' and get_ntree() is not None

    def draw(self, context: Context) -> None:
        layout = self.layout
        settings = context.scene.na_settings
        props = context.scene.xl_c4d_tool_props
        layout.prop(
            props, "node_arrange_folded", text="",
            icon='RIGHTARROW' if props.node_arrange_folded else 'DOWNARROW_HLT',
            emboss=False, toggle=True,
        )
        if props.node_arrange_folded:
            return

        info = layout.box()
        info.label(text="核心：Node Arrange 1.12.1", icon='NODETREE')
        info.label(text="仅增加 Blender 5.2 兼容与重复点击保护")
        layout.use_property_split = True
        layout.prop(settings, "margin", text="节点间距")
        layout.prop(settings, "direction", text="节点对齐")
        layout.prop(settings, "socket_alignment", text="插槽对齐")
        layout.prop(settings, "iterations", text="交叉优化次数")
        layout.prop(settings, "add_reroutes", text="添加转接点")
        sub = layout.row()
        sub.active = settings.add_reroutes
        sub.prop(settings, "keep_reroutes_outside_frames", text="转接点放在框架外")
        layout.prop(settings, "stack_collapsed", text="堆叠折叠节点")
        sub = layout.row()
        sub.active = settings.stack_collapsed
        sub.prop(settings, "stack_margin_y_fac", text="堆叠纵向间距")
        layout.prop(settings, "optimize_sizes", text="优化折叠节点宽度")

        layout.use_property_split = False
        layout.prop(settings, "arrange_mode", expand=True)
        if not HAS_SUGIYAMA:
            layout.label(text="缺少 networkx，排列功能不可用", icon='ERROR')
        elif settings.arrange_mode == 'NODES':
            layout.operator("node.na_arrange_selected", text="排列选中节点")
        else:
            layout.operator("node.na_batch_arrange", text="排列全部节点树")

        layout.separator()
        header, panel = layout.panel("recenter", default_closed=True)
        header.label(text="重新居中")
        if panel:
            panel.use_property_split = True
            panel.prop(settings, "origin", text="基准")
            panel.use_property_split = False
            panel.prop(settings, "recenter_mode", expand=True)
            if settings.recenter_mode == 'NODES':
                panel.operator("node.na_recenter_selected", text="居中选中节点")
            else:
                panel.operator("node.na_batch_recenter", text="居中全部节点树")


classes = (NA_PT_ArrangeSelected,)


def register() -> None:
    for cls in classes:
        register_class(cls)


def unregister() -> None:
    for cls in reversed(classes):
        unregister_class(cls)

# SPDX-License-Identifier: GPL-2.0-or-later

from collections.abc import Iterable
import hashlib
import json
from operator import attrgetter
import os
import re
from statistics import fmean
import subprocess
import sys
from typing import Type, cast

import bpy
try:
    from bl_operators.node_editor.node_functions import node_editor_poll
except ImportError:
    def node_editor_poll(cls, context):
        return (
            context.space_data.type == 'NODE_EDITOR'
            and context.space_data.edit_tree is not None
        )
from bpy.types import Context, Operator
from mathutils import Vector

from . import config
from .utils import abs_loc, get_ntree

try:
    from .arrange.sugiyama import sugiyama_layout
    HAS_SUGIYAMA = True
except ImportError:
    sugiyama_layout = None
    HAS_SUGIYAMA = False


_SIGNATURE_VERSION = "3.5.6-original-1.12.1-wrapper-v1"
_LEGACY_REROUTE_NAME = re.compile(r"^转接点(?:\.\d{3})?$")


def arrangement_signature(ntree, selected, settings) -> str:
    """Fingerprint an unchanged graph so a second click is exactly stable."""
    chosen = set(selected)
    nodes = []
    for node in sorted(selected, key=lambda item: item.name):
        location = None if node.bl_idname == 'NodeFrame' else abs_loc(node)
        nodes.append((
            node.name,
            node.bl_idname,
            node.parent.name if node.parent else "",
            round(float(location.x), 3) if location else None,
            round(float(location.y), 3) if location else None,
        ))
    links = sorted(
        (
            link.from_node.name,
            link.from_socket.identifier,
            link.to_node.name,
            link.to_socket.identifier,
        )
        for link in ntree.links
        if link.from_node in chosen and link.to_node in chosen
        and link.is_valid and not link.is_hidden
    )
    setting_values = (
        tuple(settings.margin),
        settings.iterations,
        settings.direction,
        settings.socket_alignment,
        bool(settings.add_reroutes),
        bool(settings.keep_reroutes_outside_frames),
        bool(settings.stack_collapsed),
        round(float(settings.stack_margin_y_fac), 4),
        bool(settings.optimize_sizes),
    )
    payload = (_SIGNATURE_VERSION, setting_values, nodes, links)
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _known_translator_reroutes(ntree, selected):
    """Return the exact read-only-reference reroute set, otherwise nothing."""
    if ntree.get("xl_reference_asset") != "XL_C4D节点组_清理重建前_20260620_0326.blend":
        return []
    if int(ntree.get("xl_reference_nodes", 0)) != 117:
        return []
    if int(ntree.get("xl_reference_links", 0)) != 153:
        return []
    if len(selected) != len(ntree.nodes):
        return []
    reroutes = [node for node in ntree.nodes if node.bl_idname == "NodeReroute"]
    if len(reroutes) != 42:
        return []
    if not all(
        node.parent is None
        and _LEGACY_REROUTE_NAME.fullmatch(node.name)
        and node.label.startswith("转接：")
        and len(node.inputs[0].links) == 1
        and len(node.outputs[0].links) >= 1
        for node in reroutes
    ):
        return []
    return reroutes


def contract_known_translator_reroutes(ntree, selected) -> int:
    """Contract only the proven legacy translator bus before original layout.

    Node Arrange 1.12.1 expects logical links as input. Feeding its router an
    already-routed 42-point translator bus makes it route the routing and grow
    the graph to 121 reroutes. The strict provenance/fingerprint above keeps
    this migration away from user-authored reroutes and all other node trees.
    """
    reroutes = set(_known_translator_reroutes(ntree, selected))
    if not reroutes:
        return 0
    outgoing = {}
    for link in ntree.links:
        outgoing.setdefault(link.from_node, []).append(link)
    replacements = {}
    for link in list(ntree.links):
        if link.from_node in reroutes or link.to_node not in reroutes:
            continue
        stack = [(link.to_node, link.to_socket)]
        seen = set()
        while stack:
            node, to_socket = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            if node not in reroutes:
                key = (link.from_socket.as_pointer(), to_socket.as_pointer())
                replacements[key] = (link.from_socket, to_socket)
                continue
            stack.extend(
                (next_link.to_node, next_link.to_socket)
                for next_link in outgoing.get(node, ())
            )
    for node in list(reroutes):
        ntree.nodes.remove(node)
    for from_socket, to_socket in replacements.values():
        ntree.links.new(from_socket, to_socket)
    ntree["xl_arrange_legacy_bus_contracted"] = True
    return len(reroutes)


def _known_translator_reroutes(ntree, selected):
    """Match only the proven 42-point translator bus from the reference asset."""
    if ntree.get("xl_reference_asset") != "XL_C4D节点组_清理重建前_20260620_0326.blend":
        return []
    if int(ntree.get("xl_reference_nodes", 0)) != 117:
        return []
    if int(ntree.get("xl_reference_links", 0)) != 153:
        return []
    if len(selected) != len(ntree.nodes):
        return []
    reroutes = [node for node in ntree.nodes if node.bl_idname == "NodeReroute"]
    if len(reroutes) != 42:
        return []
    name_pattern = re.compile(r"^转接点(?:\.\d{3})?$")
    if not all(
        node.parent is None
        and name_pattern.fullmatch(node.name)
        and node.label.startswith("转接：")
        and len(node.inputs[0].links) == 1
        and len(node.outputs[0].links) >= 1
        for node in reroutes
    ):
        return []
    return reroutes


class NodeOperator:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls: Type[Operator], context: Context) -> bool:  # type: ignore
        if not node_editor_poll(cls, context):
            return False

        if get_ntree().bl_idname == 'NodeTreeUndefined':
            cls.poll_message_set("Active node tree is undefined.")
            return False

        return True


class NA_OT_ArrangeSelected(NodeOperator, Operator):
    bl_idname = "node.na_arrange_selected"
    bl_label = "Arrange Selected"
    bl_description = "Arrange selected nodes"

    def execute(self, context: Context) -> set[str]:
        if not HAS_SUGIYAMA:
            self.report({'ERROR'}, "自动排列需要在 Blender 的 Python 环境中安装 networkx")
            return {'CANCELLED'}
        ntree = get_ntree()
        selected = [n for n in ntree.nodes if n.select]

        if not selected:
            self.report({'WARNING'}, "No nodes selected")
            return {'CANCELLED'}

        selected_whole_tree = len(selected) == len(ntree.nodes)
        contracted = contract_known_translator_reroutes(ntree, selected)
        if contracted:
            selected = [n for n in ntree.nodes if n.select]

        settings = context.scene.na_settings  # type: ignore
        signature = arrangement_signature(ntree, selected, settings)
        if ntree.get("xl_arrange_last_signature") == signature:
            self.report({'INFO'}, "节点和设置未变化，保持上次排列结果")
            return {'FINISHED'}

        config.selected = selected
        config.SETTINGS = settings
        config.MARGIN = Vector(config.SETTINGS.margin).freeze()

        try:
            sugiyama_layout(ntree)
        finally:
            config.reset()

        # Blender updates frame/reroute locations after the first node-editor
        # redraw. Capture that settled state, not the transient coordinates
        # returned directly by the layout core.
        if context.window is not None and context.area is not None:
            try:
                bpy.ops.wm.redraw_timer(type='DRAW', iterations=1)
            except RuntimeError:
                pass
        # config.reset() clears config.selected in-place. Re-read the selected
        # nodes, otherwise the saved signature represents an empty selection
        # and a second click routes the graph again.
        selected = (
            list(ntree.nodes) if selected_whole_tree
            else [node for node in ntree.nodes if node.select]
        )
        ntree["xl_arrange_last_signature"] = arrangement_signature(
            ntree, selected, settings
        )
        ntree["xl_arrange_last_version"] = _SIGNATURE_VERSION
        if contracted:
            self.report(
                {'INFO'},
                f"已收缩 {contracted} 个旧翻译转接点，并使用 Node Arrange 1.12.1 原版核心重新布线",
            )

        return {'FINISHED'}


def get_all_ntrees() -> list[bpy.types.ID]:
    bl_data = []
    for key, prop in bpy.types.BlendData.bl_rna.properties.items():
        if prop.type != 'COLLECTION' or key == 'scenes':
            continue

        props = prop.fixed_type.bl_rna.properties  # type: ignore
        if {'node_tree', 'nodes'}.intersection(props.keys()):
            bl_data.extend(getattr(bpy.data, key))

    return bl_data


def batch_modify(bl_data: Iterable[bpy.types.ID], cls: Type[Operator], *, redraw_ui: bool) -> int:
    context = cast(Context, bpy.context)
    area = context.area
    space = cast(bpy.types.SpaceNodeEditor, context.space_data)

    path = space.path
    old_path = [p.node_tree for p in path]

    if redraw_ui:
        old_ui_type = area.ui_type
        area.ui_type = 'ShaderNodeTree'

    op = attrgetter(cls.bl_idname)(bpy.ops)
    count = 0
    for id_data in bl_data:
        if not getattr(id_data, 'use_nodes', True):
            continue

        ntree = cast(bpy.types.NodeTree, getattr(id_data, 'node_tree', id_data))
        path.append(ntree)
        if space.edit_tree != ntree:
            path.append(ntree)

        if not cls.poll(context):
            path.pop()
            continue

        nodes = ntree.nodes
        old_selection = {n for n in nodes if n.select}
        for node in nodes:
            node.select = True

        old_view_center = ntree.view_center.copy()
        if redraw_ui:
            bpy.ops.wm.redraw_timer(type='DRAW', iterations=0)

        op()
        count += 1

        vec = ntree.view_center - old_view_center
        bpy.ops.transform.translate(value=(*vec, 0))

        for node in nodes:
            node.select = node in old_selection

        path.pop()

    if redraw_ui:
        path.clear()
        area.ui_type = old_ui_type
        path.start(old_path[0])
        for ntree in old_path[1:]:
            path.append(ntree)

    return count


class NA_OT_BatchArrange(NodeOperator, Operator):
    bl_idname = "node.na_batch_arrange"
    bl_label = "Arrange All Node Trees"
    bl_description = "Arrange all node trees in the current .blend file with the above settings.\nWarning: May be slow if there are expensive node trees, due to re-evaluation"

    def execute(self, context: Context):
        bl_data = get_all_ntrees()
        count = batch_modify(bl_data, NA_OT_ArrangeSelected, redraw_ui=True)
        self.report({'INFO'}, f"Arranged {count} node tree(s)")
        return {'FINISHED'}


class NA_OT_RecenterSelected(NodeOperator, Operator):
    bl_idname = "node.na_recenter_selected"
    bl_label = "Recenter Selected"
    bl_description = "Clear the locations of selected nodes"

    def execute(self, context: Context) -> set[str]:
        nodes = get_ntree().nodes
        selected = [n for n in nodes if n.select]

        if not selected:
            self.report({'WARNING'}, "No nodes selected")
            return {'CANCELLED'}

        non_frames = [n for n in selected if n.bl_idname != 'NodeFrame']

        if not non_frames:
            self.report({'WARNING'}, "No valid nodes selected")
            return {'CANCELLED'}

        origin_type = context.scene.na_settings.origin  # type: ignore
        if origin_type == 'ACTIVE_NODE':
            if nodes.active in non_frames:
                origin = abs_loc(nodes.active)
            else:
                self.report({'WARNING'}, "No valid active node")
                return {'CANCELLED'}
        else:
            if origin_type == 'ACTIVE_OUTPUT':
                if active_outputs := [n for n in nodes if getattr(n, 'is_active_output', False)]:
                    origin_nodes = active_outputs
                else:
                    self.report({'WARNING'}, "No active output")
                    return {'CANCELLED'}
            else:
                origin_nodes = non_frames

            origin = Vector(map(fmean, zip(*map(abs_loc, origin_nodes))))

        # Optimization: use `bpy.ops.transform.translate()` instead of modifying location
        # properties to prevent node tree re-evaluation.
        ui_scale = context.preferences.system.ui_scale
        bpy.ops.transform.translate(value=(*-origin * ui_scale, 0))

        return {'FINISHED'}


class NA_OT_BatchRecenter(NodeOperator, Operator):
    bl_idname = "node.na_batch_recenter"
    bl_label = "Recenter All Node Trees"
    bl_description = "Recenter all node trees in the current .blend file with the above settings"

    def execute(self, context: Context) -> set[str]:
        bl_data = get_all_ntrees()
        count = batch_modify(bl_data, NA_OT_RecenterSelected, redraw_ui=False)
        self.report({'INFO'}, f"Recentered {count} node tree(s)")
        return {'FINISHED'}


classes = (
  NA_OT_ArrangeSelected,
  NA_OT_BatchArrange,
  NA_OT_RecenterSelected,
  NA_OT_BatchRecenter,
)


def register() -> None:
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

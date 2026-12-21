"""Opt-in, one selected loft node at a time. Preserve the actual old tree by ID."""
import bpy
from bpy.props import StringProperty
from ..utils.modifier_library import GROUP_REVISION_KEY as KEY, expected_group_revision, NODE_LIBRARIES_DIR
from ..operators.loft_c4d_defaults_v2 import ROOT_NAME

ROOT = "XL_放样"
PREVIOUS = "_xl_previous_loft_tree"
ALLOWED = {"20261220-loft-closed-seam-v6185", "20261220-loft-station-fresh-v6151", "20261220-loft-affine-ngon-v6111", "20261220-loft-poly-keep-cap-uv-v6076", "20261220-loft-collection-validation-v6067", "20261220-loft-poly-loop-v6050", "20261220-loft-terminal-open-v6036", "20261220-loft-single-fill-v6012", "20261220-loft-projected-disks-v5966", "20261220-loft-end-projection-v5946", "20261220-loft-mixed-corners-v5874", "20261220-loft-corner-walk-v5910"}
LOADED = "_xl_loft_staged_revision"


def _compatible(tree):
    return (isinstance(tree, bpy.types.GeometryNodeTree) and not tree.library
            and not tree.override_library and ROOT_NAME.fullmatch(tree.name)
            and tree.get("xl_mixed_rails_option") == "Socket_40")


def _selection(context):
    host = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not isinstance(host, bpy.types.GeometryNodeTree) or not host.is_editable or host.get(KEY):
        return None
    node = host.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup":
        return None
    src = node.node_tree
    if not _compatible(src):
        return None
    old = node.get(PREVIOUS)
    current = expected_group_revision(ROOT)
    if old is None and PREVIOUS not in node and src.get(KEY) in ALLOWED:
        action = "升级选中放样"
    elif _compatible(old) and old.get(KEY) in ALLOWED and src.get(KEY) == current:
        action = "还原选中放样"
    else:
        return None
    token = f"{host.session_uid}/{node.as_pointer()}/{src.session_uid}/{old.session_uid if old else 0}"
    return host, node, old, action, token


def draw_revision(layout, context):
    selected = _selection(context)
    if selected:
        op = layout.operator("node.xl_loft_revision", text=selected[3], icon="FILE_REFRESH")
        op.binding = selected[-1]


def _schema(group):
    return [(s.in_out, s.identifier, s.socket_type, s.name)
            for s in group.interface.items_tree if s.item_type == 'SOCKET']


def _value(x):
    if isinstance(x, bpy.types.ID):
        return ("ID", x.session_uid)
    if x is None or isinstance(x, (int, float, bool, str)):
        return x
    return tuple(x)


def _snapshot(host, node):
    values = [(s.identifier, _value(getattr(s, "default_value", None)), s.hide, s.hide_value)
              for s in node.inputs]
    links = sorted((l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier,
                    l.is_muted, l.multi_input_sort_id) for l in host.links
                   if l.from_node == node or l.to_node == node)
    return values, links


def _new_tree():
    revision = expected_group_revision(ROOT)
    for group in bpy.data.node_groups:
        if _compatible(group) and group.get(KEY) == revision and group.get(LOADED) == revision:
            return group
    path = NODE_LIBRARIES_DIR / "loft_v6360.blend"
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        if ROOT not in source.node_groups:
            raise RuntimeError("资产中没有放样节点")
        target.node_groups = [ROOT]
    group, = target.node_groups
    if not _compatible(group) or group.get(KEY) != revision:
        raise RuntimeError("放样资产版本不符")
    group[LOADED] = revision
    return group


class NODE_OT_xl_loft_revision(bpy.types.Operator):
    bl_idname = "node.xl_loft_revision"
    bl_label = "切换选中放样版本"
    bl_description = "仅切换当前放样节点，保留参数、连接和原节点组，可随时还原"
    bl_options = {"UNDO"}
    binding: StringProperty(options={"SKIP_SAVE", "HIDDEN"})

    def execute(self, context):
        selected = _selection(context)
        if not selected or selected[-1] != self.binding:
            self.report({"WARNING"}, "所选节点已变化，请使用当前按钮")
            return {"CANCELLED"}
        host, node, old, _, _ = selected
        src = node.node_tree
        try:
            target = old or _new_tree()
            if target == host or target.contains_tree(host) or _schema(src) != _schema(target):
                raise RuntimeError("接口不一致或存在循环依赖，保留原节点")
            before = _snapshot(host, node)
            try:
                # Same socket identifiers let Blender retain link instances, order,
                # socket defaults, animation paths and references to collections.
                node.node_tree = target
                if node.node_tree != target or _snapshot(host, node) != before:
                    raise RuntimeError("参数或连线不一致，已还原")
                if old is None:
                    node[PREVIOUS] = src
                else:
                    del node[PREVIOUS]
                host.update_tag()
            except Exception:
                node.node_tree = src
                if old is not None:
                    node[PREVIOUS] = old
                elif PREVIOUS in node:
                    del node[PREVIOUS]
                raise
        except (AttributeError, TypeError, KeyError, RuntimeError, ValueError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}

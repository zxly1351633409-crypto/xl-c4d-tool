"""Explicit multi-spline binding for an XL group connected directly to the host."""
import bpy
from . import spline_binding as bind
from ..utils.modifier_library import GROUP_REVISION_KEY, expected_group_revision

ROOT = "XL_样条约束"


def selection(ctx):
    tree = getattr(getattr(ctx, "space_data", None), "edit_tree", None)
    if not tree or tree.bl_idname != "GeometryNodeTree":
        return None
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup" or not node.node_tree:
        return None
    group = node.node_tree
    if group.name.split(".", 1)[0] != ROOT or group.get(GROUP_REVISION_KEY) != expected_group_revision(ROOT):
        return None
    return tree, node


def count_changed(obj, guide):
    if not guide or guide.type != "CURVE" or guide.modifiers or obj.data.get("_xl_rail_owner") != guide:
        return False
    stored = obj.data.get("xlmt_bind_rail_count")
    fit = bind.fit_bind_snapshot(obj) or {}
    return (type(stored) is int and stored >= 2 and fit.get("rails") == stored
            and len(guide.data.splines) >= 2 and stored != len(guide.data.splines))


def rail_edit(obj, guide):
    """Offer an explicit rebind only for a static open POLY structural edit."""
    mesh = obj.data
    if not guide or mesh.get("_xl_rail_owner") != guide or guide.modifiers:
        return ""
    rails = guide.data.splines
    if (len(rails) < 2 or mesh.get("xlmt_bind_rail_count") != len(rails)
            or any(s.type != "POLY" or s.use_cyclic_u or len(s.points) < 2 for s in rails)
            or guide.data.shape_keys or bind.guide_runtime(guide).get("dynamic")):
        return ""
    snap = bind._snapshot_for_guide(mesh, guide.name, {}) or {}
    baseline = snap.get("rails")
    if not isinstance(baseline, list) or len(baseline) != len(rails) or snap.get("source"):
        return ""
    if any(not isinstance(old, list) or len(old) < 2 for old in baseline):
        return ""
    if any(len(s.points) != len(old) for s, old in zip(rails, baseline)):
        return "控制点数量已变化"
    # A static permutation must match both endpoints to distinct original
    # rails. A control-point move by itself keeps following the existing bind.
    def near_point(point, saved):
        return all(abs(point.co[a] - saved[a]) <= bind.REORDER_TOL for a in range(3))

    def direction(points, old):
        if len(points) != len(old):
            return 0
        if near_point(points[0], old[0]) and near_point(points[-1], old[-1]):
            return 1
        if near_point(points[0], old[-1]) and near_point(points[-1], old[0]):
            return -1
        return 0

    try:
        # Avoid scanning every interior control point on ordinary panel draws.
        if any(not direction(sp.points, old) for sp, old in zip(rails, baseline)):
            used = set()
            changed = False
            for sp in rails:
                points = sp.points
                matches = [(idx, d) for idx, old in enumerate(baseline)
                           if (d := direction(points, old))]
                if len(matches) != 1 or matches[0][0] in used:
                    break
                idx, d = matches[0]
                used.add(idx)
                old = baseline[idx]
                if not changed:
                    changed = any(not near_point(points[i], old[i if d == 1 else -1-i])
                                  for i in range(1, len(old)-1))
            else:
                if changed:
                    return "导轨端点顺序和内部控制点均有变化"
                return "导轨顺序已变化"
        # Coincident endpoints cannot identify a rail. For this case require a
        # unique permutation of entire polylines before offering a rebind.
        tol = bind.REORDER_TOL
        starts = sorted(tuple(old[0]) for old in baseline)
        # Only a cheap prefilter. The full check applies Euclidean tolerance.
        for p, q in zip(starts, starts[1:]):
            if abs(p[0] - q[0]) <= tol:
                current = [[tuple(pt.co[:3]) for pt in sp.points] for sp in rails]
                if bind.moved_rails(baseline, current, tol):
                    return "共端点导轨顺序已变化"
                break
    except (IndexError, TypeError, KeyError, ValueError):
        return ""
    for spline, old in zip(rails, baseline):
        # Check the two endpoints before looking at any intermediate points.
        try:
            def near(i, j):
                return all(abs(spline.points[i].co[a] - old[j][a]) <= bind.REORDER_TOL for a in range(3))
            if (near(0, -1) and near(-1, 0) and not near(0, 0)
                    and all(near(i, -1-i) for i in range(1, len(old)-1))):
                return "导轨方向已反转"
        except (IndexError, TypeError, KeyError, ValueError):
            return ""
    return ""


def resolve(ctx):
    active = selection(ctx)
    if active is None:
        return None, ""
    tree, node = active
    port = node.inputs.get("样条")
    if not port or port.is_linked:
        return None, "请直接在节点上指定多轨样条"
    guide = port.default_value
    if not guide or guide.type != "CURVE" or len(guide.data.splines) < 2:
        return None, ""
    obj = ctx.active_object
    if not obj or obj.type != "MESH" or obj.mode != "OBJECT" or not obj.is_editable or not obj.data.is_editable:
        return None, "请在物体模式选中节点所属网格"
    if obj.data.users > 1 or tree.users > 1:
        return None, "请先将网格和节点树转为单用户"
    if len(obj.modifiers) < 1 or obj.modifiers[0].type != "NODES" or obj.modifiers[0].node_group != tree:
        return None, "绑定要求该节点树直接读取原始网格"
    if node.mute or any(p.is_linked for p in node.inputs if p.type != "GEOMETRY" or p.name == "导轨曲线"):
        return None, "绑定要求使用未静音节点和直接输入的导轨参数"
    ins = [link for link in tree.links if link.to_node == node]
    outs = [link for link in tree.links if link.from_node == node]
    if (len(ins) != 1 or len(outs) != 1 or ins[0].from_node.type != "GROUP_INPUT"
            or outs[0].to_node.type != "GROUP_OUTPUT" or not outs[0].to_node.is_active_output
            or ins[0].from_socket.type != "GEOMETRY" or outs[0].to_socket.type != "GEOMETRY"
            or not all(link.is_valid and not link.is_muted for link in ins + outs)):
        return None, "请将组输入、样条约束和组输出直接相连"
    def first_geo(side):
        return next((p.identifier for p in tree.interface.items_tree
                     if p.item_type == "SOCKET" and p.in_out == side
                     and p.socket_type == "NodeSocketGeometry"), None)
    if (ins[0].from_socket.identifier != first_geo("INPUT")
            or outs[0].to_socket.identifier != first_geo("OUTPUT")
            or ins[0].to_socket != next(p for p in node.inputs if p.type == "GEOMETRY")
            or outs[0].from_socket != next(p for p in node.outputs if p.type == "GEOMETRY")):
        return None, "绑定需要原始网格的主几何输入与输出"
    has_data = any(obj.data.attributes.get(k) is not None for k, _ in bind.ATTRS)
    owner = obj.data.get("_xl_rail_owner")
    if has_data and owner is not None and (owner != guide or count_changed(obj, guide) or rail_edit(obj, guide)):
        fit = bind.fit_bind_snapshot(obj) or {}
        if (fit.get("source") != "node" or not obj.data.get("xlmt_bind_has_owner")
                or bind.binding_integrity(obj.data)[0] != "ok" or owner.library
                or bpy.data.objects.get(owner.name) != owner):
            return None, "检测到其他导轨的绑定，请检查原绑定"
        if any(m.type == "NODES" and m.node_group and m.node_group.name.split(".", 1)[0] == ROOT
               for m in list(obj.modifiers)[1:]):
            return None, "存在其他样条约束，请先检查绑定归属"
    elif has_data:
        return None, "网格已有绑定数据，保留现有绑定"
    if any(len(sp.points) < 2 if sp.type != "BEZIER" else len(sp.bezier_points) < 2 for sp in guide.data.splines):
        return None, "每条导轨至少需要两个控制点"
    return (obj, obj.modifiers[0], node, guide), ""


def _source_link(socket):
    if not socket or len(socket.links) != 1:
        return None
    edge = socket.links[0]
    # Only walk transparent reroutes. Other nodes may change the guide's space.
    seen = set()
    while edge.from_node.bl_idname == 'NodeReroute':
        reroute = edge.from_node
        pointer = reroute.as_pointer()
        if (pointer in seen or reroute.mute or not edge.is_valid or edge.is_muted
                or len(reroute.inputs) != 1 or len(reroute.outputs) != 1
                or edge.from_socket != reroute.outputs[0]
                or reroute.inputs[0].type != socket.type
                or len(reroute.inputs[0].links) != 1):
            return None
        seen.add(pointer)
        edge = reroute.inputs[0].links[0]
    return edge if edge.is_valid and not edge.is_muted else None


def _space_warning(curve, space):
    path = _source_link(curve)
    transform = _source_link(space)
    if not path or not transform:
        return ""
    info, matrix = path.from_node, transform.from_node
    if (any(n.bl_idname != 'GeometryNodeObjectInfo' or n.mute for n in (info, matrix))
            or path.from_socket != info.outputs.get('Geometry')
            or transform.from_socket != matrix.outputs.get('Transform')
            or info.transform_space != 'RELATIVE'):
        return ""
    a, b = (n.inputs.get('Object') for n in (info, matrix))
    if not a or not b or a.is_linked or b.is_linked or not a.default_value or not b.default_value:
        return ""
    if a.default_value != b.default_value:
        return "导轨几何与原始空间来自不同物体，请检查两处物体信息"
    if matrix.transform_space != 'RELATIVE':
        return "导轨使用相对几何，请将原始空间也连接到相对变换"
    return ""


def _guide_input_hint(curve):
    """Highlight upstream controls without changing shared branches or driven sockets."""
    edge = _source_link(curve)
    if not edge:
        return ""
    info = edge.from_node
    if (info.bl_idname != 'GeometryNodeObjectInfo' or info.mute
            or edge.from_socket != info.outputs.get('Geometry')):
        return ""
    source = info.inputs.get('Object')
    inst = info.inputs.get('As Instance')
    if (not source or source.is_linked or not source.default_value
            or source.default_value.type != 'CURVE' or not inst or inst.is_linked):
        return ""
    if inst.default_value:
        return "导轨输入为实例，请在物体信息中关闭「作为实例」"
    if info.transform_space == 'ORIGINAL':
        return "导轨使用原始几何，跟随物体变换请选择「相对」"
    return ""


def guide_pair(context, *, repair=False):
    pair = selection(context)
    if not pair:
        return None, ""
    tree, node = pair
    curve = node.inputs.get("导轨曲线")
    space = node.inputs.get("导轨原始空间")
    if not curve or not space or not curve.is_linked or node.mute:
        return None, ""
    hint = _guide_input_hint(curve)
    if hint:
        return None, "" if repair else hint
    if repair:
        # Only offer replacement for a diagnosed mismatch, never arbitrary matrices.
        if not space.is_linked or not _space_warning(curve, space):
            return None, ""
    elif space.is_linked:
        return None, _space_warning(curve, space)
    hint = "导轨有变换时，请同时提供相对几何和对应的原始空间"
    if not tree.is_editable or len(curve.links) != 1:
        return None, hint
    edge = _source_link(curve)
    if not edge:
        return None, hint
    info = edge.from_node
    if (info.bl_idname != "GeometryNodeObjectInfo" or info.mute
            or info.transform_space != 'RELATIVE' or not edge.is_valid or edge.is_muted
            or edge.from_socket != info.outputs.get('Geometry')):
        return None, hint
    source = info.inputs.get('Object')
    as_instance = info.inputs.get('As Instance')
    matrix = info.outputs.get('Transform')
    if (not source or source.is_linked or not source.default_value or source.default_value.type != 'CURVE'
            or not as_instance or as_instance.is_linked or as_instance.default_value
            or not matrix or matrix.type != 'MATRIX' or space.type != 'MATRIX'
            or not matrix.enabled or not space.enabled or matrix.is_unavailable or space.is_unavailable
            or (matrix.link_limit > 0 and len(matrix.links) >= matrix.link_limit)):
        return None, hint
    return (tree, matrix, space), "缺少导轨原始空间，缩放和旋转可能让结果偏移"


class NODE_OT_xl_link_guide_space(bpy.types.Operator):
    bl_idname = "node.xl_link_guide_space"
    bl_label = "连接导轨原始空间"
    bl_description = "将同一物体信息节点的相对变换接到导轨原始空间，保留几何连线"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return guide_pair(context)[0] is not None

    def execute(self, context):
        args, _ = guide_pair(context)
        if not args:
            return {"CANCELLED"}
        tree, matrix, space = args
        try:
            edge = tree.links.new(matrix, space, verify_limits=False)
            if not edge.is_valid or edge.from_socket != matrix or edge.to_socket != space:
                tree.links.remove(edge)
                self.report({"WARNING"}, "无法连接导轨原始空间")
                return {"CANCELLED"}
        except (TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, "导轨连线失败 " + str(exc))
            return {"CANCELLED"}
        tree.update_tag()
        return {"FINISHED"}


class NODE_OT_xl_repair_guide_space(bpy.types.Operator):
    bl_idname = "node.xl_repair_guide_space"
    bl_label = "改接到导轨的相对变换"
    bl_description = "只替换当前节点的导轨原始空间连线，保留原有物体信息、转接点和其他分支"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return guide_pair(context, repair=True)[0] is not None

    def execute(self, context):
        args, _ = guide_pair(context, repair=True)
        if not args:
            return {"CANCELLED"}
        tree, matrix, space = args
        old = space.links[0].from_socket
        try:
            tree.links.remove(space.links[0])
            link = tree.links.new(matrix, space, verify_limits=False)
            if not link.is_valid or link.from_socket != matrix or link.to_socket != space:
                tree.links.remove(link)
                raise RuntimeError("新连线无效")
        except (RuntimeError, TypeError) as exc:
            if not space.is_linked:
                try:
                    tree.links.new(old, space, verify_limits=False)
                except (RuntimeError, TypeError):
                    self.report({"ERROR"}, "原连线恢复失败，请撤销本次改接")
                    return {"FINISHED"}
            self.report({"WARNING"}, "未能改接导轨原始空间 " + str(exc))
            return {"CANCELLED"}
        tree.update_tag()
        return {"FINISHED"}


def _own_path(target, upstream):
    """Only follow reroutes if every output is consumed exactly once."""
    edge = _source_link(target)
    if not edge or edge.from_socket != upstream:
        return False
    link = target.links[0]
    while True:
        source = link.from_socket
        if len(source.links) != 1:
            return False
        if source == upstream:
            return True
        link = link.from_node.inputs[0].links[0]


def relative_guide_target(context):
    pair = selection(context)
    if not pair:
        return None
    tree, node = pair
    if (node.mute or not tree.is_editable or tree.users != 1 or tree.animation_data
            or tree.library or tree.override_library):
        return None
    curve = node.inputs.get("导轨曲线")
    space = node.inputs.get("导轨原始空间")
    if not space or not space.enabled or not _guide_input_hint(curve):
        return None
    info = _source_link(curve).from_node
    transform = info.outputs.get('Transform')
    geometry = info.outputs.get('Geometry')
    if not transform or not _own_path(curve, geometry):
        return None
    if any(s.is_linked for s in info.outputs if s != transform and s != geometry):
        return None
    if space.is_linked:
        if not _own_path(space, transform):
            return None
    elif transform.is_linked:
        return None
    return tree, node, info, space


class NODE_OT_xl_relative_guide(bpy.types.Operator):
    bl_idname = "node.xl_relative_guide"
    bl_label = "改用相对导轨"
    bl_description = "仅修正此节点独用的物体信息。关闭作为实例，使用相对变换，缺少原始空间连线时补接"
    bl_options = {"REGISTER", "UNDO"}

    target_uid: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    target_node: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    target_info: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    target_object: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        target = relative_guide_target(context)
        if not target:
            return {"CANCELLED"}
        tree, node, info, space = target
        if (str(tree.session_uid) != self.target_uid or node.name != self.target_node
                or info.name != self.target_info
                or str(info.inputs["Object"].default_value.session_uid) != self.target_object):
            return {"CANCELLED"}
        inst = info.inputs["As Instance"]
        old_mode, old_inst = info.transform_space, inst.default_value
        added = None
        try:
            info.transform_space = "RELATIVE"
            inst.default_value = False
            if not space.is_linked:
                added = tree.links.new(info.outputs["Transform"], space, verify_limits=False)
            if (info.transform_space != 'RELATIVE' or inst.default_value
                    or not _own_path(space, info.outputs["Transform"])
                    or not _own_path(node.inputs["导轨曲线"], info.outputs["Geometry"])):
                raise RuntimeError("导轨连线不可用")
        except (RuntimeError, TypeError, ValueError) as exc:
            if added is not None:
                tree.links.remove(added)
            info.transform_space, inst.default_value = old_mode, old_inst
            tree.update_tag()
            self.report({"WARNING"}, "未能修正导轨输入 " + str(exc))
            return {"CANCELLED"}
        tree.update_tag()
        return {"FINISHED"}


def draw_binding(layout, ctx):
    pair, hint = guide_pair(ctx)
    if hint:
        layout.label(text=hint, icon="INFO")
        if pair:
            layout.operator("node.xl_link_guide_space", icon="LINKED")
        elif guide_pair(ctx, repair=True)[0]:
            layout.operator("node.xl_repair_guide_space", icon="FILE_REFRESH")
        elif (target := relative_guide_target(ctx)):
            tree, node, info, space = target
            label = "改用相对导轨" if space.is_linked else "改用相对导轨并连接原始空间"
            if info.inputs['As Instance'].default_value:
                label = "关闭实例并" + label
            action = layout.operator("node.xl_relative_guide", text=label, icon="LINKED")
            action.target_uid = str(tree.session_uid)
            action.target_node = node.name
            action.target_info = info.name
            action.target_object = str(info.inputs["Object"].default_value.session_uid)
        return True
    args, reason = resolve(ctx)
    if args:
        obj, _, _, guide = args
        previous = obj.data.get("_xl_rail_owner")
        if previous == guide and count_changed(obj, guide):
            layout.label(text="导轨数量已变化，仍保留原绑定", icon="INFO")
            layout.operator("node.xl_bind_spline_rails", text="按当前轨数重新绑定", icon="FILE_REFRESH")
        elif previous == guide and (edit := rail_edit(obj, guide)):
            layout.label(text=edit + "，仍保留原绑定", icon="INFO")
            layout.operator("node.xl_bind_spline_rails", text="按当前曲线重新绑定", icon="FILE_REFRESH")
        elif previous is not None and previous != guide:
            layout.label(text="当前绑定仍属于 " + previous.name, icon="INFO")
            layout.operator("node.xl_bind_spline_rails", text="重新绑定到 " + guide.name, icon="FILE_REFRESH")
        else:
            layout.operator("node.xl_bind_spline_rails", icon="LINKED")
    elif reason:
        layout.label(text=reason, icon="INFO")
    return bool(args or reason)


class NODE_OT_xl_bind_spline_rails(bpy.types.Operator):
    bl_idname = "node.xl_bind_spline_rails"
    bl_label = "绑定多轨样条"
    bl_description = "记录当前网格和多轨样条的关系，编辑各条导轨时让相应的顶点跟随"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return resolve(context)[0] is not None

    def execute(self, context):
        args, reason = resolve(context)
        if not args:
            return {"CANCELLED"}
        obj, modifier, node, guide = args
        before = bind.snapshot_binding(obj)
        previous = obj.data.get("_xl_rail_owner")
        replacing = previous is not None and (previous != guide or count_changed(obj, guide) or rail_edit(obj, guide))
        if before.get("unsupported_backup"):
            self.report({"WARNING"}, "无法完整保留当前绑定")
            return {"CANCELLED"}
        try:
            result = bind.bind_object(obj, modifier, node.node_tree, guide=guide, source="node", fit_node=node, force=replacing)
            if (result["status"] != "bound" or not result["fit_bind"]["recorded"]
                    or not bind._bound_guide_matches(obj.data, guide)) :
                raise RuntimeError(result["status"])
        except Exception as exc:
            bind.restore_binding(obj, before, restore_guide=False)
            if replacing:
                node.inputs["样条"].default_value = previous
            self.report({"WARNING"}, "无法完成多轨绑定 " + str(exc))
            return {"CANCELLED"}
        obj.update_tag()
        return {"FINISHED"}

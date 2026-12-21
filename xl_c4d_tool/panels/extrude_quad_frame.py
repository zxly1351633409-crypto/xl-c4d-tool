"""Explicit opt-in for a single closed POLY profile with four points."""
KEY = "四边轮廓采用 C4D 贴图和面序"
EXPLICIT = "按 C4D 指定轴贴图和面序"
CHECKS = ("挤出方向", "实验分离封盖和UV", "实验世界距离补偿", "使用生成器坐标", "生成器坐标对象",
          "起点封盖", "终点封盖", "三角填充", "轴向分段", "轮廓细分", "挤出距离")
MENUS = ("起点封盖", "终点封盖", "三角填充")


def _single_quad(ob):
    if ob is None or ob.type != "CURVE" or len(ob.data.splines) != 1:
        return False
    spline = ob.data.splines[0]
    return spline.type == "POLY" and spline.use_cyclic_u and len(spline.points) == 4


def _shape(ob, enabled):
    if not _single_quad(ob):
        return (True, "需要一条闭合的四点折线") if enabled else (False, "")
    return quad_shape_hint([list(p.co[:3]) for p in ob.data.splines[0].points], enabled)


def _draw(layout, target, path, values, linked, enabled, owner, shape, explicit=None):
    for key in MENUS:
        value = values.get(key)
        if value in ("启用", "禁用"):
            values[key] = value == "启用"
    visible, note = quad_cap_hint(values, linked, enabled)
    if not visible:
        return False
    if "挤出方向" in linked:
        if not enabled:
            return False
        note = "方向由连线控制，请检查连线"
    elif not note or note == "负向时侧壁会反转":
        def matrix(obj):
            if obj is None or not hasattr(obj, "matrix_world"):
                return None
            return [list(row) for row in obj.matrix_world]
        axis = str(values.get("挤出方向", "")).removesuffix("轴")
        visible, reason = quad_transform_hint(axis, matrix(owner), values.get("使用生成器坐标"),
                                              matrix(values.get("生成器坐标对象")), enabled)
        if not visible:
            return False
        note = reason or note
    if not shape[0]:
        return False
    note = shape[1] or note
    layout.prop(target, path, text=KEY)
    if enabled and explicit is not None:
        if getattr(explicit, "is_linked", False) or getattr(explicit, "use_attribute", False):
            layout.label(text="指定轴由外部输入控制", icon="LINKED")
            if note == "负向时侧壁会反转":
                note = ""
        else:
            layout.prop(explicit, path, text=EXPLICIT)
            if getattr(explicit, path) and note == "负向时侧壁会反转":
                note = ""
    if note:
        layout.label(text=note, icon="INFO")
    return True


def modifier_quad(layout, mod):
    from ..utils.modifier_inputs import get_modifier_input, modifier_input_entry
    group = mod.node_group
    if group.get("xl_frame_quad") != "Socket_34":
        return False
    entry = modifier_input_entry(mod, "Socket_34")
    if entry is None or getattr(entry, "use_attribute", False):
        return False
    if not entry.value and not _single_quad(mod.id_data):
        return False
    values, linked = {}, set()
    for key in CHECKS:
        port = group.interface.items_tree.get(key)
        if not port:
            continue
        handle = modifier_input_entry(mod, port.identifier)
        if getattr(handle, "use_attribute", False):
            linked.add(key)
        values[key] = get_modifier_input(mod, port.identifier)
    explicit = modifier_input_entry(mod, "Socket_35") if group.get("xl_frame_explicit") == "Socket_35" else None
    return _draw(layout, entry, "value", values, linked, entry.value, mod.id_data, _shape(mod.id_data, entry.value), explicit)


def node_quad(layout, context):
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or not tree.is_editable:
        return False
    node = tree.nodes.active
    if not node or not node.select or node.mute or node.bl_idname != "GeometryNodeGroup":
        return False
    g = node.node_tree
    if not g or g.name.split(".", 1)[0] != "XL_挤压" or g.get("xl_frame_quad") != "Socket_34":
        return False
    option = node.inputs.get(KEY)
    if not option or option.identifier != "Socket_34":
        return False
    if option.is_linked:
        layout.label(text="四边轮廓贴图和面序由连线控制", icon="LINKED")
        return True
    geom = next((p for p in node.inputs if p.type == "GEOMETRY"), None)
    shape = (True, "")
    if geom and geom.is_linked:
        source = geom.links[0].from_node
        if source.bl_idname == "GeometryNodeObjectInfo" and not source.inputs["Object"].is_linked:
            shape = _shape(source.inputs["Object"].default_value, option.default_value)
    values, linked = {}, set()
    for key in CHECKS:
        port = node.inputs.get(key)
        if not port:
            continue
        if port.is_linked:
            linked.add(key)
        values[key] = port.default_value
    explicit = node.inputs.get(EXPLICIT) if g.get("xl_frame_explicit") == "Socket_35" else None
    return _draw(layout, option, "default_value", values, linked, option.default_value, getattr(context, "object", None), shape, explicit)


def quad_cap_hint(values, linked, enabled):
    def has(k):
        return isinstance(values, dict) and k in values
    def lk(k):
        try:
            return k in linked
        except Exception:
            return False
    def fail(m):
        return (True, m) if enabled is True else (False, "")
    B = lambda v: type(v) is bool
    I = lambda v: type(v) is int
    R = lambda v: type(v) in (int, float) and v == v and abs(v) != float("inf") and v != 0
    S = [
        ("实验分离封盖和UV", lambda v: B(v) and v is True),
        ("实验世界距离补偿", lambda v: B(v) and v is True),
        ("起点封盖", lambda v: B(v) and v is True),
        ("终点封盖", lambda v: B(v) and v is True),
        ("三角填充", lambda v: B(v) and v is False),
        ("轴向分段", lambda v: I(v) and v >= 2),
        ("轮廓细分", lambda v: I(v) and v == 0),
        ("使用生成器坐标", B),
    ]
    if has("使用生成器坐标") and values["使用生成器坐标"] is True:
        S.append(("生成器坐标对象", lambda v: v is not None))
    S.append(("挤出距离", R))
    if any(lk(k) for k, _ in S):
        return (True, "请检查连线") if enabled is True else (False, "")
    for k, ok in S:
        if not has(k):
            return fail("缺少" + k)
        if not ok(values[k]):
            return fail(k + "不满足")
    if values["挤出距离"] < 0:
        return True, "负向时侧壁会反转"
    return True, ""


def quad_transform_hint(axis, owner, use_generator, generator, enabled):
    if type(enabled) is not bool: return (False, '')
    def R(s): return (True, s) if enabled else (False, '')
    if type(use_generator) is not bool: return R('参数非法')
    if not isinstance(axis,str) or axis not in ('X','Y','Z'): return R('方向参数非法')
    def M(m):
        if not isinstance(m,(list,tuple)) or len(m)!=4: return False
        for r in m:
            if not isinstance(r,(list,tuple)) or len(r)!=4: return False
            for v in r:
                if isinstance(v,bool) or not isinstance(v,(int,float)) or v!=v or v in (float('inf'),float('-inf')): return False
        return tuple(m[3]) == (0, 0, 0, 1)
    if not M(owner): return R('轮廓变换无效')
    if use_generator and not M(generator): return R('生成器变换无效')
    a='XYZ'.index(axis); o=[i for i in range(3) if i!=a]
    def A(m):
        if m[a][a]<=1e-6: return False
        return sum(m[r][a]*m[r][a] for r in o)<1e-12
    if not A(owner): return R('轮廓方向不符')
    if use_generator:
        if not A(generator): return R('生成器方向不符')
        for c in o:
            if abs(generator[c][c]-1)>=1e-6: return R('生成器不符')
            if sum(generator[r][c]*generator[r][c] for r in range(3) if r!=c)>=1e-12: return R('生成器不符')
    return (True,'')


def quad_shape_hint(points, enabled):
    def bad(reason):
        return (True, reason) if enabled is True else (False, "")

    try:
        if type(enabled) is not bool:
            return (False, "")
        if not isinstance(points, (list, tuple)) or len(points) != 4:
            return bad("需要四点坐标")
        for p in points:
            if not isinstance(p, (list, tuple)) or len(p) != 3:
                return bad("四点坐标非法")
            for v in p:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    return bad("四点含非法数值")
                if not (v == v and -float("inf") < v < float("inf")):
                    return bad("四点含非法数值")

        zs = [p[2] for p in points]
        if max(zs) - min(zs) >= 1e-6:
            return bad("四点不在同一平面")

        s = 0
        for i in range(4):
            x1, y1 = points[i][0], points[i][1]
            x2, y2 = points[(i + 1) % 4][0], points[(i + 1) % 4][1]
            s += x1 * y2 - y1 * x2
        if not (s == s and -float("inf") < s < float("inf")) or s <= 1e-8:
            return bad("四点方向反向")
        return (True, "")
    except Exception:
        return bad("四点坐标非法")

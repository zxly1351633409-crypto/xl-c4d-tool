"""Resolve new XL formula instances while retaining the original editor source."""
import bpy

XL = "XL_公式域"
MARKER = "xl_formula_candidate_stock"
EXPECTED = [('Socket_0', '几何数据', 'NodeSocketGeometry'), ('Socket_53', '启用公式域空间坐标兼容', 'NodeSocketBool'), ('Socket_54', 'C4D 图层蒙版兼容（实验）', 'NodeSocketBool'), ('Socket_55', '前层权重属性', 'NodeSocketString'), ('Socket_56', '公式域 C4D对象（实验）', 'NodeSocketObject'), ('Socket_1', '公式类型', 'NodeSocketMenu'), ('Socket_2', '波形类型', 'NodeSocketMenu'), ('Socket_3', 'Voronoi 类型', 'NodeSocketMenu'), ('Socket_4', '正弦轴向', 'NodeSocketMenu'), ('Socket_5', '自动动画', 'NodeSocketMenu'), ('Socket_6', '动画速度', 'NodeSocketFloat'), ('Socket_7', '循环动画', 'NodeSocketMenu'), ('Socket_8', '循环结束帧', 'NodeSocketInt'), ('Socket_9', '自定义域名称', 'NodeSocketString'), ('Socket_10', '域遮罩', 'NodeSocketBool'), ('Socket_11', '振幅', 'NodeSocketFloat'), ('Socket_12', '偏移', 'NodeSocketFloat'), ('Socket_13', '缩放', 'NodeSocketFloat'), ('Socket_14', '扭曲', 'NodeSocketFloat'), ('Socket_15', '细节', 'NodeSocketFloat'), ('Socket_16', '细节缩放', 'NodeSocketFloat'), ('Socket_17', '细节粗糙度', 'NodeSocketFloat'), ('Socket_18', '平滑度（曼哈顿）', 'NodeSocketFloat'), ('Socket_19', '指数（闵可夫斯基）', 'NodeSocketFloat'), ('Socket_20', '间隙度（Voronoi）', 'NodeSocketFloat'), ('Socket_21', '随机度（Voronoi）', 'NodeSocketFloat'), ('Socket_34', '模式', 'NodeSocketMenu'), ('Socket_23', '图层不透明度', 'NodeSocketFloat'), ('Socket_24', '图层混合模式', 'NodeSocketMenu'), ('Socket_22', '反转公式', 'NodeSocketBool'), ('Socket_26', '反转', 'NodeSocketBool'), ('Socket_27', '内部衰减', 'NodeSocketFloat'), ('Socket_28', '最小值', 'NodeSocketFloat'), ('Socket_29', '钳制最小值', 'NodeSocketBool'), ('Socket_30', '最大值', 'NodeSocketFloat'), ('Socket_31', '钳制最大值', 'NodeSocketBool'), ('Socket_32', '柔和衰减', 'NodeSocketBool'), ('Socket_33', '乘数', 'NodeSocketFloat'), ('Socket_35', '步数', 'NodeSocketInt'), ('Socket_36', '曲线', 'NodeSocketFloat'), ('Socket_25', '渲染域检查', 'NodeSocketBool'), ('Socket_44', '默认公式兼容', 'NodeSocketBool'), ('Socket_46', '索引比例兼容（候选）', 'NodeSocketBool'), ('Socket_48', '默认公式兼容（手动时间候选）', 'NodeSocketBool'), ('Socket_49', '默认公式频率', 'NodeSocketFloat'), ('Socket_51', '时间秒', 'NodeSocketFloat'), ('Socket_52', '时间倍率', 'NodeSocketFloat')]
STOCK = [('Socket_0', '几何数据', 'NodeSocketGeometry'), ('Socket_53', '启用公式域空间坐标兼容', 'NodeSocketBool'), ('Socket_1', '公式类型', 'NodeSocketMenu'), ('Socket_2', '波形类型', 'NodeSocketMenu'), ('Socket_3', 'Voronoi 类型', 'NodeSocketMenu'), ('Socket_4', '正弦轴向', 'NodeSocketMenu'), ('Socket_5', '自动动画', 'NodeSocketMenu'), ('Socket_6', '动画速度', 'NodeSocketFloat'), ('Socket_7', '循环动画', 'NodeSocketMenu'), ('Socket_8', '循环结束帧', 'NodeSocketInt'), ('Socket_9', '自定义域名称', 'NodeSocketString'), ('Socket_10', '域遮罩', 'NodeSocketBool'), ('Socket_11', '振幅', 'NodeSocketFloat'), ('Socket_12', '偏移', 'NodeSocketFloat'), ('Socket_13', '缩放', 'NodeSocketFloat'), ('Socket_14', '扭曲', 'NodeSocketFloat'), ('Socket_15', '细节', 'NodeSocketFloat'), ('Socket_16', '细节缩放', 'NodeSocketFloat'), ('Socket_17', '细节粗糙度', 'NodeSocketFloat'), ('Socket_18', '平滑度（曼哈顿）', 'NodeSocketFloat'), ('Socket_19', '指数（闵可夫斯基）', 'NodeSocketFloat'), ('Socket_20', '间隙度（Voronoi）', 'NodeSocketFloat'), ('Socket_21', '随机度（Voronoi）', 'NodeSocketFloat'), ('Socket_34', '模式', 'NodeSocketMenu'), ('Socket_23', '图层不透明度', 'NodeSocketFloat'), ('Socket_24', '图层混合模式', 'NodeSocketMenu'), ('Socket_22', '反转公式', 'NodeSocketBool'), ('Socket_26', '反转', 'NodeSocketBool'), ('Socket_27', '内部衰减', 'NodeSocketFloat'), ('Socket_28', '最小值', 'NodeSocketFloat'), ('Socket_29', '钳制最小值', 'NodeSocketBool'), ('Socket_30', '最大值', 'NodeSocketFloat'), ('Socket_31', '钳制最大值', 'NodeSocketBool'), ('Socket_32', '柔和衰减', 'NodeSocketBool'), ('Socket_33', '乘数', 'NodeSocketFloat'), ('Socket_35', '步数', 'NodeSocketInt'), ('Socket_36', '曲线', 'NodeSocketFloat'), ('Socket_25', '渲染域检查', 'NodeSocketBool'), ('Socket_44', '默认公式兼容', 'NodeSocketBool'), ('Socket_46', '索引比例兼容（候选）', 'NodeSocketBool'), ('Socket_48', '默认公式兼容（手动时间候选）', 'NodeSocketBool'), ('Socket_49', '默认公式频率', 'NodeSocketFloat'), ('Socket_51', '时间秒', 'NodeSocketFloat'), ('Socket_52', '时间倍率', 'NodeSocketFloat')]

def _input_rows(group):
    return [(i.identifier, i.name, i.socket_type) for i in group.interface.items_tree
            if i.item_type == "SOCKET" and i.in_out == "INPUT"]


def _is_candidate_for(group, stock):
    if group is None or not group.get(MARKER) or group.library is not None:
        return False
    if group.get("xl_formula_restore_group") or group.get("xl_formula_source"):
        return False
    return (group.get("xl_formula_source_group") == stock
            and group.get("xl_compat_original") == stock
            and _input_rows(group) == EXPECTED)


def _existing_candidate(stock):
    for g in bpy.data.node_groups:
        if _is_candidate_for(g, stock):
            return g
    return None


def _build(stock):
    from . import formula_expression as fe
    from . import formula_spatial_compat as fsc

    source = stock.get("xl_formula_source") or "0.5 + 0.5 * sin((id/count+d)*360*f)"
    bindings = (fe.parse(source, caret_xor=bool(stock.get("xl_formula_caret_xor", True))),
                stock.get("xl_formula_subfields") or "",
                stock.get("xl_formula_uvw_attribute") or fe.DEFAULT_UVW,
                stock.get("xl_formula_scale_attribute") or fe.DEFAULT_SCALE)
    created = []
    try:
        tree, _flag = fsc.build(stock, bindings, created=created)
        if _input_rows(tree) != EXPECTED:
            raise ValueError("公式域输入与当前版本不匹配")
    except Exception as exc:
        for block in reversed(created):
            if block.users == 0:
                bpy.data.node_groups.remove(block)
        raise RuntimeError("公式域创建失败 " + str(exc)) from exc
    tree[fe.BASE] = stock
    tree["xl_compat_original"] = stock
    tree[MARKER] = True
    tree["xl_compat_flag"] = _flag
    tree.use_fake_user = True
    return tree


def resolve(group_name, *, ensure_node_group=None):
    """Drop-in for ensure_node_group at the two creation call sites."""
    if ensure_node_group is None:
        from .utils.modifier_library import ensure_node_group as _eng
        ensure_node_group = _eng
    group = ensure_node_group(group_name)
    if group_name != XL:
        return group
    if group is None or group.name != XL or _input_rows(group) != STOCK:
        return group
    stock = group
    cached = _existing_candidate(stock)
    if cached is not None:
        return cached
    return _build(stock)

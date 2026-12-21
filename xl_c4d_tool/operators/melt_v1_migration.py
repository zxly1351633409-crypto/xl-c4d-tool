"""Keep authored inputs and stack order during an in-place update from a known older Melt root."""
from .basic_field_migration import _comparable, _inputs, _stored, _write

ROOT = "XL_融化"
KEY = "xl_c4d_tool_asset_revision"
PREVIOUS = "20261213-melt-point-mask-v165"
SAME_INTERFACE = "20261214-melt-random-mask-v1610"
PRE_PLANE = "20261214-melt-precision-routes-v1628"
PRE_DIRECTION = "20261214-melt-radial-local-plane-v1704"
PRE_ANGULAR = "20261215-melt-angle-cubic-v2271"
PRE_CELL = "20261215-melt-vertical-cell-v2283"
PRE_SUPPORT = "20261215-melt-gradient-support-v2356"
PRE_PRODUCT = "20261216-melt-gradient-8cells-v2981"
PRE_WIDE = "20261219-melt-field-product-v5611"
CURRENT = "20261219-melt-wide-gradient-v5643"
# The six additional controls are opt-in. All earlier inputs retain their IDs. An unrelated
# renamed graph or arbitrary user variant is not an upgrade source.
OLDER = {"20261213-melt-affine-pair-v75", "20261209-melt-public-ordinary-weak-strength-precision-v2", "20261208-melt-public-norandom-precise-affine-v1", "20261024-melt-relative-fullmatrix-r3"}


def upgrade_melt_stack(obj, group):
    if group.get(KEY) != CURRENT:
        return False
    eligible = [
        m for m in obj.modifiers if m.type == "NODES" and m.node_group is not None
        and m.node_group.name.split(" [")[0] == ROOT and m.node_group.get(KEY) in OLDER | {PREVIOUS, SAME_INTERFACE, PRE_PLANE, PRE_DIRECTION, PRE_ANGULAR, PRE_CELL, PRE_SUPPORT, PRE_PRODUCT, PRE_WIDE}
        and (m.show_viewport or m.show_render)
    ]
    if not eligible:
        return False
    available = _inputs(group)
    (product_id,) = [k for k,v in available.items() if v == ("C4D遮罩乘积钳制","NodeSocketBool")]
    (wide_id,) = [k for k,v in available.items() if v == ("C4D垂直噪波扩展","NodeSocketBool")]
    with_product = {k:v for k,v in available.items() if k != wide_id}
    full = {k:v for k,v in with_product.items() if k != product_id}
    new_controls = {"启用融化域遮罩（实验）":"NodeSocketBool", "融化遮罩强度":"NodeSocketFloat", "融化遮罩属性":"NodeSocketString"}
    added = {'启用垂直随机兼容（实验）': 'NodeSocketBool', '随机场随融化原点平移（实验）': 'NodeSocketBool', '融化仿射精度（实验）': 'NodeSocketBool', '启用C4D随机幅值公式（实验）': 'NodeSocketBool', 'C4D径向随机幅度': 'NodeSocketFloat', 'C4D垂直随机幅度': 'NodeSocketFloat'}
    extra = {k:v for k,v in full.items() if v[0] in new_controls}
    random_controls = {k:v for k,v in full.items() if v[0] in added}
    if len(full) != 26 or len(random_controls)!=6 or dict(random_controls.values())!=added or len(extra)!=3 or dict(extra.values())!=new_controls:
        raise RuntimeError("新版融化的遮罩或随机参数不完整")
    legacy = {k:v for k,v in full.items() if k not in random_controls}
    tasks = []
    for active in eligible:
        prior = active.node_group
        iface = with_product if prior.get(KEY)==PRE_WIDE else full if prior.get(KEY) in {SAME_INTERFACE, PRE_PLANE, PRE_DIRECTION, PRE_ANGULAR, PRE_CELL, PRE_SUPPORT, PRE_PRODUCT} else legacy if prior.get(KEY)==PREVIOUS else {k:v for k,v in legacy.items() if k not in extra}
        if _inputs(prior) != iface:
            raise RuntimeError("旧融化的已保存接口与新版不匹配")
        values = {}
        for k in iface:
            value, use, name = _stored(active, k)
            values[k] = (_comparable(value), use, name)
        tasks.append((active, prior, values))

    backups, applied = [], []
    try:
        for active, prior, values in tasks:
            b = obj.modifiers.new(name=active.name + " · 旧版备份", type="NODES")
            backups.append(b)
            b.show_viewport = b.show_render = False
            b.show_in_editmode = active.show_in_editmode
            b.show_expanded = active.show_expanded
            b.node_group = prior
            for k, state in values.items():
                _write(b, k, state)
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(b), order.index(active))
        # Keep the authored modifier, name and input identifiers. Blender Action,
        # NLA and driver channels bind through those paths, not just input values.
        for active, prior, values in tasks:
            applied.append((active, prior, values))
            active.node_group = group
            # Preserve the pre-upgrade order for existing signed masks.
            _write(active, wide_id, (False, False, ""))
            if product_id not in values:
                _write(active, product_id, (False, False, ""))
            for k, state in values.items():
                _write(active, k, state)
        obj.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        for active, prior, values in reversed(applied):
            active.node_group = prior
            for k, state in values.items():
                _write(active, k, state)
        for b in reversed(backups):
            obj.modifiers.remove(b)
        obj.update_tag()
        raise
    return True

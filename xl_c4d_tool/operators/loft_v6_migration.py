"""Keep authored inputs and stack order when replacing a known older Loft root."""
from bpy.types import ID

from .basic_field_migration import _inputs, _stored, _write

ROOT = "XL_放样"
KEY = "xl_c4d_tool_asset_revision"
CURRENT = "20261220-loft-rect-atlas-v6360"
# Only known authored revisions and the four known default-off control extensions. An unrelated
# renamed graph or arbitrary user variant is not an upgrade source.
OLDER = {"20261220-loft-closed-seam-v6185", "20261220-loft-station-fresh-v6151", "20261220-loft-affine-ngon-v6111", "20261220-loft-poly-keep-cap-uv-v6076", "20261220-loft-collection-validation-v6067", "20261220-loft-poly-loop-v6050", "20261220-loft-terminal-open-v6036", "20261220-loft-single-fill-v6012", "20261220-loft-projected-disks-v5966", "20261220-loft-end-projection-v5946", "20261220-loft-corner-walk-v5910", "20261220-loft-mixed-corners-v5874", "20261220-loft-direct-validation-v5790", "20261220-loft-rect-diagonals-slot-v5747", "20261219-loft-even-phong-v5086", "20261219-loft-direct-index-v5029", "20261219-loft-turnback-v5002", "20261219-loft-mixed-order-v4742", "20261219-loft-opt-in-v4670", "20261216-loft-order-v4516", "20261216-loft-ear-pair-v4488", "20261216-loft-follow-open-v4294", "20261216-loft-cap-chart-v4283", "20261216-loft-center-v-v3097", "20261216-loft-wall-u-v3087", "20261216-loft-vector-stage-v3076", "20261216-loft-smooth-v3011", "20261215-loft-multiple-section-v2788", "20261215-loft-four-section-v2653", "20261215-loft-paired-profile-uv-v2572", "20261215-loft-polygon-rails-v2475", "20261215-loft-mixed-section-rails-v2447", "20261215-loft-four-sections-v2413", "20261215-loft-uv-precedence-v2226", "20261215-loft-matching-rails-v2209", "20261215-loft-reverse-collection-v2191", "20261215-loft-empty-profile-v2176", "20261215-loft-three-profile-unfold-v1807", "20261209-loft-realize-direct-curve-ingress-v20", "20261209-loft-mixed-direct-realize-instances-v19", "20261209-loft-usable-collection-curve-priority-v18", "20261209-loft-three-mixed-direct-input-v17", "20261208-loft-explicit-full-legacy-chart-v16", '20261208-loft-section-closed-loop-v15', '20261208-loft-section-v-and-perimeter-v14', '20261208-loft-profile-field-provenance-v13', '20261208-loft-explicit-profile-order-v12', '20261208-loft-side-face-provenance-v11', '20261208-loft-affine-low-u-order-claims-v10', '20261208-loft-octagon-u7-corner-categories-v9', '20261208-loft-affine-decagon-half-tie-v8p2', "20261203-loft-generic-uv-atlas-v1", "20261208-loft-main112-direct-global-cap-v6", "20261208-loft-tilted-rectangle-stations-cap-v7p1"}


def upgrade_loft_stack(obj, group):
    if group.get(KEY) != CURRENT:
        return False
    eligible = [
        m for m in obj.modifiers if m.type == "NODES" and m.node_group is not None
        and m.node_group.name.split(" [")[0] == ROOT and m.node_group.get(KEY) in OLDER
        and (m.show_viewport or m.show_render)
    ]
    if not eligible:
        return False
    iface = _inputs(group)
    extensions = {}
    for label in ("反转侧面法线", "启用显式Profile索引排序", "启用Profile字段缩放", "逐截面适配 UV", '沿用旧版完整 UV', '三截面独立展开 UV', '反转集合截面顺序', '优先采用手动 UV 设置', '三截面平滑插值（实验）', '跟随截面开闭', '四截面原生拓扑与 UV（实验）', '折返时采用 C4D 末盖面序', '无盖时按面等权平滑', '矩形分面封盖', '起盖起点侧换边', '起盖对侧换边', '末盖起点侧换边', '末盖对侧换边', '四截面混合折线保角（实验）'):
        opts = [i for i in group.interface.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT"
                and i.name == label and i.socket_type == "NodeSocketBool" and i.default_value is False]
        if len(opts) != 1:
            raise RuntimeError("新版放样缺少独立的扩展控件")
        extensions[label] = opts[0].identifier
    # Keep the active modifier's identity and name. Blender targets both through
    # the original RNA path for Actions, NLA, drivers and cross-object observers.
    flags = ("show_viewport", "show_render", "show_in_editmode", "show_expanded")
    tasks = []
    for old in eligible:
        source = old.node_group
        if source.get(KEY) in ("20261208-loft-explicit-full-legacy-chart-v16", "20261209-loft-three-mixed-direct-input-v17", "20261209-loft-usable-collection-curve-priority-v18", "20261209-loft-mixed-direct-realize-instances-v19", "20261209-loft-realize-direct-curve-ingress-v20"):
            missing = set()
        else:
            missing = {extensions['沿用旧版完整 UV']}
        if source.get(KEY) not in ('20261208-loft-section-closed-loop-v15', "20261208-loft-explicit-full-legacy-chart-v16", "20261209-loft-three-mixed-direct-input-v17", "20261209-loft-usable-collection-curve-priority-v18", "20261209-loft-mixed-direct-realize-instances-v19", "20261209-loft-realize-direct-curve-ingress-v20"):
            if source.get(KEY) != '20261208-loft-section-v-and-perimeter-v14':
                missing.add(extensions["逐截面适配 UV"])
                if source.get(KEY) != '20261208-loft-profile-field-provenance-v13':
                    missing.add(extensions["启用Profile字段缩放"])
                    if source.get(KEY) != '20261208-loft-explicit-profile-order-v12':
                        missing.add(extensions["启用显式Profile索引排序"])
                        if source.get(KEY) != '20261208-loft-side-face-provenance-v11':
                            missing.add(extensions["反转侧面法线"])
        missing.add(extensions["三截面独立展开 UV"])
        if source.get(KEY) == "20261215-loft-three-profile-unfold-v1807":
            missing.clear()
        if source.get(KEY) == "20261215-loft-empty-profile-v2176":
            missing.clear()
        missing.add(extensions["反转集合截面顺序"])
        if source.get(KEY) == "20261215-loft-reverse-collection-v2191":
            missing.clear()
        if source.get(KEY) == "20261215-loft-matching-rails-v2209":
            missing.clear()
        missing.add(extensions["优先采用手动 UV 设置"])
        if source.get(KEY) == "20261215-loft-uv-precedence-v2226":
            missing.clear()
        if source.get(KEY) == "20261215-loft-four-sections-v2413":
            missing.clear()
        if source.get(KEY) == "20261215-loft-mixed-section-rails-v2447":
            missing.clear()
        if source.get(KEY) == "20261215-loft-polygon-rails-v2475":
            missing.clear()
        if source.get(KEY) == "20261215-loft-paired-profile-uv-v2572":
            missing.clear()
        if source.get(KEY) == "20261215-loft-four-section-v2653":
            missing.clear()
        if source.get(KEY) == "20261215-loft-multiple-section-v2788":
            missing.clear()
        missing.add(extensions["三截面平滑插值（实验）"])
        if source.get(KEY) == "20261216-loft-smooth-v3011":
            missing.clear()
        if source.get(KEY) == "20261216-loft-vector-stage-v3076":
            missing.clear()
        if source.get(KEY) == "20261216-loft-wall-u-v3087":
            missing.clear()
        if source.get(KEY) == "20261216-loft-center-v-v3097":
            missing.clear()
        if source.get(KEY) == "20261216-loft-cap-chart-v4283":
            missing.clear()
        missing.add(extensions["跟随截面开闭"])
        if source.get(KEY) == "20261216-loft-follow-open-v4294":
            missing.clear()
        if source.get(KEY) == "20261216-loft-ear-pair-v4488":
            missing.clear()
        if source.get(KEY) == "20261216-loft-order-v4516":
            missing.clear()
        missing.add(extensions["四截面原生拓扑与 UV（实验）"])
        if source.get(KEY) == "20261219-loft-opt-in-v4670":
            missing.clear()
        if source.get(KEY) == "20261219-loft-mixed-order-v4742":
            missing.clear()
        missing.add(extensions["折返时采用 C4D 末盖面序"])
        if source.get(KEY) == "20261219-loft-turnback-v5002":
            missing.clear()
        if source.get(KEY) == "20261219-loft-direct-index-v5029":
            missing.clear()
        missing.add(extensions["无盖时按面等权平滑"])
        if source.get(KEY) == "20261219-loft-even-phong-v5086":
            missing.clear()
        missing.add(extensions["矩形分面封盖"])
        missing.add(extensions["起盖起点侧换边"])
        missing.add(extensions["起盖对侧换边"])
        missing.add(extensions["末盖起点侧换边"])
        missing.add(extensions["末盖对侧换边"])
        if source.get(KEY) == "20261220-loft-rect-diagonals-slot-v5747":
            missing.clear()
        if source.get(KEY) == "20261220-loft-direct-validation-v5790":
            missing.clear()
        missing.add(extensions["四截面混合折线保角（实验）"])
        if source.get(KEY) == "20261220-loft-mixed-corners-v5874":
            missing.clear()
        if source.get(KEY) == "20261220-loft-corner-walk-v5910":
            missing.clear()
        if source.get(KEY) == "20261220-loft-end-projection-v5946":
            missing.clear()
        if source.get(KEY) == "20261220-loft-projected-disks-v5966":
            missing.clear()
        if source.get(KEY) == "20261220-loft-single-fill-v6012":
            missing.clear()
        if source.get(KEY) == "20261220-loft-terminal-open-v6036":
            missing.clear()
        if source.get(KEY) == "20261220-loft-poly-loop-v6050":
            missing.clear()
        if source.get(KEY) == "20261220-loft-collection-validation-v6067":
            missing.clear()
        if source.get(KEY) == "20261220-loft-poly-keep-cap-uv-v6076":
            missing.clear()
        if source.get(KEY) == "20261220-loft-affine-ngon-v6111":
            missing.clear()
        if source.get(KEY) == "20261220-loft-station-fresh-v6151":
            missing.clear()
        if source.get(KEY) == "20261220-loft-closed-seam-v6185":
            missing.clear()
        prior_iface = {key: value for key, value in iface.items() if key not in missing}
        if _inputs(source) != prior_iface:
            raise RuntimeError("旧放样的已保存接口与新版不匹配")
        values = {}
        for key in prior_iface:
            value, use, attr = _stored(old, key)
            copy = getattr(value, "copy", None)
            if copy is not None and not isinstance(value, ID):
                value = copy()
            values[key] = value, use, attr
        tasks.append((old, source, values, tuple(getattr(old, flag) for flag in flags), missing))

    backups = []
    mutated = []

    def restore(modifier, tree, values, display):
        modifier.node_group = tree
        for key, state in values.items():
            _write(modifier, key, state)
        for flag, state in zip(flags, display, strict=True):
            setattr(modifier, flag, state)

    try:
        # Prepare all muted old copies before changing a single live slot.
        for old, source, values, display, _ in tasks:
            backup = obj.modifiers.new(name=old.name + " · 旧版备份", type="NODES")
            backups.append(backup)
            backup.show_viewport = backup.show_render = False
            restore(backup, source, values, (False, False, *display[2:]))
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(backup), order.index(old))
        for task in tasks:
            old, source, values, display, missing = task
            mutated.append(task)
            restore(old, group, {**values, **{key: (False, False, "") for key in missing}}, display)
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        for old, source, values, display, _ in reversed(mutated):
            restore(old, source, values, display)
        for backup in reversed(backups):
            obj.modifiers.remove(backup)
        raise RuntimeError("未能原位保留旧放样的设置") from exc
    return True

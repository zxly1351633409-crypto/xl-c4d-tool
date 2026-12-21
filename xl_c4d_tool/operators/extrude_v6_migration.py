"""Keep authored inputs and stack order during in-place upgrades of known Extrude roots."""
from .basic_field_migration import _comparable, _inputs, _stored as _classic_read, _write as _classic_write
from ..utils.modifier_inputs import modifier_input_entry, get_modifier_input, set_modifier_input


def _dynamic_entry(modifier, key):
    item = modifier_input_entry(modifier, key)
    if (item is not None and hasattr(item, 'attribute_name')
            and getattr(item, 'type', None) in {'ATTRIBUTE', 'VALUE'}):
        return item
    return None


def _stored(modifier, key):
    entry = _dynamic_entry(modifier, key)
    if entry is None:
        return _classic_read(modifier, key)
    return (get_modifier_input(modifier, key), entry.type == 'ATTRIBUTE', entry.attribute_name)


def _write(modifier, key, state):
    entry = _dynamic_entry(modifier, key)
    if entry is None:
        return _classic_write(modifier, key, state)
    value, linked, name = state
    mode = 'ATTRIBUTE' if linked else 'VALUE'
    if entry.type != mode:
        entry.type = mode
    set_modifier_input(modifier, key, value)
    if entry.attribute_name != name:
        entry.attribute_name = name
    val, enabled, attr = _stored(modifier, key)
    if (_comparable(val), enabled, attr) != (_comparable(value), linked, name):
        raise RuntimeError('挤压修改器属性连接读回不同，已取消升级 ' + key)


ROOT = "XL_挤压"
KEY = "xl_c4d_tool_asset_revision"
CURRENT = "20261220-extrude-local-returns-v8619"
# These two public revisions have the same verified interface. An unrelated
# renamed graph or arbitrary user variant is not an upgrade source.
OLDER = {
    "20261220-extrude-corner-crossing-v8266",
    "20261220-extrude-equal-return-v8216",
    "20261220-extrude-ear-competition-v8180",
    "20261220-extrude-projected-run-v8080",
    "20261220-extrude-strip-seam-v8023",
    "20261220-extrude-opening-and-return-v7975",
    "20261220-extrude-boundary-seam-v7926",
    "20261220-extrude-competing-ear-v7892",
    "20261220-extrude-opposed-return-v7822",
    "20261220-extrude-double-seam-v7753",
    "20261220-extrude-projected-returns-v7660",
    "20261220-extrude-adjacent-v7615",
    "20261220-extrude-return-fan-v7556",
    "20261220-extrude-both-strips-v7330",
    "20261220-extrude-end-ears-v7240",
    "20261220-extrude-entry-chords-v7044",
    "20261220-extrude-front-grid-v6978",
    "20261220-extrude-end-foot-v6926",
    "20261220-extrude-seam-foot-v6877",
    "20261220-extrude-end-support-v6801",
    "20261220-extrude-seam-stable-v6765",
    "20261220-extrude-return-strip-v6724",
    "20261220-extrude-return-spoke-v6675",
    "20261220-extrude-return-cell-v6665",
    "20261220-extrude-paired-projection-v6623",
    "20261220-extrude-local-projection-v6575",
    "20261220-extrude-projected-strip-v6529",
    "20261220-extrude-inner-index-v6468",
    "20261220-extrude-split-entry-v6425",
    "20261220-extrude-equal-ring-seam-v6388",
    "20261220-extrude-reject-six-v6241",
    "20261220-extrude-signed-cap-map-v6224",
    "20261220-extrude-ring-ref-uv-v6210",
    "20261220-extrude-xy-frame-v6200",
    "20261220-extrude-multi-axial-v6160",
    "20261220-extrude-cap-groups-v6004",
    "20261220-extrude-native-flat-uv-v5934",
    "20261220-extrude-hole-budget-v5900",
    "20261220-extrude-approach-lift-v5762",
    "20261220-extrude-return-contact-v5702",
    "20261219-extrude-annulus-pin-priority-v5550",
    "20261219-extrude-annulus-return-v5269",
    "20261219-extrude-explicit-axis-v5144",
    "20261219-extrude-quad-space-v4983",
    "20261219-extrude-frame-caps-v4941",
    "20261219-extrude-single-step-v4916",
    "20261219-extrude-single-step-v4896",
    "20261219-extrude-axis-priority-v4874",
    "20261219-extrude-six-cap-v4849",
    "20261219-extrude-author-xy-v4824",
    "20261219-extrude-cap-seam-v4782",
    "20261219-extrude-axis-chart-v4758",
    "20261216-extrude-round-caps-v4574",
    "20261216-extrude-sampled-rings-v4542",
    "20261216-extrude-unequal-return-v4458",
    "20261216-extrude-arc-return-v4437",
    "20261216-extrude-seam-arc-v4424",
    "20261216-extrude-rim-reflection-v4411",
    "20261216-extrude-cyclic-ramp-v4397",
    "20261216-extrude-eccentric-contact-v4388",
    "20261216-extrude-rim-transition-v4372",
    "20261216-extrude-aligned-bridge-v4354",
    "20261216-extrude-bridge-walk-v4340",
    "20261216-extrude-first-bridge-v4321",
    "20261216-extrude-axial-seam-v4313",
    "20261216-extrude-signed-windings-v3071",
    "20261216-extrude-signed-template-v3050",
    "20261216-extrude-oriented-cap-v3002",
    "20261215-extrude-concave-winding-v2834",
    "20261215-extrude-concave-wall-v2818",
    "20261215-extrude-legacy-wall-carrier-v2766",
    "20261215-extrude-detach-cap-v2752",
    "20261215-extrude-concave-pair-preserve-v2742",
    "20261215-extrude-pair-cap-projection-v2522",
    "20261215-extrude-triangle-split-v2335",
    "20261215-extrude-thin-segmented-v2160",
    "20261215-extrude-thin-annulus-v2147",
    "20261215-extrude-xz-both-v2134",
    "20261215-extrude-xz-default-v2122",
    "20261215-extrude-uncapped-preserve-v2098",
    "20261215-extrude-single-cap-uv-v2077",
    "20261215-extrude-multi-solid-v2057",
    "20261215-extrude-open-walls-v2000",
    "20261215-extrude-three-open-walls-v1989",
    "20261215-extrude-three-solid-v1977",
    "20261215-extrude-solid-winding-v1839",
    "20261215-extrude-solid-plane-v1834",
    "20261215-extrude-solid-negative-depth-v1826",
    "20261214-extrude-cap-only-iso-v1719",
    "20261214-extrude-segment-iso-v1711",
    "20261214-extrude-pair-origin-v1692",
    "20261214-extrude-axis-pair-concave-v1684",
    "20261214-extrude-axis-pair-seam-v1675",
    "20261214-extrude-z-pair-seam-v1666",
    "20261214-extrude-uv-negative-pair-v1637",
    "20261214-extrude-rect-plain-project-v1295",
    "20261214-extrude-rect-plain-tri-v1286",
    "20261214-extrude-rect-plain-v1263",
    "20261214-extrude-rect-negative-v1252",
    "20261214-extrude-rect-axes-v1246",
    "20261214-extrude-rect-caps-v1228",
    "20261214-extrude-relative-wall-v1175",
    "20261214-extrude-relative-plane-v1167",
    "20261214-extrude-spoke-balance-v1147",
    "20261214-extrude-spoke-balance-v1125",
    "20261214-extrude-rounded-axes-v1067",
    "20261214-extrude-aligned-uv-v1045",
    "20261214-extrude-single-axis-uv-v1027",
    "20261214-extrude-ngon-uv-v984",
    "20261214-extrude-subdiv-uv-v968",
    "20261214-extrude-single-walls-v934",
    "20261214-extrude-dual-walls-v915",
    "20261214-extrude-flat-uv-v897",
    "20261214-extrude-cap-side-v878",
    "20261214-extrude-zerocap-v867",
    "20261214-extrude-preserved-axis-v834",
    "20261214-extrude-compound-axis-v822",
    "20261214-extrude-iso-axis-v794",
    "20261214-extrude-segmented-axis-v707",
    "20261214-extrude-normal-axis-v700",
    "20261213-extrude-author-plane-v301",
    "20261213-extrude-author-plane-v299",
    "20261213-extrude-author-plane-v293",
    "20261213-extrude-author-plane-v277",
    "20261213-extrude-author-plane-v274",
    "20261213-extrude-author-plane-v265",
    "20261213-extrude-author-plane-v253",
    "20261213-extrude-author-plane-v247",
    "20261213-extrude-positive-equal-caps-v125",
    "20261213-extrude-negative-tri-chart-v121",
    "20261213-extrude-nested-wall-uv-v116",
    "20261213-extrude-nested-walls-v114",
    "20261213-extrude-nested-flat-uv-v110",
    "20261213-extrude-compound-tri-v43",
    "20261209-extrude-xy-rect-dual-cap-material-roles-v23",
    "20261209-extrude-xy-negative-dual-quad-cap-chart-v22",
    "20261209-extrude-xy-closed-tri-uv-toggle-v21",
    "20261209-extrude-negative-open-inplane-uv-toggle-v20",
    "20261209-extrude-annulus-uv-toggle-independent-v19",
    "20261209-extrude-open-z-keep-author-profile-and-uv-v18",
    "20261209-extrude-signed-compound-wall-footprint-v17",
    "20261209-extrude-compound-wall-footprint-nocap-v16c",
    "20261209-extrude-compound-wall-footprint-final-v16b",
    "20261209-extrude-realize-direct-curve-ingress-v15",
    "20261209-extrude-rounded-cap-groups-both-fill-modes-v14",
    "20261209-extrude-native-round-side-preserved-with-triangular-caps-v13",
    "20261209-extrude-native-rounded-cap-face-groups-v12",
    "20261209-extrude-native-round-rect-quad-band-v11",
    "20261209-extrude-preserve-cap-and-restore-round-v10",
    "20261209-extrude-compound-cap-face-orientation-v9p1",
    '20261209-extrude-compound-independent-caps-v9',
    '20261208-extrude-axial-single-ngon-uv-v8p1',
    '20261208-extrude-single-tri-side-winding-v7p1',
    '20261208-extrude-axial-single-ngon-uv-v8',
    '20261208-extrude-signed-z-compound-v6',
    "20261203-extrude-inplane-keep-uv-optout-v1",
    "20261208-extrude-segmented-uv-weld-v3",
}


RESTORED_INPUT_IDS = {'Socket_26', 'Socket_27', 'Socket_24', 'Socket_20', 'Socket_23', 'Socket_28', 'Socket_21', 'Socket_25', 'Socket_29', 'Socket_22'}


def upgrade_extrude_stack(obj, group):
    if group.get(KEY) != CURRENT:
        return False
    from .extrude_legacy_frame import legacy_stack, handle_legacy_pair
    if handle_legacy_pair(obj):
        return True
    if legacy_stack(obj, group):
        return True
    eligible = [
        m for m in obj.modifiers if m.type == "NODES" and m.node_group is not None
        and m.node_group.name.split(" [")[0] == ROOT and m.node_group.get(KEY) in OLDER
        and (m.show_viewport or m.show_render)
    ]
    if not eligible:
        return False
    iface = _inputs(group)
    tasks = []
    for active in eligible:
        prior = active.node_group
        previous = _inputs(prior)
        if iface.get("Socket_32") != ("原生曲线双环采样（实验）","NodeSocketBool"):
            raise RuntimeError("曲线双环选项与预期不符")
        if iface.get("Socket_33") != ("仅用轴向分段","NodeSocketBool"):
            raise RuntimeError("挤压轴向分段输入不匹配")
        if iface.get("Socket_34") != ("四边轮廓采用 C4D 贴图和面序","NodeSocketBool"):
            raise RuntimeError("挤压四边轮廓面序输入不匹配")
        if iface.get("Socket_35") != ("按 C4D 指定轴贴图和面序","NodeSocketBool"):
            raise RuntimeError("挤压指定轴输入不匹配")
        added = set(iface) - set(previous) - {"Socket_32","Socket_33","Socket_34","Socket_35"}
        uv_id = "Socket_30"
        if iface.get("Socket_31") != ("双环负向三角面 UV","NodeSocketBool") or iface.get(uv_id) != ("双环非三角封盖 UV", "NodeSocketBool"):
            raise RuntimeError("新版双环封盖 UV 接口不匹配")
        if any(iface.get(k) != v for k, v in previous.items()) or added not in (set(), {"Socket_31"}, {uv_id,"Socket_31"}, RESTORED_INPUT_IDS | {uv_id,"Socket_31"}):
            raise RuntimeError("旧挤压的已保存接口与新版不匹配")
        values = {}
        for k in _inputs(prior):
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

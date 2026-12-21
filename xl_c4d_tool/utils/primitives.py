"""Object-mode creation policy. Geometry editor and legacy modifier API are independent."""
MESH = {
    "C4D_圆柱": ("半径", "高度", "旋转分段"),
    "球体": ("半径", "分段", "球体类型"),
    "C4D_立方体": ("尺寸X", "尺寸Y", "尺寸Z"),
    "C4D_平面": ("宽度", "高度", "方向"),
    "C4D_圆环": ("环半径", "管半径", "环分段"),
    "C4D_圆盘": ("外半径", "内半径", "旋转分段"),
    "C4D_圆锥": ("底半径", "顶半径", "高度"),
    "C4D_管": ("外半径", "内半径", "高度"),
    "C4D_胶囊": ("半径", "高度", "方向"),
    "C4D_油罐": ("半径", "高度", "封盖高度"),
    "C4D_金字塔": ("尺寸", "分段", "方向"),
    "C4D_柏拉图体": ("类型", "半径", "分段"),
    "C4D_人形素体": ("身高（默认姿态候选）", "分段"),
    "XL_贝塞尔曲面": ("横向点数", "纵向点数"),
}
SPLINE = {
    "C4D_样条_圆形": ("半径", "平面", "椭圆"),
    "C4D_样条_矩形": ("宽度", "高度", "平面"),
    "C4D_样条_星形": ("外半径", "内半径", "点数", "平面"),
    "C4D_样条_N边形": ("半径", "边数", "平面"),
    "C4D_样条_螺旋": ("起始半径", "结束半径", "高度", "圈数", "平面"),
    "C4D_样条_弧形": ("半径", "起始角度", "结束角度", "平面"),
    "C4D_样条_花形": ("外半径", "内半径", "花瓣数", "平面"),
    "C4D_样条_齿轮": ("外半径", "内半径", "齿数", "平面"),
}
CONTROLS = {**MESH, **SPLINE}


def primitive_name(name):
    return name.removeprefix('C4D_').removeprefix('XL_').replace('样条_', '样条 · ')



# The bundled circle predates revision markers. Verify the shipped socket layout
# and graph size before treating a same-named local tree as a primitive.
CIRCLE = 'C4D_样条_圆形'
_CIRCLE_PORTS = (
    ('OUTPUT', 'Socket_12', '几何数据', 'NodeSocketGeometry'),
    ('INPUT', 'Socket_18', 'C4D圆形四点兼容', 'NodeSocketBool'),
    ('INPUT', 'Socket_19', '椭圆', 'NodeSocketBool'),
    ('INPUT', 'Socket_20', '第二半径', 'NodeSocketFloat'),
    ('INPUT', 'Socket_21', '圆角自动适应兼容（实验）', 'NodeSocketBool'),
    ('INPUT', 'Socket_22', '圆角细分最大长度兼容（实验）', 'NodeSocketBool'),
    ('INPUT', 'Socket_0', '平面', 'NodeSocketMenu'),
    ('INPUT', 'Socket_3', '反转', 'NodeSocketBool'),
    ('INPUT', 'Socket_8', '半径', 'NodeSocketFloat'),
    ('INPUT', 'Socket_9', '环形', 'NodeSocketBool'),
    ('INPUT', 'Socket_10', '内半径', 'NodeSocketFloat'),
    ('INPUT', 'Socket_1', '圆角', 'NodeSocketBool'),
    ('INPUT', 'Socket_2', '圆角半径', 'NodeSocketFloat'),
    ('INPUT', 'Socket_13', '圆角段数', 'NodeSocketInt'),
    ('INPUT', 'Socket_4', '点插值方式', 'NodeSocketMenu'),
    ('INPUT', 'Socket_5', '数量', 'NodeSocketInt'),
    ('INPUT', 'Socket_6', '角度', 'NodeSocketFloat'),
    ('INPUT', 'Socket_7', '最大长度', 'NodeSocketFloat'),
    ('INPUT', 'Socket_11', '分辨率', 'NodeSocketInt'),
)


def known_circle(group):
    if not group or group.bl_idname != 'GeometryNodeTree':
        return False
    if len(group.nodes) != 343 or len(group.links) != 508:
        return False
    ports = tuple((p.in_out, p.identifier, p.name, p.socket_type)
                  for p in group.interface.items_tree if p.item_type == 'SOCKET')
    return ports == _CIRCLE_PORTS


VIEW_ICONS = {
    'C4D_人形素体': 'ARMATURE_DATA', 'XL_贝塞尔曲面': 'SURFACE_DATA',
    'C4D_样条_矩形': 'MESH_PLANE', 'C4D_样条_星形': 'SOLO_ON',
    'C4D_样条_N边形': 'MESH_CIRCLE', 'C4D_样条_螺旋': 'FORCE_VORTEX',
    'C4D_样条_弧形': 'CURVE_BEZCURVE', 'C4D_样条_齿轮': 'PREFERENCES',
}

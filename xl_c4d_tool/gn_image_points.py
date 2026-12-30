"""Native GN image-weighted ordering for an existing local-space point cloud.

No image datablock is stored here. All seven inputs are external output sockets.
The incoming geometry must be a pure point cloud; XY bounds are in the same
space as Position. The caller selects the first N *after* this function.
"""
import math


def build_image_points(g, geo, image, invert, contrast, seed, lo, hi,
                       node_x=-2000, node_y=-2000, lookup=None, encoded=None, partial_gray=None, depth_fields=None):
    """Return a geometry socket: positive-luminance points in weighted order.

    Weight = clamp(luminance or 1-luminance, 0, 1) ** max(contrast, 1e-6).
    Lower exponential-race score -ln(U)/weight sorts first. U is a native
    seeded per-original-index random field, clamped away from zero. Sorting is
    deliberately before deletion so Index means the incoming point index.
    """
    nodes, links = g.nodes, g.links
    frame = nodes.new('NodeFrame')
    frame.label = '图片灰度加权 · 点云排序'
    frame.name = '图片灰度加权 · 点云排序'
    frame.location = (node_x, node_y)

    def node(kind, label, x, y):
        n = nodes.new(kind)
        n.label = label
        n.parent = frame
        n.location = (x, y)
        return n

    def wire(src, dst):
        links.new(src, dst)

    def op(operation, label, x, y, a=None, b=None):
        n = node('ShaderNodeMath', label, x, y)
        n.operation = operation
        for i, v in enumerate((a, b)):
            if v is not None:
                if isinstance(v, (float, int)):
                    n.inputs[i].default_value = v
                else:
                    wire(v, n.inputs[i])
        return n.outputs[0]

    pos = node('GeometryNodeInputPosition', '候选点局部位置', 0, 0)
    sp = node('ShaderNodeSeparateXYZ', '点坐标', 190, 0)
    sl = node('ShaderNodeSeparateXYZ', '包围盒最小值', 190, -170)
    sh = node('ShaderNodeSeparateXYZ', '包围盒最大值', 190, -340)
    wire(pos.outputs['Position'], sp.inputs[0]); wire(lo, sl.inputs[0]); wire(hi, sh.inputs[0])
    coords = []
    for axis, row in (('X', 0), ('Y', -380)):
        extent = op('SUBTRACT', axis + ' 轴范围', 400, row - 80, sh.outputs[axis], sl.outputs[axis])
        safe = op('MAXIMUM', axis + ' 防零范围', 590, row - 80, extent, 1e-8)
        offset = op('SUBTRACT', axis + ' 相对最小值', 400, row + 80, sp.outputs[axis], sl.outputs[axis])
        uv = op('DIVIDE', axis + ' 归一化', 780, row + 80, offset, safe)
        uv = op('MAXIMUM', axis + ' 下限', 970, row + 80, uv, 0.0)
        uv = op('MINIMUM', axis + ' 上限', 1160, row + 80, uv, 1.0)
        coords.append(uv)
    vector = node('ShaderNodeCombineXYZ', 'XY 图片坐标', 1370, 0)
    wire(coords[0], vector.inputs['X']); wire(coords[1], vector.inputs['Y'])
    tex = node('GeometryNodeImageTexture', '图片采样（颜色）', 1570, 0)
    tex.extension = 'REPEAT'
    vec = vector.outputs['Vector']
    if lookup is not None:
        add = node('ShaderNodeVectorMath','亮度行对照',1390,-400)
        add.operation='ADD'
        wire(vec,add.inputs[0])
        wire(lookup,add.inputs[1])
        vec=add.outputs[0]
    wire(image, tex.inputs['Image']); wire(vec, tex.inputs['Vector'])
    bw = node('ShaderNodeVectorMath', '线性亮度 · Rec.709', 1780, 0)
    bw.operation = 'DOT_PRODUCT'
    bw.inputs[1].default_value = (0.2126, 0.7152, 0.0722)
    wire(tex.outputs['Color'], bw.inputs[0])
    lum = op('MAXIMUM', '亮度下限', 1980, 0, bw.outputs[1], 0.0)
    lum = op('MINIMUM', '亮度上限', 2180, 0, lum, 1.0)
    if encoded is not None:
        # Encode the filtered scalar, not the individual RGB channels. Keep
        # exact endpoints so white remains zero after inversion. The high
        # branch equals 1.055 * L**(1/2.4) - 0.055.
        low = op('MULTIPLY', 'sRGB 暗部直线', 2030, -800, lum, 12.92)
        root = op('POWER', 'sRGB 幂函数', 2030, -1030, lum, 1.0/2.4)
        diff = op('SUBTRACT', '到白点的距离', 2230, -1030, 1.0, root)
        scaled = op('MULTIPLY', 'sRGB 白点距离', 2430, -1030, diff, 1.055)
        high = op('SUBTRACT', 'sRGB 亮部曲线', 2630, -1030, 1.0, scaled)
        branch = op('GREATER_THAN', 'sRGB 分界', 2430, -780, lum, 0.0031308)
        def choose(label, x, selector, a, b):
            use = node('GeometryNodeSwitch', label, x, -800)
            use.input_type = 'FLOAT'
            wire(selector, use.inputs['Switch'])
            wire(a, use.inputs['False'])
            wire(b, use.inputs['True'])
            return use.outputs['Output']
        gray = choose('合成 sRGB 灰度', 2830, branch, low, high)
        if partial_gray is not None:
            # Blend before inversion and contrast. Keep both endpoints exact.
            factor, straight = partial_gray
            mix = node('ShaderNodeMix', '半透明表面平滑读色', 3030, -800)
            mix.data_type = 'FLOAT'
            f, a, b = (s for s in mix.inputs if s.enabled and s.type == 'VALUE')
            wire(factor, f); wire(gray, a); wire(straight, b)
            gray = mix.outputs[0]
        lum = choose('线性或 sRGB 灰度', 3230, encoded, lum, gray)
    inv = op('SUBTRACT', '反相亮度', 2380, -120, 1.0, lum)
    switch = node('GeometryNodeSwitch', '按输入选择反相', 2580, 0)
    switch.input_type = 'FLOAT'
    wire(invert, switch.inputs['Switch']); wire(lum, switch.inputs['False']); wire(inv, switch.inputs['True'])
    exponent = op('MAXIMUM', '对比度指数下限', 2580, -220, contrast, 1e-6)
    weight = op('POWER', '灰度权重（指数对比）', 2790, 0, switch.outputs['Output'], exponent)

    index = node('GeometryNodeInputIndex', '原始点序号', 1980, -430)
    rand = node('FunctionNodeRandomValue', '种子与序号确定随机数', 2180, -430)
    rand.data_type = 'FLOAT'
    # Random Value has identically named sockets for different data types.
    # Select the enabled float sockets, never the first name match blindly.
    def active_float(sockets, name):
        hits = [s for s in sockets if s.name == name and s.enabled and s.type == 'VALUE']
        if len(hits) != 1:
            raise RuntimeError('Random Value float socket is ambiguous: ' + name)
        return hits[0]
    active_float(rand.inputs, 'Min').default_value = 0.0
    active_float(rand.inputs, 'Max').default_value = 1.0
    wire(index.outputs['Index'], rand.inputs['ID']); wire(seed, rand.inputs['Seed'])
    u = op('MAXIMUM', '随机数避免对数零', 2390, -430, active_float(rand.outputs, 'Value'), 1e-7)
    log = op('LOGARITHM', '自然对数', 2590, -430, u, math.e)
    neglog = op('MULTIPLY', '指数竞赛分子', 2790, -430, log, -1.0)
    divisor = op('MAXIMUM', '排序除数保护', 2990, -170, weight, 1e-30)
    score = op('DIVIDE', '竞赛分数：越小越先', 3190, -170, neglog, divisor)
    if depth_fields is not None:
        # Capture before the sort. Re-evaluating the random field after it
        # would silently replace candidate IDs with their new order.
        cap = node('GeometryNodeCaptureAttribute', '记录入选前的竞赛分数', 3190, -480)
        cap.domain = 'POINT'
        cap.capture_items.new('FLOAT', '分数')
        cap.capture_items.new('FLOAT', '抽样值')
        wire(geo, cap.inputs[0]); wire(score, cap.inputs['分数'])
        wire(neglog, cap.inputs['抽样值'])
        geo = cap.outputs[0]
        # Uncaptured fields can rank a different point cloud in its own
        # Index/Position context. The captured values remain surface-only.
        depth_fields.update(score=cap.outputs['分数'], draw=cap.outputs['抽样值'],
                            volume_weight=weight, volume_race=score)
    sort = node('GeometryNodeSortElements', '按竞赛分数排列点', 3400, -170)
    sort.domain = 'POINT'
    wire(geo, sort.inputs['Geometry']); wire(score, sort.inputs['Sort Weight'])
    # Weight is recomputed from Position on the sorted geometry, not from Index.
    positive = op('GREATER_THAN', '亮度大于零', 3190, 120, weight, 0.0)
    remove = node('FunctionNodeBooleanMath', '剔除零权重', 3400, 120)
    remove.operation = 'NOT'; wire(positive, remove.inputs[0])
    delete = node('GeometryNodeDeleteGeometry', '移除零亮度点', 3610, -170)
    delete.domain = 'POINT'
    wire(sort.outputs['Geometry'], delete.inputs['Geometry'])
    wire(remove.outputs[0], delete.inputs['Selection'])
    return delete.outputs['Geometry']

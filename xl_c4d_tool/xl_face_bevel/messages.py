"""Localized feedback for mesh validation errors."""

MESSAGES = {
    "UV overlap broad-phase budget exceeded": "UV 重叠筛查超出粗筛计算预算",
    "UV overlap scale too small": "UV 三角形退化或精度不足，无法筛查",
    "UV overlap screening budget exceeded": "UV 重叠筛查超出计算预算",
    "UV overlap screening contains degenerate triangles": "UV 三角形退化或精度不足，无法筛查",
    "UV overlap triangle scale too small": "UV 三角形退化或精度不足，无法筛查",
    "UV repair displacement budget": "UV 修复位移过大，请减少偏移",
    "UV repair flipped after storage": "生成后出现 UV 翻转，请减小偏移",
    "UV repair introduced triangle overlap": "倒角产生 UV 重叠，请减小偏移",
    "UV repair work budget": "UV 修复计算量过大，请缩小选区",
    "UV seam collapse touches concave UV repair": "UV 接缝连接凹形修复区域，无法安全投影，已取消生成",
    "UV seam collapsed": "UV 接缝重合，请检查源 UV",
    "UV seam collapsed during inset": "倒角会合并原有 UV 接缝，已取消生成",
    "UV seam correspondence unavailable": "无法确认原 UV 接缝对应关系，已取消生成",
    "UV seam projection outside source face": "接缝投影超出源面，请减小偏移",
    "UV seam projection requires a planar source face": "UV 接缝投影需要平面",
    "UV seam projection work budget exceeded": "接缝投影计算量过大，请缩小选区",
    "ambiguous UV at coincident generated vertices": "生成的重合顶点存在无法区分的 UV",
    "bevel parameters contain nonfinite values": "倒角参数包含非有限数值，已取消生成",
    "concave UV cap correspondence unavailable": "凹形 UV 与面帽顶点无法对应，已取消生成",
    "concave UV has no safe interior kernel": "凹形 UV 没有可验证的安全内部区域",
    "concave UV has zero signed area": "凹形 UV 的有向面积为零，无法安全修复",
    "concave UV repair did not preserve triangle orientation": "凹形 UV 修复未保持三角方向，已取消生成",
    "concave UV repair for more than twelve connected faces is unsupported": "凹形 UV 安全修复暂不支持超过十二个连续面",
    "concave UV repair would split a continuous UV edge": "安全修复会割裂连续 UV 边，已取消生成",
    "continuous-region inset exceeds safe boundary": "连续面偏移超出已验证的安全边界",
    "degenerate edge": "源边退化或几何尺寸超出安全数值范围，已取消生成",
    "degenerate face": "源面退化或几何尺寸超出安全数值范围，已取消生成",
    "expected FACE BOOLEAN selection attribute": "找不到指定的面域布尔属性",
    "limit currently requires planar convex faces": "所选面需要平整且为凸多边形",
    "native UV sampling work budget exceeded": "原生 UV 采样规模超出当前预算，请分批处理",
    "output contains degenerate faces": "面已退化，请减小偏移或更换选区",
    "selected face contains coincident vertices at the current tolerance": "所选面含无法区分的重合顶点",
    "selected region touches a non-manifold edge": "所选区域连接非流形边，已取消生成",
    "shape keys are not supported": "当前不支持含形态键的源网格",
    "shared-edge triangle degenerate during intersection screening": "共享边的退化三角面无法安全筛查，已取消生成",
    "shared-vertex triangle degenerate during intersection screening": "共享顶点的退化三角面无法安全筛查，已取消生成",
    "source UV contains nonfinite coordinates": "源 UV 包含非有限数值，已取消生成",
    "source UV folded": "源 UV 已折叠，请先修复 UV",
    "source UV island already overlaps": "源 UV 连通岛已重叠，无法验证修复",
    "source concave UV triangulation is already folded": "源凹形 UV 的三角化已翻转，无法安全修复",
    "source geometry contains nonfinite coordinates": "源网格含无效的点坐标",
    "source triangle UV degenerate": "源三角面 UV 已退化",
}


def describe_error(exc):
    message = str(exc)
    if message in MESSAGES:
        return MESSAGES[message]
    if any("一" <= x <= "鿿" for x in message):
        return message
    print("[XL face bevel]", type(exc).__name__, message)
    if "UV" in message:
        return "无法安全保留 UV，请检查接缝和重叠，或缩小选区"
    return "无法生成面倒角，请检查源网格与所选区域"

"""Manual, axis-aligned two-quad preset. No effect on auto-created modifier defaults."""
from math import isfinite


def quad_relation(a, b):
    def cross(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    def edges(poly):
        return list(zip(poly, poly[1:]+poly[:1]))

    def orientation(poly):
        lengths = [(q[0]-p[0])**2+(q[1]-p[1])**2 for p, q in edges(poly)]
        area = [cross(poly[i-2], poly[i-1], poly[i]) for i in range(4)]
        scale = max(lengths)*1e-9
        return (1 if min(area)>scale else -1 if max(area)<-scale else 0), scale

    try:
        if any(len(p)!=4 or any(len(v)!=2 or any(type(x) not in (float, int) or not isfinite(x)
                for x in v) for v in p) for p in (a,b)):
            return
        outer, sa = orientation(a)
        inner, sb = orientation(b)
        if outer != 1:
            return
        eps = max(sa, sb)
        if inner == -1 and all(cross(p,q,v)>eps for p,q in edges(a) for v in b):
            return "hole"
        if inner == 1:
            for poly, other in ((a,b),(b,a)):
                if any(max(cross(p,q,v) for v in other)<-eps for p,q in edges(poly)):
                    return "island"
    except (OverflowError, ValueError, TypeError, IndexError):
        return


def quad_plane(points):
    try:
        if len(points) != 8 or any(len(p) != 3 or any(type(x) not in (float, int)
                or not isfinite(x) for x in p) for p in points):
            return
        flat = [i for i, values in enumerate(zip(*points)) if max(values)-min(values) < 1e-6]
        if len(flat) != 1:
            return
        axis = flat[0]
        projected = [((-z,y), (x,-z), (x,y))[axis] for x,y,z in points]
        ox, oy = projected[0]
        a,b,c = [(x-ox, y-oy) for x,y in projected[1:4]]
        area = a[0]*b[1]-a[1]*b[0] + b[0]*c[1]-b[1]*c[0]
        if isfinite(area) and area > 1e-9:
            return axis, projected[:4], projected[4:]
    except (OverflowError, ValueError, TypeError, IndexError):
        return


def quad_axis(ob, transform=None):
    rings = ob.data.splines
    if len(rings)!=2 or any(s.type!='POLY' or not s.use_cyclic_u or len(s.points)!=4 for s in rings):
        return
    points = [p.co.xyz for s in rings for p in s.points]
    if transform is not None:
        points = [transform @ p for p in points]
    result = quad_plane([tuple(p) for p in points])
    if result and quad_relation(*result[1:]):
        return result[0]


QUAD_FLAGS = ("保持输入轮廓坐标", "实验分离封盖和UV", "使用 C4D 等比封盖 UV")
QUAD_EXCLUDE = ("保留分离实例", "实验世界距离补偿", "使用生成器坐标", "C4D封盖圆角兼容（实验）",
                "C4D孔洞封盖倒角兼容（实验）", "双环负向三角面 UV", "双环非三角封盖 UV")
QUAD_CHECK = ("仅用轴向分段", "三角填充", "轮廓细分", "挤出距离", "高级参数", *QUAD_EXCLUDE)


def quad_controls(read):
    return (read("高级参数") in (True,"启用") and read("三角填充") in (True,"启用")
            and (read("轮廓细分")==0 or read("仅用轴向分段") is True) and abs(read("挤出距离"))>1e-6
            and all(read(k) in (False, "禁用") for k in QUAD_EXCLUDE))

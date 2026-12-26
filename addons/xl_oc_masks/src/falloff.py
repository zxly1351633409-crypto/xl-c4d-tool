"""Native Cycles Falloff Map. Coordinates supplied in Octane space by default."""
import math
from masks import Graph

MODES = ('视角', '方向 90°', '方向 180°')

def build():
    g = Graph('衰减', '按视线、半球或整球方向计算衰减。方向以原始表面朝向为准。')
    tree = g.t
    menu = tree.interface.new_socket(name='模式', in_out='INPUT', socket_type='NodeSocketMenu')
    menu.description = '视角随相机变化。方向 90° 在直角处饱和。方向 180° 保留背面渐变。'
    g.port('应用凹凸法线', True, tip='把凹凸或法线贴图的法线输出接到下方「法线」。关闭时按平滑表面计算。')
    g.port('最小值', 0., tip='平行时的值。与最大值互换可以反相。')
    g.port('最大值', 1., tip='达到模式上限时的值。')
    g.port('衰减偏斜', 6., .1, 15., '1 为线性角度，较小扩大过渡，较大收窄过渡。')
    g.port('衰减方向', (0.,1.,0.), -1, 1, '方向模式使用。OC 的 Y 轴朝上，Z 轴对应 Blender 的负 Y。零向量返回最小值。')
    g.port('法线', (0.,0.,0.), -1, 1, '接 Blender 世界空间着色法线，可与 BSDF 共用凹凸节点。留空使用表面法线。')
    g.port('使用 Blender 坐标', False, tip='仅改变衰减方向的输入坐标系。使用 Blender 世界向量时打开。')
    tree.interface.items_tree['衰减方向'].subtype='DIRECTION'
    for key in ('最小值', '最大值'):
        tree.interface.items_tree[key].subtype='FACTOR'
    switch = g.node('GeometryNodeMenuSwitch', '衰减模式')
    switch.data_type = 'FLOAT'
    switch.enum_items.clear()
    for label in MODES:
        switch.enum_items.new(label)
    for i in range(3):
        switch.inputs[i+1].default_value = float(i)
    g.feed(g.inputs('模式')[0],switch.inputs[0])
    menu.default_value = MODES[0]
    mode = switch.outputs[0]
    m,v = g.m,g.v
    directed = m('GREATER_THAN',mode,.5,'方向模式')
    full = m('GREATER_THAN',mode,1.5,'整球')
    geo = g.node('ShaderNodeNewGeometry','表面与视线')
    base = geo.outputs['Normal']
    enabled, ext = g.inputs('应用凹凸法线','法线')
    norm = g.mix(enabled,base,g.unit(ext,base,'未接入时使用表面法线'),'使用凹凸',True)
    view = geo.outputs['Incoming']
    # At silhouettes keep the reflected ray above the actual triangle.
    # In the plane of the two normals, the admissible tilt is half the
    # angle between the projected view and the tangent toward the input.
    face = geo.outputs['True Normal']
    axis = v('CROSS_PRODUCT',face,norm,'倾斜平面法向')
    tangent = v('NORMALIZE',v('CROSS_PRODUCT',axis,face,'面内分量'),lab='倾斜方向')
    side = v('PROJECT',view,axis,'平面外分量')
    projected = v('NORMALIZE',v('SUBTRACT',view,side,'面内视线'),lab='单位视线投影')
    edge = v('NORMALIZE',v('ADD',projected,tangent,'夹角平分线'),lab='极限法线')
    inverse = v('REFLECT',view,norm,'反射反方向')
    inward = m('GREATER_THAN',v('DOT_PRODUCT',inverse,face,'反射反向高度'),0.,'反射指向面内')
    norm = g.mix(inward,norm,edge,'修正掠射角',True)
    direction,native = g.inputs('衰减方向','使用 Blender 坐标')
    raw = v('NORMALIZE',direction,lab='参考方向单位化')
    xyz = g.node('ShaderNodeSeparateXYZ','OC 方向分量')
    g.feed(raw,xyz.inputs[0])
    remap = g.node('ShaderNodeCombineXYZ','OC 的 Y 轴朝上')
    g.feed(xyz.outputs[0],remap.inputs[0])
    g.feed(m('MULTIPLY',xyz.outputs[2],-1,'OC 的 Z 轴朝向负 Y'),remap.inputs[1])
    g.feed(xyz.outputs[1],remap.inputs[2])
    world = g.mix(native,remap.outputs[0],raw,'方向坐标系',True)
    # A direction in the mesh frame keeps its sign across front and back faces.
    back = geo.outputs['Backfacing']
    signed = g.mix(back,world,v('SCALE',world,-1.,'反向参考轴'),'面朝向',True)
    ref = g.mix(directed,view,signed,'视线或参考轴',True)
    cosine = v('DOT_PRODUCT',norm,ref,'余弦分量')
    sine = v('LENGTH',v('CROSS_PRODUCT',norm,ref,'方向叉积'),lab='正弦分量')
    angle = g.mix(directed,m('ARCCOSINE',cosine,lab='视线夹角'),m('ARCTAN2',sine,cosine,'方向夹角'),'参考夹角')
    extent = g.mix(full,2./math.pi,1./math.pi,'角度转换比例')
    valid = g.mix(directed,1.,m('GREATER_THAN',v('DOT_PRODUCT',direction,direction,'方向长度平方'),0.,'有效参考方向'),'检查指定方向')
    u = m('MULTIPLY',angle,m('MULTIPLY',extent,valid,'零向量取起点'),'角度比例',True)
    skew, = g.inputs('衰减偏斜')
    a,b = g.inputs('最小值','最大值')
    low = m('LESS_THAN',skew,1.,'低偏斜')
    power = g.mix(low,skew,m('DIVIDE',1,skew,'低偏斜倒数'),'指数')
    base = m('ABSOLUTE',m('SUBTRACT',u,low,'与参考端的距离'),lab='角度基数')
    curve = m('POWER',base,power,'偏斜曲线')
    a,b = g.mix(low,a,b,'曲线起点'),g.mix(low,b,a,'曲线终点')
    g.out('衰减',g.mix(curve,a,b,'端点映射'),'按偏斜和端点映射后的灰度')
    g.out('归一化角度',u,'偏斜之前的角度比例')
    return tree

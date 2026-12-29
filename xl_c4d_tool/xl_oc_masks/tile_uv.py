"""Independent native Cycles UV layout group; importing does not modify Blender data."""
import bpy
import math
NAME = 'XL_OC_砖瓦UV布局'

def build_uv_group():
    for group in bpy.data.node_groups:
        if group.library is None and group.bl_idname=='ShaderNodeTree' and group.name.split('.')[0]==NAME and group.get('xl_oc_revision')=='xl-tile-uv-1':
            return group,False
    g = bpy.data.node_groups.new(NAME, 'ShaderNodeTree')
    g['xl_oc_revision']='xl-tile-uv-1'
    g.description = '活动UV围绕中心先缩放、再旋转、再偏移；不提供OC零尺度奇异标记。'

    def port(name, kind, direction, default=None):
        x = g.interface.new_socket(name=name, in_out=direction, socket_type=kind)
        if default is not None:
            x.default_value = default
        return x
    port('横向倍率', 'NodeSocketFloat', 'INPUT', 1.0)
    port('纵向倍率', 'NodeSocketFloat', 'INPUT', 1.0)
    r = port('旋转（度）', 'NodeSocketFloat', 'INPUT', 0.0)
    r.description = '绕UV中心旋转，单位为度'
    port('横向偏移', 'NodeSocketFloat', 'INPUT', 0.0)
    port('纵向偏移', 'NodeSocketFloat', 'INPUT', 0.0)
    port('坐标', 'NodeSocketVector', 'OUTPUT')
    n = g.nodes
    L = g.links
    i = n.new('NodeGroupInput')
    o = n.new('NodeGroupOutput')
    uv = n.new('ShaderNodeTexCoord')
    sub = n.new('ShaderNodeVectorMath')
    sub.operation = 'SUBTRACT'
    sub.inputs[1].default_value = (0.5, 0.5, 0)
    L.new(uv.outputs['UV'], sub.inputs[0])
    sc = n.new('ShaderNodeCombineXYZ')
    sc.inputs['Z'].default_value = 1
    L.new(i.outputs['横向倍率'], sc.inputs['X'])
    L.new(i.outputs['纵向倍率'], sc.inputs['Y'])
    mul = n.new('ShaderNodeVectorMath')
    mul.operation = 'MULTIPLY'
    L.new(sub.outputs[0], mul.inputs[0])
    L.new(sc.outputs[0], mul.inputs[1])
    ang = n.new('ShaderNodeMath')
    ang.operation = 'MULTIPLY'
    ang.inputs[1].default_value = math.pi / 180
    L.new(i.outputs['旋转（度）'], ang.inputs[0])
    rot = n.new('ShaderNodeVectorRotate')
    rot.rotation_type = 'Z_AXIS'
    L.new(mul.outputs[0], rot.inputs['Vector'])
    L.new(ang.outputs[0], rot.inputs['Angle'])
    center = n.new('ShaderNodeVectorMath')
    center.operation = 'ADD'
    center.inputs[1].default_value = (0.5, 0.5, 0)
    L.new(rot.outputs[0], center.inputs[0])
    offset = n.new('ShaderNodeCombineXYZ')
    L.new(i.outputs['横向偏移'], offset.inputs['X'])
    L.new(i.outputs['纵向偏移'], offset.inputs['Y'])
    add = n.new('ShaderNodeVectorMath')
    add.operation = 'ADD'
    L.new(center.outputs[0], add.inputs[0])
    L.new(offset.outputs[0], add.inputs[1])
    L.new(add.outputs[0], o.inputs['坐标'])
    assert all((x.is_valid for x in L))
    arrange(g)
    return (g, True)

def arrange(g):
    levels={}
    def level(n):
        if n not in levels:
            levels[n]=max([0]+[level(l.from_node)+1 for i in n.inputs for l in i.links])
        return levels[n]
    counts={}
    for node in g.nodes:
        col=level(node)
        node.location=(235*col,-counts.get(col,0)*490)
        node.width=185
        counts[col]=counts.get(col,0)+1

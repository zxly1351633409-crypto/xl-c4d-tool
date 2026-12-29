from .motion_check import intact, stamp
import bpy
NAME='XL_OC_动画私有坐标'
REV='xl-motion-space-5'

def build():
    for g in bpy.data.node_groups:
        if g.library is None and g.bl_idname=='ShaderNodeTree' and g.name.split('.')[0]==NAME and g.get('xl_oc_revision')==REV and intact(g):
            return g,False
    g=bpy.data.node_groups.new(NAME,'ShaderNodeTree')
    g.description='将 OC 三轴尺度与偏移转换为 Blender 世界坐标。接入噪波向量并启用外部向量。'
    for name,value in [('三轴尺度',(1.,1.,1.)),('三轴偏移',(0.,0.,0.))]:
        x=g.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketVector')
        x.default_value=value
        x.description='OC 轴序 X、Y、Z 对应 Blender X、Z、−Y。尺度为零时该轴输出零。'
    angle=g.interface.new_socket(name='OC旋转 XYZ（度）',in_out='INPUT',socket_type='NodeSocketVector')
    angle.description='按旋转顺序菜单处理，采用角度。先减平移，再逆旋转，最后按轴除以尺度。'
    order=g.interface.new_socket(name='OC旋转顺序',in_out='INPUT',socket_type='NodeSocketMenu')
    order.description='默认 YXZ。设「顺序动画」为 −1 时使用此菜单。可在面板将选中顺序记录为空白帧上的常量键。'
    ext=g.interface.new_socket(name='外部坐标',in_out='INPUT',socket_type='NodeSocketVector')
    ext.description='Blender XYZ，先于三轴偏移、旋转和尺度。接线后需启用使用外部坐标。'
    enabled=g.interface.new_socket(name='使用外部坐标',in_out='INPUT',socket_type='NodeSocketBool')
    enabled.default_value=False
    enabled.description='关闭时始终使用世界位置。开启时使用外部坐标，未接线则取输入值。'
    key=g.interface.new_socket(name='顺序动画',in_out='INPUT',socket_type='NodeSocketInt')
    key.min_value=-1;key.max_value=5;key.default_value=-1
    key.description='−1 跟随菜单。用面板记录顺序关键帧，常量插值。0 XYZ、1 XZY、2 YXZ、3 YZX、4 ZXY、5 ZYX。'
    g.interface.new_socket(name='向量',in_out='OUTPUT',socket_type='NodeSocketVector')
    def node(kind,x,y):
        n=g.nodes.new(kind);n.location=(x,y);return n
    link=g.links.new
    i=node('NodeGroupInput',-900,0);o=node('NodeGroupOutput',650,0)
    pos=node('ShaderNodeNewGeometry',-160,430)
    def convert(k,y):
        sep=node('ShaderNodeSeparateXYZ',-670,y);join=node('ShaderNodeCombineXYZ',-200,y)
        link(i.outputs[k],sep.inputs[0])
        link(sep.outputs[0],join.inputs[0]);link(sep.outputs[1],join.inputs[2])
        z=sep.outputs[2]
        if k==1:
            inv=node('ShaderNodeMath',-440,y-150);inv.operation='MULTIPLY';inv.inputs[1].default_value=-1
            link(z,inv.inputs[0]);z=inv.outputs[0]
        link(z,join.inputs[1]);return join.outputs[0]
    sub=node('ShaderNodeVectorMath',100,150);sub.operation='SUBTRACT'
    div=node('ShaderNodeVectorMath',380,80);div.operation='DIVIDE'
    pos.location=(-750,620)
    choose=node('ShaderNodeMix',-230,290);choose.data_type='VECTOR'
    link(i.outputs['使用外部坐标'],choose.inputs[0]);link(pos.outputs['Position'],choose.inputs[4]);link(i.outputs['外部坐标'],choose.inputs[5])
    link(choose.outputs[1],sub.inputs[0]);link(convert(1,-300),sub.inputs[1])
    prev=sub.outputs[0]
    menu=node('GeometryNodeMenuSwitch',20,-650);menu.data_type='VECTOR';menu.enum_items.clear()
    orders=('YXZ','XYZ','XZY','YZX','ZXY','ZYX')
    for key in orders:menu.enum_items.new(key)
    link(i.outputs['OC旋转顺序'],menu.inputs['Menu']);order.default_value='YXZ'
    for key in orders:menu.inputs[key].default_value=tuple('XYZ'.index(c) for c in key)
    prev_order=menu.outputs[0]
    for idx,label in enumerate(('XYZ','XZY','YXZ','YZX','ZXY','ZYX')):
        eq=node('ShaderNodeMath',-1350+idx*230,-1750);eq.operation='COMPARE'
        link(i.outputs['顺序动画'],eq.inputs[0]);eq.inputs[1].default_value=idx;eq.inputs[2].default_value=.1
        sel=node('ShaderNodeMix',-1350+idx*230,-2100);sel.data_type='VECTOR';sel.label=label
        link(eq.outputs[0],sel.inputs[0]);link(prev_order,sel.inputs[4]);sel.inputs[5].default_value=tuple('XYZ'.index(c) for c in label)
        prev_order=sel.outputs[1]
    ids=node('ShaderNodeSeparateXYZ',280,-650);link(prev_order,ids.inputs[0])
    angles=node('ShaderNodeCombineXYZ',270,-1000)
    sep=node('ShaderNodeSeparateXYZ',20,-1100);link(i.outputs[2],sep.inputs[0])
    for j,k in enumerate((0,2,1)):
        if j!=1:link(sep.outputs[k],angles.inputs[j])
        else:
            flip=node('ShaderNodeMath',20,-1350);flip.operation='MULTIPLY';flip.inputs[1].default_value=-1
            link(sep.outputs[k],flip.inputs[0]);link(flip.outputs[0],angles.inputs[j])
    for j in range(3):
        x=550+j*1100
        axis=node('ShaderNodeCombineXYZ',x+250,-420)
        for k,(idx,sign) in enumerate([(0,-1),(2,1),(1,-1)]):
            eq=node('ShaderNodeMath',x,-410-230*k);eq.operation='COMPARE'
            link(ids.outputs[j],eq.inputs[0]);eq.inputs[1].default_value=idx;eq.inputs[2].default_value=.1
            link(eq.outputs[0],axis.inputs[k])
        dot=node('ShaderNodeVectorMath',x+480,-420);dot.operation='DOT_PRODUCT'
        link(angles.outputs[0],dot.inputs[0]);link(axis.outputs[0],dot.inputs[1])
        mult=node('ShaderNodeMath',x+720,-420);mult.operation='MULTIPLY'
        link(dot.outputs['Value'],mult.inputs[0]);mult.inputs[1].default_value=-0.017453292519943295
        rot=node('ShaderNodeVectorRotate',x+720,100);rot.rotation_type='AXIS_ANGLE';rot.label='逆旋转 '+str(j+1)
        link(prev,rot.inputs['Vector']);link(axis.outputs[0],rot.inputs['Axis']);link(mult.outputs[0],rot.inputs['Angle']);prev=rot.outputs[0]
    div.location.x=3900;o.location.x=4160
    link(prev,div.inputs[0]);link(convert(0,0),div.inputs[1]);link(div.outputs[0],o.inputs[0])
    g['xl_oc_revision']=REV
    stamp(g)
    return g,True

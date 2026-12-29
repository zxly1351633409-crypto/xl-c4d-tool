import bpy
ORDERS=('XYZ','XZY','YXZ','YZX','ZXY','ZYX')

def build(order):
    if order not in ORDERS or order=='YXZ':
        raise ValueError('Use the existing YXZ group for the default order; expected XYZ, XZY, YZX, ZXY or ZYX')
    NAME='XL_OC_颜色投影变换_'+order
    REV='xl-marble-uvw-order-1-'+order
    for g in bpy.data.node_groups:
        if not g.library and g.bl_idname=='ShaderNodeTree' and g.name.split('.')[0]==NAME and g.get('xl_oc_revision')==REV:
            return g,False
    g=bpy.data.node_groups.new(NAME,'ShaderNodeTree')
    try:
        g['xl_oc_revision']=REV
        new=g.interface.new_socket
        new(name='线性颜色',in_out='INPUT',socket_type='NodeSocketVector')
        scale=new(name='OC 缩放',in_out='INPUT',socket_type='NodeSocketVector')
        scale.default_value=(1,1,1)
        scale.description='按 OC 的 X、Y、Z 顺序输入非零缩放。零分量按 Blender 除法输出 0。'
        rot=new(name='OC 旋转',in_out='INPUT',socket_type='NodeSocketVector')
        rot.subtype='EULER'
        rot.description='OC 旋转顺序 '+order+'，脚本赋值使用弧度'
        new(name='OC 平移',in_out='INPUT',socket_type='NodeSocketVector')
        new(name='坐标',in_out='OUTPUT',socket_type='NodeSocketVector')
        def node(typ,x,y,label):
            n=g.nodes.new(typ);n.location=(x,y);n.label=label;return n
        a=node('NodeGroupInput',-1800,0,'线性颜色与缩放')
        sub=node('ShaderNodeVectorMath',-1560,0,'减去平移')
        sub.operation='SUBTRACT'
        g.links.new(a.outputs[0],sub.inputs[0]);g.links.new(a.outputs[3],sub.inputs[1])
        ang=node('ShaderNodeSeparateXYZ',-1560,-260,'旋转分量')
        g.links.new(a.outputs[2],ang.inputs[0])
        prev=sub.outputs[0]
        for i,axis in enumerate(order):
            r=node('ShaderNodeVectorRotate',-1320+230*i,0,'逆旋转 '+axis)
            r.rotation_type=axis+'_AXIS';r.invert=True
            g.links.new(prev,r.inputs['Vector']);g.links.new(ang.outputs[axis],r.inputs['Angle'])
            prev=r.outputs[0]
        v=node('ShaderNodeVectorMath',-610,0,'按轴逆缩放');v.operation='DIVIDE'
        s=node('ShaderNodeSeparateXYZ',-390,0,'拆分 RGB')
        m=node('ShaderNodeMath',-180,-150,'B 取负');m.operation='MULTIPLY';m.inputs[1].default_value=-1
        c=node('ShaderNodeCombineXYZ',40,0,'组合 R、−B、G')
        o=node('NodeGroupOutput',240,0,'大理石外接坐标')
        for x,y in [(prev,v.inputs[0]),(a.outputs[1],v.inputs[1]),(v.outputs[0],s.inputs[0]),(s.outputs[0],c.inputs[0]),(s.outputs[2],m.inputs[0]),(m.outputs[0],c.inputs[1]),(s.outputs[1],c.inputs[2]),(c.outputs[0],o.inputs[0])]:
            g.links.new(x,y)
        return g,True
    except Exception:
        bpy.data.node_groups.remove(g)
        raise


import bpy
NAME='XL_OC_微缩放漫反射颜色保护'
REV='xl-marble-diffuse-color-1'
def build():
    for g in bpy.data.node_groups:
        if g.name.split('.')[0]==NAME and g.get('xl_oc_revision')==REV and not g.library:
            return g,False
    g=bpy.data.node_groups.new(NAME,'ShaderNodeTree')
    try:
        g['xl_oc_revision']=REV
        add=g.interface.new_socket
        add(name='最终漫反射颜色',in_out='INPUT',socket_type='NodeSocketColor')
        sc=add(name='OC 缩放',in_out='INPUT',socket_type='NodeSocketVector')
        sc.default_value=(1,1,1)
        sc.description='与投影变换共用同一缩放向量。仅模拟 OC 变换参数的零舍入。任一轴绝对值 ≤ 0.0000005 时直连输出黑色。'
        add(name='漫反射颜色',in_out='OUTPUT',socket_type='NodeSocketColor')
        def node(typ,x,y,label):
            n=g.nodes.new(typ);n.location=(x,y);n.label=label;return n
        a=node('NodeGroupInput',-930,0,'灰度和缩放')
        v=node('ShaderNodeVectorMath',-740,-130,'轴向绝对值');v.operation='ABSOLUTE'
        s=node('ShaderNodeSeparateXYZ',-535,-130,'分离三轴')
        link=g.links.new;link(a.outputs[1],v.inputs[0]);link(v.outputs[0],s.inputs[0])
        def op(name,x,label,u,b):
            n=node('ShaderNodeMath',x,-130,label);n.operation=name;link(u,n.inputs[0])
            if b is None:n.inputs[1].default_value=5e-7
            else:link(b,n.inputs[1])
            return n.outputs[0]
        t=op('MINIMUM',-330,'较小轴',s.outputs[0],s.outputs[1])
        t=op('MINIMUM',-130,'最小轴',t,s.outputs[2])
        t=op('GREATER_THAN',70,'排除舍入至零的缩放',t,None)
        gate=node('ShaderNodeMixRGB',285,0,'无效时为黑色')
        gate.blend_type='MIX'
        gate.use_clamp=False
        gate.inputs[1].default_value=(0,0,0,1)
        link(t,gate.inputs[0])
        link(a.outputs[0],gate.inputs[2])
        link(gate.outputs[0],node('NodeGroupOutput',530,0,'漫反射颜色').inputs[0])
        return g,True
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

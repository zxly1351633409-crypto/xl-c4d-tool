"""Two inverse OC transforms in one coordinate frame. No material side effects."""
import bpy

ORDERS=('XYZ','XZY','YXZ','YZX','ZXY','ZYX')

def build(projection='YXZ', texture='YXZ'):
    if projection not in ORDERS or texture not in ORDERS:
        raise ValueError('Expected two OC rotation orders')
    name=f'XL_OC_双段投影_{projection}_{texture}'
    rev=f'xl-marble-pair-1-{projection}-{texture}'
    for g in bpy.data.node_groups:
        if not g.library and g.bl_idname=='ShaderNodeTree' and g.name.split('.')[0]==name and g.get('xl_oc_revision')==rev:
            return g,False
    g=bpy.data.node_groups.new(name,'ShaderNodeTree')
    try:
        g['xl_oc_revision']=rev
        def socket(label,desc,io='INPUT'):
            s=g.interface.new_socket(name=label,in_out=io,socket_type='NodeSocketVector')
            s.description=desc
            return s
        socket('投影源','接物体或世界投影源。不要预先做大理石转轴。')
        for label,order in [('投影',projection),('纹理',texture)]:
            socket(label+'缩放','OC 三轴尺度，使用非零值。').default_value=(1,1,1)
            socket(label+'旋转',f'OC {order} 顺序，脚本赋值使用弧度。').subtype='EULER'
            socket(label+'平移','OC 三轴原始平移。')
        socket('坐标','直连大理石外接坐标。','OUTPUT')
        def node(typ,x,y,label):
            a=g.nodes.new(typ);a.location=(x,y);a.label=label;return a
        link=g.links.new
        v=None
        for j,(label,order) in enumerate([('投影',projection),('纹理',texture)]):
            x=-2450+j*1230
            src=node('NodeGroupInput',x,-230,label+'参数')
            start=1+3*j
            for i,p in enumerate(src.outputs):
                if not (start<=i<start+3 or (not j and i==0)):p.hide=True
            sub=node('ShaderNodeVectorMath',x+200,50,label+'减平移');sub.operation='SUBTRACT'
            link(src.outputs[0] if j==0 else v,sub.inputs[0]);link(src.outputs[start+2],sub.inputs[1])
            ang=node('ShaderNodeSeparateXYZ',x+200,-270,label+'旋转分量')
            link(src.outputs[start+1],ang.inputs[0]);v=sub.outputs[0]
            for i,axis in enumerate(order):
                rot=node('ShaderNodeVectorRotate',x+395+205*i,50,label+'逆旋转 '+axis)
                rot.rotation_type=axis+'_AXIS';rot.invert=True
                link(v,rot.inputs['Vector']);link(ang.outputs[axis],rot.inputs['Angle']);v=rot.outputs[0]
            div=node('ShaderNodeVectorMath',x+1010,50,label+'按轴逆缩放');div.operation='DIVIDE'
            link(v,div.inputs[0]);link(src.outputs[start],div.inputs[1]);v=div.outputs[0]
        sep=node('ShaderNodeSeparateXYZ',35,50,'拆分 OC 坐标');link(v,sep.inputs[0])
        neg=node('ShaderNodeMath',245,-145,'Z 取反');neg.operation='MULTIPLY';neg.inputs[1].default_value=-1
        link(sep.outputs[2],neg.inputs[0])
        xyz=node('ShaderNodeCombineXYZ',460,50,'转为 X、−Z、Y')
        for i,p in enumerate((sep.outputs[0],neg.outputs[0],sep.outputs[1])):link(p,xyz.inputs[i])
        link(xyz.outputs[0],node('NodeGroupOutput',680,50,'大理石坐标').inputs[0])
        return g,True
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

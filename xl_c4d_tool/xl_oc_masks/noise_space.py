import bpy
NAME='XL_OC_噪波坐标'
REV='xl-noise-space-1'

def build():
    for g in bpy.data.node_groups:
        if g.library is None and g.bl_idname=='ShaderNodeTree' and g.name.split('.')[0]==NAME and g.get('xl_oc_revision')==REV:
            return g,False
    g=bpy.data.node_groups.new(NAME,'ShaderNodeTree')
    g.description='将 OC 三轴尺度与偏移转换为 Blender 世界坐标。接入噪波向量并启用外部向量。'
    for name,value in [('三轴尺度',(1.,1.,1.)),('三轴偏移',(0.,0.,0.))]:
        x=g.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketVector')
        x.default_value=value
        x.description='OC 轴序 X、Y、Z 对应 Blender X、Z、−Y。尺度为零时该轴输出零。'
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
    link(pos.outputs['Position'],sub.inputs[0]);link(convert(1,-300),sub.inputs[1])
    link(sub.outputs[0],div.inputs[0]);link(convert(0,0),div.inputs[1]);link(div.outputs[0],o.inputs[0])
    g['xl_oc_revision']=REV
    return g,True

"""Create a self-contained Cycles instance-attribute group in a shader tree."""
import bpy

def add_reader(tree, value_name, valid_name, kind='COLOR'):
    if not value_name or valid_name == '' or value_name == valid_name:
        raise ValueError('需要不同的属性名和有效标记名')
    if kind not in ('COLOR', 'FLOAT'):
        raise ValueError('类型应为 COLOR 或 FLOAT')
    g = bpy.data.node_groups.new('XL_自定义实例属性_' + kind, 'ShaderNodeTree')
    def port(name, direction, typ, default=None):
        s = g.interface.new_socket(name=name, in_out=direction, socket_type=typ)
        if default is not None: s.default_value = default
    if valid_name is not None: port('自动检测','INPUT','NodeSocketFloat',1)
    port('手动使用属性','INPUT','NodeSocketFloat',1)
    port('回退颜色','INPUT','NodeSocketColor',(0.8,0.3,0.1,1))
    port('回退数值','INPUT','NodeSocketFloat',.6)
    port('回退透明度','INPUT','NodeSocketFloat',1)
    port('颜色','OUTPUT','NodeSocketColor')
    port('数值','OUTPUT','NodeSocketFloat')
    port('透明度','OUTPUT','NodeSocketFloat')
    n=g.nodes; l=g.links
    i=n.new('NodeGroupInput');i.location=(-700,220)
    o=n.new('NodeGroupOutput');o.location=(350,180)
    v=n.new('ShaderNodeAttribute');v.attribute_type='INSTANCER';v.attribute_name=value_name;v.label='读取 '+value_name;v.location=(-700,-180)
    weight=i.outputs['手动使用属性']
    if valid_name is not None:
        flag=n.new('ShaderNodeAttribute');flag.attribute_type='INSTANCER';flag.attribute_name=valid_name;flag.label='读取有效标记 '+valid_name;flag.location=(-700,-450)
        selector=n.new('ShaderNodeMixRGB');selector.label='自动标记 / 手动选择';selector.location=(-400,100)
        l.new(i.outputs['自动检测'],selector.inputs[0]);l.new(i.outputs['手动使用属性'],selector.inputs[1]);l.new(flag.outputs['Fac'],selector.inputs[2])
        weight=selector.outputs[0]
    for row,(label,fallback,source,target) in enumerate((('颜色','回退颜色','Color','颜色'),('数值','回退数值','Fac','数值'),('透明度','回退透明度','Alpha','透明度'))):
        m=n.new('ShaderNodeMixRGB');m.label=label+'回退';m.location=(-80,300-row*220)
        l.new(weight,m.inputs[0]);l.new(i.outputs[fallback],m.inputs[1]);l.new(v.outputs[source],m.inputs[2]);l.new(m.outputs[0],o.inputs[target])
    g['xl_custom_attribute']=value_name;g['xl_custom_valid']=valid_name or '';g['xl_custom_kind']=kind
    node=tree.nodes.new('ShaderNodeGroup');node.node_tree=g
    return node

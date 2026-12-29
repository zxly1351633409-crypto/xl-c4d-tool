"""Explicit optional OC object-space source. Never mutates the supplied meshes."""
import bpy

NAME='XL_OC_形变双空间投影源'
REV='xl-marble-rest-spaces-1'

def source_index(objects, depsgraph, use_rest, world=False):
    """Validate every mesh sharing a mapping before selecting one output."""
    if not use_rest:
        return 2 if world else 0
    choices=set()
    for obj in objects:
        if obj.type!='MESH':
            raise ValueError('Only evaluated mesh objects are supported')
        mesh=obj.evaluated_get(depsgraph).data
        a=mesh.attributes.get('rest_position')
        if a is not None and (a.domain!='POINT' or a.data_type!='FLOAT_VECTOR'):
            raise ValueError('Expected point-domain vector rest_position')
        choices.add(int(a is not None))
    if len(choices)!=1:
        raise ValueError('Supply a nonempty selection with consistent rest_position availability')
    return choices.pop() + (2 if world else 0)

def build():
    for g in bpy.data.node_groups:
        if not g.library and g.bl_idname=='ShaderNodeTree' and g.get('xl_oc_revision')==REV and g.name.split('.')[0]==NAME:
            return g,False
    g=bpy.data.node_groups.new(NAME,'ShaderNodeTree')
    try:
        g['xl_oc_revision']=REV
        out=g.nodes.new('NodeGroupOutput');out.location=(540,140)
        for i,(name,doc,kind,port) in enumerate([
                ('当前物体位置','默认。未启用静止属性或属性缺失时使用。','ShaderNodeTexCoord','Object'),
                ('静止位置','仅在网格具有 rest_position 点向量时接入。','ShaderNodeAttribute','Vector')]):
            g.interface.new_socket(name=name,in_out='OUTPUT',socket_type='NodeSocketVector').description=doc
            n=g.nodes.new(kind);n.location=(-530,220-i*410);n.label=name
            if i:n.attribute_name='rest_position'
            g.links.new(n.outputs[port],out.inputs[i])
        def node(typ,x,y,label):
            n=g.nodes.new(typ);n.location=(x,y);n.label=label;return n
        position=node('ShaderNodeNewGeometry',-530,-490,'当前世界位置')
        rest=node('ShaderNodeVectorTransform',-240,-250,'静止点转世界位置')
        rest.vector_type='POINT';rest.convert_from='OBJECT';rest.convert_to='WORLD'
        g.links.new(out.inputs[1].links[0].from_socket,rest.inputs[0])
        for i,(name,src) in enumerate([('当前世界位置',position.outputs['Position']),('静止世界位置',rest.outputs[0])]):
            g.interface.new_socket(name=name,in_out='OUTPUT',socket_type='NodeSocketVector').description='已转换为 OC 世界轴向。静止输出需有效 rest_position。'
            rot=node('ShaderNodeVectorRotate',100,-560+i*410,'转换世界轴向')
            rot.rotation_type='X_AXIS';rot.inputs['Angle'].default_value=-1.5707963267948966
            g.links.new(src,rot.inputs[0]);g.links.new(rot.outputs[0],out.inputs[2+i])
        return g,True
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

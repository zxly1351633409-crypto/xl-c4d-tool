import bpy
from pathlib import Path

REV='xl-marble-diffuse-zero-1'
NAME='XL_OC_大理石直连漫反射'

def build():
    for g in bpy.data.node_groups:
        if g.library is None and g.bl_idname=='ShaderNodeTree' and g.name.split('.')[0]==NAME and g.get('xl_oc_revision')==REV:
            return g,False
    path=Path(__file__).with_name('XL_Marble.blend')
    with bpy.data.libraries.load(str(path),link=False) as (a,b):
        b.node_groups=['XL_OC_大理石']
    g=b.node_groups[0]
    try:
        if not g or g.get('xl_oc_revision')!='xl-marble-1': raise RuntimeError('大理石库与预期版本不符')
        g.name=NAME
        g.asset_clear()
        g.use_fake_user=False
        g['xl_oc_revision']=REV
        port=g.interface.new_socket(name='直连漫反射',in_out='OUTPUT',socket_type='NodeSocketFloat')
        port.description='仅用于直接连接漫反射颜色。八度为0时输出黑色。需要反相、渐变或其他处理请用原大理石输出。'
        out=next(n for n in g.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        raw=out.inputs['大理石'].links[0].from_socket
        x,y=out.location
        y=min(n.location.y-n.height for n in g.nodes)-350
        inp=g.nodes.new('NodeGroupInput')
        inp.location=(x-620,y)
        for s in inp.outputs:
            if s.name!='八度':s.hide=True
        gate=g.nodes.new('ShaderNodeMath')
        gate.operation='GREATER_THAN'
        gate.inputs[1].default_value=0
        gate.label='正八度通过'
        gate.location=(x-420,y)
        mul=g.nodes.new('ShaderNodeMath')
        mul.operation='MULTIPLY'
        mul.location=(x-210,y)
        mul.label='直连漫反射'
        for a,b in [(inp.outputs['八度'],gate.inputs[0]),(gate.outputs[0],mul.inputs[1]),(raw,mul.inputs[0]),(mul.outputs[0],out.inputs[port.name])]:
            g.links.new(a,b)
        assert all(l.is_valid for l in g.links)
        return g,True
    except Exception:
        if g is not None and g.users==0:bpy.data.node_groups.remove(g)
        raise


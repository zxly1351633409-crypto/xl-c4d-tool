import bpy
from pathlib import Path

NAME = 'XL_OC_曲率_单距接触'
REV = 'xl-optional-single-contact-1'

def _connect(t):
 src=t.nodes['Mix.012'];gate=t.nodes['Math.062'];power=t.nodes['Math.059']
 assert {src.inputs[i].links[0].from_node.inside for i in (2,3)}=={True,False}
 assert all(src.inputs[i].links[0].from_node.inputs['Distance'].links[0].from_node.inputs[1].default_value==1 for i in (2,3))
 t.interface.new_socket(name='单距接触',in_out='OUTPUT',socket_type='NodeSocketFloat')
 n=t.nodes.new('ShaderNodeMath');n.operation='POWER';n.label='单距接触强度'
 t.links.new(src.outputs[0],n.inputs[0]);t.links.new(power.outputs[0],n.inputs[1])
 m=t.nodes.new('ShaderNodeMix');m.data_type='FLOAT';m.inputs[2].default_value=1;m.label='无半径时无遮挡'
 t.links.new(gate.outputs[0],m.inputs[0]);t.links.new(n.outputs[0],m.inputs[3])
 dest=next(x for x in t.nodes if x.type=='GROUP_OUTPUT' and x.is_active_output)
 t.links.new(m.outputs[0],dest.inputs['单距接触'])
 for i,v in enumerate([n,m]):v.location=(dest.location.x-480+i*220,min(x.location.y-x.height for x in t.nodes if x not in (n,m))-180)

def build():
    for t in bpy.data.node_groups:
        if t.library is None and t.bl_idname=='ShaderNodeTree' and t.name.split('.')[0]==NAME and t.get('xl_oc_revision')==REV:
            return t,False
    path=Path(__file__).with_name('XL_OC_Assets.blend')
    with bpy.data.libraries.load(str(path),link=False) as (src,dst):
        if 'XL_OC_曲率' not in src.node_groups:
            raise RuntimeError('曲率库缺失')
        dst.node_groups=['XL_OC_曲率']
    t=dst.node_groups[0]
    if t is None:raise RuntimeError('未加载曲率库')
    t.asset_clear()
    t.use_fake_user=False
    try:
        if t.get('xl_oc_revision')!='oc2027.1-r5':
            raise RuntimeError('曲率库与预期版本不符')
        t.name=NAME
        _connect(t)
        t['xl_oc_revision']=REV
        if not all(l.is_valid for l in t.links):raise RuntimeError('新增曲率输出连线无效')
        return t,True
    except Exception:
        if not t.users:bpy.data.node_groups.remove(t)
        raise

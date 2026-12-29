from .motion_check import intact, stamp
import bpy

def build(noise,space):
    rev='xl-box-edge-time-16' if noise.get('xl_oc_revision')=='xl-box-time-14' else 'xl-noise-2d4d-edge-3'
    for g in bpy.data.node_groups:
        if g.library is None and g.get('xl_oc_revision')==rev and {n.node_tree for n in g.nodes if n.type=='GROUP'}=={noise,space} and intact(g):
            return g,False
    g=bpy.data.node_groups.new('XL_OC_噪波三轴边界','ShaderNodeTree')
    try:
        def node(typ,x,y):
            n=g.nodes.new(typ);n.location=(x,y);return n
        i=node('NodeGroupInput',-1600,0);o=node('NodeGroupOutput',1250,0);link=g.links.new
        source=node('ShaderNodeGroup',-1200,500);source.node_tree=space
        tex=node('ShaderNodeGroup',-800,500);tex.node_tree=noise;tex.width=245
        for tree,start,end in [(space,0,2),(noise,2,None),(space,2,None)]:
            for a in [x for x in tree.interface.items_tree if x.item_type=='SOCKET' and x.in_out=='INPUT'][start:end]:
                b=g.interface.new_socket(name=a.name,in_out='INPUT',socket_type=a.socket_type)
                for prop in ('min_value','max_value','default_value','description'):
                    if not (a.socket_type=='NodeSocketMenu' and prop=='default_value') and hasattr(a,prop):setattr(b,prop,getattr(a,prop))
                link(i.outputs[a.name],(source if tree==space else tex).inputs[a.name])
        g.interface.items_tree['OC旋转顺序'].default_value='YXZ'
        link(source.outputs[0],tex.inputs[0]);tex.inputs[1].default_value=True
        parts=node('ShaderNodeSeparateXYZ',-1360,-600);link(i.outputs[0],parts.inputs[0])
        def op(kind,x,y,*args):
            n=node('ShaderNodeMath',x,y);n.operation=kind
            for a,b in zip(args,n.inputs):
                if isinstance(a,(float,int)):b.default_value=a
                else:link(a,b)
            return n.outputs[0]
        xs=[op('ABSOLUTE',-1140,-600-j*205,p) for j,p in enumerate(parts.outputs)]
        low=op('MINIMUM',-700,-680,op('MINIMUM',-920,-600,*xs[:2]),xs[2])
        tiny=op('SUBTRACT',-280,-680,1,op('GREATER_THAN',-490,-680,low,5e-7))
        box=op('COMPARE',-490,-970,i.outputs['噪波类型'],0,.1)
        dents=op('COMPARE',-490,-1200,i.outputs['噪波类型'],2,.1)
        active=op('MULTIPLY',180,-700,tiny,op('ADD',-270,-970,box,dents))
        folded=op('MULTIPLY',-50,-1210,dents,i.outputs['绝对值'])
        power=op('MULTIPLY',180,-1120,folded,i.outputs['强度'])
        clamp=op('ADD',410,-1120,power,0);clamp.node.use_clamp=True
        for j,v in enumerate((clamp,power)):
            g.interface.new_socket(name=tex.outputs[j].name,in_out='OUTPUT',socket_type='NodeSocketFloat')
            m=node('ShaderNodeMix',850,350-j*390);m.data_type='FLOAT';link(active,m.inputs[0]);link(tex.outputs[j],m.inputs[2]);link(v,m.inputs[3]);link(m.outputs[0],o.inputs[j])
        g.description='方格和凹痕，任一轴尺度绝对值不超过 5e-7 时使用近零输出，二维和四维均适用。'
        g['xl_oc_revision']=rev
    except Exception:
        if not g.users:bpy.data.node_groups.remove(g)
        raise
    stamp(g)
    return g,True

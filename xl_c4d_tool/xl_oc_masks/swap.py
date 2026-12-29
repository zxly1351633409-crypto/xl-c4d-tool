"""Native optional swap of tangent offset only, without reversing hemisphere."""
def build(g):
 t=g.copy();t.name='曲率 · 切面换侧';t.use_fake_user=False
 rays=[r for r in t.nodes if r.bl_idname=='ShaderNodeRaycast']
 assert len(rays)==24
 starts=[r.inputs['Position'].links[0].from_node for r in rays]
 tangent=[z for z in starts if z.type=='MIX']
 assert len(tangent)==8,[(n.name,n.type) for n in starts]
 origins={n.inputs[5].links[0].from_node for n in tangent}
 assert len(origins)==1
 start=origins.pop();assert start.operation=='ADD'
 scale=start.inputs[1].links[0].from_node;assert scale.operation=='SCALE'
 bias=scale.inputs[3].links[0].from_socket
 uses=[l.to_socket for l in t.links if l.from_node.type=='GROUP_INPUT' and l.from_socket.name=='反转法线']
 assert uses
 opt=t.interface.new_socket(name='仅切面换侧',in_out='INPUT',socket_type='NodeSocketBool')
 opt.default_value=False;opt.description='反转法线时，仅让切向探测从另一侧出发，保留原半球。'
 l=t.links.new;inp=t.nodes.new('NodeGroupInput');inp.location=(-3600,-42500)
 def op(kind,a,b,i):
  m=t.nodes.new('ShaderNodeMath');m.operation=kind;m.location=(-3250+230*(i%3),-42500-320*(i//3))
  for k,v in enumerate([a,b]):
   if isinstance(v,float):m.inputs[k].default_value=v
   else:l(v,m.inputs[k])
  return m.outputs[0]
 rev=inp.outputs['反转法线'];flip=op('MULTIPLY',rev,inp.outputs[opt.name],0)
 remain=op('SUBTRACT',rev,flip,1)
 for dst in uses:l(remain,dst)
 l(op('MULTIPLY',bias,op('SUBTRACT',1.,op('MULTIPLY',2.,flip,3),4),5),scale.inputs[3])
 return t

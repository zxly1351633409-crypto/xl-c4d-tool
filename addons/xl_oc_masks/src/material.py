"""Sample material coverage at individual camera hits. Preserve the original camera mask."""
def add(t,strength):
 out=next(n for n in t.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
 f=out.inputs['污渍'].links[0].from_socket
 socket=t.interface.new_socket(name='颗粒混色',in_out='OUTPUT',socket_type='NodeSocketFloat')
 socket.description='按污渍遮罩逐次采样两层材质的覆盖率。只用于混色，平滑遮罩仍使用污渍口。'
 def op(k,x,y,z=None,clamp=False):
  n=t.nodes.new('ShaderNodeMath');n.operation=k;n.label='微粒 · 材质覆盖率';n.use_clamp=clamp
  for v,s in zip((x,y,z),n.inputs):
   if v is None:continue
   if isinstance(v,(float,int)):s.default_value=v
   else:t.links.new(v,s)
  return n.outputs[0]
 src=t.nodes.new('ShaderNodeTexCoord');src.label='着色采样点 · 物体空间'
 cut=t.nodes.new('ShaderNodeTexWhiteNoise');cut.noise_dimensions='3D';cut.label='微粒 · 采样阈值'
 t.links.new(src.outputs['Object'],cut.inputs['Vector'])
 # Apply coverage at the initial material evaluation only, not at later bounces.
 path=next(n for n in t.nodes if n.type=='LIGHT_PATH' and n.label=='漫反射回弹')
 first=path.outputs['Is Camera Ray']
 gate=op('MULTIPLY_ADD',f,8.,-1.60,True)
 weight=op('MULTIPLY',first,gate)

 # A soft shoulder in the reflected surface term, with exact end points.
 shoulder=op('SUBTRACT',f,.30,clamp=True)
 tail=op('MULTIPLY',op('MULTIPLY',f,f),op('SUBTRACT',1.,f))
 fold=op('MULTIPLY',op('MULTIPLY',tail,shoulder),first)
 # Reduce the shoulder on convex fine fibres and open interiors.
 edge=next(n for n in t.nodes if n.label=='棱面响应').outputs[0]
 cavity=next(n for n in t.nodes if n.label=='内侧 · 自身 · 中'and n.type=='AMBIENT_OCCLUSION').outputs['AO']
 closed=op('MULTIPLY_ADD',cavity,-2.,1.4,True)
 face=op('MULTIPLY_ADD',edge,-1.7,1.12,True)
 level=op('MULTIPLY_ADD',op('MULTIPLY',closed,face),-.57,-.11)
 # Tight convex strands keep contrast. A broad interior wall requires a softer transition.
 p=next(n for n in t.nodes if n.label=='表面凹凸').outputs['Pointiness']
 shell=next(n for n in t.nodes if n.label=='内侧 · 全场 · 中' and n.type=='AMBIENT_OCCLUSION').outputs['AO']
 micro=next(n for n in t.nodes if n.label=='微结构厚度').outputs[0]
 convex=op('MULTIPLY_ADD',p,70.,-37.80,True)
 thin=op('MULTIPLY',convex,op('MULTIPLY_ADD',cavity,-7.,1.54,True))
 wall=op('MULTIPLY',op('MULTIPLY_ADD',cavity,-6.,2.22,True),op('SUBTRACT',1.,thin))
 visibility=op('MINIMUM',.06,op('MAXIMUM',-.11,op('SUBTRACT',.12,shell)))
 d=op('MULTIPLY_ADD',f,.23,-.1081)
 d=op('MULTIPLY_ADD',op('SUBTRACT',micro,.055),.30,d)
 transition=op('MULTIPLY_ADD',thin,d,op('MULTIPLY',wall,visibility))
 # The substrate shows through on broad outward-facing ridges.
 # Fade the adjustment out at thin strands and in deep mask values.
 near=next(n for n in t.nodes if n.label=='内侧 · 全场 · 近' and n.type=='AMBIENT_OCCLUSION').outputs['AO']
 raised=op('MULTIPLY_ADD',p,150.,-77.10,True)
 broad=op('MULTIPLY_ADD',p,-82.,44.444,True)
 smooth=op('MULTIPLY_ADD',edge,-2.,1.26,True)
 open_wall=op('MULTIPLY_ADD',near,-3.,2.04,True)
 closed_wall=op('MULTIPLY_ADD',near,5.,-3.60,True)
 rim=op('MULTIPLY',op('MULTIPLY',broad,raised),open_wall)
 rim=op('MULTIPLY_ADD',closed_wall,-.45,rim)
 amount=op('MULTIPLY',op('MULTIPLY_ADD',f,4.,-1.68,True),op('SUBTRACT',1.,thin))
 lift=op('MULTIPLY',op('MULTIPLY',rim,smooth),amount)
 transition=op('MULTIPLY_ADD',lift,.25,transition)
 extent=op('MULTIPLY',f,op('SUBTRACT',1.,f))
 correction=op('MULTIPLY',transition,op('MULTIPLY',extent,weight))
 extra=op('MULTIPLY',thin,op('SUBTRACT',first,weight))
 strength=op('MULTIPLY',op('MULTIPLY_ADD',extra,.80,weight),strength)
 f=op('ADD',correction,op('MULTIPLY_ADD',fold,level,f),clamp=True)
 # Fade the remaining substrate contribution in sheltered recesses.
 recess=op('MULTIPLY_ADD',f,-7.0,1.96,True)
 solid=op('MULTIPLY',first,op('SUBTRACT',1.,thin))
 f=op('MULTIPLY_ADD',op('MULTIPLY',op('MULTIPLY',solid,recess),f),-.061,f)
 chosen=op('LESS_THAN',cut.outputs['Value'],f)
 delta=op('SUBTRACT',chosen,f)
 result=op('MULTIPLY_ADD',delta,strength,f,True)
 t.links.new(result,out.inputs[socket.name])
 return socket.name


def apply(tree):
    t = tree
    amp = .62
    o=next(n for n in t.nodes if n.type=='GROUP_OUTPUT'and n.is_active_output)
    a,c=[o.inputs[k].links[0].from_socket for k in ('污渍','白色积灰')]
    assert a.node.operation=='SUBTRACT' and a.node.inputs[1].links[0].from_socket==c
    level=float(amp);assert 0<=level<=1
    def op(s,x,y,z=None):
     q=t.nodes.new('ShaderNodeMath');q.operation=s;q.label='间接光 · 接触过渡'
     for port,value in zip(q.inputs,[x,y,z]):
      if value is None:continue
      if isinstance(value,(float,int)):port.default_value=value
      else:t.links.new(value,port)
     return q.outputs[0]
    light=t.nodes.new('ShaderNodeLightPath');light.label='漫反射回弹'
    bounce=op('MULTIPLY',light.outputs['Is Diffuse Ray'],level)
    correction=op('MULTIPLY',a,c)
    new=op('MULTIPLY_ADD',bounce,correction,c)
    t.links.new(new,o.inputs['白色积灰'])
    t.links.new(op('SUBTRACT',1.,new),o.inputs['污渍'])
    add(t,.43)
    t['xl_oc_variant'] = 'Q'
    t['xl_oc_patch'] = 'diffuse-contact'

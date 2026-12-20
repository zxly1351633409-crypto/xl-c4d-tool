"""Native Cycles ray queries for front hemisphere occlusion by different objects."""
import math
def ray_sample(Graph,layout,steps=3):
 h=Graph('穿过自身 · 射线','沿同一射线穿过自身表面，记录遇到的第一处其他物体')
 for s in ['起点','方向']:h.port(s,(0.,0.,0.),-1.e8,1.e8)
 h.port('距离',1.,0.,1.e6)
 pos,ray,limit=h.inputs('起点','方向','距离')
 m=h.m;v=h.v
 def mul(x,y,z):return m('MULTIPLY',x,y,z)
 step=m('MAXIMUM',mul(limit,.00003,'相对偏移'),.000003,'表面偏移')
 delta=v('SCALE',ray,step,'离开表面')
 loc=pos;active=1;total=0;cost=0;first=0
 for i in range(steps):
  node=h.node('ShaderNodeRaycast','第 %d 次命中'%(i+1))
  h.feed(loc,node.inputs['Position']);h.feed(ray,node.inputs['Direction'])
  h.feed(m('MAXIMUM',m('SUBTRACT',limit,total,'可追踪长度'),.000001,'有效范围') if i else limit,node.inputs['Length'])
  hit,own,depth,point=list(node.outputs)[:4]
  passed=mul(active,hit,'有效碰撞') if i else hit
  other=mul(passed,m('SUBTRACT',1,own,'排除当前物体'),'外部命中')
  reach=m('ADD',total,depth,'到表面距离') if i else depth
  val=mul(other,m('SUBTRACT',1,m('DIVIDE',reach,limit,'相对距离'),'剩余距离',True),'有效距离')
  if i:cost=m('ADD',cost,val,'外物响应')
  else:cost=val
  if i+1<steps:
   active=mul(passed,own,'穿透本体')
   total=m('ADD',reach,step,'下段起点')
   loc=v('ADD',point,delta,'越过表面')
 h.out('余距',cost,'0 为未命中，否则为一减归一化距离')
 layout(h.t);h.t.use_fake_user=False;h.t['xl_dirt_ray']=True;h.t.name='细节 · 外部遮挡射线'
 return h.t
def other_field(g,Graph,n,tx,ty,distance,count=16):
 from polish import layout
 h=ray_sample(Graph,layout)
 m=g.m;v=g.v
 def mul(x,y,label):return m('MULTIPLY',x,y,label)
 def add(x,y,label):return m('ADD',x,y,label)
 def scale(x,y):return v('SCALE',x,y,'方向分量')
 def plus(x,y):return v('ADD',x,y,'合成方向')
 pos=n.node.outputs['Position'];gn=n.node.outputs['True Normal']
 start=plus(pos,scale(gn,m('MAXIMUM',mul(distance,.00003,'光线偏移'),.000003,'最小偏移')))
 wn=g.node('ShaderNodeTexWhiteNoise','分层角度抖动');wn.noise_dimensions='3D'
 g.feed(pos,wn.inputs['Vector'])
 a=mul(wn.outputs[0],math.tau,'随机旋转')
 sin=m('SINE',a,lab='转角正弦');cos=m('COSINE',a,lab='转角余弦')
 xx=plus(scale(tx,cos),scale(ty,sin));yy=v('CROSS_PRODUCT',n,xx,'正交旋转轴')
 bins=[[]for _ in range(4)]
 for i in range(count):
  k=(i+.5)/count;b=2.3999632297*i
  axis=plus(plus(scale(xx,math.sqrt(k)*math.cos(b)),scale(yy,math.sqrt(k)*math.sin(b))),scale(n,math.sqrt(1-k)))
  r=g.node('ShaderNodeGroup','外部射线 '+str(i+1));r.node_tree=h
  for p,s in zip([start,axis,distance],r.inputs):g.feed(p,s)
  for ix,d in enumerate((.05,.16,.32,1.)):
   bins[ix].append(m('MULTIPLY',m('SUBTRACT',r.outputs[0],1.-d,'距离范围'),7.75/d,'分层遮挡',True))
 def collect(w):
  while len(w)>1:w=[add(w[i],w[i+1],'射线合计') if i+1<len(w)else w[i]for i in range(0,len(w),2)]
  return mul(w[0],1./count,'半球平均')
 return [collect(w)for w in bins]

"""Cycles native 5.2 material masks. All math stays editable in the tree."""
import bpy,math
class Graph:
 def __init__(self,name,desc):
  self.t=t=bpy.data.node_groups.new('XL_OC_'+name,'ShaderNodeTree')
  t.description=desc;t.color_tag='CONVERTER';t.use_fake_user=True
  self.o=self.node('NodeGroupOutput','输出')
 def node(self,typ,label):
  n=self.t.nodes.new(typ);n.label=label;n.width=175;n.select=False;return n
 def port(self,name,d=0.,lo=0,hi=1,tip='',typ=None):
  typ=typ or ('Vector' if isinstance(d,tuple) else 'Bool' if isinstance(d,bool) else 'Float')
  p=self.t.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocket'+typ)
  if typ!='Bool':p.min_value=lo;p.max_value=hi
  p.default_value=d;p.description=tip
  return self
 def inputs(self,*names):
  n=self.node("NodeGroupInput"," · ".join(names))
  for s in n.outputs:s.hide=s.name not in names
  return [n.outputs[q] for q in names]
 def feed(self,v,s):
  if isinstance(v,bpy.types.NodeSocket):self.t.links.new(v,s)
  else:s.default_value=v
 def out(self,name,v,desc):
  self.t.interface.new_socket(name=name,in_out="OUTPUT",socket_type="NodeSocketFloat").description=desc
  self.feed(v,self.o.inputs[name])
 def m(self,op,x,y=None,lab='',cap=False):
  n=self.node("ShaderNodeMath",lab or op);n.operation=op;n.use_clamp=cap
  self.feed(x,n.inputs[0])
  if y!=None:self.feed(y,n.inputs[1])
  return n.outputs[0]
 def v(self,op,x,y=None,lab=''):
  n=self.node("ShaderNodeVectorMath",lab or op);n.operation=op
  self.feed(x,n.inputs[0])
  if y!=None:self.feed(y,n.inputs[3 if op=='SCALE' else 1])
  return n.outputs[1 if op in ('LENGTH','DOT_PRODUCT') else 0]
 def mix(self,f,a,b,label,vector=False):
  n=self.node("ShaderNodeMix",label);n.data_type='VECTOR' if vector else 'FLOAT'
  i=4 if vector else 2
  self.feed(f,n.inputs[0]);self.feed(a,n.inputs[i]);self.feed(b,n.inputs[i+1])
  return n.outputs[int(vector)]
 def choose(self,f,a,b,c,lab,vector=False):
  m=self.m
  return self.mix(m('GREATER_THAN',f,1.5,'第三档'),self.mix(m('GREATER_THAN',f,.5,'第二档'),a,b,lab+' ①②',vector),c,lab+' ③',vector)
 def unit(self,x,default,lab):
  return self.mix(self.m('GREATER_THAN',self.v('LENGTH',x,lab='向量长度'),.000001,'有效方向'),default,self.v('NORMALIZE',x,lab='单位化'),lab,True)
def fall():
 g=Graph('衰减','按视线或世界方向求夹角，再做偏斜和端点映射。凹凸法线需从外部接入。')
 g.port('模式',0,0,2,'0 视角   1 方向 90°   2 方向 180°','Int')
 g.port('应用凹凸法线',True,tip='接入法线时使用它。关闭时使用表面着色法线。')
 g.port('最小值',0.,tip='法线与参考方向平行时的结果。与最大值互换可反相。')
 g.port('最大值',1.,tip='达到模式的最大角度时输出的值。')
 g.port('衰减偏斜',6.,.1,15.,'1 按角度线性。小于 1 扩展亮部，大于 1 收窄亮部。')
 g.port('衰减方向',(0.,1.,0.),-1,1,'与 OC 一致，默认 Y 向上，+Z 朝 Blender 的 −Y。仅方向模式使用。')
 g.port('法线',(0.,0.,0.),-1,1,'可接凹凸或法线贴图节点。留空自动使用表面法线。')
 g.port('使用 Blender 坐标',False,tip='默认按 OC 方向输入。接入 Blender 世界空间向量时打开，此时 Z 向上。')
 m=g.m;v=g.v;geo=g.node('ShaderNodeNewGeometry','表面法线和视线')
 base=geo.outputs['Normal'];enabled,ext=g.inputs('应用凹凸法线','法线')
 norm=g.mix(enabled,base,g.unit(ext,base,'零长度回退'),'选择法线',True)
 mode,direction=g.inputs('模式','衰减方向')
 directed=m('GREATER_THAN',mode,.5,'使用指定方向')
 raw=g.unit(direction,(0,1,0),'零长度回退')
 xyz=g.node('ShaderNodeSeparateXYZ','OC 参考方向');g.feed(raw,xyz.inputs[0])
 remap=g.node('ShaderNodeCombineXYZ','OC 的 Y 轴向上')
 g.feed(xyz.outputs[0],remap.inputs[0]);g.feed(m('MULTIPLY',xyz.outputs[2],-1,'Z 映射到负 Y'),remap.inputs[1]);g.feed(xyz.outputs[1],remap.inputs[2])
 native,=g.inputs('使用 Blender 坐标')
 world=g.mix(native,remap.outputs[0],raw,'输入坐标系',True)
 vec=g.mix(directed,v('NORMALIZE',geo.outputs['Incoming'],lab='指向观察点'),world,'视线或参考轴',True)
 cosine=v('DOT_PRODUCT',norm,vec,'夹角余弦')
 angle=m('ARCCOSINE',m('MINIMUM',m('MAXIMUM',cosine,-1,'下限'),1,'上限'),lab='法线夹角')
 extent=g.mix(m('GREATER_THAN',mode,1.5,'全角模式'),math.pi/2,math.pi,'90° 或 180°')
 u=m('DIVIDE',angle,extent,'角度归一化',True)
 skew,=g.inputs('衰减偏斜');a,b=g.inputs('最小值','最大值')
 steep=m('POWER',u,skew,'高偏斜')
 reverse=m('POWER',m('SUBTRACT',1,u,'距终点'),m('DIVIDE',1,skew,'低偏斜倒数'),'反向曲线')
 curve=g.mix(m('LESS_THAN',skew,1.,'低于单位偏斜'),steep,m('SUBTRACT',1,reverse,'低偏斜'),'OC 分段响应')
 result=g.mix(curve,a,b,'端点混合')
 g.out('衰减',result,'按偏斜系数和端点映射后的灰度')
 g.out('归一化角度',u,'偏斜之前，夹角除以当前角度上限')
 return g.t
def dirt():
 g=Graph('污渍','多距离遮蔽近似 OC Dirt。第一输出缝隙暗，第二输出缝隙亮。第三口是本机 OC 2027.1 的对照近似，建议容差 0.001。')
 g.port('强度',1.,.1,10.,'衰减曲线的强度。增大时接触区域变暗。')
 g.port('细节',0.,0,100,'强化小缝与细棱，建议 3 到 8。高值可能显出低模分面，0 保持常规遮挡。')
 g.port('半径',1.,.00001,100000.,'遮蔽的最大距离，场景单位。')
 g.port('半径贴图',1.,0,1,'与半径相乘。可接噪波来打散污渍边缘，黑色区域无污渍。')
 g.port('容差',.001,0,.3,'0 时无积灰。主口建议 0.001。第三口联动范围，实测 0.007 只取自身。')
 g.port('扩散',1.,0,1,'用遮蔽曲线近似采样锥收窄。1 使用原生余弦采样。')
 g.port('分布',1.,1,100,'以响应曲线近似边缘采样密度，1 保持原生 AO。')
 g.port('偏置',(0.,0.,1.),-1,1,'按表面朝向调制积灰。世界空间按 OC 的 Y 轴向上，零向量回退至原法线。')
 g.port('偏置空间',0,0,2,'0 法线空间（默认）   1 世界空间   2 物体空间','Int')
 g.port('包含对象',0,0,2,'0 全部，1 仅自身，2 仅其他（射线）。在容差 0.001 时，需完全排除邻件请把对象隔离度设为 1。','Int')
 g.port('反转法线',False,tip='混入内侧遮挡，突出凸缘和薄壁。本机 0.001 下取约三分之一内侧。')
 g.port('纹理调制',1.,0,1,'XL 扩展。可接噪波控制污渍强度，不影响作用距离。')
 m=g.m;v=g.v;n=g.node('ShaderNodeNewGeometry','表面几何').outputs['Normal']
 g.port('弱遮挡补偿',1.,0.,1.,'柔化积灰衰减，0 时减弱浅色积灰。')
 g.port('对象隔离度',.05,0.,1.,'选仅自身或仅其他时，0 采用 OC 2027.1 实测范围。1 按独立物体隔离。默认 0.05，保留少量手动范围差异。外侧用射线穿过两层自身表面。反转内侧保留差值估算。')
 separate,=g.inputs('对象隔离度')
 adjust,=g.inputs('弱遮挡补偿')
 rolloff=m('SUBTRACT',.92,m('MULTIPLY',adjust,.255,'弱遮挡幅度'),'遮挡响应')
 bias,space=g.inputs('偏置','偏置空间')
 # Construct an orthonormal basis, stable even at poles.
 nz=v('DOT_PRODUCT',n,(0,0,1),'法线 Z')
 axis=g.mix(m('GREATER_THAN',m('ABSOLUTE',nz,lab='绝对 Z'),.999,'切换参考轴'),(0,0,1),(0,1,0),'参考轴',True)
 tx=v('NORMALIZE',v('CROSS_PRODUCT',axis,n,'切线'),lab='单位切线')
 ty=v('CROSS_PRODUCT',n,tx,'副切线')
 xyz=g.node('ShaderNodeSeparateXYZ','法线空间分量');g.feed(bias,xyz.inputs[0])
 local=v('ADD',v('ADD',v('SCALE',tx,xyz.outputs[0],'沿切线'),v('SCALE',ty,xyz.outputs[1],'沿副切线'),'平面偏移'),v('SCALE',n,xyz.outputs[2],'沿法线'),'法线空间方向')
 obj=g.node('ShaderNodeVectorTransform','物体方向转世界');obj.vector_type='VECTOR';obj.convert_from='OBJECT';obj.convert_to='WORLD';g.feed(bias,obj.inputs[0])
 axes=g.node('ShaderNodeCombineXYZ','OC 世界方向')
 g.feed(xyz.outputs[0],axes.inputs[0]);g.feed(m('MULTIPLY',xyz.outputs[2],-1,'Z 轴向后'),axes.inputs[1]);g.feed(xyz.outputs[1],axes.inputs[2])
 vec=g.unit(g.choose(space,local,axes.outputs[0],obj.outputs[0],'偏置空间',True),n,'采样轴')
 rad,rmap=g.inputs('半径','半径贴图');radius=m('MULTIPLY',rad,rmap,'贴图半径')
 distance=m('MAXIMUM',radius,.000001,'避免零半径变为无限')
 rev,mode=g.inputs('反转法线','包含对象')
 det,tol=g.inputs('细节','容差')
 spread,dist=g.inputs('扩散','分布')
 power,texture=g.inputs('强度','纹理调制')
 def add(x,y,label):return m('ADD',x,y,label)
 def mul(x,y,label):return m('MULTIPLY',x,y,label)
 def inv(x,label):return m('SUBTRACT',1,x,label,True)
 def div(x,y,label):return m('DIVIDE',x,y,label)
 # Sample octants of the distance response separately. Nonlinear response per
 # radius prevents distant, broad surfaces from filling a narrow groove.
 lengths=[mul(distance,q,'采样距离 '+str(q)) if q!=1 else distance for q in (.05,.16,.32,1.)]
 def field(inside,only):
  out=[]
  for i in (range(1,4) if inside else range(4)):
   label=('内侧' if inside else '外侧')+' · '+('自身' if only else '全场')+' · '+('极近','近','中','远')[i]
   node=g.node('ShaderNodeAmbientOcclusion',label)
   node.samples=(76 if i==2 and only else 24) if inside else ((72 if i==2 else 32 if i==3 else 26) if not only else (32 if i==3 else 26));node.inside=inside;node.only_local=only
   g.feed(lengths[i],node.inputs['Distance']);g.feed(n,node.inputs['Normal'])
   out.append(inv(node.outputs['AO'],'采样遮挡'))
  return out
 outer,inner=field(False,False),field(True,False)
 own,own_in=field(False,True),field(True,True)
 from cross import other_field
 other=other_field(g,Graph,n,tx,ty,distance,24)
 def select(a,b):
  return [g.choose(mode,x,y,m('SUBTRACT',x,y,'其他物体估计',True),'对象范围') for x,y in zip(a,b)]
 outside=[g.choose(mode,x,y,z,'对象外侧') for x,y,z in zip(outer,own,other)];inside=select(inner,own_in)
 def dot(a,w,label):
  vals=[mul(x,z,label+'贡献')for x,z in zip(a,w) if z]
  while len(vals)>1:
   vals=[add(vals[i],vals[i+1],label) if i+1<len(vals) else vals[i] for i in range(0,len(vals),2)]
  return vals[0]
 # The same shape is used across all scenes and object selections.
 blend=div(mul(det,1.5,'细节幅度'),add(det,4.,'软饱和'),'细节响应')
 shoulder=mul(rolloff,.99,'基础曲线')
 gentle=mul(rolloff,.317,'掠射曲线')
 ang=div(add(1,mul(inv(spread,'收束'),.79,'采样锥近似'),'角度修正'),m('POWER',dist,.013,'分布修正'),'扩散与分布')
 corrected=div(mul(power,1.14,'强度增益'),add(1,mul(power,.14,'强度软限'),'强度分母'),'强度响应')
 point=g.node('ShaderNodeNewGeometry','表面凹凸').outputs['Pointiness']
 rounding=m('ADD',.24,mul(m('MAXIMUM',0,m('SUBTRACT',point,.52,'曲率偏离'),'圆凸边'),12,'曲面增益'),'弧面过渡',True)
 recess=m('MINIMUM',.165,mul(m('MAXIMUM',0,m('SUBTRACT',.5,point,'凹槽偏离'),'负曲率'),3.4,'凹面强调'),'凹槽限幅')
 # The deviation between smooth and geometric normals estimates a fine ridge
 # of a rounded facet. Restrict its action to existing contacts.
 geom=n.node.outputs['True Normal']
 diff=inv(m('ABSOLUTE',v('DOT_PRODUCT',n,geom,'法线一致度'),lab='法线夹角'),'法线差异')
 slope=m('MULTIPLY',m('SQRT',diff,lab='半角幅度'),6.6,'局部棱角',True)
 fine_facet=g.mix(rounding,mul(slope,.071,'锐角暗线'),m('SUBTRACT',mul(slope,.148,'弧面棱线'),.139,'圆弧中心提亮'),'曲率明暗')
 # Gently recover narrow contact lines and the shoulders of bent fibers.
 concave=m('MULTIPLY',m('SUBTRACT',.5,point,'内凹程度'),18,'凹边深度',True)
 raised=m('MULTIPLY',m('SUBTRACT',point,.55,'纤维弧顶'),25,'细棱限幅',True)
 rim=add(mul(concave,.106,'窄槽增益'),mul(raised,.165,'纤维对比'),'形状差异')
 ridge=add(mul(slope,.04,'面间微角'),m('SUBTRACT',.07,mul(rounding,.061,'弧线柔化'),'接触基线'),'局部曲面')
 arc=m('MULTIPLY',m('SUBTRACT',point,.539,'曲面门限'),48,'细弧响应',True)
 bevel=m('MULTIPLY',m('SUBTRACT',.50,point,'内槽门限'),28,'窄槽深度',True)
 crest=m('MULTIPLY',m('SQRT',diff,lab='棱角幅度'),7.,'棱面响应',True)
 def sub(a,b,label):return m('SUBTRACT',a,b,label)
 face=g.node('ShaderNodeAmbientOcclusion','纤维分面 · 真法线')
 face.samples=61
 g.feed(lengths[2],face.inputs['Distance']);crossing=v('NORMALIZE',v('SUBTRACT',v('SCALE',geom,1.87,'分面方向加强'),v('SCALE',n,.87,'弧面方向抑制'),'横向折角'),lab='分面方向')
 g.feed(crossing,face.inputs['Normal'])
 facet=inv(face.outputs['AO'],'分面接触')
 # Smooth response fitted to linear diffuse masks. Only the native geometry,
 # the inward wall and the four outward AO radii enter the projections.
 # Coefficients are packed into ordinary vector dots, no external data at render time.
 # Reuse exactly coincident cones instead of tracing them twice.
 stable=outer[2]
 strand_probe=g.node('ShaderNodeAmbientOcclusion','短距棱面 · 内侧')
 strand_probe.inside=True;strand_probe.samples=24
 g.feed(mul(distance,.02,'细棱短距'),strand_probe.inputs['Distance'])
 g.feed(crossing,strand_probe.inputs['Normal'])
 micro_facet=inv(strand_probe.outputs['AO'],'微结构厚度')
 wall_depth=own_in[1]
 # Measure the lateral extent just under the current face. The offset and
 # search distance scale only with the user's radius. Ignore nearby objects.
 origin=v('SUBTRACT',n.node.outputs['Position'],v('SCALE',geom,mul(distance,.0018,'板内偏移'),'向内微移'),'侧向测距起点')
 reach_limit=mul(distance,.39,'边缘测距范围')
 edge_presence=0.
 for ix in range(8):
  theta=math.tau*ix/8
  if ix%2==0:direction=(tx if ix==0 else ty if ix==2 else v('SCALE',tx if ix==4 else ty,-1.,'反向切线'))
  else:direction=v('ADD',v('SCALE',tx,math.cos(theta),'侧向分量'),v('SCALE',ty,math.sin(theta),'切线分量'),'侧向斜角')
  sidecast=g.node('ShaderNodeRaycast','板内侧向测距 %02d'%(ix+1))
  g.feed(origin,sidecast.inputs['Position']);g.feed(direction,sidecast.inputs['Direction']);g.feed(reach_limit,sidecast.inputs['Length'])
  found,local,depth=list(sidecast.outputs)[:3]
  proximal=m('MULTIPLY',m('SUBTRACT',.32,div(depth,distance,'归一侧距'),'近缘起点'),9.5,'板边接近程度',True)
  seen=mul(mul(found,local,'仅物体边界'),proximal,'可见边缘')
  edge_presence=m('MAXIMUM',edge_presence,seen,'最近侧面') if ix else seen
 def pack(x,y,z,lab):
  node=g.node('ShaderNodeCombineXYZ',lab)
  for j,scalar in enumerate((x,y,z)):g.feed(scalar,node.inputs[j])
  return node.outputs[0]
 tightwall=g.node('ShaderNodeAmbientOcclusion','近壁厚度 · 细纹')
 tightwall.samples=32;tightwall.inside=True
 g.feed(mul(distance,.04,'内测短距'),tightwall.inputs['Distance']);g.feed(n,tightwall.inputs['Normal'])
 inward=inv(tightwall.outputs['AO'],'近壁次数')
 facet_ratio=m('MULTIPLY',crest,4.,'平面与细弧',True)
 convex=m('MULTIPLY',sub(point,.48,'曲率偏移'),10.,'投影曲率',True)
 vectors=[pack(convex,facet_ratio,inner[0],'面型与近壁'),pack(inner[1],inner[2],outer[0],'内侧与接触'),pack(*outer[1:],'不同距离的遮挡')]
 fitdata={'layers': [[4.25995, 0.91883, -0.08479, -1.38697, 0.12604, -1.89406, -0.81608, 1.99405, 2.10584, 0.25991, 3.37017], [10.3717, -1.44901, 1.59682, -0.24431, 2.98451, -1.24157, -1.05293, -0.72171, 1.20778, 1.98272, -6.77311], [-6.49407, 2.02419, 2.96379, -0.69661, -0.52568, 4.33012, 2.05496, -3.35418, -0.79356, 1.44613, 3.8415], [3.07187, -0.0821, 1.29573, 2.78713, 0.11808, -1.24258, -3.15701, -0.05636, 0.30594, -0.49438, -2.75923], [-3.76676, -0.12938, 1.92519, 1.55005, 0.65418, 0.26046, 3.18976, 0.0074, -6.52708, 1.15213, 4.16841], [-4.22954, -1.35902, -1.6319, 1.73391, 0.59062, 1.37402, 0.31896, -3.64504, -2.20829, 2.61182, -5.58719], [9.03737, -1.42664, -0.00587, 0.40273, -0.52882, 2.94102, -4.14874, -1.52725, -1.80345, -0.67713, -3.89718], [-4.99323, 0.93057, -0.78523, 0.16725, 0.76135, 2.29481, 1.57552, -0.12319, -4.33345, -3.06844, -1.52205], [-1.15959, -0.11168, 2.06072, 4.34501, 0.88307, -2.18796, -3.8339, -1.38437, 0.17748, -1.95061, -3.90264], [1.29617, -1.05122, 1.13782, 3.44271, -1.43219, 0.04505, -1.0314, 0.16459, -2.58385, 1.83996, -6.05716], [-5.93619, -1.15033, -2.86478, 0.32806, -1.39164, -0.70816, -1.05842, 1.01409, 1.27916, -0.73699, 6.87682], [2.20513, 1.2917, 1.73975, -2.10213, -1.07649, -2.00561, -0.02945, 2.15575, 2.00745, -2.81248, 7.53493]], 'offset': [-4.07711, -3.67377, 1.28813, -1.88997, -2.25139, 4.72959, -3.07265, 4.71811, 0.0265, 1.54964, 3.41062, -3.65218], 'intensity': [-0.1606, -0.15362, -0.09839, 0.19564, -0.05117, -0.18921, -0.13932, -0.06502, -0.11498, -0.09464, -0.12438, -0.14538], 'bias': -0.0011910784830391874}
 responses=[]
 for j,(row,bias,amp) in enumerate(zip(fitdata['layers'],fitdata['offset'],fitdata['intensity'])):
  parts=[v('DOT_PRODUCT',vec3,tuple(row[3*i:3*i+3]),'几何响应 %02d'%(j+1))for i,vec3 in enumerate(vectors)]
  off=add(mul(inward,row[9],'近壁比例'),bias,'区间偏移')
  responses.append((add(add(parts[0],parts[1],'内侧响应'),add(parts[2],off,'间距响应'),'表面区间'),row[-1],amp))
 def calibrated(x):
  terms=[m('TANH',add(proj,mul(x,scale,'原有遮挡比例'),'连续过渡'),lab='软区间')for proj,scale,amp in responses]
  return add(dot(terms,fitdata['intensity'],'范围权重'),fitdata['bias'],'表面校正')
 def response(q,inside=False,back=None,free=1.,global_view=1.):
  if inside:base=dot([m('POWER',x,shoulder,'单段柔化')for x in q],(.31,.24,.39),'常规遮挡')
  else:
   exponent=mul(rolloff,.81,'常规弱遮挡')
   standard=dot([m('POWER',x,exponent,'宽度响应')for x in q[1:]],(.155,.227,.218),'接触曲线')
   base=add(standard,dot(q,(.077,0.,0.,.174),'距离衰减'),'基础遮挡')
  rays=[m('POWER',x,gentle,'弱接触提升')for x in q]
  if inside:
   fine=dot(rays,(.415,.17,.413),'凸缘遮挡')
  else:
   focus=dot(rays,(.108,.213,.25,.423),'近细节遮挡')
   mask=dot(q,(0.,0.,.153,.135),'开阔面补偿')
   segmented=m('SUBTRACT',focus,mask,'限制宽区积灰',True)
   broad=dot(q,(.15,.30,.21,.34),'连续弱遮挡')
   smooth=add(mul(m('POWER',broad,mul(rolloff,.242,'圆弧指数'),'曲面细节'),.79,'弧面权重'),mul(rays[1],.151,'接触响应'),'曲面细缝')
   soft=m('SUBTRACT',smooth,dot(q,(0.,0.,.055,.182),'远处减弱'),'弧面限制',True)
   echo=g.mix(rounding,segmented,soft,'直面与弧面')
   fine=m('ADD',echo,mul(recess,m('MULTIPLY',broad,15,'接触门限',True),'凹槽增强'),'真实遮挡细节',True)
   density=m('MULTIPLY',fine,3,'已有接触',True)
   fine=m('ADD',fine,mul(density,fine_facet,'细棱强化'),'微小倒角',True)
   original=fine
   # Blend near penetration with a restrained response to the far side.
   thin=dot(back,(-.14,.114,.192),'内壁厚度')
   curve=add(rim,add(ridge,dot(back,(0.,-.066,-.057),'内面保护'),'内缘明暗'),'窄槽与纤维')
   width=add(dot(q,(.048,0.,.12,-.059),'距离校正'),add(mul(mul(q[1],q[1],'近遮蔽平方'),.109,'窄边强化'),mul(mul(q[3],q[3],'远遮蔽平方'),.103,'缝底强化'),'凹槽衰减'),'接触宽度')
   tone=m('SUBTRACT',mul(fine,.677,'宽面过渡'),mul(base,.138,'压缩宽面'),'限制过密遮挡')
   bias=add(thin,mul(density,curve,'接触处曲面'),'表层校正')
   fine=m('ADD',add(tone,width,'宽度与明暗'),bias,'保留小结构',True)
   # A deep recess has an early hit and little gain from extending the ray.
   gain=m('MULTIPLY',sub(q[3],q[1],'远近增量'),6,'开放程度',True)
   nearby=m('MULTIPLY',q[1],4,'缝口附近',True)
   bottom=mul(nearby,inv(gain,'紧贴底部'),'近处围合')
   rolled=mul(bevel,m('MULTIPLY',q[2],2.8,'槽壁交界',True),'凹面接触')
   lip=mul(bottom,sub(.042,mul(crest,.075,'棱边收窄'),'孔口系数'),'窄孔明暗')
   pocket=mul(m('MULTIPLY',sub(q[1],.46,'深槽下界'),5,'密闭深槽',True),inv(crest,'平整槽底'),'密闭孔底')
   missing=add(mul(rolled,.12,'凹面刻线'),add(lip,mul(pocket,.235,'压暗孔底'),'窄槽层次'),'沟槽明暗')
   # Restore contrast in the transverse ridges. Thickness also varies at a crossing.
   strand=dot([sub(back[0],.76,'近壁差'),sub(crest,.73,'细棱差'),sub(.54,fine,'交织亮度差')],(.215,.052,.105),'曲面细节')
   fibre=add(strand,mul(m('MULTIPLY',sub(q[3],.57,'交叠下界'),6,'圆弧交叠',True),.045,'纤维交错'),'纤维线')
   # When the sampling radius is shorter than the fibre section the
   # inner wall disappears. Compensate only on curved, nearby surfaces.
   sparse=m('MULTIPLY',sub(.78,back[1],'内壁不足'),2.4,'短程缺失',True)
   fade=m('MULTIPLY',back[2],2.4,'远端内壁响应',True)
   fibre=add(fibre,mul(mul(sparse,fade,'短程弧面'),.09,'内壁缺失补偿'),'细线深度')
   # Estimate an abrupt facet response with two differently directed AO cones.
   # This follows the polygon surface independently of the view and UV.
   facetrise=sub(facet,q[2],'分面相对遮挡')
   close_turn=sub(q[2],q[1],'弯曲接触范围')
   raw=add(fine,fibre,'纤维底色')
   bend=add(mul(facetrise,.982,'几何遮挡还原'),mul(sub(close_turn,.052,'中近偏移'),.19,'边缘层次'),'横向分面')
   soften=add(mul(sub(crest,.62,'棱边收束'),.043,'细棱过渡'),mul(sub(.552,raw,'亮区内收'),.34,'亮斑压制'),'纤维平衡')
   strand_gate=mul(m('MULTIPLY',q[3],4.,'交叉接触',True),m('MULTIPLY',back[1],2.3,'纤维内壁',True),'弧面接触')
   fibre=add(fibre,mul(mul(global_view,strand_gate,'全场纤维'),add(bend,soften,'横纹与明暗'),'局部细节'),'恢复纤维分面')
   value=m('ADD',fine,g.mix(arc,missing,fibre,'孔底与纤维'),'接触明暗',True)
   # A faceted edge can carry high vertex curvature across a broad, planar
   # polygon. Confirm it with the shading normal before adding fine response.
   flat=m('MULTIPLY',sub(.554,point,'平缓曲率'),42,'曲率可信度',True)
   normal_turn=m('MULTIPLY',slope,4.,'连续法线变化',True)
   micro=m('MAXIMUM',flat,normal_turn,'真实曲面')
   # Prevent a back face alone from creating a stain on an exposed plane.
   smear=inv(mul(q[3],100.,'远侧可见性'),'无遮挡面')
   reach=inv(mul(smear,mul(inv(normal_turn,'平面区域'),.28,'面上限制'),'平面保护'),'内侧覆盖')
   detail_weight=mul(mul(micro,reach,'细节作用域'),free,'按范围增强')
   shape=g.mix(detail_weight,original,value,'限制平面误染')
   # Narrow, enclosed grooves have a close inner wall with little
   # additional masking at longer distances.
   seat=mul(m('MULTIPLY',sub(back[1],.69,'内壁门限'),4,'槽内近壁',True),m('MULTIPLY',sub(back[0],.40,'槽内距离'),3,'紧贴内壁',True),'近壁区间')
   recess_w=mul(mul(seat,inv(gain,'短距离闭合'),'封闭环槽'),mul(inv(arc,'开阔角度'),inv(crest,'细棱衰减'),'环槽内面'),'槽底接触')
   shape=m('ADD',shape,mul(mul(recess_w,detail_weight,'凹槽分布'),.076,'深槽对比'),'深槽细节',True)
   # A recessed bed sees a rapid increase of inward hits in the near
   # interval. A uniformly thin part gives high hits at both distances.
   def ramp(x,y,z,label):return m('MULTIPLY',sub(x,y,label+'起点'),z,label,True)
   thickness=ramp(back[1],back[0],6,'内壁距离变化')
   floor=mul(ramp(back[1],.72,5,'内层包围'),thickness,'孔底回折')
   flatbed=mul(ramp(.549,point,60,'孔底曲率'),inv(mul(crest,1.9,'圆角保护'),'底部平整度'),'环形平底')
   tight=mul(inv(gain,'深槽闭合'),ramp(q[1],0,14,'窄孔接触'),'小孔壁')
   below=mul(mul(tight,flatbed,'凹槽底部'),floor,'孔底增强')
   sheer=mul(ramp(back[0],.78,5,'极薄内壁'),ramp(back[1],.76,5,'薄壁范围'),'恒定薄片')
   broadplate=mul(mul(sheer,inv(crest,'薄片表面'),'薄片亮面'),mul(bottom,ramp(.55,point,60,'平板曲率'),'薄片接触'),'保留板面')
   spreadlight=mul(inv(mul(q[0],5,'极近遮挡量'),'极近开阔度'),mul(gain,m('MULTIPLY',q[3],3,'远端接触',True),'远处增量'),'大面补偿')
   seat_contact=mul(mul(ramp(back[1],.75,6,'近距离内壁'),ramp(q[0],.014,20,'孔缘接触'),'紧贴凹孔'),mul(inv(gain,'深孔遮挡'),inv(arc,'非纤维'),'平底窄孔'),'遮住的孔底')
   # A near wall surrounding a flat, slightly rounded bed, against a closed back.
   cavity=mul(mul(ramp(back[1],.68,6,'内壁合拢'),ramp(.33,q[1],10,'排除深色面'),'底部限制'),mul(ramp(q[1],.04,9,'近壁宽度'),ramp(.092,sub(q[3],q[1],'远端留量'),17,'窄槽围合'),'孔缘分布'),'圆底层次')
   deep=add(mul(below,.275,'小孔深度'),mul(add(mul(seat_contact,.052,'深槽微调'),mul(cavity,.164,'孔底连续'), '近槽压暗'),inv(arc,'纤维保护'),'限定平面'),'凹孔总量')
   # Keep open, tall objects or grilles from darkening the whole plate.
   plane=mul(mul(inv(mul(crest,3.5,'平面角差'),'平面权重'),ramp(point,.504,41,'板面弧度'),'平面形状'),inv(mul(cavity,1.7,'围合权重'),'保留孔底'),'浅凹板面')
   cleanup=mul(plane,mul(ramp(q[3],.02,9,'远处遮挡'),.088,'平面微调'),'保护平面')
   deep=sub(deep,cleanup,'修正明暗')
   boost=sub(deep,add(mul(broadplate,.176,'薄片幅度'),mul(spreadlight,.027,'开阔幅度'),'外层补偿'),'孔底与面')
   original_floor=m('ADD',shape,mul(free,boost,'只增强全场'),'槽内与外侧',True)
   # Soften sample spikes in the bed of a narrow wall, preserving the lip.
   enclosed=mul(mul(ramp(back[1],.79,7,'受限内层'),ramp(.92,back[0],7,'内壁非薄板'),'周围厚度'),mul(ramp(.548,point,63,'平底范围'),inv(mul(crest,1.7,'边缘陡度'),'内缘保护'),'平面衰减'),'孔底条件')
   core=mul(mul(ramp(q[2],.025,22,'壁面接触'),inv(mul(gain,1.4,'远端增量'),'封闭趋势'),'近壁条件'),mul(ramp(.36,q[2],8,'宽沟限制'),enclosed,'孔内平底'),'内环受限')
   bed=g.mix(mul(mul(global_view,core,'全场平底'),.74,'底部柔和'),original_floor,.913,'孔底明暗')
   ledge=mul(mul(ramp(back[0],.81,9,'内层饱和'),ramp(.992,back[0],13,'薄片排除'),'环肩厚度'),mul(inv(mul(q[3],11,'外侧可见性'),'弱外侧遮挡'),ramp(back[1],.935,20,'下层厚度'),'肩部限定'),'槽肩')
   edgegate=mul(mul(global_view,inv(arc,'无弧度'),'环面限定'),inv(mul(crest,3,'高棱'),'边缘衰减'),'环肩边缘')
   bed=m('ADD',bed,mul(mul(ledge,edgegate,'槽肩亮度'),.241,'薄壁环肩'),'整合孔底',True)
   # Limit an abrupt inward hit on the near side of a lip.
   curl=mul(mul(ramp(bed,.565,4,'过密处'),ramp(.69,back[0],5,'凸缘内面'),'凸缘暗面'),ramp(back[1],.49,4,'短壁外沿'),'压低厚边积灰')
   # Restore a broad contact where the outer obstruction starts deeper
   # than the first two cones, avoiding open, flat plates.
   cast=mul(mul(ramp(q[2],.10,6,'连续遮挡'),ramp(sub(q[3],q[1],'遮挡宽度'),.135,7,'远距离分布'),'宽接触'),mul(ramp(back[0],.51,5,'内壁厚度'),inv(mul(crest,2.7,'排除曲线'),'宽部平面'),'实际宽面'),'板件交界')
   limit=mul(global_view,inv(mul(arc,m('MULTIPLY',crest,5.,'高弧度限制',True),'弯曲隔离'),'平整边缘'),'修正范围')
   base_adjust=mul(limit,sub(mul(cast,.128,'接触增强'),mul(curl,.156,'凸缘收紧'),'过渡修正'),'交界调整')
   fine=m('ADD',bed,base_adjust,'边缘与环肩',True)
   # A leaf, cord or bead has a changing surface normal as well as
   # positive vertex curvature. A box with sharp edges only has the latter.
   curved=mul(arc,facet_ratio,'保留圆弧纹理')
   relief=mul(inv(curved,'直面与低棱'),calibrated(fine),'面形分离')
   # Wall thickness discriminates close crossing fibres from an exposed crest.
   sback=mul(ramp(.24,back[0],6,'短程内壁'),ramp(back[1],.185,5.8,'内壁中段'),'短程厚度')
   rounded=ramp(point,.557,82,'圆弧尖端')
   thinwire=mul(ramp(back[0],.805,9,'极薄圆弧'),inv(mul(inward,4.8,'薄壁重叠'),'薄壁外侧'),'独立圆弧')
   under=mul(ramp(inward,.045,6.8,'接触面厚度'),ramp(back[0],.77,7,'侧面连通'),'交叠弧面')
   fibre_gain=add(mul(sback,add(.019,mul(rounded,.082,'弧顶增量'),'细弧深度'),'短程亮度'),mul(thinwire,add(.020,mul(rounded,.081,'圆弧恢复'),'边缘亮度'),'贴面亮度'),'薄件透光')
   shadow_turn=mul(mul(ramp(q[3],.12,4,'深层过渡'),ramp(.73,q[3],5,'限制深层'),'交叠幅度'),.007,'线股层次')
   fiber_shift=sub(fibre_gain,add(mul(under,.070,'薄壁修正'),shadow_turn,'纤维暗部'),'纤维透光')
   # A recessed plate receives a broad shadow, unlike a rounded,
   # outward-facing lip. Protect the shallow side of the lip.
   broad_shadow=mul(mul(ramp(q[2],.105,6,'板内触及'),ramp(back[0],.735,7,'薄壁背面'),'凹入板内'),mul(inv(mul(crest,4.,'直面限定'),'大面'),inv(mul(inward,11.,'侧向接触'),'非边缘'),'大面受光'),'板底阴影')
   plate=mul(broad_shadow,mul(ramp(.565,point,65,'板件棱角'),.073,'背板深度'),'背面响应')
   metal=mul(mul(ramp(q[2],.065,7,'弧边接触'),ramp(.54,point,76,'大弧边'),'低曲率'),mul(facet_ratio,ramp(inward,.13,5,'几何侧壁'),'弧边厚度'),'凸面外沿')
   roll=sub(plate,mul(metal,.066,'保留外沿高光'),'板面与凸沿')
   edge_response=sub(add(relief,roll,'宽窄接触'),mul(curved,fiber_shift,'细弧修正'),'高频分离')
   contact_width=mul(ramp(back[1],.73,5,'弧面围合'),ramp(q[3],.021,8,'触及细线'),'细线可见度')
   turn=sub(mul(sub(facet,stable,'稳定分面'),.125,'线股转折'),mul(mul(sub(micro_facet,.011,'细部起伏'),ramp(.202,inward,9,'接缝限制'),'明暗约束'),.208,'曲面过渡'),'内外棱面')
   edge_response=add(edge_response,mul(mul(contact_width,curved,'真实弧面'),turn,'顺应弯折'),'线股微纹')
   updated=m('ADD',fine,mul(global_view,edge_response,'全局响应'),'高细节平衡',True)
   # The central bed of a blind hole can miss the nearest interval altogether.
   # Use a denser, independent middle-distance cone to stabilize its contact.
   sidewall=mul(ramp(back[0],.44,5.6,'近壁可见度'),ramp(back[1],.69,6.6,'内壁围合度'),'孔底围合')
   nearavg=dot([q[1],q[2],q[3]],(.34,.38,.28),'平底邻域')
   interval=mul(ramp(nearavg,.002,50,'孔内接触'),ramp(.48,nearavg,10,'孔缘外沿'),'内孔范围')
   flatseat=mul(ramp(.543,point,96,'中心平面'),inv(mul(crest,1.4,'内壁保留'),'棱角保留'),'平滑底面')
   island=mul(ramp(.94,back[0],12,'窄壁限制'),inv(add(mul(gain,.103,'近端波动'),ramp(gain,.54,2.8,'开放远端'),'远端修正'),'孔内衰减'),'围合面')
   floor_w=mul(mul(sidewall,interval,'孔内测距'),mul(mul(flatseat,global_view,'细节覆盖率'),island,'底部限幅'),'内孔稳定度')
   inner_shoulder=mul(mul(ramp(inward,.052,10,'紧贴内缘'),ramp(.054,stable,31,'内缘限制'),'狭窄内壁'),mul(ramp(.537,point,100,'低弧度'),ramp(back[0],.83,9,'薄壁斜面'),'外缘限制'),'槽肩遮挡')
   adjusted=m('ADD',updated,mul(mul(inner_shoulder,global_view,'环肩覆盖'),.179,'内缘深度'),'内缘层次',True)
   # The inner wall of a deep cylindrical part closes most of the local
   # inward cone. An outward-facing ledge has a wider escape angle.
   self_contact=ramp(wall_depth,.826,17.,'深孔内层')
   floor_w=mul(floor_w,self_contact,'局部孔底约束')
   crease_hint=mul(mul(ramp(.903,wall_depth,12.,'表层开放'),ramp(own_in[0],.39,5.,'内壁表面'),'中空凸面'),mul(ramp(.34,stable,8.,'浅层接触'),ramp(stable,.012,17,'微接触'),'接触区间'),'低台阶')
   flare=mul(mul(flatseat,global_view,'环面高光'),mul(crease_hint,ramp(inward,.045,8,'环壁紧贴'),'凸沿限定'),'外突轮廓')
   adjusted=m('SUBTRACT',adjusted,mul(flare,.15,'降低浅环积灰'),'保留环面明暗',True)
   # Shade the sloped foot where the broad flat bed meets the inner wall.
   trim=mul(mul(ramp(.532,point,92,'孔内低棱'),ramp(stable,.204,8,'窄边受光'),'平缓内缘'),mul(ramp(wall_depth,.855,10,'局部深壁'),ramp(.47,stable,9,'密闭保护'),'孔内过渡'),'内壁边缘')
   adjusted=m('ADD',adjusted,mul(mul(mul(trim,inv(gain,'开放曲面保护'),'闭合轮廓'),global_view,'孔底明暗范围'),.109,'内壁层次'),'深槽过渡',True)
   fine=g.mix(mul(floor_w,.985,'孔底融合'),adjusted,.874,'孔底低频明暗')
   # A blind seat receives early self-hits, a closed medium-radius cone,
   # and substantially fewer inward hits on its core than at the next radius.
   def times(*args):
    a=args[0]
    for t in args[1:]:a=mul(a,t,'局部范围')
    return a
   low_wall=times(ramp(.694,own_in[0],7,'内壁前沿'),ramp(wall_depth,.572,7.4,'内壁后沿'),ramp(.538,point,120,'底面范围'))
   blocked=times(ramp(own[2],.068,12,'近处有自身孔壁'),ramp(stable,.098,12,'底部有遮挡'),ramp(.31,inward,7,'离开口沿'))
   seat_shape=times(ramp(point,.505,94,'排除低曲率大面'),ramp(.55,point,80,'排除高曲率面'),inv(mul(crest,.83,'保留倒角'),'孔内平面'))
   well=times(low_wall,blocked,seat_shape,global_view)
   shaft=times(ramp(stable,.583,6,'深处遮挡'),ramp(.54,point,105,'深槽边界'),ramp(point,.505,95,'内壁转折'),ramp(own[2],.114,7,'内壁自身'),ramp(wall_depth,.634,6.,'狭窄凹面'),global_view)
   closed_end=times(ramp(.207,sub(q[3],q[2],'中段以外的遮挡'),11,'远层无额外遮挡'),ramp(q[1],.052,12,'先看到近壁'),ramp(.73,own_in[0],7,'非薄壁'))
   smooth_bore=times(ramp(.187,inward,11,'孔底与外肩分离'),ramp(.73,crest,4,'保护圆角'))
   well=times(m('MAXIMUM',mul(well,smooth_bore,'浅孔平底'),shaft,'内孔不同深度'),closed_end)
   target=add(.856,add(mul(ramp(.51,stable,6,'浅孔'),.044,'浅孔明暗'),mul(ramp(stable,.69,6.7,'深窄壁'),.030,'深孔压暗'),'孔内深浅'),'孔内接触程度')
   fine=g.mix(well,fine,target,'平整孔底')
   # Limit extra closure to actual transition contacts. The unobstructed
   # shell and a passing smooth surface remain clear.
   slope_hit=times(ramp(.541,point,90,'低曲率端部'),ramp(back[0],.59,8,'侧缘厚度'),ramp(own_in[0],.36,5,'实际厚度'),ramp(.045,own[2],30,'外部紧贴'),ramp(wall_depth,.851,12,'围合凸边'),ramp(stable,.035,10.,'环肩接触'),ramp(.48,stable,7.,'内圆受限'),inv(gain,'保护开放面'))
   fillet=mul(slope_hit,add(.024,mul(mul(facet_ratio,ramp(q[0],.12,6,'弯角接触'),'斜面遮挡'),.172,'倒角过渡'),'内缘压暗'),'孔壁交界')
   # A long, broad external obstruction meeting a shallow, flat plate.
   sheet=times(ramp(back[0],.71,6,'连续厚壁'),ramp(own_in[0],.49,6,'板面厚度'),ramp(.837,own_in[0],11,'排除外壳'),ramp(wall_depth,.8,8.,'平面后壁'),ramp(.104,inward,13,'无贴面结构'),inv(facet_ratio,'平面限定'),ramp(point,.533,76,'平面弧度'),ramp(.567,point,68,'平面曲率上界'),ramp(q[3],.072,11,'远端轮廓'),inv(mul(own[2],9.,'内件起伏'),'异物接触'))
   plate_target=add(.538,add(mul(q[0],.053,'接缝'),add(mul(q[3],.109,'远场接触'),mul(ramp(q[1],.19,4.9,'近墙遮挡'),.107,'遮挡下的暗部'),'平面层次'),'宽部渐变'),'背部积灰')
   limited=times(ramp(q[1],.092,8,'近处分离'),ramp(.088,sub(q[3],q[1],'远近接触落差'),16,'边沿的遮挡范围'))
   plate_target=g.mix(limited,plate_target,add(.358,mul(q[3],.14,'面板外缘接触'),'无遮蔽的边缘'),'平面相邻的薄件')
   fine=g.mix(mul(mul(sheet,global_view,'背面限定'),.93,'宽面柔化'),fine,plate_target,'背板暗部')
   groove=times(ramp(.516,point,77,'局部凹面'),ramp(point,.473,63,'凹面压暗'),ramp(q[0],.145,5.9,'紧密贴合'),ramp(inward,.105,6,'内部紧贴'),ramp(.705,wall_depth,5,'宽壁槽'),inv(gain,'合拢槽'))
   open_rim=times(ramp(.515,point,50,'轻度凹面'),ramp(.37,wall_depth,6,'开放内层'),ramp(.105,q[0],15,'近距离无接触'),ramp(own[2],.095,7,'自体斜面'),inv(gain,'远处保护'))
   fine=m('SUBTRACT',fine,mul(mul(open_rim,global_view,'低弧限定'),.134,'减弱宽边遮挡'),'宽边斜面',True)
   fine=m('ADD',fine,mul(add(fillet,mul(groove,.167,'内槽深度'),'深槽与边缘'),global_view,'高细节限定'),'内槽明暗',True)

   # Thin continuous rim, low mean curvature and an open front.
   lip_metal=times(ramp(point,.510,85,'金属平面'),ramp(.542,point,85,'排除板件'),ramp(.049,stable,35,'无外部覆盖'),ramp(own_in[0],.87,9,'短近壁'),ramp(.47,inward,5,'非侧面'),inv(facet_ratio,'直面'),global_view)
   fine=g.mix(mul(lip_metal,.92,'薄面透光'),fine,.018,'通畅的前缘')
   free_lip=times(ramp(point,.511,84,'小弧边'),ramp(.541,point,80,'小弧面'),ramp(own[2],.1,10,'单体弧面'),ramp(.41,stable,8,'外环有限遮挡'),ramp(.89,wall_depth,12,'外环局部开放'),ramp(inward,.12,7,'薄外壳'),ramp(.18,q[0],9,'未贴合'),global_view)
   fine=m('SUBTRACT',fine,mul(free_lip,.074,'弱缝外沿'),'外环浅接触',True)

   # Broad exposed shoulder. Low outward coverage with a measurable
   # inward contact separates the front lip from a closed floor.
   ledge_radius=times(ramp(point,.507,82,'唇口曲率'),ramp(.541,point,88,'排除平板'),ramp(.042,own[2],38,'排除闭合内沿'),ramp(wall_depth,.736,10,'唇口近壁'),ramp(.971,wall_depth,18,'独立台肩'),ramp(inward,.057,10,'边沿厚度'),inv(mul(crest,3.4,'高棱面保护'),'光滑前面'),global_view)
   exposed=times(ledge_radius,ramp(.094,q[1],18,'未封闭的弧面'),ramp(.203,q[3],11,'肩部开阔度'))
   rim_light=add(.244,mul(q[1],.64,'沿接缝的衰减'),'外肩弧度')
   fine=g.mix(mul(exposed,.91,'裸露肩部'),fine,rim_light,'肩部恢复')
   seal=times(ledge_radius,ramp(.852,wall_depth,24,'薄环外沿'),ramp(q[0],.081,10,'近面夹缝'),ramp(.312,q[3],10,'开口限制'))
   fine=g.mix(mul(seal,.78,'环肩恢复'),fine,.36,'窄边高光')

   # An inset planar floor with an obstructed front and no local lip.
   recess_end=times(ramp(point,.508,86,'凹入平底'),ramp(.54,point,84,'平底约束'),ramp(q[1],.018,18,'前壁接触'),ramp(.42,stable,10,'开孔外缘'),ramp(.062,own[2],22,'无自遮挡'),ramp(.787,own_in[0],10,'排除薄顶'),ramp(wall_depth,.858,24,'窄壁围合'),inv(facet_ratio,'底面限制'),global_view)
   fine=g.mix(mul(recess_end,.87,'贴面抑制'),fine,add(.856,mul(ramp(q[0],.036,7,'接触前沿'),.031,'孔缘细微渐变'),'封闭平底'),'凹面内缘')
   dark_slope=times(ramp(.534,point,90,'内弧范围'),ramp(crest,.18,3,'实际斜面'),ramp(own[2],.1,8,'接触内壁'),ramp(own_in[0],.52,6,'深处圆角'),ramp(wall_depth,.87,13,'背面闭合'),ramp(q[0],.127,6,'斜面厚度'),inv(gain,'远场保护'),global_view)
   fine=m('ADD',fine,mul(dark_slope,.092,'小斜面暗线'),'孔内收口',True)
   weave=times(curved,ramp(.24,inward,8,'避免交织部位提亮'),global_view)
   light_strand=mul(ramp(back[0],.79,10,'纤细处'),.018,'细弧持光')
   dark_strand=times(ramp(back[0],.71,14,'短轴厚度'),ramp(.885,back[0],12,'中等厚度'),.015)
   bevel_line=mul(times(ramp(.84,crest,6,'横棱两端'),ramp(crest,.26,6,'横向过渡'),ramp(.81,back[0],10,'真实起伏')),.013,'细线之间')
   fine=m('ADD',fine,mul(weave,sub(add(dark_strand,bevel_line,'横向层次'),light_strand,'贴合与开放'),'纤维明暗微调'),'编织细纹',True)

   # A shallow panel can be close to a rib yet open to a lateral edge.
   # The occlusion profile in the middle is different from its perimeter.
   flat_panel=times(ramp(point,.535,78,'平板下界'),ramp(.566,point,75,'平板上界'),ramp(back[0],.753,8,'平板内层'),ramp(wall_depth,.844,13,'连续的薄壁'),ramp(.055,own[2],24,'外部覆件'),ramp(.131,inward,11,'平坦背面'),inv(facet_ratio,'平面区域'),ramp(q[3],.055,12,'遮挡有效'),global_view)
   clear_edge=add(.151,add(mul(q[3],.468,'板缘外部遮挡'),mul(q[0],.09,'边沿缝隙'),'侧面柔和过渡'),'露出部分')
   edge_weight=times(flat_panel,edge_presence)
   fine=g.mix(mul(edge_weight,.946,'边缘亮部比例'),fine,clear_edge,'向外开口的板沿')
   mid_shadow=times(flat_panel,inv(edge_presence,'中间板件'),ramp(q[2],.256,4.,'密集的中距遮挡'),ramp(sub(q[3],q[1],'外部延伸'),.01,10.,'动态遮挡'),ramp(back[0],.836,10,'薄板近面'))
   mid_level=add(.523,add(mul(q[1],.32,'贴合件凹部'),mul(q[3],.217,'远处遮挡量'),'中心轮廓'),'相邻结构阴影')
   fine=g.mix(mul(mid_shadow,.94,'避开外缘'),fine,mid_level,'板件深处')

   # Retain the narrow highlights when the radius reaches just the next wall.
   curve_contact=times(curved,global_view)
   airy=times(ramp(.806,back[0],13,'开放线股'),ramp(back[0],.58,8,'中距支持'),ramp(back[1],.75,6,'近处完整截面'),ramp(.165,q[3],8,'横纹受光'),.036)
   crossing_line=times(ramp(back[0],.73,8,'较细线股'),ramp(inward,.071,9,'线股下压'),.039)
   fine_shadow=times(ramp(back[0],.83,11,'薄交叠'),ramp(q[0],.018,10,'遮挡处'),.022)
   airy_short=times(ramp(.216,back[0],7,'无极近遮挡'),ramp(back[1],.264,4,'中距离内壁'),ramp(.854,back[1],4,'短程限定'),ramp(.092,inward,19,'独立线段'),.026)
   density_shift=sub(add(crossing_line,fine_shadow,'相交细纹'),add(airy,airy_short,'细股受光'),'薄厚调节')
   fine=m('ADD',fine,mul(curve_contact,density_shift,'线股可见性'),'编织之间的积灰',True)
   hollow_cap=times(ramp(sub(q[3],q[1],'远近分离'),.005,20,'保护封闭底面'),ramp(.716,own_in[0],13,'隔开实心端面'),ramp(.088,q[1],22,'离开孔底接触'),ramp(point,.509,87,'尖端曲率'),ramp(.542,point,96,'中等弧度'),ramp(.706,back[0],11,'近壁通过'),ramp(back[0],.28,5,'可见内壁'),ramp(back[1],.815,8,'远端封闭'),ramp(.252,q[3],8,'低遮挡'),ramp(.123,inward,13,'非贴合区域'),ramp(.082,q[0],18,'开口曲面'),global_view)
   fine=g.mix(mul(hollow_cap,.85,'薄端表面'),fine,add(.207,mul(q[3],.615,'远端遮挡值'),'开口弧面受光'),'薄端外露')

   shoulder_plane=times(ramp(point,.528,128,'凹板转折'),ramp(.549,point,120,'限制平面'),ramp(back[0],.5,6,'弧顶厚度'),ramp(.855,back[0],9,'开口下沿'),ramp(back[1],.881,12,'下层封闭'),ramp(.16,inward,9,'板芯无阻'),inv(facet_ratio,'平板限定'),ramp(q[3],.082,10,'局部可见'),ramp(.60,q[3],6,'排除深槽'),global_view)
   fine=g.mix(mul(shoulder_plane,.72,'浅肩校正'),fine,add(.32,mul(q[3],.399,'弧顶向内过渡'),'开放板件'),'浅层内收')

   # Fine contact in a groove, only when the back face remains open.
   narrow_bed=times(ramp(point,.462,76,'窄弧下限'),ramp(.508,point,68,'窄弧上限'),ramp(back[1],.25,6,'壁板存在'),ramp(.681,back[1],7,'深槽下方开敞'),ramp(q[0],.184,8,'双重遮挡'),ramp(q[1],.228,10,'窄槽轮廓'),inv(gain,'深部闭合'),global_view)
   fine=g.mix(mul(narrow_bed,.855,'内槽底部'),fine,.922,'内槽闭合的底面')
   skim=times(ramp(.161,back[0],9,'远离分面'),ramp(.317,back[1],12,'短程内壁未闭合'),ramp(.261,q[3],6,'亮线开敞'),.028)
   contact_band=times(ramp(back[1],.246,6,'内壁渐现'),ramp(.857,back[1],6,'未穿过弧面'),ramp(q[2],.115,6,'线股内侧交叠'),.029)
   clear_gap=times(ramp(back[0],.867,10,'连续细绳'),ramp(.112,inward,21,'薄件开放'),ramp(.085,q[0],17,'线股凸面'),.018)
   wire_adjust=times(curve_contact,sub(contact_band,add(skim,clear_gap,'开放横向细纹'),'线股细节'))
   fine=m('ADD',fine,wire_adjust,'线束远近过渡',True)

   # The front and middle cones separate on an exposed, short-radius slope.
   separated_cap=times(ramp(point,.503,88,'小弧起点'),ramp(.544,point,94,'小弧限制'),ramp(.126,back[1],10,'局部开放'),ramp(sub(q[3],q[1],'远端有遮挡'),.022,12,'小丘投影'),ramp(.28,q[3],8,'未贴合'),ramp(.056,q[0],20,'光滑弧端'),global_view)
   fine=m('SUBTRACT',fine,mul(separated_cap,.028,'远处微光'),'低半径弧面',True)

   # Continuous correction on bent surfaces. Coefficients are a regularized
   # projection of the signed residual on curvature and AO, shared across
   # all geometry. There is no object, camera, UV or texture lookup.
   thread_top=ramp(point,.552,45,'纤维弧顶')
   narrow=ramp(back[0],.79,8,'线束截面')
   cross_line=ramp(inward,.05,8,'交叉内壁')
   direct=ramp(q[0],0.,6,'极近遮挡幅度')
   gather=ramp(sub(q[3],q[1],'深度变化'),.015,7,'交织深度')
   strand_wall=ramp(back[0],.61,5,'细股近面')
   terms=[1.,thread_top,narrow,mul(narrow,thread_top,'细弧曲面'),crest,mul(crest,thread_top,'线股棱面'),mul(crest,narrow,'横向厚度'),mul(crest,cross_line,'交叉处弧面'),mul(crest,direct,'近接触棱面'),strand_wall,q[0],q[1],q[3],gather,direct,cross_line,mul(narrow,cross_line,'细股下压'),mul(narrow,direct,'线股贴合'),mul(strand_wall,direct,'近端截面'),mul(q[3],thread_top,'弧顶附近'),mul(narrow,gather,'相邻编织'),sub(q[2],q[1],'中近交接')]
   coeff=(.0008,-.030,-.022,.046,-.030,.061,-.041,.070,-.020,.015,.013,.068,-.042,.010,.046,-.045,-.016,.037,-.050,-.035,.022,.116)
   texture_delta=dot(terms,coeff,'线束微调')
   weight_close=times(curve_contact,ramp(back[1],.76,6,'交搭内层'))
   fine=m('SUBTRACT',fine,mul(weight_close,texture_delta,'横向线股受光'),'交叉明暗',True)
   # Compensate a small convex step below a local overhang. Distinguish
   # the inner facet from a bright exposed lip via local depth and opening.
   bore_edge=times(ramp(point,.514,159,'孔边曲率起点'),ramp(.541,point,93,'孔边曲率终点'),ramp(.49,own_in[0],10,'短内壁开放'),ramp(wall_depth,.53,8,'中内壁闭合'),ramp(q[1],.102,13,'近距离围合'),ramp(own[2],.10,13,'有内侧孔壁'),ramp(.225,sub(q[3],q[2],'孔外增长'),9,'表面封闭'),ramp(.209,inward,12,'离开外螺帽'),global_view)
   low_rim=times(ramp(.338,own_in[0],13,'浅孔内沿'),ramp(.606,stable,7,'壁面离开'),ramp(.117,sub(stable,own[2],'外物深度'),15,'同一内壁'))
   micro_rim=m('MAXIMUM',low_rim,facet_ratio,'孔内细棱')
   inner_value=add(.856,add(mul(ramp(.513,stable,7,'浅孔光线'),.030,'浅孔内沿'),mul(ramp(stable,.68,7,'深角遮挡'),.067,'窄壁遮蔽'),'孔底弧度'),'孔内稳定值')
   fine=g.mix(times(bore_edge,micro_rim,.99),fine,inner_value,'孔内细棱去亮点')
   layered=times(ramp(point,.499,83,'叠层曲率起点'),ramp(.543,point,97,'叠层弧面范围'),ramp(stable,.694,8,'上方遮挡'),m('MAXIMUM',facet_ratio,ramp(q[0],.221,9,'近处相交'),'重合内侧斜面'),ramp(.933,wall_depth,12,'内壁有出口'),ramp(own[2],.222,6,'内侧有壁'),ramp(sub(stable,own[2],'前方覆盖'),.096,8,'深处双壁'),ramp(wall_depth,.562,9,'周围闭合'),global_view)
   fine=g.mix(mul(layered,.976,'重叠稳定度'),fine,.954,'重合边内侧')
   # The cavity behind the overlap remains flat. Preserve the floor
   # independently of the tiny arc on the overlapping surface.
   inner_flat=times(ramp(point,.508,88,'双壁平底下界'),ramp(.542,point,96,'双壁平底上界'),ramp(stable,.663,8,'平底上方封闭'),ramp(own[2],.225,7,'围合本体'),ramp(sub(stable,own[2],'多层包围'),.126,8,'双壁区间'),ramp(.632,own_in[0],9,'内层中空'),ramp(.19,inward,11,'背面无叠件'),inv(facet_ratio,'平底保持明度'),global_view)
   fine=g.mix(mul(inner_flat,.923,'平面过渡'),fine,.863,'叠层孔底不变黑')
   # Avoid bright spill from a nearby occluder over an open groove.
   slot_depth=times(ramp(point,.457,78,'窄槽凹弧'),ramp(.516,point,94,'槽心曲率'),ramp(q[0],.078,11,'近处槽壁'),ramp(q[1],.13,9,'沿槽遮挡'),ramp(own[2],.009,16,'确认为本体沟槽'),ramp(.609,wall_depth,9.7,'槽底薄壁'),ramp(back[1],.205,9,'背部有支撑'),ramp(.216,sub(q[3],q[1],'远处开口量'),9,'内槽近闭合'),global_view)
   end_wall=times(ramp(sub(q[0],own[0],'靠近槽底的外壁'),.012,12,'两侧包围'),ramp(.417,own_in[0],7,'外侧底缘'))
   inner_step=times(ramp(inward,.063,5,'侧面围合量'),ramp(.45,wall_depth,8,'深部下缘'))
   vgroove=add(.873,add(mul(end_wall,.051,'双面暗部'),mul(inner_step,.034,'内角加深'),'内槽衰减'),'深槽目标')
   fine=g.mix(mul(slot_depth,.978,'内槽匹配幅度'),fine,vgroove,'补全环槽暗部')
   raised_wall=times(ramp(point,.491,84,'弧线起点'),ramp(.548,point,118,'弧线终点'),ramp(crest,.32,3,'圆弧内缘'),ramp(.166,own[2],13,'外侧压住'),ramp(sub(back[0],own_in[0],'弧面外侧厚度'),.067,7,'外壁遮挡'),ramp(inward,.206,8,'触及侧面'),ramp(.766,own_in[0],8,'板内侧缘'),ramp(stable,.001,22,'局部接触'),ramp(.12,sub(q[3],q[1],'斜面开敞度'),14,'压住的角落'),global_view)
   turn_up=add(mul(ramp(.541,point,106,'槽边内转'),.124,'内侧角度'),mul(times(ramp(point,.531,110,'外面'),ramp(q[0],.233,8,'贴面')), .125,'凹部遮挡'),'两类斜面')
   fine=m('ADD',fine,mul(raised_wall,turn_up,'局部压暗'),'深槽斜面',True)

   # A short thin step below an overhanging edge has a visibly open
   # rear cone and a measurable inward-facing local wall.
   arc_inside=times(ramp(point,.487,93,'窄角起始'),ramp(.538,point,99,'窄角曲率'),ramp(crest,.305,4,'内侧曲率'),ramp(.75,wall_depth,9,'曲面内侧开口'),ramp(own_in[0],.248,8.2,'内角短侧'),ramp(.59,own_in[0],10,'内侧厚度限制'),ramp(stable,.092,9,'紧邻表面'),ramp(.39,stable,8,'排除内槽底'),ramp(.17,sub(q[3],q[1],'远近角度'),12,'局部沟槽'),global_view)
   fine=m('ADD',fine,mul(arc_inside,.094,'内角过渡'),'沟槽反折',True)

   # Preserve open washers, where the illuminated side is flat and the
   # adjacent lip intersects only a small fraction of the inward cone.
   exposed_lip=times(ramp(.782,fine,9,'保留深处孔底'),ramp(point,.514,105,'平滑台肩起点'),ramp(.544,point,104,'纤维过渡之前'),ramp(inward,.101,7,'沿壁内缘'),ramp(.513,inward,8,'凸肩上限'),ramp(own_in[0],.42,6.9,'台阶前壁'),ramp(.822,own_in[0],9,'薄壳保护'),ramp(wall_depth,.692,8,'受支撑的表面'),inv(facet_ratio,'光滑片面'),ramp(.39,stable,6,'开敞台阶'),ramp(q[1],.036,11,'有近处外壁'),global_view)
   fine=m('SUBTRACT',fine,mul(exposed_lip,.085,'保留外肩亮度'),'外肩反射',True)
   # Shallow swept channel. The nearest arc only sees its own wall.
   open_arc=times(ramp(point,.467,91,'浅槽凹曲面'),ramp(.521,point,92,'离开凸缘'),ramp(.216,own_in[0],8,'背面开敞'),ramp(.35,wall_depth,7,'薄壁孔道'),ramp(own[2],.136,10,'局部形成弧线'),ramp(.071,sub(stable,own[2],'是否受覆盖'),21,'无外部覆盖'),ramp(.065,inward,22,'内侧开放'),global_view)
   arc_light=sub(mul(ramp(.128,q[0],10,'近处开口'),.107,'外弧微光'),mul(ramp(q[0],.057,10,'靠近内侧'),.059,'弧线根部'),'扫掠角度')
   fine=m('SUBTRACT',fine,mul(open_arc,arc_light,'薄壁明暗'),'薄圆沟槽',True)

   # Preserve low-coverage highlights on broad metal faces, but not
   # when the inward wall is closed by the neighbouring part.
   bevel_light=times(ramp(point,.513,104,'宽弧起点'),ramp(.547,point,94,'宽弧终点'),ramp(back[1],.672,7,'宽弧厚度'),ramp(.16,q[3],10,'开敞弧段'),ramp(.535,fine,8,'亮面反射'),ramp(.145,sub(back[0],own_in[0],'交接厚度'),10,'凸面限定'),global_view)
   fine=m('SUBTRACT',fine,mul(bevel_light,.041,'凸弧微光'),'宽弧表面',True)
   # A sparse open side on a round strand should not lose its highlight
   # when its middle cone is more densely sampled.
   thread_side=times(curve_contact,ramp(back[1],.81,9,'连续线芯'),ramp(back[0],.58,7,'细股内弧'))
   open_side=mul(ramp(.146,q[3],14,'弧面开口'),.023,'外侧微光')
   attached=times(ramp(q[3],.092,13,'交搭背光'),ramp(.35,q[3],8,'轻触状态'),ramp(back[0],.781,10,'细交点'),.021)
   fine=m('SUBTRACT',fine,mul(thread_side,sub(open_side,attached,'正背面过渡'),'横向弧度'),'线股透气感',True)

   # Keep angular detail in sparse contacts when the tracing radius
   # ends between the first and second strands.
   short_light=times(curve_contact,ramp(.881,back[1],12,'短距离接触'),ramp(.157,q[3],12,'低密度纤维'),.038)
   filament=times(thread_side,ramp(.056,q[3],26,'纤维反光'),.024)
   fine=m('SUBTRACT',fine,add(short_light,filament,'线股开口'),'短半径线股高光',True)

   # Dense winding casts a continuous side shadow until the rear face
   # closes it. Interleaved detail stays visible at the crossing.
   side_fold=times(ramp(q[3],.268,8,'交叉弧线'),ramp(.753,q[3],9,'留出封闭处'),.012)
   dense_fold=times(ramp(q[3],.715,10,'紧密弯折'),.021)
   fine=m('ADD',fine,mul(thread_side,sub(side_fold,dense_fold,'交叠转折'),'弯曲线股侧面'),'交叉纹理平衡',True)

   # A partially visible back wall softens the crossing. Keep the
   # stronger shadow where the opposite strand is out of reach.
   weave_close=times(curve_contact,ramp(.865,back[1],9,'短程内侧'),ramp(q[3],.32,6,'密集交叉'))
   close_turn=sub(mul(ramp(back[1],.302,6,'短距内壁可见'),.031,'部分交叠'),.008,'交点形状')
   fine=m('SUBTRACT',fine,mul(weave_close,close_turn,'近处受光面'),'近交叉协调',True)
   # Restore the return from curved fibres where the normal at a facet
   # and the smooth normal disagree. Shared, bounded response in object
   # scale, with no texture, camera, UV or object identification.
   ridge_light=ramp(fine,.5,3,'纤维暗部')
   thin_gap=ramp(.24,q[3],6,'小开口远距')
   mid_gap=ramp(.28,q[2],5,'小开口中距')
   depth_change=ramp(sub(q[3],q[1],'线股遮挡变化'),.03,6,'交叉深度变化')
   peak_shape=ramp(point,.554,48,'弧顶起伏')
   thin_wall=ramp(.805,back[0],8,'交叉薄壁')
   soft_edge=ramp(.36,crest,4,'圆滑边缘')
   # Use the existing AO cones. Multiply-add avoids a chain of separate
   # scale and offset nodes, and each partial sum remains editable.
   fibre_terms=[1.,fine,mul(fine,fine,'密度平方'),q[3],q[2],q[1],q[0],back[0],crest,facet,micro_facet,inward,peak_shape,depth_change,thin_gap,mid_gap,ridge_light,thin_wall,soft_edge]
   fibre_terms+=[mul(t,fine,'弧面遮蔽量') for t in (thin_wall,mid_gap,thin_gap,depth_change,peak_shape,crest,inward,facet)]
   fibre_terms+=[ramp(.065,q[2],24,'中距透光'),ramp(.055,q[3],28,'远距透光'),ramp(.08,q[1],16,'近距透光'),ramp(.09,q[0],14,'贴面透光'),ramp(.3,fine,4,'弧面高亮'),ramp(.9,back[1],10,'交界透光'),ramp(fine,.74,5,'弧面暗斑'),ramp(q[3],.58,4,'远距遮蔽'),ramp(q[2],.33,5,'中距遮蔽'),mul(back[0],crest,'线芯侧面'),mul(back[0],peak_shape,'线芯顶部'),0.,mul(crest,thin_gap,'弧线留白'),ramp(sub(q[2],facet,'内收量'),.008,8,'弧面阴影'),ramp(sub(facet,q[2],'外放量'),.008,8,'弧面反光')]
   gains=(-0.003289, 0.328874, 0.326224, -0.246476, 0.142497, -0.10033, -0.027896, -0.175006, -0.172095, -0.164966, 0.161886, -0.193481, -0.170776, 0.118497, 0.01408, 0.007186, 0.036547, -0.077878, 0.020791, 0.090746, -0.078285, -0.181525, -0.003556, -0.049277, 0.209295, -0.066995, 0.114121, 0.050613, 0.059791, -0.003831, 0.024056, -0.095274, 0.249958, -0.033398, -0.017145, 0.062806, -0.137739, 0.251106, 0.0, 0.17365, 0.078959, -0.154672)
   assert len(gains)==len(fibre_terms)
   def accumulate(items):
    value=items[0][1] if items[0][0]==1. else mul(*items[0],'交点起始值')
    for j,(feature,k) in enumerate(items[1:]):
     if not k and j==37:continue
     node=g.node('ShaderNodeMath','交织响应 %02d'%(j+1));node.operation='MULTIPLY_ADD'
     g.feed(feature,node.inputs[0]);g.feed(k,node.inputs[1]);g.feed(value,node.inputs[2]);value=node.outputs[0]
    return value
   delta=accumulate(list(zip(fibre_terms,gains)))
   limited_delta=m('MAXIMUM',m('MINIMUM',delta,.165,'开口受光上限'),-.165,'开口阴影下限')
   fine=m('SUBTRACT',fine,mul(mul(thread_side,1.,'线股融合度'),limited_delta,'密集弧面响应'),'保留交叉细纹',True)
   # Distinguish the flat surface facing two near walls from a curved
   # bevel under an overhang. Do not add to an already closed shadow.
   pocket=times(ramp(point,.514,155,'内凹台肩'),ramp(.54,point,111,'弧缘阈值'),ramp(wall_depth,.554,8,'孔壁支撑'),ramp(own[2],.254,8,'窄面自身遮蔽'),ramp(q[1],.237,8,'斜壁接触'),ramp(.19,sub(q[3],q[1],'斜壁的远近差'),10,'近壁范围'),global_view)
   lip_floor=times(inv(facet_ratio,'浅面筛选'),ramp(q[0],.129,7.9,'平面向内'),ramp(.653,stable,8,'平面上方留白'),ramp(.121,inward,15,'薄边开口'),ramp(own_in[0],.164,9,'底部内侧'),ramp(.538,own_in[0],10,'平面内缘'),ramp(.935,wall_depth,9,'窄壁后方'))
   lip_arc=times(facet_ratio,ramp(.332,own_in[0],10,'狭角短壁'),ramp(wall_depth,.737,9,'曲面后壁'),ramp(stable,.367,8,'斜面前缘'),ramp(.777,stable,10,'遮盖上界'),ramp(.259,inward,10,'背部开口'))
   relief_limit=m('MAXIMUM',0.,sub(.913,fine,'窄角剩余量'),'排除已暗的凹处')
   fine=m('ADD',fine,times(pocket,add(mul(lip_floor,.927,'面内暗角'),mul(lip_arc,.769,'斜壁暗角'),'交接棱角'),relief_limit),'开口边缘稳定',True)

   # On a stepped wall the main remaining error is on the bright side
   # of the bevel. The fully enclosed floor has a different response.
   bank=times(ramp(point,.501,83,'内壁凸弧'),ramp(.559,point,98,'内壁弧度限制'),ramp(crest,.27,3.1,'内壁弧面'),ramp(inward,.219,7,'相邻面遮蔽'),ramp(.143,own[2],12,'对向遮蔽'),ramp(sub(back[0],own_in[0],'槽面背侧差'),.068,9,'重合背面'),global_view)
   low_side=times(ramp(.541,point,144,'转折凹侧'),ramp(.197,stable,10,'稀疏槽缘'))
   high_side=times(ramp(point,.531,110,'转折凸侧'),ramp(stable,.102,12,'有外侧面'),ramp(.547,stable,8.3,'通道未闭合'))
   ending=times(ramp(stable,.49,9,'通道末端'),ramp(q[0],.336,9,'斜面贴合处'))
   bank_delta=sub(add(mul(low_side,.068,'反角加深'),mul(ending,.083,'接触加深'),'两侧收暗'),mul(high_side,.033,'面向亮处'),'转折形状')
   fine=m('ADD',fine,mul(bank,bank_delta,'狭缝明暗'),'保留槽底',True)
   step_foot=times(arc_inside,ramp(.318,stable,8,'转角露出'),ramp(.302,inward,8,'转角前缘'))
   fine=m('ADD',fine,mul(step_foot,.068,'高低差响应'),'凹角过渡',True)
   # Guarantee that an isolated, outward-facing surface stays clean.
   evidence=m('MULTIPLY',add(stable,q[3],'有效遮挡'),128.,'外侧接触可见性',True)
   fine=mul(fine,g.mix(global_view,1.,m('MAXIMUM',evidence,ramp(back[2],.01,32.,'内部几何'),'表面存在'),'保留隔离选择'),'保留空白表面')
  combined=m('ADD',base,mul(blend,m('SUBTRACT',fine,base,'细节增量'),'细节影响'),'分层遮挡',True)
  return m('POWER',combined,ang,'锥角响应')
 def fade(q):
  return inv(m('POWER',inv(q,'透光部分'),corrected,'强度曲线'),'积灰量')
 weight=mul(texture,m('GREATER_THAN',radius,0,'半径有效'),'纹理权重')
 align=m('MAXIMUM',v('DOT_PRODUCT',vec,n,'方向一致性'),0,'偏置正面')
 occ_bias=g.mix(m('GREATER_THAN',space,.5,'世界或物体空间'),align,g.mix(.19,1,align,'世界方向权重'),'空间衰减')
 # Practical output: object choice remains independent of the reference
 # renderer's tolerance-dependent transitions.
 valid=m('GREATER_THAN',tol,0.,'零容差关闭积灰')
 reverse=mul(rev,1/3,'法线反转份额')
 trans=m('DIVIDE',m('SUBTRACT',tol,.008,'容差偏移'),.002,'连续过渡',True)
 inner_w=m('ADD',reverse,mul(trans,2/3,'容差内侧份额'),'连续内侧权重',True)
 def amount(a,b,w,free,all_objects=1.):
  return fade(g.mix(w,response(a,back=b,free=free,global_view=all_objects),response(b,True),'内外遮挡'))
 # Empirical Octane 2027.1 compatibility profile. This is an observed
 # input-response mapping, not a claim about Octane's internal implementation.
 # Round to a binary16 grid with ties-to-even, including the subnormal interval.
 safe=m('MAXIMUM',tol,2**-14,'避免零对数')
 exp=m('FLOOR',m('LOGARITHM',safe,2,'容差量级'),lab='指数')
 spacing=m('POWER',2,m('SUBTRACT',exp,10,'十位分数'),'半精度间隔')
 real=div(tol,spacing,'间隔数')
 low=m('FLOOR',real,lab='整数部分')
 frac=m('FRACT',real,lab='小数部分')
 odd=m('MODULO',low,2,'整数奇偶')
 midpoint=m('COMPARE',frac,.5,'恰好在中点')
 midpoint.node.inputs[2].default_value=0.000001
 up=g.mix(midpoint,m('GREATER_THAN',frac,.5,'超过半格'),odd,'中点向偶数')
 index=add(low,up,'容差采样位置')
 def band(step,lab):
  return m('MODULO',m('FLOOR',div(index,step,lab+'周期'),lab=lab+'区间'),2,lab)
 self_on=band(8,'对照自身');other_on=band(16,'对照其他')
 inside_on=band(4,'内侧区间');extra=band(64,'特殊暗区')
 def pick(glob,only):
  return [g.mix(self_on,mul(other_on,m('SUBTRACT',x,y,'仅其他近似',True),'其他范围'),g.mix(other_on,y,x,'自身或全部'),'按容差联动') for x,y in zip(glob,only)]
 oc_factor=m('ADD',reverse,mul(inside_on,2/3,'内侧混合'),'对照内侧份额',True)
 normal=amount(pick(outer,own),pick(inner,own_in),oc_factor,m('MAXIMUM',mul(self_on,other_on,'全场条件'),mul(arc,slope,'细弧自身'),'细节覆盖'),mul(self_on,other_on,'联合细节'))
 # Model the special interval as self thickness. The secondary
 # gate follows the band changes seen on disconnected test cards.
 perm=m('MAXIMUM',band(32,'次级区间'),band(128,'高位区间'),'允许组合对象')
 ok=g.mix(other_on,1,perm,'全场条件')
 gate=mul(mul(self_on,ok,'特殊区间自身'),inv(inside_on,'特殊区间外侧'),'厚度条件')
 shadow=mul(gate,dot(own_in,(.31,.425,.048),'自身厚度近似'),'暗区表面')
 profile=g.mix(extra,normal,inv(shadow,'暗区遮蔽'),'对照区间')
 # The measured object response and strict isolation are both evaluated.
 # Only the primary output follows this control. Bias and texture remain active.
 isolation=amount(outside,inside,inner_w,m('MAXIMUM',m('LESS_THAN',mode,.5,'全场模式'),mul(arc,slope,'细弧独立'),'手动范围覆盖'),m('LESS_THAN',mode,.5,'全场细面'))
 enabled=m('GREATER_THAN',mode,.5,'指定对象')
 linked=mul(enabled,inv(separate,'联动强度'),'范围联动')
 # No outside dirt where every external trace missed.
 only_other=m('GREATER_THAN',mode,1.5,'仅其他物体')
 coverage=m('MULTIPLY',other[3],14.,'光线覆盖',True)
 isolation=mul(isolation,g.mix(mul(only_other,inv(inner_w,'外侧比例'),'外部限制'),1.,coverage,'外部命中保护'),'阻止自身泄漏')
 # Restore weak contacts at low coverage and limit the overlap of near hits.
 # The correction vanishes for a miss, a self-only trace and a reversed cone.
 outer_weight=mul(mul(only_other,inv(inner_w,'正向射线'),'正面外件'),inv(blend,'基础采样比例'),'保留外件细节')
 foot=m('MULTIPLY',other[3],28,'外件命中量',True)
 light=mul(foot,inv(mul(other[3],6.6,'近遮挡强度'),'零星遮挡'),'浅层遮挡')
 tight=m('MULTIPLY',m('SUBTRACT',inner[0],.70,'薄壁内层'),4.6,'薄件交叠',True)
 broadangle=m('MULTIPLY',m('SUBTRACT',point,.535,'侧弧起点'),69,'外侧弧度',True)
 bent=mul(crest,broadangle,'外部弧面')
 over=mul(m('MULTIPLY',m('SUBTRACT',other[3],.09,'重叠起点'),5.4,'密集外件',True),inv(mul(other[0],1.22,'贴面限制'),'保留贴面'),'邻近遮挡')
 smoothplate=mul(broadangle,inv(mul(crest,3,'保护弧面'),'平面保留'),'薄件平面')
 soften=add(mul(bent,add(.018,mul(tight,.085,'细弧边缘'),'圆弧外层'),'曲面透光'),mul(mul(smoothplate,inv(m('MULTIPLY',m('SUBTRACT',other[3],.26,'远层界限'),5,'保留大面积遮挡',True),'连续遮挡'),'稀疏平面'),.041,'浅凹外层'),'透光修正')
 strength=mul(isolation,inv(isolation,'剩余光线'),'积灰范围')
 extfix=add(mul(light,.027,'微弱外件'),m('SUBTRACT',mul(foot,.006,'外件底色'),mul(over,soften,'重叠边缘'),'外层平衡'),'外件过渡')
 # A very short inside trace separates lapped thin strands from an exposed cord.
 thin_contact=mul(bent,m('MULTIPLY',m('SUBTRACT',inner[0],.768,'薄弧下界'),7.5,'纤维外侧',True),'仅外部细线')
 crossed=m('MULTIPLY',m('SUBTRACT',inward,.052,'薄弧接触'),7.,'贴合弧面',True)
 deep_hit=m('MULTIPLY',m('SUBTRACT',outer[3],.39,'深部外侧'),5.,'重叠遮挡',True)
 extfix=add(extfix,mul(mul(thin_contact,foot,'有外件命中'),m('SUBTRACT',mul(crossed,.047,'相接外件'),mul(deep_hit,.047,'密集线股'),'线股外件'),'交叠细节'),'细线隔离')
 strand_foot=mul(bent,mul(m('MULTIPLY',other[3],23,'边缘覆盖率',True),inv(mul(other[3],3.8,'近缘保护'),'远缘限定'),'局部边缘'),'相邻线股')
 extfix=add(extfix,mul(strand_foot,.009,'远缘浓度'),'纤维末端')
 isolation=m('ADD',isolation,mul(outer_weight,mul(extfix,m('MULTIPLY',strength,12,'边缘保护',True),'保留强度范围'),'控制外件范围'),'外侧合成',True)
 main=g.mix(linked,isolation,profile,'对象隔离与联动')
 result=mul(weight,mul(valid,mul(main,occ_bias,'方向控制'),'容差启用'),'纹理控制')
 g.out('污渍',inv(result,'积灰处暗'),'接缝暗。容差 0.001 默认贴近 OC 范围，要排除邻件请把对象隔离度设为 1。')
 g.out('白色积灰',result,'缝隙亮。等于 1 减去污渍。')
 oc=mul(weight,profile,'对照纹理')
 g.out('OC 2027.1 对照',inv(oc,'对照明暗'),'仅针对本机 2027.1 实测。容差会联动对象范围及内外侧，忽略包含对象和偏置。暗区与开放表面为近似。')
 retune(g.t)
 tweaks(g.t)
 from refine import apply
 apply(g.t)
 return g.t
def build():return {'dirt_texture':dirt(),'falloff_map':fall()}

def retune(t):
 # The paired response functions use the same geometric controls.
 report=[]
 for label,idx,before,after,num in [['深槽目标', 0, 0.873, 0.877, 2], ['内角过渡', 1, 0.094, 0.116, 2], ['局部接触起点', 1, 0.001, 0.023, 2], ['板内侧缘起点', 0, 0.766, 0.81, 2], ['小斜面暗线', 1, 0.092, 0.166, 2], ['凸弧微光', 1, 0.041, 0.026, 2], ['保留深处孔底起点', 0, 0.782, 0.616, 2], ['低密度纤维', 1, 12, 5.12, 2], ['贴面起点', 1, 0.233, 0.194, 2], ['槽边内转起点', 0, 0.541, 0.5425, 2], ['内侧 · 自身 · 远', 'ao', 24, 8, 1], ['外侧 · 全场 · 中', 'ao', 72, 64, 1], ['内侧 · 自身 · 中', 'ao', 76, 78, 1], ['纤维分面 · 真法线', 'ao', 61, 43, 1], ['纤维反光起点', 0, 0.056, 0.028, 2], ['纤维反光', 1, 26, 43, 2], ['弧面开口起点', 0, 0.146, 0.091, 2], ['弧面开口', 1, 14, 23, 2], ['外侧微光', 1, 0.023, 0.029, 2], ['线股转折', 1, 0.125, 0.171, 2], ['孔底融合', 1, 0.985, 0.999, 2], ['孔缘外沿起点', 0, 0.48, 0.526, 2], ['内侧 · 全场 · 远', 'ao', 24, 8, 1], ['短距棱面 · 内侧', 'ao', 24, 15, 1]]:
  nodes=[nd for nd in t.nodes if nd.label==label]
  assert len(nodes)==num,(label,len(nodes),num)
  for nd in nodes:
   if idx=='ao':
    assert nd.type=='AMBIENT_OCCLUSION' and nd.samples==before
    nd.samples=after
   else:
    socket=nd.inputs[idx]
    assert not socket.is_linked and abs(socket.default_value-before)<1.e-6,(label,idx,socket.default_value)
    socket.default_value=after
  report.append((label,before,after,num))
 return report

def tweaks(t):
 # The paired response functions use the same geometric controls.
 report=[]
 for label,idx,before,after,num in [['内侧 · 自身 · 中', 'ao', 78, 85, 1], ['内侧 · 自身 · 远', 'ao', 8, 6, 1], ['内侧 · 全场 · 远', 'ao', 8, 6, 1], ['接触加深', 1, 0.083, 0.055, 2], ['面向亮处', 1, 0.033, 0.031, 2], ['反角加深', 1, 0.068, 0.071, 2], ['高低差响应', 1, 0.068, 0.138, 2], ['保留外肩亮度', 1, 0.085, 0.109, 2], ['狭角短壁起点', 0, 0.332, 0.379, 2], ['斜壁暗角', 1, 0.769, 0.956, 2], ['浅孔明暗', 1, 0.044, 0.041, 2], ['深孔压暗', 1, 0.03, 0.025, 2], ['相邻面遮蔽起点', 1, 0.219, 0.316, 2], ['相邻面遮蔽', 1, 7, 9.8, 2], ['重合边内侧', 3, 0.954, 0.971, 2], ['重叠稳定度', 1, 0.976, 0.989, 2], ['孔内接触起点', 1, 0.002, 0.0007, 2], ['孔内接触', 1, 50, 58, 2], ['内壁保留', 1, 1.4, 1.36, 2], ['深槽目标', 0, 0.877, 0.8782, 2], ['内壁有出口起点', 0, 0.933, 0.936, 2], ['背部积灰', 0, 0.538, 0.545, 2], ['孔底低频明暗', 3, 0.874, 0.8758, 2], ['叠层孔底不变黑', 3, 0.863, 0.859, 2], ['平面过渡', 1, 0.923, 0.957, 2], ['近处有自身孔壁起点', 1, 0.068, 0.052, 2], ['底部有遮挡起点', 1, 0.098, 0.075, 2], ['底部有遮挡', 1, 12, 15, 2], ['交织响应 01', 2, -0.003289, -0.031713, 2], ['交织响应 01', 1, 0.328874, 0.469383, 2], ['交织响应 02', 1, 0.326224, 0.348552, 2], ['交织响应 03', 1, -0.246476, -0.343279, 2], ['交织响应 04', 1, 0.142497, 0.399325, 2], ['交织响应 05', 1, -0.10033, -0.117523, 2], ['交织响应 06', 1, -0.027896, -0.054674, 2], ['交织响应 07', 1, -0.175006, -0.168721, 2], ['交织响应 08', 1, -0.172095, -0.285443, 2], ['交织响应 09', 1, -0.164966, -0.483123, 2], ['交织响应 10', 1, 0.161886, 0.230882, 2], ['交织响应 11', 1, -0.193481, -0.20186, 2], ['交织响应 12', 1, -0.170776, -0.238526, 2], ['交织响应 13', 1, 0.118497, 0.167153, 2], ['交织响应 14', 1, 0.01408, 0.068918, 2], ['交织响应 15', 1, 0.007186, 0.009427, 2], ['交织响应 16', 1, 0.036547, 0.003675, 2], ['交织响应 17', 1, -0.077878, -0.086768, 2], ['交织响应 18', 1, 0.020791, 0.047374, 2], ['交织响应 19', 1, 0.090746, 0.126421, 2], ['交织响应 20', 1, -0.078285, -0.07852, 2], ['交织响应 21', 1, -0.181525, -0.334171, 2], ['交织响应 22', 1, -0.003556, -0.030624, 2], ['交织响应 23', 1, -0.049277, -0.0252, 2], ['交织响应 24', 1, 0.209295, 0.360999, 2], ['交织响应 25', 1, -0.066995, -0.167342, 2], ['交织响应 26', 1, 0.114121, 0.242721, 2], ['交织响应 27', 1, 0.050613, 0.070512, 2], ['交织响应 28', 1, 0.059791, 0.064986, 2], ['交织响应 29', 1, -0.003831, -0.017105, 2], ['交织响应 30', 1, 0.024056, 0.024463, 2], ['交织响应 31', 1, -0.095274, -0.067686, 2], ['交织响应 32', 1, 0.249958, 0.421829, 2], ['交织响应 33', 1, -0.033398, -0.045684, 2], ['交织响应 34', 1, -0.017145, -0.017196, 2], ['交织响应 35', 1, 0.062806, 0.077201, 2], ['交织响应 36', 1, -0.137739, -0.1853, 2], ['交织响应 37', 1, 0.251106, 0.311965, 2], ['交织响应 39', 1, 0.17365, 0.231757, 2], ['交织响应 40', 1, 0.078959, 0.106039, 2], ['交织响应 41', 1, -0.154672, -0.174637, 2]]:
  nodes=[nd for nd in t.nodes if nd.label==label]
  assert len(nodes)==num,(label,len(nodes),num)
  for nd in nodes:
   if idx=='ao':
    assert nd.type=='AMBIENT_OCCLUSION' and nd.samples==before
    nd.samples=after
   else:
    socket=nd.inputs[idx]
    assert not socket.is_linked and abs(socket.default_value-before)<1.e-6,(label,idx,socket.default_value)
    socket.default_value=after
  report.append((label,before,after,num))

 # Restrict the fibre response to exposed thin walls. A folded flange
 # has an immediately opposing surface, even though it is curved too.
 depth=next(nd for nd in t.nodes if nd.label=='近壁次数').outputs[0]
 def extra(label,op,x,y,clamp=False):
  step=t.nodes.new('ShaderNodeMath');step.label=label;step.operation=op;step.use_clamp=clamp
  for i,a in enumerate([x,y]):
   if isinstance(a,(int,float)):step.inputs[i].default_value=a
   else:t.links.new(a,step.inputs[i])
  step.width=205;step.select=False
  return step.outputs[0]
 nodes=[n for n in t.nodes if n.label=='线股融合度']
 assert len(nodes)==2
 for nd in nodes:
  original=nd.inputs[0].links[0].from_socket
  a=extra('线股背面间距','SUBTRACT',0.286,depth)
  b=extra('薄层间距','MULTIPLY',a,8.,True)
  k=extra('保留单股弧面','MULTIPLY',b,original)
  x,y=nd.location
  for j,v in enumerate([a,b,k]):
   v.node.location=(x-3*295+j*295,y-330)
  t.links.new(k,nd.inputs[0])
 # A small contact can end before the neighbouring filament. Reuse the
 # same curvature and cone measurements. No new AO samples or ray nodes.
 short_gain={0: 0.003365, 31: -0.154543, 41: -0.051103, 28: 0.075164, 18: 0.034406, 2: 0.339543, 9: -0.161952, 8: -0.187757, 40: 0.063052, 12: 0.013278, 7: -0.187112, 27: 0.018958, 37: 0.199709, 24: 0.177423, 10: 0.174466, 11: -0.258838, 3: 0.042465}
 find=lambda label:[e for e in t.nodes if e.label==label]
 def source(node,i=0):return node.inputs[i].links[0].from_socket
 for j,n in enumerate(find('保留交叉细纹')):
  nd=find('线股融合度')[j]
  # Read the input of the long cone selection, before the narrow wall check.
  linked=source(source(nd).node,1).node
  curved=source(source(linked).node)
  short_range=source(find('短距离接触起点')[j],1)
  a=extra('背面在范围内','SUBTRACT',.887,short_range)
  b=extra('短程圆弧','MULTIPLY',a,10.,True)
  q=extra('短程覆盖','MULTIPLY',curved,b)
  value=short_gain[0]
  for idx,k in short_gain.items():
   if not idx:continue
   nd=find('交织响应 %02d'%idx)[j]
   feature=source(nd)
   step=t.nodes.new('ShaderNodeMath');step.operation='MULTIPLY_ADD';step.label='短程分面 %02d'%idx
   t.links.new(feature,step.inputs[0]);step.inputs[1].default_value=k
   if isinstance(value,float):step.inputs[2].default_value=value
   else:t.links.new(value,step.inputs[2])
   value=step.outputs[0]
  a=extra('短程亮部限制','MINIMUM',value,.133)
  b=extra('短程暗部限制','MAXIMUM',a,-.133)
  correction=extra('短程交接','MULTIPLY',q,b)
  merged=extra('近远受光','ADD',source(n,1),correction)
  t.links.new(merged,n.inputs[1])
 # A narrow, closed seat has two edges with opposite lighting.
 # Near-rim pressure only acts on the inward side of the step.
 def ramp2(a,b,gain,key):
  return extra(key,'MULTIPLY',extra(key+'差','SUBTRACT',a,b),gain,True)
 def lands(*args):
  z=args[0]
  for y in args[1:]:z=extra('孔沿范围','MULTIPLY',z,y)
  return z
 for j,out in enumerate(find('保留空白表面')):
  def term(label,i=0):
   return source(find(label)[j],i)
  wall=term('孔壁支撑起点');y=term('底部内侧起点')
  q=term('平面向内起点');mid=term('斜面前缘起点');own=term('窄面自身遮蔽起点')
  p=term('弧缘阈值起点',1);c=find('棱面响应')[0].outputs[0]
  whole=find(('联合细节','全场细面')[j])[0].outputs[0]
  cut=lands(ramp2(wall,.927,20,'窄壁透光'),ramp2(p,.494,85,'座面弧度'),ramp2(.541,p,104,'内弧弯角'),ramp2(c,.213,3.75,'圆角内侧'),whole)
  bed=lands(ramp2(depth,0.183,8.5,'侧壁有效深度'),ramp2(y,.664,10,'近壁转折'),ramp2(own,.197,9,'内壁遮蔽'),ramp2(q,.204,8,'近端封闭'),ramp2(.734,mid,7,'排除叠层'))
  ledge=lands(ramp2(.194,mid,7,'受光侧'),ramp2(.748,y,10,'外侧透光'),ramp2(depth,.117,9,'离开平底'))
  diff=extra('内外侧照度','SUBTRACT',extra('窄壁暗处','MULTIPLY',bed,0.073),extra('朝光转角','MULTIPLY',ledge,0.023))
  pressure=extra('槽口前后层','MULTIPLY',cut,diff)

  # A raised rim may hide a fraction of the flat floor. Do not use this
  # response on the deep cut or the face exposed above the shoulder.
  floor_turn=lands(whole,ramp2(p,.509,111,'台肩曲线'),ramp2(.541,p,93,'台肩上缘'),ramp2(c,.082,4.7,'内侧圆弧'),ramp2(y,.517,9,'厚壁下方'),ramp2(.871,y,9,'台阶后方'),ramp2(wall,.821,14,'壁面连贯'),ramp2(1.013,wall,16,'底面可见度'),ramp2(.172,depth,12,'近端开放'),ramp2(.163,own,12,'圆面有空间'),ramp2(.254,mid,8,'中程有空间'),ramp2(mid,.019,17,'通道接缝'))
  dark=extra('环形底部半影','MULTIPLY',floor_turn,0.073)
  field=extra('孔内转折变化','ADD',pressure,dark)
  result=extra('槽口亮度过渡','ADD',source(out),field,True)
  t.links.new(result,out.inputs[0])
 # Separate a distant occluder from a nearby one on an open, curved
 # wall. Reuse the AO samples that are already active in this branch.
 slopes={0: 0.013855, 15: -0.126527, 24: -0.011008, 16: 0.188435, 23: -0.558137, 14: -0.332555, 11: 0.297277, 38: 0.189298, 12: -0.014586, 26: 0.139095, 9: -0.427231, 3: 0.635234, 41: -0.115868, 33: -0.1723, 21: 0.053581, 32: -0.092984, 36: -0.037199, 13: 0.178963, 22: -0.090664, 35: 0.119052, 17: -0.08672}
 def ramp3(a,b,c):return ramp2(a,b,c,'开敞弧面')
 def raw(what):
  return next(e.to_node for e in find(what)[0].outputs['AO'].links if e.to_node.label=='采样遮挡').outputs[0]
 a=raw('内侧 · 全场 · 近');b=raw('内侧 · 全场 · 中')
 u=raw('外侧 · 全场 · 极近');l=raw('外侧 · 全场 · 近');w=raw('外侧 · 全场 · 中');h=raw('外侧 · 全场 · 远')
 fac=find('分面接触')[0].outputs[0];c=find('棱面响应')[0].outputs[0];p=find('表面凹凸')[0].outputs['Pointiness']
 own=raw('外侧 · 自身 · 中')
 x0=lands(ramp3(p,.494,74),ramp3(.546,p,95),ramp3(.767,b,8),ramp3(.226,depth,8),ramp3(.336,own,9))
 for j,n in enumerate(find('保留空白表面')):
  whole=find(('联合细节','全场细面')[j])[0].outputs[0]
  f=find('近交叉协调')[j].outputs[0]
  main=[1.,f,h,w,l,u,a,b,c,fac,depth,own]
  options=[(p,.512,50),(c,.33,2.3),(h,.094,7),(.095,w,14),(a,.086,6),(b,.164,5),(None,.021,9),(f,.52,4),(.17,a,10),(.075,u,18)]
  used={}
  value=slopes[0]
  for idx,k in slopes.items():
   if not idx:continue
   if idx<len(main):signal=main[idx]
   else:
    q,r=divmod(idx-12,3)
    if q not in used:
     left,base,slope=options[q]
     if left is None:left=extra('弧面遮蔽差','SUBTRACT',h,w)
     used[q]=ramp3(left,base,slope)
    signal=used[q] if r==0 else extra('表面响应','MULTIPLY',used[q],f if r==1 else w)
   nd=t.nodes.new('ShaderNodeMath');nd.operation='MULTIPLY_ADD';nd.label='半开弧面 %02d'%idx
   t.links.new(signal,nd.inputs[0]);nd.inputs[1].default_value=k
   if isinstance(value,float):nd.inputs[2].default_value=value
   else:t.links.new(value,nd.inputs[2])
   value=nd.outputs[0]
  out1=extra('斜面反光限值','MINIMUM',value,.114)
  out2=extra('斜面暗部限值','MAXIMUM',out1,-.114)
  diff=lands(x0,whole,out2)
  final=extra('敞开内壁亮度','SUBTRACT',source(n),diff,True)
  t.links.new(final,n.inputs[0])
 # When the same curved surface encloses both sides of a contact,
 # restrain rare bright and dark misses using the existing AO probes.
 y1=raw('内侧 · 自身 · 中')
 def span(x,y,k):return ramp2(x,y,k,'近壁密接')
 contact=lands(span(p,.507,108),span(.54,p,122),span(y1,.544,9),span(own,.106,11))
 density=lands(contact,span(w,.671,9),span(l,.34,9),span(u,.211,8))
 opposed=lands(density,span(extra('近壁遮挡差','SUBTRACT',w,own),.069,8),span(depth,.103,7),span(.788,a,10))
 for j,n in enumerate(find('保留空白表面')):
  whole=find(('联合细节','全场细面')[j])[0].outputs[0]
  f=source(n)
  delta=extra('密接区偏差','SUBTRACT',.898,f)
  adj=lands(whole,opposed,.56,delta)
  t.links.new(extra('密接亮度稳定','ADD',f,adj,True),n.inputs[0])
 return report

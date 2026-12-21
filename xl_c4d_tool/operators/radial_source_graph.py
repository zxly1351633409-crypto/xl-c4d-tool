"""Private probe only: add an optional exact import table to the copied XL Basic Field.
The table stores converted source coordinates, never field weights. With no table,
a stale position, or a changed transform each original radial branch is retained.
"""
from . import radial_source_math as imp
SWITCH='使用导入的径向坐标'
TABLE='径向坐标来源'
POSITION='xl342_controller_local'
SENTINEL='xl342_imported'
def add_table(bpy,name,packet,state):
 local=packet.read(**state)
 if local is None:raise ValueError('invalid source table')
 mesh=bpy.data.meshes.new(name)
 mesh.from_pydata(state['positions'],[],[]);mesh.update()
 obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj)
 obj.hide_render=True;obj.display_type='WIRE'
 obj['xl_source_sha']=packet.source_hash.hex();obj['xl_import_revision']=packet.source_revision
 def store(key,vs):
  attr=mesh.attributes.new(key,'FLOAT_VECTOR','POINT')
  assert attr.name==key and len(attr.data)==len(vs)
  for elt,v in zip(attr.data,vs,strict=True):elt.vector=v
 store(POSITION,local)
 store('xl_radial_local_copy',local)
 sequence=mesh.attributes.new('xl_radial_row','INT','POINT')
 for i,value in enumerate(sequence.data):value.value=i
 for label,m in [('world',state['owner']),('control',state['controller'] if state['controller'] is not None else imp.IDENTITY)]:
  for i in range(4):store(f'xl342_{label}_{i}',[[row[i] for row in m[:3]]]*len(local))
 flag=mesh.attributes.new(SENTINEL,'INT','POINT')
 for v in flag.data:v.value=342
 mesh.update()
 return obj

def install(root,local_core,source_name):
 assert root.name.startswith('XL_基础域') and not root.get('xl342_installed')
 call=root.nodes['群组'];selector=root.nodes['C4D矩阵_LinearField既有判定']
 assert call.node_tree==selector.node_tree
 assert call.node_tree==local_core and not local_core.library and not root.library
 core=local_core
 radial,=[n for n in core.nodes if n.type=='GROUP' and n.label=='C4D径向域原生扇区']
 ports=('Position','整次迭代的控制器局部位置')
 assert all(len(radial.inputs[k].links)==1 for k in ports)
 nodes=root.nodes;links=root.links
 def socket(name,kind):
  s=root.interface.new_socket(name=name,in_out='INPUT',socket_type=kind)
  if kind=='NodeSocketBool':s.force_non_field=True;s.default_value=False
  return s.identifier
 enable=socket(SWITCH,'NodeSocketBool');table=socket(TABLE,'NodeSocketObject')
 vec=core.interface.new_socket(name='导入坐标',in_out='INPUT',socket_type='NodeSocketVector')
 vec.hide_value=True;vec.force_non_field=False
 valid=core.interface.new_socket(name='导入坐标有效',in_out='INPUT',socket_type='NodeSocketBool')
 valid.default_value=False;valid.force_non_field=False
 inp=core.nodes.new('NodeGroupInput');inp.location=(radial.location.x-740,radial.location.y-400)
 for i,k in enumerate(ports):
  to=radial.inputs[k];old=to.links[0].from_socket
  choose=core.nodes.new('GeometryNodeSwitch');choose.input_type='VECTOR';choose.label='仅在导入数据仍匹配时使用'
  choose.location=(radial.location.x-330,radial.location.y-450-i*235)
  core.links.new(old,choose.inputs['False']);core.links.new(inp.outputs[vec.identifier],choose.inputs['True'])
  core.links.new(inp.outputs[valid.identifier],choose.inputs['Switch']);core.links.new(choose.outputs['Output'],to)
  assert to.links[0].from_node==choose
 step=[0]
 def node(kind,label):
  n=nodes.new(kind);n.label=label;i=step[0];step[0]+=1
  n.location=(call.location.x-3200+(i//10)*265,call.location.y-2400-(i%10)*320)
  return n
 entry=node('NodeGroupInput','导入坐标选项')
 geometry,=[o for o in entry.outputs if o.type=='GEOMETRY']
 def use(a,b):
  if hasattr(a,'is_output'):links.new(a,b)
  else:b.default_value=a
 def math(op,a,b):
  n=node('ShaderNodeMath',op);n.operation=op;use(a,n.inputs[0]);use(b,n.inputs[1]);return n.outputs[0]
 def both(a,b):
  n=node('FunctionNodeBooleanMath','全部检查通过');n.operation='AND';use(a,n.inputs[0]);use(b,n.inputs[1]);return n.outputs[0]
 def eq(a,b):
  n=node('FunctionNodeCompare','数量相同');n.data_type='INT';n.operation='EQUAL'
  for v,key in [(a,'A'),(b,'B')]:
   s,=[i for i in n.inputs if i.enabled and i.type=='INT'and i.name==key];use(v,s)
  return n.outputs['Result']
 def check(a,b):
  n=node('ShaderNodeVectorMath','坐标逐项复核');n.operation='DISTANCE';use(a,n.inputs[0]);use(b,n.inputs[1])
  return math('LESS_THAN',n.outputs['Value'],1.e-18)
 def size(g,component):
  z=node('GeometryNodeAttributeDomainSize','检查点数');z.component=component
  use(g,z.inputs['Geometry']);return z.outputs['Instance Count' if component=='INSTANCES' else 'Point Count']
 src=node('GeometryNodeObjectInfo','导入时记录的局部坐标');src.transform_space='ORIGINAL'
 use(entry.outputs[table],src.inputs['Object']);src.inputs['As Instance'].default_value=False
 geo=src.outputs['Geometry'];index=node('GeometryNodeInputIndex','原点序').outputs['Index']
 def sample(value,ix,kind='FLOAT_VECTOR'):
  n=node('GeometryNodeSampleIndex','逐点读取源表');n.data_type=kind;n.domain='POINT';n.clamp=False
  use(geo,n.inputs['Geometry']);use(value,n.inputs['Value']);use(ix,n.inputs['Index']);return n.outputs['Value']
 def get(key,ix=0,kind='FLOAT_VECTOR'):
  n=node('GeometryNodeInputNamedAttribute',key);n.data_type=kind;n.inputs['Name'].default_value=key
  return sample(n.outputs['Attribute'],ix,kind)
 def named(label,kind):
  attr=node('GeometryNodeInputNamedAttribute',label)
  attr.data_type=kind;attr.inputs['Name'].default_value=label
  return attr.outputs
 # Validate the table on its own domain, before looking up any owner row.
 local=named(POSITION,'FLOAT_VECTOR');backup=named('xl_radial_local_copy','FLOAT_VECTOR')
 rank=named('xl_radial_row','INT')
 row_ok=both(both(local['Exists'],backup['Exists']),check(local['Attribute'],backup['Attribute']))
 row_ok=both(row_ok,both(rank['Exists'],eq(index,rank['Attribute'])))
 stats=node('GeometryNodeAttributeStatistic','确认整张坐标表未改动')
 stats.data_type='FLOAT';stats.domain='POINT'
 use(geo,stats.inputs['Geometry']);use(row_ok,stats.inputs['Attribute'])
 gate=both(entry.outputs[enable],eq(get(SENTINEL,0,'INT'),342))
 gate=both(gate,math('GREATER_THAN',stats.outputs['Min'],.5))
 if source_name:
  src_id=named(source_name,'INT')
  gate=both(gate,src_id['Exists'])
  sub=node('FunctionNodeIntegerMath','还原导入时点序');sub.operation='SUBTRACT'
  use(src_id['Attribute'],sub.inputs[0]);sub.inputs[1].default_value=1
  index=sub.outputs[0]
  gate=both(gate,eq(index,get('xl_radial_row',index,'INT')))
 count=size(geometry,'MESH')
 for component in ('POINTCLOUD','CURVE','INSTANCES'):count=math('ADD',count,size(geometry,component))
 gate=both(gate,eq(count,size(geo,'MESH')))
 pos=node('GeometryNodeInputPosition','当前载体及原表位置').outputs['Position']
 gate=both(gate,check(pos,sample(pos,index)))
 for label,name in [('world','C4D矩阵_owner世界矩阵'),('control','C4D矩阵_复用旧域控制器世界矩阵')]:
  dec=node('FunctionNodeSeparateMatrix','当前坐标系');use(nodes[name].outputs['Transform'],dec.inputs['Matrix'])
  for i in range(4):
   v=node('ShaderNodeCombineXYZ','坐标系列向量')
   for j in range(3):use(dec.outputs[f'Column {i+1} Row {j+1}'],v.inputs[j])
   gate=both(gate,check(v.outputs[0],get(f'xl342_{label}_{i}')))
 use(gate,call.inputs[valid.identifier]);use(get(POSITION,index),call.inputs[vec.identifier])
 assert not selector.inputs[valid.identifier].is_linked and not selector.inputs[valid.identifier].default_value
 root['xl342_installed']=True
 return dict(nodes=step[0],controls=[enable,table],ports=list(ports))

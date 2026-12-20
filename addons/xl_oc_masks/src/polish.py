"""Independent, deterministic layout and graph validation before saving assets."""
import bpy,collections
def layout(t):
 nodes=t.nodes;links=t.links
 for n in list(nodes):
  if n.type=='FRAME':nodes.remove(n)
 # Local fanouts keep distant controls readable. Every copy shares the interface.
 for n in list(nodes):
  if n.type!='GROUP_INPUT':continue
  if len([s for s in n.outputs if s.is_linked])>5:
   for port in list(n.outputs):
    if not port.is_linked:continue
    dup=nodes.new('NodeGroupInput');dup.label=port.name
    for edge in list(port.links):links.new(dup.outputs[port.name],edge.to_socket)
   nodes.remove(n)
 head=next(n for n in nodes if n.type=='GROUP_OUTPUT')
 prev={n:[] for n in nodes};follow={n:[] for n in nodes}
 for link in links:
  assert link.is_valid and link.from_socket.enabled and link.to_socket.enabled,(t.name,link.from_node.name,link.from_socket.name,link.to_node.name,link.to_socket.name)
  prev[link.to_node].append(link.from_node);follow[link.from_node].append(link.to_node)
 stages={}
 def depth(n):
  if n not in stages:stages[n]=1+max([depth(a) for a in prev[n]] or [-1])
  return stages[n]
 end=depth(head)
 assert len(stages)==len(nodes),(t.name,'dead',[n.name for n in nodes if n not in stages])
 for n in nodes:
  if not prev[n]:stages[n]=min(stages[x] for x in follow[n])-1
  for s in n.outputs:
   if not s.is_linked:s.hide=True
  if n.type=='GROUP_INPUT':n.width=195
  else:n.width=205
  if n.type in {'MATH','VECT_MATH','MIX','SEPARATE_XYZ','COMBINE_XYZ'} and all(s.is_linked for s in n.inputs if s.enabled and not s.hide):n.hide=True
  n.select=False
 groups=collections.defaultdict(list)
 for n in nodes:groups[stages[n]].append(n)
 def height(n):
  if n.hide:return 115
  if n.type=='GROUP_INPUT':return 120+sum(30 for s in n.outputs if s.is_linked)
  return 175+sum(49 if s.type in ['RGBA','VECTOR'] and not s.is_linked else 28 for s in n.inputs if s.enabled and not s.hide)+sum(25 for s in n.outputs if s.is_linked)
 def place(stage,order):
  h=sum(height(n) for n in order);pos=h/2
  for n in order:n.location=((stage-end/2)*295,pos);pos-=height(n)
 for stage in reversed(range(end+1)):
  def priority(n):
   return sum(x.location.y-32*prev[x].index(n) for x in follow[n])/max(1,len(follow[n]))
  place(stage,sorted(groups[stage],key=priority,reverse=True))
 for item in t.interface.items_tree:
  if item.item_type!='SOCKET':continue
  if item.in_out=='INPUT':assert any(n.outputs[item.name].is_linked for n in nodes if n.type=='GROUP_INPUT'),(t.name,item.name,'unused')
  else:assert head.inputs[item.name].is_linked,(t.name,item.name,'dead output')
 t.use_fake_user=True;t.color_tag='TEXTURE';t['xl_oc_revision']='oc2027.1-r14'
 if hasattr(t,'default_group_node_width'):t.default_group_node_width=270
 return {'nodes':len(nodes),'links':len(links),'ports':[p.name for p in t.interface.items_tree]}

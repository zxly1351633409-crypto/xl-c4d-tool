"""Narrow upgrade from the 20261104 generator-frame experiment. Keep the original modifier intact."""
import bpy
from .extrude_v6_migration import CURRENT, OLDER, ROOT, KEY, _inputs, _stored, _comparable, _write

OLD = "20261104-extrude-generator-coordinate-candidate-v1"
TAG = "xl_legacy_generator_uv_5061"

def _legacy_stack_block_reason(obj, group, source):
    """Only explain gates that already prevent the legacy replacement."""
    prior = source.node_group
    if len(obj.modifiers) != 1:
        return "无法升级。旧挤压位于多修改器列表。已保留原顺序和显示状态。"
    if group.get(KEY) != CURRENT:
        return "无法升级。当前 XL_挤压版本不匹配。旧修改器未改动。"
    if not obj.is_editable:
        return "无法升级。对象不可编辑。旧挤压状态未变。"
    if prior.library:
        return "无法升级。旧节点组来自链接库。旧挤压状态未变。"
    if prior.animation_data or obj.animation_data:
        return "无法升级。旧挤压含动画或驱动。旧挤压状态未变，避免动画通道静默失效。"
    if obj.override_library:
        return "无法升级。对象是库覆盖。旧挤压状态未变，避免写入覆盖数据。"
    if not prior.name.startswith(ROOT + " · 轮廓兼容候选"):
        return "无法升级。旧节点组的轮廓版本无法识别。旧修改器未改动。"
    if _inputs(prior) != EXPECTED:
        return "无法升级。旧节点组接口无法逐项对应。旧修改器未改动。"
    return None


def _legacy_pair_block_reason(obj, old, new, equal):
    """Called only after pair action declined to resume; never changes its gate."""
    if not obj.is_editable:
        return "无法升级。对象不可编辑。两个挤压版本均已保留。"
    if obj.animation_data:
        return "无法升级。对象含动画或驱动。两个挤压版本均已保留，避免动画通道静默失效。"
    if obj.override_library:
        return "无法升级。对象是库覆盖。两个挤压版本均已保留。"
    if old.node_group.animation_data or new.node_group.animation_data:
        return "无法升级。节点组含动画或驱动。两个挤压版本均已保留，避免动画通道静默失效。"
    if old.node_group.library or new.node_group.library:
        return "无法升级。节点组来自链接库。两个挤压版本均已保留。"
    if not equal:
        return "无法升级。旧版与投影版参数不一致。两个版本均已保留供核对。"
    return "无法升级。请只启用旧挤压后再升级。两个版本均已保留供核对。"

def restore_legacy_xy_caps(e, mesh, enabled):
    mk, op = e.make, e.op
    exists = mk('GeometryNodeInputNamedAttribute', ('Name','UVMap'), data_type='FLOAT_VECTOR')['Exists']
    box = mk('GeometryNodeBoundBox', ('Geometry',mesh))
    minx,miny,_ = mk('ShaderNodeSeparateXYZ', (0,box['Min']))
    maxx,maxy,_ = mk('ShaderNodeSeparateXYZ', (0,box['Max']))
    rx,ry = e.sub(maxx,minx),e.sub(maxy,miny)
    for check in (e.stat(mesh,exists,'Min'),op('GREATER_THAN',rx,1e-7),op('GREATER_THAN',ry,1e-7)):
        enabled = mk('FunctionNodeBooleanMath',(0,enabled),(1,check),operation='AND')[0]
    def on(domain,kind,value):
        return mk('GeometryNodeFieldOnDomain',('Value',value),domain=domain,data_type=kind)[0]
    normal = on('FACE','FLOAT_VECTOR',mk('GeometryNodeInputNormal')[0])
    nz = mk('ShaderNodeSeparateXYZ',(0,normal))[2]
    cap = on('CORNER','BOOLEAN',op('GREATER_THAN',op('ABSOLUTE',nz),.99999))
    x,y,_ = mk('ShaderNodeSeparateXYZ',(0,mk('GeometryNodeInputPosition')[0]))
    uv = mk('ShaderNodeCombineXYZ',(0,e.div(e.sub(x,minx),rx)),(1,e.div(e.sub(y,miny),ry)))[0]
    dst = mk('GeometryNodeStoreNamedAttribute',('Geometry',mesh),('Selection',cap),('Name','UVMap'),('Value',uv),domain='CORNER',data_type='FLOAT2')[0]
    return mk('GeometryNodeSwitch',(0,enabled),(1,mesh),(2,dst),input_type='GEOMETRY')[0]

def legacy_stack(obj, group):
    old = [m for m in obj.modifiers if m.type == 'NODES' and m.node_group is not None
           and m.node_group.get(KEY) == OLD and (m.show_viewport or m.show_render)]
    if not old:
        return False
    source = old[0]
    blocked = _legacy_stack_block_reason(obj, group, source)
    if blocked:
        raise RuntimeError(blocked)
    prior = source.node_group
    target = _inputs(group)
    names = {pair: k for k, pair in target.items()}
    if len(names) != len(target) or any(pair not in names for pair in EXPECTED.values()):
        raise RuntimeError("旧版生成器的参数无法唯一对应")
    values = {}
    for key, pair in EXPECTED.items():
        value, linked, name = _stored(source, key)
        values[names[pair]] = (_comparable(value), linked, name)
    for k, (_, tp) in target.items():
        if k not in values and tp != 'NodeSocketBool':
            raise RuntimeError("生成器出现未识别的额外参数")
    upgraded = next((g for g in bpy.data.node_groups if g.get(TAG)==OLD
                     and g.get(KEY)==CURRENT and not g.library and _inputs(g)==target
                     and g.get('xl_legacy_base')==group),None)
    made = upgraded is None
    active = None
    vis = source.show_viewport,source.show_render
    try:
        if made:
            upgraded = group.copy()
            upgraded.name = ROOT + " [旧版生成器投影]"
            _install(upgraded)
            upgraded[TAG] = OLD
            upgraded['xl_legacy_base'] = group
        active = obj.modifiers.new(name=ROOT, type="NODES")
        active.show_viewport = active.show_render = False
        active.node_group = upgraded
        for k in target:
            _write(active,k,values.get(k,(False,False,'')))
        active.show_in_editmode = source.show_in_editmode
        active.show_expanded = source.show_expanded
        source.show_viewport = source.show_render = False
        active.show_viewport,active.show_render = vis
        obj.update_tag()
    except Exception:
        source.show_viewport,source.show_render = vis
        if active is not None:
            obj.modifiers.remove(active)
        if made and upgraded is not None:
            bpy.data.node_groups.remove(upgraded)
        raise
    return True

EXPECTED = {'Socket_2': ('挤出距离', 'NodeSocketFloat'), 'Socket_3': ('起点封盖', 'NodeSocketMenu'), 'Socket_4': ('终点封盖', 'NodeSocketMenu'), 'Socket_5': ('平滑着色', 'NodeSocketMenu'), 'Socket_6': ('高级参数', 'NodeSocketMenu'), 'Socket_11': ('挤出方向', 'NodeSocketMenu'), 'Socket_12': ('实验分离封盖和UV', 'NodeSocketBool'), 'Socket_18': ('轮廓 UV 参考', 'NodeSocketObject'), 'Socket_19': ('轴向分段', 'NodeSocketInt'), 'Socket_20': ('C4D封盖圆角兼容（实验）', 'NodeSocketBool'), 'Socket_21': ('起始封盖圆角尺寸', 'NodeSocketFloat'), 'Socket_22': ('结束封盖圆角尺寸', 'NodeSocketFloat'), 'Socket_23': ('封盖圆角分段', 'NodeSocketInt'), 'Socket_24': ('C4D孔洞封盖倒角兼容（实验）', 'NodeSocketBool'), 'Socket_8': ('平滑角度', 'NodeSocketFloat'), 'Socket_9': ('轮廓细分', 'NodeSocketInt'), 'Socket_10': ('三角填充', 'NodeSocketMenu'), 'Socket_14': ('实验世界距离补偿', 'NodeSocketBool'), 'Socket_16': ('使用生成器坐标', 'NodeSocketBool'), 'Socket_17': ('生成器坐标对象', 'NodeSocketObject')}

class Ops:
 def __init__(self,g):self.g=g
 def link(self,a,b):
  if hasattr(a,'bl_idname'):
   if not self.g.links.new(a,b).is_valid:raise RuntimeError('旧版投影连线无效')
  else:b.default_value=a
 def node(self,kind,*args,**kw):
  q=self.g.nodes.new(kind)
  for k,v in kw.items():setattr(q,k,v)
  for k,v in args:self.link(v,q.inputs[k])
  return q
 def make(self,kind,*args,**kw):return self.node(kind,*args,**kw).outputs
 def op(self,kind,*args):return self.make('ShaderNodeMath',*enumerate(args),operation=kind)[0]
 def vec(self,kind,a,b=None):
  v=self.make('ShaderNodeVectorMath',*enumerate([a]if b is None else [a,b]),operation=kind)
  return v['Value' if kind in ('DISTANCE','DOT_PRODUCT','LENGTH')else 'Vector']
 def read(self,k,kind='INT'):return self.make('GeometryNodeInputNamedAttribute',('Name',k),data_type=kind)['Attribute']
 def stat(self,geo,v,mode,sel=True):
  return self.make('GeometryNodeAttributeStatistic',('Geometry',geo),('Attribute',v),('Selection',sel),domain='POINT',data_type='FLOAT')[mode]
 def add(self,a,b):return self.op('ADD',a,b)
 def sub(self,a,b):return self.op('SUBTRACT',a,b)
 def mul(self,a,b):return self.op('MULTIPLY',a,b)
 def div(self,a,b):return self.op('DIVIDE',a,b)

def _install(g):
 old={n.as_pointer()for n in g.nodes}
 e=Ops(g);mk=e.make;op=e.op;vec=e.vec
 def flag(kind,*s):return mk('FunctionNodeBooleanMath',*enumerate(s),operation=kind)[0]
 def both(x,*more):
  for y in more:x=flag('AND',x,y)
  return x
 def inv(x):return flag('NOT',x)
 def eq(x,y):return op('COMPARE',x,y,.1)
 dst=next(n for n in g.nodes if n.type=='GROUP_OUTPUT'and n.is_active_output).inputs[0]
 mesh=dst.links[0].from_socket
 p=mk('NodeGroupInput');raw=p['几何数据']
 code=g.nodes['XL_Extrude_Direction_Menu'].outputs[0];xa=eq(code,2.);ya=eq(code,0.);za=eq(code,1.)
 pos=mk('GeometryNodeInputPosition')[0];x,y,z=mk('ShaderNodeSeparateXYZ',(0,pos))
 index=mk('GeometryNodeInputIndex')[0]
 nxt=mk('GeometryNodeOffsetPointInCurve',('Point Index',index),('Offset',1))['Point Index']
 neighbor=mk('GeometryNodeFieldAtIndex',('Index',nxt),('Value',pos),data_type='FLOAT_VECTOR',domain='POINT')[0]
 a,b,_=mk('ShaderNodeSeparateXYZ',(0,neighbor));area=e.stat(raw,e.sub(e.mul(x,b),e.mul(y,a)),'Sum')
 count=mk('GeometryNodeAttributeDomainSize',('Geometry',raw),component='CURVE')
 active=both(za,p['实验分离封盖和UV'],inv(p['实验世界距离补偿']),inv(p['使用生成器坐标']),
             inv(p['使用 C4D 等比封盖 UV']),inv(p['四边轮廓采用 C4D 贴图和面序']),
             g.nodes['菜单切换'].outputs[0],g.nodes['菜单切换.001'].outputs[0],inv(g.nodes['菜单切换.004'].outputs[0]),
             op('GREATER_THAN',p['轴向分段'],1.5),eq(p['轮廓细分'],0.),op('GREATER_THAN',p['挤出距离'],1.e-6),
             eq(count['Spline Count'],1.),eq(count['Point Count'],4.),eq(e.stat(raw,eq(e.read('curve_type'),1.),'Min'),1.),
             e.stat(raw,mk('GeometryNodeInputSplineCyclic')[0],'Min'),op('LESS_THAN',e.stat(raw,z,'Range'),1.e-6),op('GREATER_THAN',area,1.e-8))
 for label in ('保持输入轮廓坐标','保留分离实例','C4D封盖圆角兼容（实验）','C4D孔洞封盖倒角兼容（实验）'):
  active=both(active,inv(p[label]))
 mapped=restore_legacy_xy_caps(e,mesh,active)
 e.link(mapped,dst)
 fresh=[n for n in g.nodes if n.as_pointer()not in old]
 frame=g.nodes.new('NodeFrame');frame.label='旧版生成器 · 保留局部封盖投影';frame.location=(-3200,-34400)
 for i,n in enumerate(fresh):n.parent=frame;n.location=(i%16*240,-(i//16)*380)
 if any(not l.is_valid for l in g.links):raise RuntimeError('旧版投影连线检查失败')


def legacy_pair_action(old_view, old_render, new_view, new_render, unchanged, editable):
    def _is_bool(value):
        return type(value) is bool

    def _hold():
        return ("hold", False, False)

    args = (old_view, old_render, new_view, new_render, unchanged, editable)
    if not all(_is_bool(item) for item in args):
        return _hold()

    old_any = old_view or old_render
    new_any = new_view or new_render

    if (not old_any) and new_any:
        return ("keep", new_view, new_render)

    if old_any and (not new_any) and unchanged and editable:
        return ("resume", old_view, old_render)

    return _hold()


def _projected_revision(tree):
    # Only the explicitly marked projection paired with its generator is
    # resumable. A newer library must not insert a third stack entry.
    revision = tree.get(KEY)
    base = tree.get('xl_legacy_base')
    return (tree.get(TAG) == OLD and isinstance(revision, str)
            and (revision == CURRENT or revision in OLDER)
            and isinstance(base, bpy.types.GeometryNodeTree) and base != tree
            and base.get(KEY) == revision and base.get(TAG) is None
            and not base.library and not base.override_library
            and _inputs(base) == _inputs(tree))


def handle_legacy_pair(obj):
    mods = list(obj.modifiers)
    if not any(m.type=='NODES' and m.node_group is not None and m.node_group.get(TAG)==OLD for m in mods):
        return False
    if len(mods)!=2 or any(m.type!='NODES' or m.node_group is None for m in mods):
        raise RuntimeError("无法升级。旧挤压位于多修改器列表。已保留原顺序和显示状态。")
    old, new = mods
    if (old.node_group.get(KEY)!=OLD or _inputs(old.node_group)!=EXPECTED
            or not _projected_revision(new.node_group)):
        raise RuntimeError("无法升级。挤压备份或投影来源不匹配，两个版本均未改动。")
    ports = {v:k for k,v in _inputs(new.node_group).items()}
    def snapshot(mod,key):
        value, use, name = _stored(mod,key)
        return _comparable(value), use, name
    equal = all(pair in ports and snapshot(old,k)==snapshot(new,ports[pair])
                for k,pair in EXPECTED.items())
    editable = bool(obj.is_editable and not obj.animation_data and not obj.override_library
                    and not old.node_group.animation_data and not new.node_group.animation_data
                    and not old.node_group.library and not new.node_group.library)
    previous = (old.show_viewport,old.show_render,new.show_viewport,new.show_render)
    action, view, render = legacy_pair_action(*previous, equal, editable)
    if action == "keep":
        return True
    if action != "resume":
        raise RuntimeError(_legacy_pair_block_reason(obj, old, new, equal))
    try:
        old.show_viewport = old.show_render = False
        new.show_viewport, new.show_render = view, render
        obj.update_tag()
    except Exception:
        old.show_viewport,old.show_render,new.show_viewport,new.show_render = previous
        raise
    return True

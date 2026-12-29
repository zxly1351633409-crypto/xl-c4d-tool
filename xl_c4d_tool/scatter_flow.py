"""Splice native fields at existing XL branch points. Only copied roots are wired."""
import bpy
from .scatter_upgrade import Graph,setup,src,socket,density,trim,rotation,ROOTS,VERSION,TAG,Z

def targets(socket):
    return [l.to_socket for l in socket.links]

def weight(g,p):
    # Share the actual channel/inversion logic. The old threshold gates remain independent.
    node=g.t.nodes['权重纹理遮罩']
    sub=node.node_tree.copy()
    sub.name='XL_散布 · 原遮罩与连续值'
    end=next(n for n in sub.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    for name,key in [('顶点权重','比较'),('纹理权重','比较.001')]:
        socket(sub,name,'F',out=True)
        sub.links.new(src(sub.nodes[key].inputs['A']),end.inputs[name])
    node.node_tree=sub
    channel=g.menu('权重来源',[('无',0),('XL 域或属性',1),('顶点组',2),('纹理',3)])
    g.weight_active=g.math('GREATER_THAN',channel,0)
    painted=g.sw('FLOAT',g.math('GREATER_THAN',channel,2),node.outputs['顶点权重'],node.outputs['纹理权重'])
    field=g.attr(p['域属性名'])
    selected=g.sw('FLOAT',g.math('GREATER_THAN',channel,1),field,painted)
    value=g.sw('FLOAT',g.weight_active,1.,selected)
    w=g.math('MAXIMUM',0.,g.math('MINIMUM',value,1.))
    pts=g.store(node.outputs['几何数据'],'xl_scatter_weight',w,'FLOAT')
    pts=g.store(pts,'xl_scatter_weight_active',g.weight_active,'BOOLEAN')
    # Independent streams for soft selection and truncation. Reusing the sorting
    # variate would make a half-grey region just as dense as white after trimming.
    density_seed=g.fn('FunctionNodeIntegerMath',{0:p['种子'],1:73241},operation='ADD')
    draw=g.fn('FunctionNodeRandomValue',{'Seed':density_seed},'Value',data_type='FLOAT')
    reject=g.fn('FunctionNodeCompare',{'A':draw,'B':w},data_type='FLOAT',operation='GREATER_EQUAL')
    reject=g.boolean('AND',reject,g.math('LESS_THAN',w,1.))
    return g.fn('GeometryNodeDeleteGeometry',{'Geometry':pts,'Selection':g.boolean('AND',p['权重影响密度'],reject)},domain='POINT',label='连续密度筛选')

def sampled_points(g,p,full):
    ns=g.t.nodes
    core=g.group('表面采样预算',[('几何数据','G'),('目标数量','I'),('采样倍率','I'),('候选密度','>F')],density)
    proposal=g.sub(core,{k:p[k] for k in ['几何数据','目标数量','采样倍率']},'按表面积分配候选')['候选密度']
    d=g.sw('FLOAT',p['按数量'],p['密度'],proposal)
    for node in tuple(ns):
        if node.bl_idname!='GeometryNodeDistributePointsOnFaces':continue
        g.put(node.inputs['Density' if node.distribute_method=='RANDOM' else 'Density Max'],d)
        original=targets(node.outputs['Points'])
        pts=g.store(node.outputs['Points'],'xl_scatter_normal',node.outputs['Normal'],'FLOAT_VECTOR')
        g.replace(original,pts)
    if full:
        dest=targets(ns['权重纹理遮罩'].outputs['几何数据'])
        base=weight(g,p)
    else:
        g.put(ns['XL 需要抽样'].inputs[0],g.boolean('AND',p['启用数量上限'],g.boolean('NOT',p['按数量'])))
        base=ns['XL 不超限时保持点序'].outputs[0]
        dest=targets(base)
    # C4D local +Y corresponds to Blender local +Z. Never fold the underside.
    normal=g.attr('xl_scatter_normal','FLOAT_VECTOR')
    cross=g.fn('ShaderNodeVectorMath',{0:normal,1:Z},operation='CROSS_PRODUCT')
    sine=g.fn('ShaderNodeVectorMath',{0:cross},'Value',operation='LENGTH')
    cosine=g.fn('ShaderNodeVectorMath',{0:normal,1:Z},'Value',operation='DOT_PRODUCT')
    angle=g.math('ARCTAN2',sine,cosine)
    low=p['法线最小角'];high=p['法线最大角']
    below=g.math('LESS_THAN',angle,g.math('SUBTRACT',low,1e-6))
    above=g.math('GREATER_THAN',angle,g.math('ADD',high,1e-6))
    skip=g.boolean('OR',g.math('GREATER_THAN',low,high),g.boolean('OR',below,above))
    refill=g.boolean('AND',p['按数量'],p['阈值后补足'])
    early=g.boolean('AND',p['启用法线阈值'],refill)
    late=g.boolean('AND',p['启用法线阈值'],g.boolean('NOT',refill))
    if full:late=g.boolean('AND',late,g.boolean('NOT',p['使用外部点位']))
    def filtered(points,enabled,label):
        kept=g.fn('GeometryNodeDeleteGeometry',{'Geometry':points,'Selection':skip},domain='POINT',label=label)
        return g.sw('GEOMETRY',enabled,points,kept,label)
    base=filtered(base,early,'先按本地法线筛选，再按目标数抽样')
    core=g.group('有效区域计数',[('点','G'),('按数量','B'),('目标数量','I'),('种子','I'),('点','>G')],trim)
    pts=g.sub(core,{'点':base,**{k:p[k] for k in ['按数量','目标数量','种子']}},'有效区域内按目标数量抽样')['点']
    use=p['按数量']
    if full:
        geo=g.fn('GeometryNodeObjectInfo',{'Object':p['点位物体']},'Geometry',transform_space='ORIGINAL')
        ext=g.fn('GeometryNodeMeshToPoints',{'Mesh':geo},mode='VERTICES')
        pts=g.sw('GEOMETRY',p['使用外部点位'],pts,ext,'读入外部或冻结的本地点位')
        use=g.boolean('AND',use,g.boolean('NOT',p['使用外部点位']))
    count=g.count(pts)
    use=g.boolean('AND',use,g.boolean('NOT',late))
    few=g.fn('FunctionNodeCompare',{'A':count,'B':p['目标数量']},data_type='INT',operation='LESS_THAN')
    warning=g.new('GeometryNodeWarning','数量不足')
    g.wire(warning,{'Show':g.boolean('AND',use,few),'Message':'未达到目标数量，请检查间距、遮罩、有效表面，或提高采样倍率。'})
    ident=g.fn('GeometryNodeInputIndex',{})
    if full:
        upstream=g.attr('xl_instance_id','INT')
        explicit=g.boolean('AND',p['使用外部点位'],upstream.node.outputs['Exists'])
        ident=g.sw('INT',explicit,ident,upstream,'保留外部点位编号')
    pts=g.store(pts,'xl_instance_id',ident,'INT')
    pts=filtered(pts,late,'仅剔除超出角度的点，保留原编号')
    final_count=g.count(pts)
    g.send('有效点数',final_count)
    pts.node['xl_points_tap']=True
    g.replace(dest,pts)
    if full:
        # Index changes when culling removes earlier points. Opt into a persistent
        # lookup only for enhanced workflows. Legacy distributions keep their key.
        stable=g.boolean('OR',p['独立种子'],g.boolean('OR',p['按数量'],p['使用外部点位']))
        point_id=g.attr('xl_instance_id','INT')
        for key in ('随机值.002','随机值.003'):
            sock=ns[key].inputs['ID']
            g.put(sock,g.sw('INT',stable,src(sock),point_id,'剔除后保持模型与预览选择'))
    # Publish the count on the evaluated carrier mesh only, never the source data.
    output=g.output.inputs['几何数据']
    g.put(output,g.store(src(output),'xl_scatter_count',final_count,'INT'))

def mapped(g,p,k):
    w=g.attr('xl_scatter_weight')
    result=g.fn('ShaderNodeMapRange',{'Value':w,'From Min':0.,'From Max':1.,'To Min':p['黑端'+k],'To Max':p['白端'+k]},clamp=True,label=k+' · 黑白映射')
    enabled=g.sw('BOOLEAN',p['使用外部点位'],g.weight_active,g.attr('xl_scatter_weight_active','BOOLEAN'))
    return g.sw('FLOAT',enabled,1. if k in ('缩放','法线') else 0.,result)

def direction(g,p,kind):
    ns=g.t.nodes
    obj=g.fn('GeometryNodeSelfObject',{})
    rot=g.fn('GeometryNodeObjectInfo',{'Object':obj},'Rotation',transform_space='ORIGINAL')
    world=g.fn('FunctionNodeRotateVector',{'Vector':Z,'Rotation':g.fn('FunctionNodeInvertRotation',{0:rot})})
    world=g.fn('ShaderNodeVectorMath',{0:world,1:rot.node.outputs['Scale']},operation='DIVIDE',label='还原载体的非均匀缩放')
    mode=g.menu('朝向基准',[('沿用原设置',0),('世界向上',1),('物体向上',2),('自定义向量',3)])
    custom=g.math('GREATER_THAN',mode,0)
    up=g.sw('VECTOR',g.math('GREATER_THAN',mode,1),world,g.sw('VECTOR',g.math('GREATER_THAN',mode,2),Z,p['自定义向上']))
    axis=g.menu('模型朝上轴',[('+Z',Z),('+Y',(0,1,0)),('+X',(1,0,0)),('-Z',(0,0,-1)),('-Y',(0,-1,0)),('-X',(-1,0,0))],'VECTOR')
    core=g.group('朝向求解',[('向上','V'),('法线','V'),('强度','F'),('模型轴','V'),('旋转','>R'),('轴修正','>R')],rotation)
    factor=p['法线强度']
    if kind=='完整系统':factor=g.math('MULTIPLY',factor,mapped(g,p,'法线'))
    normal=g.attr('xl_scatter_normal','FLOAT_VECTOR') if kind in ('完整系统','随机分布') else src(ns['对齐旋转至矢量'].inputs['Vector'])
    solved=g.sub(core,{'向上':up,'法线':normal,'模型轴':axis,'强度':factor},'模型朝向与连续贴合')
    original=ns['旋转实例'].inputs['Rotation']
    g.put(original,g.sw('ROTATION',custom,src(original),solved['旋转']))
    g.put(ns['切换'].inputs[0],g.boolean('OR',p['对齐法线'],custom))
    return solved['轴修正']

def spin(g,geo,r,label):
    return g.fn('GeometryNodeRotateInstances',{'Instances':geo,'Rotation':r,'Local Space':True},label=label)
def scale(g,geo,s):
    return g.fn('GeometryNodeScaleInstances',{'Instances':geo,'Scale':s,'Local Space':True})
def transform(g,p,kind,fix):
    ns=g.t.nodes
    for key,seed in [('随机值','缩放种子'),('随机值.001','旋转种子')]:
        a=ns[key].inputs['Seed']
        g.put(a,g.sw('INT',p['独立种子'],src(a) if a.is_linked else a.default_value,p[seed],seed))
    geo=ns['切换.002'].outputs[0]
    dest=targets(geo)
    full=kind=='完整系统'
    if full:
        geo=scale(g,geo,mapped(g,p,'缩放'))
        z=g.fn('ShaderNodeCombineXYZ',{'Z':mapped(g,p,'高度')})
        geo=g.fn('GeometryNodeTranslateInstances',{'Instances':geo,'Translation':z,'Local Space':False},label='沿载体局部 Z 偏移')
        geo=spin(g,geo,g.fn('FunctionNodeAxisAngleToRotation',{'Axis':Z,'Angle':mapped(g,p,'转角')}),'绕生长轴旋转')
    tilt=g.fn('FunctionNodeRandomValue',{'Min':(-1,-1,0),'Max':(1,1,0),'Seed':p['旋转种子']},'Value',data_type='FLOAT_VECTOR')
    tilt=g.fn('ShaderNodeVectorMath',{0:tilt,'Scale':p['随机倾斜']},operation='SCALE')
    geo=spin(g,geo,g.fn('FunctionNodeEulerToRotation',{0:tilt}),'随机倾斜')
    if fix is not None:geo=spin(g,geo,fix,'源模型轴修正')
    if full:
        external=ns['LOD_选择'].outputs[0]
        external=spin(g,external,g.fn('FunctionNodeEulerToRotation',{0:g.attr('xl_rotation','FLOAT_VECTOR')}),'外部旋转')
        s=g.attr('xl_scale','FLOAT_VECTOR')
        external=scale(g,external,g.sw('VECTOR',s.node.outputs['Exists'],(1,1,1),s))
        geo=g.sw('GEOMETRY',g.boolean('AND',p['使用外部点位'],p['使用点位变换']),geo,external,'外部点位直接使用矩阵变换')
    g.replace(dest,geo)

def extend(name,stock):
    kind=name.removeprefix('XL_散布_')
    if kind not in ROOTS or stock is None or stock.name!=name or stock.library:return stock
    from .utils.modifier_library import GROUP_REVISION_KEY,expected_group_revision
    if stock.get(GROUP_REVISION_KEY)!=expected_group_revision(name):return stock
    for candidate in bpy.data.node_groups:
        if (candidate.get(TAG)==VERSION
            and (kind not in ('随机分布','完整系统') or candidate.get('xl_normal_angle_v1')) and candidate.get('xl_scatter_base')==name
            and candidate.name.rpartition('.')[0]==name and not candidate.library
            and candidate.get(GROUP_REVISION_KEY)==stock.get(GROUP_REVISION_KEY)):
            return candidate
    # Retain the original graph. Fresh groups are the only writable datablocks.
    t=stock.copy()
    try:
        g=Graph(t)
        p=setup(g,kind)
        if kind in ('随机分布','完整系统'):sampled_points(g,p,kind=='完整系统')
        else:
            inlet=t.nodes['实例化于点上'].inputs['Points']
            g.put(inlet,g.store(src(inlet),'xl_instance_id',g.fn('GeometryNodeInputIndex',{}),'INT'))
        fix=direction(g,p,kind) if kind!='体积分布' else None
        transform(g,p,kind,fix)
        for s in p:
            if not s.is_linked:s.hide=True
        g.layout()
        t.interface_update(bpy.context)
        bad=[(l.from_node.name,l.to_node.name) for l in t.links if not l.is_valid]
        if bad:raise RuntimeError('Invalid scatter links: '+str(bad[:5]))
        if kind in ('随机分布','完整系统'):t['xl_normal_angle_v1']=True
        t[TAG]=VERSION;t['xl_scatter_base']=name
        return t
    except Exception:
        bpy.data.node_groups.remove(t)
        raise

def resolve(name,*,ensure_node_group):
    from .formula_candidate import resolve as existing
    group=existing(name,ensure_node_group=ensure_node_group)
    if name.startswith('XL_散布_'):
        return extend(name,group)
    return group

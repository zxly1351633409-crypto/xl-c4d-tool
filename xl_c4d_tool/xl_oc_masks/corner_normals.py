"""Optional evaluated mesh normal interpolation. No writes to the source mesh."""
import bpy
from uuid import uuid4

def _normal_attribute(obj, name):
    group = bpy.data.node_groups.new('XL_面角法线采样', 'GeometryNodeTree')
    mod = None
    try:
        for direction in ('INPUT','OUTPUT'):
            group.interface.new_socket(name='几何数据', in_out=direction, socket_type='NodeSocketGeometry')
        source = group.nodes.new('NodeGroupInput')
        target = group.nodes.new('NodeGroupOutput')
        normal = group.nodes.new('GeometryNodeInputNormal')
        store = group.nodes.new('GeometryNodeStoreNamedAttribute')
        source.location = (-300,100)
        normal.location = (-300,-120)
        target.location = (340,100)
        store.location = (0,100)
        store.domain = 'CORNER'
        store.data_type = 'FLOAT_VECTOR'
        store.inputs['Name'].default_value = name
        group.links.new(source.outputs[0],store.inputs['Geometry'])
        group.links.new(normal.outputs[0],store.inputs['Value'])
        group.links.new(store.outputs[0],target.inputs[0])
        mod = obj.modifiers.new('XL · 面角法线采样','NODES')
        group['xl_corner_provider'] = name
        mod.node_group = group
        _seal(group)
        return mod,group
    except Exception:
        if mod is not None:
            obj.modifiers.remove(mod)
        if not group.users:
            bpy.data.node_groups.remove(group)
        raise


def _projection_normal(group,geo,normal,back):
    # Match the pre-perturbation reflection constraint of the material node.
    # normal is already an outward facing, interpolated world normal.
    n=group.nodes.new
    l=group.links.new
    def vm(op, a=None, c=None):
        q = n('ShaderNodeVectorMath')
        q.operation = op
        for i, v in enumerate((a, c)):
            if v is not None:
                if hasattr(v, 'node'):
                    l(v, q.inputs[i])
                else:
                    q.inputs[i].default_value = v
        return q

    def math(op, a=None, c=None):
        q = n('ShaderNodeMath')
        q.operation = op
        for i, v in enumerate((a, c)):
            if v is not None:
                if hasattr(v, 'node'):
                    l(v, q.inputs[i])
                else:
                    q.inputs[i].default_value = v
        return q.outputs[0]

    def scale(v, s):
        q = vm('SCALE', v)
        l(s, q.inputs[3]) if hasattr(s, 'node') else setattr(q.inputs[3], 'default_value', s)
        return q.outputs[0]
    trueN = scale(geo.outputs['True Normal'], back)
    eye = scale(geo.outputs['Incoming'], back)

    # Preserve the incident-plane direction while bounding reflection below the surface.
    def limit(v, surface):
        vi = vm('DOT_PRODUCT', v, eye).outputs['Value']
        vg = vm('DOT_PRODUCT', v, surface).outputs['Value']
        ig = vm('DOT_PRODUCT', eye, surface).outputs['Value']
        reflect = math('SUBTRACT', math('MULTIPLY', 2.0, math('MULTIPLY', vi, vg)), ig)
        threshold = math('MINIMUM', 0.001, math('MULTIPLY', 0.9, math('MAXIMUM', ig, 0.0)))
        flag = math('LESS_THAN', reflect, threshold)
        tang = vm('NORMALIZE', vm('SUBTRACT', v, scale(eye, vi)).outputs[0]).outputs[0]
        tg = vm('DOT_PRODUCT', tang, surface).outputs['Value']
        radius = math('SQRT', math('ADD', math('MULTIPLY', ig, ig), math('MULTIPLY', tg, tg)))
        ratio = math('MINIMUM', 1.0, math('DIVIDE', threshold, math('MAXIMUM', radius, 1e-08)))
        theta = math('MULTIPLY', 0.5, math('ADD', math('ARCTAN2', tg, ig), math('ARCCOSINE', ratio)))
        clamped = vm('ADD', scale(eye, math('COSINE', theta)), scale(tang, math('SINE', theta))).outputs[0]
        return vm('ADD', scale(clamped, flag), scale(v, math('SUBTRACT', 1.0, flag))).outputs[0]
    return limit(normal,trueN)


def _arrange_added(group,original,output):
    # Arrange only the injected branch, never move original nodes.
    cols={}
    def assign(node,depth):
        if node in original or cols.get(node,-1)>=depth:
            return
        cols[node]=depth
        for socket in node.inputs:
            for edge in socket.links:
                assign(edge.from_node,depth+1)
    assign(output,0)
    edge=min(n.location_absolute.x for n in original)-300
    rows={}
    for node,depth in cols.items():
        row=rows.get(depth,0)
        node.location=(edge-245*depth,-390*row)
        rows[depth]=row+1


def _patch(group, name):
    # 145 Geometry.Normal is face-forward. Recover the same convention before
    # the existing backface correction. Other instances without the field fall back.
    nodes=group.nodes
    geos=[n for n in nodes if n.type=='NEW_GEOMETRY' and n.outputs['Normal'].is_linked]
    if len(geos)!=1:
        raise ValueError('不支持此组的法线结构')
    original=set(nodes)
    geo=geos[0]
    raw=geo.outputs['Normal']
    targets=[link.to_socket for link in raw.links]
    x=min(n.location.x for n in nodes)-1300
    def new(kind,dx,dy):
        n=nodes.new('ShaderNode'+kind)
        n.location=(x+dx,dy)
        return n
    link=group.links.new
    attr=new('Attribute',0,0)
    attr.attribute_name=name
    tr=new('VectorTransform',260,0)
    tr.vector_type='NORMAL'
    tr.convert_from='OBJECT'
    tr.convert_to='WORLD'

    scale=new('VectorMath',780,0)
    scale.operation='SCALE'

    sign=new('Math',520,-260)
    sign.operation='MULTIPLY_ADD'
    sign.inputs[1].default_value=-2
    sign.inputs[2].default_value=1
    link(geo.outputs['Backfacing'],sign.inputs[0])
    link(sign.outputs[0],scale.inputs[3])
    length=new('VectorMath',260,-430)
    length.operation='LENGTH'
    link(attr.outputs['Vector'],length.inputs[0])
    valid=new('Math',780,-430)
    valid.operation='GREATER_THAN'
    valid.inputs[1].default_value=1e-6
    link(length.outputs['Value'],valid.inputs[0])
    safe=new('Mix',550,-850)
    safe.data_type='VECTOR'
    safe.factor_mode='UNIFORM'
    safe.inputs[4].default_value=(0,0,1)
    link(valid.outputs[0],safe.inputs[0])
    link(attr.outputs['Vector'],safe.inputs[5])
    link(safe.outputs[1],tr.inputs[0])
    normal=tr.outputs[0]
    if group.get('xl_oc_revision') in {'xl-projection-2','xl-triplanar-2'}:
        normal=_projection_normal(group,geo,normal,sign.outputs[0])
    link(normal,scale.inputs[0])
    mix=new('Mix',1030,0)
    mix.data_type='VECTOR'
    mix.factor_mode='UNIFORM'
    link(valid.outputs[0],mix.inputs[0])
    link(raw,mix.inputs[4])
    link(scale.outputs[0],mix.inputs[5])
    for dest in targets:
        link(mix.outputs[1],dest)
    _arrange_added(group,original,mix)
    group['xl_oc_revision']='xl-corner-private-v1'
    group['xl_corner_field']=name


def restore(state):
    for node,original,clone in reversed(state['pairs']):
        if node.node_tree==clone:
            node.node_tree=original
        if not clone.users:
            bpy.data.node_groups.remove(clone)
    for obj,mod,group in reversed(state['mods']):
        obj.modifiers.remove(mod)
        if not group.users:
            bpy.data.node_groups.remove(group)


def _signature(group):
    # Refuse destructive cleanup when the private graph has been edited.
    from hashlib import sha256
    def value(socket):
        v=getattr(socket,'default_value',None)
        if hasattr(v,'name_full'):
            return v.name_full
        if hasattr(v,'__iter__') and not isinstance(v,str):
            return tuple(v)
        return v
    data=[]
    for n in group.nodes:
        props=tuple(getattr(n,k,None) for k in (
            'name','label','bl_idname','operation','mute','attribute_name',
            'convert_from','convert_to','vector_type','data_type','domain',
            'interpolation','extension','projection','blend_type','factor_mode'))
        data.append((props,tuple(n.location),getattr(getattr(n,'image',None),'name_full',None),
                     getattr(getattr(n,'node_tree',None),'name_full',None),
                     [(s.identifier,value(s)) for s in n.inputs]))
    data.append(sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in group.links))
    return sha256(repr(data).encode()).hexdigest()


def _seal(group):
    group['xl_corner_digest']=_signature(group)


def _verify(group):
    if group.get('xl_corner_digest')!=_signature(group) or group.animation_data or group.users>1:
        raise ValueError('面角法线私有组已编辑、添加动画或被复用，已保留原状')


def _clone(node,state,outer=False):
    src=node.node_tree
    if src.animation_data:
        raise ValueError('法线组内部已有动画或驱动，未创建面角法线副本')
    clone=src.copy()
    state['pairs'].append((node,src,clone))
    clone.use_fake_user=False
    clone['xl_corner_original']=src
    clone['xl_corner_field']=state['field']
    if not outer:
        _patch(clone,state['field'])
    node.node_tree=clone
    return clone


def _nested(group):
    parts=[n for n in group.nodes if n.type=='GROUP']
    rev=sorted((n.node_tree.get('xl_corner_original') or n.node_tree).get('xl_oc_revision','') for n in parts)
    if rev!=['xl-projection-2']+['xl-triplanar-2']*(3 if group.get('xl_hard_border') else 2):
        raise ValueError('裁剪法线组不符合预期的投影、颜色和 Alpha 结构')
    return parts


def attach(objects,projection,tri,surface):
    """Only for a verified, closed 145 chain. Caller owns explicit undo."""
    nodes=(projection,tri,surface)
    revisions=('xl-projection-2','xl-triplanar-2','xl-normal-uvless-surface-1')
    if projection is None:
        nodes=(surface,)
        revisions=revisions[-1:]
    if any(n.type!='GROUP' or not n.node_tree or n.node_tree.get('xl_oc_revision')!=r for n,r in zip(nodes,revisions)):
        raise ValueError('需要原版 145 投影、三平面与无 UV 法线组')
    if not objects or any(o.type!='MESH' or not o.is_editable for o in objects):
        raise ValueError('需要可编辑的网格对象')
    state=dict(pairs=[],mods=[],field='xl_corner_'+uuid4().hex)
    try:
        for obj in dict.fromkeys(objects):
            mod,group=_normal_attribute(obj,state['field'])
            state['mods'].append((obj,mod,group))
        for node in nodes:
            _clone(node,state)
        if projection is None:
            outer=_clone(tri,state,outer=True)
            for inner in _nested(outer):
                _clone(inner,state)
        for _,_,clone in state['pairs']:
            _seal(clone)
        return state
    except Exception:
        restore(state)
        raise


def _chain(surface):
    def upstream(socket):
        if not socket or len(socket.links)!=1 or not socket.links[0].is_valid:
            raise ValueError('需要直接连接的三平面法线链')
        return socket.links[0].from_socket
    color=upstream(surface.inputs.get('切线法线颜色'))
    tri=color.node
    if tri.type=='GROUP' and tri.node_tree and tri.node_tree.get('xl_clip_normal')==1 and color.name in ('法线颜色','颜色','黑边法线颜色'):
        _nested(tri.node_tree)
        return None,tri,surface
    if tri.type!='GROUP' or color.name!='颜色':
        raise ValueError('请选择直接接到三平面映射的无 UV 法线组')
    parents=set()
    for axis in 'XYZ':
        for sign in '正负':
            image=upstream(tri.inputs.get(sign+axis+'纹理'))
            if image.node.type!='TEX_IMAGE' or image.name!='Color':
                raise ValueError('需要六方向图像纹理')
            vector=upstream(image.node.inputs['Vector'])
            if vector.name!=axis+'投影向量' or vector.node.type!='GROUP':
                raise ValueError('图像未按对应投影轴连接')
            parents.add(vector.node)
    if len(parents)!=1:
        raise ValueError('六路图像需要同一投影组')
    return next(iter(parents)),tri,surface


def _matching(obj,field):
    return [m for m in obj.modifiers if m.type=='NODES' and m.node_group
            and m.node_group.get('xl_corner_provider')==field]


def _toggle(obj,tree,node,remove):
    if (not obj or obj.type!='MESH' or not obj.is_editable or not obj.active_material
        or obj.active_material.node_tree!=tree or not tree.is_editable or not node
        or node.type!='GROUP' or not node.node_tree):
        raise ValueError('请在活动网格材质中选择无 UV 法线节点')
    chain=_chain(node)
    field=node.node_tree.get('xl_corner_field')
    if not remove:
        if node.mute or chain[1].mute or node.inputs['切线法线颜色'].links[0].is_muted:
            raise ValueError('请先恢复法线链中的静音节点或连线')
        if chain[0] is not None:
            from .quick_tools import paired
            if paired(chain[1]) != chain[0]:
                raise ValueError('请使用独立且未静音的六方向图像接线')
    if not remove and chain[0] is None:
        if any(l.to_node!=node for socket in chain[1].outputs for l in socket.links):
            raise ValueError('裁剪组另有下游，请先为法线使用独立接线')
    if not field:
        if remove:
            raise ValueError('未启用面角法线')
        attach([obj],*chain)
        return
    pairs=[]
    parts=chain if chain[0] else (node,chain[1],*_nested(chain[1].node_tree))
    for part in parts:
        group=part.node_tree
        original=group.get('xl_corner_original')
        if group.get('xl_corner_field')!=field or not original:
            raise ValueError('原组引用缺失或法线链已改变')
        pairs.append((part,original,group))
    mods=_matching(obj,field)
    if not remove:
        if mods:
            raise ValueError('当前对象已启用面角法线')
        _normal_attribute(obj,field)
        return
    if len(mods)>1:
        raise ValueError('当前对象有多个同标记修改器，已保留原状')
    other=any(o!=obj and _matching(o,field) for o in bpy.data.objects)
    if not mods and other:
        raise ValueError('当前对象未启用面角法线')
    if not other:
        for _,_,group in pairs:
            _verify(group)
    if mods:
        _verify(mods[0].node_group)
    restore(dict(pairs=[] if other else pairs,mods=[(obj,m,m.node_group) for m in mods]))


class XL_OT_corner_normal(bpy.types.Operator):
    bl_idname='node.xl_corner_normal'
    bl_label='三平面 · 面角法线'
    bl_description='仅为活动网格添加或移除面角法线修改器，改善非均匀缩放下的无 UV 法线插值'
    bl_options={'REGISTER','UNDO'}
    remove:bpy.props.BoolProperty(name='移除',default=False,options={'SKIP_SAVE'})

    def execute(self,context):
        from .quick_tools import active
        try:
            _toggle(context.object,*active(context),self.remove)
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

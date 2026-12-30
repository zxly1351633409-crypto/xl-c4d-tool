import math,bpy
TITLE='切面预览 · 12'
# Blender translates automatically named nodes at creation time. Keep the
# strict graph check, including the names used to patch specific ray inputs.
# Stock pairs below have identical indexed graphs across tested languages.
STOCK=frozenset((
    # en_US (single distance, adaptive)
    'fd39f922ba5fa50b2ad51c84091a26cc309e235a07c400e84a7473c52352fe44',
    '0f205865720d20f7c869821907722503eee7a8c6fd46a35281aca13ecffb7928',
    # zh_HANS (single distance, adaptive)
    'fdbba41c87812938ed021b3127b5c8f3887ec511aba7ecb63165cd8ad556be9c',
    '2c700440d36e7625d20183a64bb14f049127441e1d77fd8d00ff3556ac59fca8',
    # ja_JP (single distance, adaptive)
    'c8811d9ce3b1fa27d019d0dbd7e53f1c606cd863188166403fc7e7b311c75763',
    '25b0b72ad2f930027b02cca5a733a8959ed9dcf7e9825d291fb06b33c809e678',
))

BACKUP='_xl_curvature_previous_571'
TOKEN='_xl_curvature_snapshot_571'

def extend(shell,core,src):
    core.name='曲率 · 十二射线预览'
    # Resample each pair at its equal-area midpoint. Every third ray stays tangent.
    for i in range(12):
        idx=2*i
        tangent=idx%3==1
        sector=i//3
        slot=2*sector+i%3
        rho=.5 if tangent else (slot+.5)/8
        z=math.sqrt(1-rho)
        a=sector*math.pi/2 if tangent else slot*math.pi*(3-math.sqrt(5))
        r=math.sqrt(rho)
        for j,val in enumerate((z,r*math.cos(a),r*math.sin(a))):
            pin=core.nodes['Mix.%03d'%(55+3*idx+j)].inputs[2]
            assert not pin.is_linked
            pin.default_value=val
        pair=core.nodes['Math.%03d'%(243+i)]
        assert pair.operation=='ADD'
        core.links.remove(pair.inputs[1].links[0]);pair.inputs[1].default_value=0.
    core.nodes['Math.299'].inputs[1].default_value=1/12
    keep=set()
    def visit(n):
        if n in keep:return
        keep.add(n)
        for pin in n.inputs:
            for e in pin.links:visit(e.from_node)
    visit(next(n for n in core.nodes if n.type=='GROUP_OUTPUT'))
    for n in list(core.nodes):
        if n not in keep:core.nodes.remove(n)
    assert sum(n.bl_idname=='ShaderNodeRaycast' for n in core.nodes)==12
    out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    shell.interface.new_socket(name=TITLE,in_out='OUTPUT',socket_type='NodeSocketFloat')
    q=shell.nodes.new('ShaderNodeGroup');q.node_tree=core;q.location=(src.location.x,src.location.y-550)
    for x in q.inputs:shell.links.new(src.inputs[x.name].links[0].from_socket,x)
    shell.links.new(q.outputs['切面首击'],out.inputs[TITLE])

    if any(not e.is_valid for g in (shell,core) for e in g.links):raise ValueError('预览接线无效')
    shell['xl_oc_revision']='xl-curvature-preview-569'

class XL_OT_contact_preview(bpy.types.Operator):
    bl_idname='node.xl_contact_preview'
    bl_label='添加切面预览输出'
    bl_description='复制活动切面首击组并追加12射线预览。细节有损，最终渲染请接回切面首击'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,node=active(context)
        return bool(tree and tree.is_editable and node and not node.mute and node.type=='GROUP' and node.node_tree and not node.node_tree.library and not node.node_tree.override_library and node.node_tree.get('xl_oc_revision')=='xl-curvature-contact-183' and len(node.outputs) in (6,7) and node.outputs[-1].name=='切面首击' and not node.outputs.get(TITLE))
    def execute(self,context):
        from .quick_tools import active
        from .animation_copy import isolate_actions,discard_unused
        if not self.poll(context):return {'CANCELLED'}
        tree,node=active(context);old=node.node_tree
        shell=core=None;actions=[]
        try:
            if BACKUP in node or TOKEN in node:
                raise ValueError('保留已有同名数据')
            if old.animation_data or fingerprint(old) not in STOCK:
                raise ValueError('组内接线或参数与原版不同，已保留当前节点')
            shell=old.copy();shell.use_fake_user=False
            isolate_actions(old,shell,actions)
            out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
            src=out.inputs['切面首击'].links[0].from_node
            if src.type!='GROUP' or src.mute or src.node_tree.animation_data or len(src.node_tree.nodes)!=428:raise ValueError('请使用原版切面首击内核')
            core=src.node_tree.copy();core.use_fake_user=False
            extend(shell,core,src)
            token=snapshot(shell)
            node.node_tree=shell
            node[BACKUP]=old
            node[TOKEN]=token
        except Exception as error:
            if shell and node.node_tree==shell:
                node.node_tree=old
                for k in (BACKUP,TOKEN):
                    if k in node:del node[k]
            for g in (shell,core):
                if g and not g.users:bpy.data.node_groups.remove(g)
            discard_unused(actions)
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

def fingerprint(tree):
    import hashlib
    def val(pin):
        x=getattr(pin,'default_value',None)
        return tuple(x) if hasattr(x,'__len__') and not isinstance(x,str) else x
    def pins(seq):
        return [(x.identifier,x.type,val(x)) for x in seq]
    props=('operation','data_type','blend_type','use_clamp','clamp_factor','clamp_result','inside','only_local','samples','is_active_output','mute','vector_type','convert_from','convert_to','noise_dimensions')
    rows=[]
    for n in sorted(tree.nodes,key=lambda x:x.name):
        nested=fingerprint(n.node_tree) if n.type=='GROUP' and n.node_tree else None
        rows.append((n.name,n.bl_idname,tuple(getattr(n,k,None) for k in props),pins(n.inputs),pins(n.outputs),nested))
    rows.extend(sorted((e.from_node.name,e.from_socket.identifier,e.to_node.name,e.to_socket.identifier,e.is_muted,e.is_valid) for e in tree.links))
    rows.extend((x.identifier,x.name,x.in_out,x.socket_type,val(x)) for x in tree.interface.items_tree if x.item_type=='SOCKET')
    return hashlib.sha256(repr(rows).encode()).hexdigest()


class XL_OT_restore_contact(bpy.types.Operator):
    bl_idname='node.xl_restore_contact'
    bl_label='恢复预览前的曲率组'
    bl_description='先断开预览输出。恢复保留的原组及原端口，保留节点外部连接和输入动画'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(tree and tree.is_editable and q and q.type=='GROUP' and not q.mute and q.node_tree and q.node_tree.get('xl_oc_revision')=='xl-curvature-preview-569' and BACKUP in q and TOKEN in q)

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        old=q[BACKUP];current=q.node_tree
        try:
            if not q.outputs.get(TITLE) or q.outputs[TITLE].is_linked:
                raise ValueError('请先把预览输出的所有下游连接切回定稿')
            if current.library or current.override_library or current.users!=1:
                raise ValueError('保留已共享或链接的预览图')
            if not isinstance(old,bpy.types.ShaderNodeTree) or old.library or old.override_library or old.get('xl_oc_revision')!='xl-curvature-contact-183':
                raise ValueError('原组不可用')
            if any(g.animation_data or any(x.type=='GROUP' and x.node_tree and x.node_tree.animation_data for x in g.nodes) for g in (current,old)):
                raise ValueError('保留组内动画')
            if not str(q[TOKEN]).startswith('572-'):
                raise ValueError('旧预览缺少属性记录，请保留原组并接回切面首击')
            if fingerprint(old) not in STOCK or snapshot(current)!=q[TOKEN]:
                raise ValueError('原组或预览已编辑，保留当前接线')
            def interface(g):
                return [(x.identifier,x.name,x.socket_type,x.in_out) for x in g.interface.items_tree if x.item_type=='SOCKET' and x.name!=TITLE]
            if interface(current)!=interface(old):raise ValueError('端口不匹配')
            q.node_tree=old
            del q[TOKEN];del q[BACKUP]
        except Exception as exc:
            if q.node_tree!=current:q.node_tree=current
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def snapshot(shell,title=TITLE):
    # The shell and preview core may lose their last user on rollback.
    # Include edits that do not change the rendered graph.
    import hashlib
    def freeze(x):
        if isinstance(x,(type(None),str,int,bool,float)):return x
        if isinstance(x,bpy.types.ID):return (x.id_type,x.name_full)
        if hasattr(x,'items'):return tuple(sorted((k,freeze(v)) for k,v in x.items()))
        if hasattr(x,'__iter__') or hasattr(x,'__len__'):return tuple(freeze(y) for y in x)
        raise ValueError('保留无法核对的自定义数据')
    def metadata(x):
        try:keys=x.keys()
        except (AttributeError,TypeError):return ()
        return tuple(sorted((k,freeze(x[k])) for k in keys))
    out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    core=out.inputs[title].links[0].from_node.node_tree
    rows=[fingerprint(shell)]
    for g in (shell,core):
        rows.append((g.name,metadata(g),getattr(g,'description','')))
        for n in sorted(g.nodes,key=lambda v:v.name):
            rows.append((n.name,n.label,tuple(n.location),n.width,n.hide,n.use_custom_color,tuple(n.color),metadata(n)))
            for pin in (*n.inputs,*n.outputs):
                rows.append((pin.identifier,pin.hide,pin.hide_value,metadata(pin)))
        for x in g.interface.items_tree:
            rows.append((x.name,x.item_type,getattr(x,'description',''),metadata(x)))
    return '572-'+hashlib.sha256(repr(rows).encode()).hexdigest()


def _redirect(tree,source,target):
    tree.links.new(source,target)
    if len(target.links)!=1 or target.links[0].from_socket!=source or not target.links[0].is_valid:
        raise ValueError('无法建立原端口接线')


class XL_OT_finalize_contact(bpy.types.Operator):
    bl_idname='node.xl_finalize_contact'
    bl_label='将预览接线全部切回切面首击'
    bl_description='仅把当前组预览输出直接连接的接收端切回定稿，保留预览口及其他接线'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(XL_OT_restore_contact.poll(context) and q.outputs.get(TITLE) and q.outputs[TITLE].is_linked)

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        preview=q.outputs[TITLE];final=q.outputs.get('切面首击')
        pending=[]
        try:
            if not final or not final.enabled or final.is_unavailable or snapshot(q.node_tree)!=q[TOKEN]:
                raise ValueError('当前曲率组已改动，请逐线核对')
            for edge in list(preview.links):
                dst=edge.to_socket
                if (not edge.is_valid or edge.is_muted or edge.to_node.mute or
                    edge.to_node.type=='REROUTE' or dst.is_multi_input or not dst.enabled or
                    dst.is_unavailable or len(dst.links)!=1):
                    raise ValueError('存在静音、转接或特殊输入，已保留全部预览连接')
                pending.append(dst)
            if final.link_limit and len(final.links)+len(pending)>final.link_limit:
                raise ValueError('定稿端口连接数不足')
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        try:
            for dst in pending:_redirect(tree,final,dst)
        except Exception as exc:
            for dst in pending:
                if not dst.links or dst.links[0].from_socket!=preview:
                    tree.links.new(preview,dst)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}


# Optional angle-dependent contact for the original six-output node.
KEY='角向扩散 · 24'
EPS='角向射线容偏'
SIDE='角向反转仅换侧'
def epsilon_socket(tree):
    e=tree.interface.new_socket(name=EPS,in_out='INPUT',socket_type='NodeSocketFloat',description='仅角向扩散分支的最小起点偏移，使用场景距离，用于微小半径和近切线接触')
    e.default_value=.0001;e.min_value=0.
def _angle_extend(t):
    # swap.build appends a translated sign node to the stock kernel.
    # Only the three fingerprinted layouts are accepted by the caller.
    def stock(name,kind):
        n=t.nodes.get(name)
        if n is None or n.bl_idname!=kind:
            raise ValueError('切面首击内核不匹配，请保留原组')
        return n
    epsilon_socket(t)
    # Input is an isolated local copy of a stock first-hit kernel.
    src=t.nodes.new('NodeGroupInput');src.location=(-4600,-48500)
    link=t.links.new
    nodes=[]
    def make(typ):
        n=t.nodes.new('ShaderNode'+typ);n.location=(-4200+230*(len(nodes)%10),-48500-300*(len(nodes)//10));nodes.append(n);return n
    def feed(dst,v):
        if hasattr(v,'node'):link(v,dst)
        else:dst.default_value=v
    def mathop(op,a,b=None):
        n=make('Math');n.operation=op;feed(n.inputs[0],a)
        if b is not None:feed(n.inputs[1],b)
        return n.outputs[0]
    def vec(op,a,b):
        n=make('VectorMath');n.operation=op;feed(n.inputs[0],a);feed(n.inputs[3 if op=='SCALE' else 1],b);return n.outputs[0]
    spread=src.outputs['扩散']

    angle=mathop('MULTIPLY',mathop('MAXIMUM',0.,spread),math.pi/2)
    axis=stock('Vector Math.004','ShaderNodeVectorMath').outputs[0]
    signs=[n for n in t.nodes if n.name in {'Math.005','数式.003','运算.003'}
           and n.bl_idname=='ShaderNodeMath' and n.operation=='SUBTRACT']
    if len(signs)!=1:raise ValueError('无法识别切面换侧方向')
    sign=signs[0].outputs[0]
    opposite=mathop('MULTIPLY',-1.,sign)
    cosine=mathop('MAXIMUM',0.,mathop('COSINE',angle))
    normal=vec('SCALE',axis,mathop('MULTIPLY',opposite,cosine))
    sin=mathop('SINE',angle)
    rays=[n for n in t.nodes if n.bl_idname=='ShaderNodeRaycast']
    if len(rays)!=24:raise ValueError('射线数量不匹配')
    tangent=[n for n in rays if n.inputs['Position'].links[0].from_node.type=='MIX']
    if len(tangent)!=8:raise ValueError('切线射线数量不匹配')
    for ray in tangent:
        p=ray.inputs['Direction'];orig=p.links[0].from_socket
        link(vec('ADD',vec('SCALE',orig,sin),normal),p)
    reach=stock('Mix.023','ShaderNodeMix').outputs[0]
    targets=[e.to_socket for e in reach.links]
    raw=stock('Math','ShaderNodeMath').outputs[0]
    # Lift an on-surface ray origin by a relative float-precision guard.
    pins=[e.to_socket for e in t.links if e.from_node.type=='GROUP_INPUT' and e.from_socket.name=='偏移']
    if not pins:raise ValueError('缺少偏移')
    offset=src.outputs['偏移']
    margin=mathop('MAXIMUM',src.outputs[EPS],mathop('MULTIPLY',raw,1e-5))
    abs_offset=mathop('ABSOLUTE',offset)
    lift=mathop('MAXIMUM',0.,mathop('SUBTRACT',margin,abs_offset))
    bias=vec('SCALE',axis,mathop('MULTIPLY',sign,lift))
    for ray in tangent:
        p=ray.inputs['Position'];original=p.links[0].from_socket
        link(vec('ADD',original,bias),p)
    dist=mathop('MAXIMUM',raw,1e-6)
    for dst in targets:link(dist,dst)
    gate=stock('Math.062','ShaderNodeMath').inputs[0];link(raw,gate)
    power=stock('Math.302','ShaderNodeMath').inputs[1]
    strength=make('Clamp')
    strength.label='角向强度 · OC 输入范围'
    strength.inputs[1].default_value=.1
    strength.inputs[2].default_value=5.
    link(src.outputs['强度'],strength.inputs[0])
    link(strength.outputs[0],power)

    # Reuse the eight tangent hits. Compare their total contribution against
    # the infinite receiver at the same angle, before the strength exponent.
    weights=[p.links[0].from_node for i in range(243,255)
             for p in stock('Math.%03d'%i,'ShaderNodeMath').inputs[:2]]
    by_ray={w.inputs[0].links[0].from_node:w for w in weights}
    if set(by_ray)!=set(rays) or len(by_ray)!=24:
        raise ValueError('未找到首击权重，保留原曲率组')
    t.interface.new_socket(name=_FOLD_OFFSET,in_out='INPUT',socket_type='NodeSocketFloat')
    t.interface.new_socket(name=FOLD,in_out='INPUT',socket_type='NodeSocketBool')
    # Offset is clamped upstream. Fade in using the unclamped input.
    fade=mathop('DIVIDE',src.outputs[_FOLD_OFFSET],.00001)
    fade.node.use_clamp=True
    # Nearby tangent probes cover a narrow footprint at low spread. Blend
    # between a balanced four-azimuth estimate and all eight directions.
    # Binary breakpoints give exact constant weights at .25 and .3125.
    cutoff=mathop('MULTIPLY',mathop('SUBTRACT',.3125,spread),16.)
    cutoff.node.use_clamp=True
    compact=mathop('MULTIPLY',cutoff,mathop('MULTIPLY',fade,mathop('MULTIPLY',
                    src.outputs[FOLD],mathop('GREATER_THAN',sign,0.))))
    samples=[];sample_index={}
    for j in range(8):
        ray=t.nodes['Raycast.%03d'%(1+3*j)]
        if ray not in tangent:raise ValueError('切向采样已变更')
        sample_index[ray]=j
        samples.append(by_ray[ray].outputs[0])
    keep=(2, 4, 5, 7)
    for src_i,dst_i in zip(keep,[i for i in range(8) if i not in keep]):
        original=samples[dst_i]
        consumers=[l.to_socket for l in original.links]
        mux=make('Mix');mux.data_type='FLOAT'
        link(compact,mux.inputs[0]);link(original,mux.inputs[2]);link(samples[src_i],mux.inputs[3])
        for consumer in consumers:link(mux.outputs[0],consumer)
        samples[dst_i]=mux.outputs[0]
    terms=[samples[sample_index[ray]] for ray,w in by_ray.items() if ray in tangent]
    while len(terms)>1:
        terms=[mathop('ADD',a,b) for a,b in zip(terms[::2],terms[1::2])]
    avg=stock('Math.299','ShaderNodeMath')
    dst=stock('Math.300','ShaderNodeMath').inputs[0]
    if (avg.operation!='MULTIPLY' or abs(avg.inputs[1].default_value-1/24)>1e-8
            or not dst.is_linked or dst.links[0].from_node!=avg):
        raise ValueError('切面首击汇总不匹配，保留原曲率组')
    projected=mathop('MULTIPLY',raw,cosine)
    valid=mathop('MULTIPLY',mathop('GREATER_THAN',sign,0.),
                 mathop('MULTIPLY',fade,mathop('GREATER_THAN',projected,offset)))
    ratio=mathop('DIVIDE',abs_offset,
                 mathop('MAXIMUM',projected,1e-12))
    flat=mathop('MULTIPLY',mathop('MAXIMUM',0.,mathop('SUBTRACT',1.,ratio)),1/3)
    observed=mathop('MULTIPLY',terms[0],1/24)
    excess=mathop('MINIMUM',flat,mathop('MAXIMUM',0.,mathop('SUBTRACT',observed,flat)))
    room=mathop('MAXIMUM',0.,mathop('SUBTRACT',1/3,observed))
    fraction=mathop('DIVIDE',room,mathop('MAXIMUM',1e-8,mathop('SUBTRACT',1/3,flat)))
    fraction.node.use_clamp=True
    extra=mathop('MULTIPLY',valid,mathop('MULTIPLY',excess,fraction))
    # Fade both terms smoothly towards zero for normal incidence.
    low=mathop('MULTIPLY',spread,4.)
    low.node.use_clamp=True
    extra=mathop('MULTIPLY',extra,low)
    switch=make('Mix')
    switch.data_type='FLOAT'
    switch.label=FOLD
    link(src.outputs[FOLD],switch.inputs[0])
    link(avg.outputs[0],switch.inputs[2])
    # When a low-spread wall is partially visible, short direction
    # vectors reduce the effective reach of the first-hit rays. Recover
    # only intermediate hits: w(1-w) vanishes on misses and at contact.
    # Stop at a quarter of the 16-ray hemisphere; close steep walls
    # already produce too much occlusion. Preserve the tangent baseline.
    # H = sum(w)/24, S = sum(w*(1-w))/24. Pair products as
    # multiply-adds. The correction is bounded by 1/6 - H whenever
    # 0 <= H <= 1/6, and vanishes for H >= 1/6.
    hemi=mathop('SUBTRACT',avg.outputs[0],observed)
    weights=[weight.outputs[0] for ray,weight in by_ray.items() if ray not in tangent]
    squares=[]
    for a,b in zip(weights[::2],weights[1::2]):
        square=mathop('MULTIPLY_ADD',a,a)
        link(mathop('MULTIPLY',b,b),square.node.inputs[2])
        squares.append(square)
    while len(squares)>1:
        squares=[mathop('ADD',a,b) for a,b in zip(squares[::2],squares[1::2])]
    partial=mathop('MAXIMUM',0.,mathop('SUBTRACT',hemi,mathop('MULTIPLY',squares[0],1./24)))
    headroom=mathop('SUBTRACT',1.,mathop('MULTIPLY',6.,hemi))
    headroom.node.use_clamp=True
    narrow=mathop('MULTIPLY',mathop('SUBTRACT',.25,spread),8.)
    narrow.node.use_clamp=True
    # Ease in from both ends of the valid range of the tangent offset.
    gain=mathop('MULTIPLY',mathop('MULTIPLY',narrow,valid),mathop('MULTIPLY',flat,3.))
    pressure=mathop('MULTIPLY',headroom,mathop('MULTIPLY',headroom,2.))
    pressure.node.use_clamp=True
    correction=mathop('MULTIPLY',gain,mathop('MULTIPLY',partial,pressure))
    link(mathop('ADD',mathop('ADD',avg.outputs[0],extra),correction),switch.inputs[3])
    link(switch.outputs[0],dst)

    # Blend the existing cosine and uniform direction endpoints in the
    # hemisphere only. The eight tangent directions remain independent.
    selector=stock('Math.100','ShaderNodeMath')
    if selector.operation!='LESS_THAN' or any(v.is_linked or v.default_value!=0 for v in selector.inputs[:2]):
        raise ValueError('半球采样源已更改，保留原组')
    factors=[]
    normal_pins=[]
    for i in (55,61,64,70,73,79,82,88,91,97,100,106,109,115,118,124):
        coords=[stock('Mix.%03d'%(i+j),'ShaderNodeMix') for j in range(3)]
        for mix in coords:
            factor=mix.inputs[0]
            if (mix.data_type!='FLOAT' or not factor.is_linked
                    or factor.links[0].from_node!=selector
                    or mix.inputs[2].is_linked or mix.inputs[3].is_linked):
                raise ValueError('半球分层输入无效，保留原组')
            factors.append(factor)
        # Follow only the existing hemisphere scales, leaving all tangent paths intact.
        out=coords[0].outputs[0]
        if len(out.links)!=1:
            raise ValueError('半球高度连线已更改，保留原组')
        scale=out.links[0].to_node
        if (scale.bl_idname!='ShaderNodeVectorMath' or scale.operation!='SCALE'
                or out.links[0].to_socket!=scale.inputs[3] or not scale.inputs[0].is_linked
                or scale.inputs[0].links[0].from_node!=stock('Vector Math.003','ShaderNodeVectorMath')):
            raise ValueError('未识别半球方向轴，保留原组')
        normal_pins.append(scale.inputs[0])
        h=coords[0].inputs[2].default_value
        if abs(h*h-coords[0].inputs[3].default_value)>2e-6:
            raise ValueError('未识别半球分层，保留原组')
    # Coefficient derived on geometric wedges. Cap at the lowest calibrated
    # angle, fading smoothly to the original distribution at zero spread.
    ramp=mathop('MULTIPLY',mathop('SUBTRACT',.70,spread),.8595/(.70-.42))
    ramp.node.use_clamp=True
    blend=mathop('MINIMUM',ramp,low)
    blend=mathop('MULTIPLY',blend,mathop('GREATER_THAN',sign,0.))
    blend=mathop('MULTIPLY',blend,fade)
    blend=mathop('MULTIPLY',blend,src.outputs[FOLD])
    for factor in factors:link(blend,factor)

    # Tilt only the existing hemisphere. A small positive normal component
    # keeps rays off the tangent plane even at the minimum input spread.
    axial=mathop('MAXIMUM',sin,mathop('MULTIPLY',4.,mathop('MULTIPLY',sin,sin)))
    axial=mathop('MAXIMUM',1./32.,axial)
    axial.node.use_clamp=True
    mask=mathop('MULTIPLY',src.outputs[FOLD],
                mathop('MULTIPLY',fade,mathop('GREATER_THAN',sign,0.)))
    amount=mathop('SUBTRACT',1.,mathop('MULTIPLY',mask,mathop('SUBTRACT',1.,axial)))
    tilted=vec('SCALE',stock('Vector Math.003','ShaderNodeVectorMath').outputs[0],amount)
    for pin in normal_pins:link(tilted,pin)
    if any(not e.is_valid for e in t.links):raise ValueError('角向射线连接无效')

def _check_angle_source(group):
    if group.library or group.override_library or group.animation_data or not group.is_editable:
        raise ValueError('请保留链接、覆写或包含动画的内部节点组')
    for n in group.nodes:
        if n.type=='GROUP' and n.node_tree:
            _check_angle_source(n.node_tree)


USE_RED='角向使用红通道'
COLOR='角向彩色半径图'
COLOR_REV='xl-curvature-color-radius-170'


ACTIVE_UV='角向按活动UV采样'
FOLD='角向深褶增强'
_FOLD_OFFSET='增强前偏移'


def _install_grid(g):
    matches=[]
    for coord in g.nodes:
        if coord.type!='TEX_COORD' or coord.object is not None:continue
        for edge in coord.outputs['Generated'].links:
            grid=edge.to_node
            if grid.type!='VECT_MATH' or grid.operation!='SCALE' or grid.inputs[3].default_value!=4096.:continue
            if len(grid.outputs[0].links)!=1:continue
            cell=grid.outputs[0].links[0].to_node
            if cell.type=='VECT_MATH' and cell.operation=='FLOOR' and any(e.to_node.type=='TEX_WHITE_NOISE' for e in cell.outputs[0].links):
                matches.append((coord,edge.to_socket))
    if len(matches)!=1:raise ValueError('未定位唯一角向射线抖动坐标，保留原组')
    coord,dst=matches[0]
    pin=g.interface.new_socket(name=ACTIVE_UV,in_out='INPUT',socket_type='NodeSocketBool')
    pin.default_value=False
    pin.description='使用活动渲染 UV。贴图岛、塌缩及重叠可能产生重复。'
    mix=g.nodes.new('ShaderNodeMix');mix.data_type='VECTOR';mix.location=(coord.location.x+210,coord.location.y-650)
    source=g.nodes.new('NodeGroupInput');source.location=(coord.location.x-100,coord.location.y-780)
    uv=coord.outputs['UV']

    # Independent U/V slopes on the geometric tangent plane. A point or line has zero area.
    surface=g.nodes.get('Geometry.002')
    if not surface or surface.bl_idname!='ShaderNodeNewGeometry' or not surface.outputs.get('True Normal'):
        raise ValueError('未找到原切面几何法线，请保留原组')
    base=surface.outputs['True Normal']
    def add(kind,x,y,op=None):
        a=g.nodes.new('ShaderNode'+kind);a.location=(coord.location.x+x,coord.location.y+y)
        if op:a.operation=op
        return a
    l=g.links.new
    split=add('SeparateXYZ',-1150,-1250);l(uv,split.inputs[0])
    slopes=[]
    for i in (0,1):
        bump=add('Bump',-925,-1150-i*390)
        l(base,bump.inputs['Normal']);l(split.outputs[i],bump.inputs['Height'])
        bump.inputs['Distance'].default_value=1.
        tangent=add('VectorMath',-680,-1150-i*390,'CROSS_PRODUCT')
        l(base,tangent.inputs[0]);l(bump.outputs[0],tangent.inputs[1])
        unit=add('VectorMath',-470,-1150-i*390,'NORMALIZE')
        l(tangent.outputs[0],unit.inputs[0])
        slopes.append(unit.outputs[0])
    cross=add('VectorMath',-260,-1850,'CROSS_PRODUCT')
    for i,z in enumerate(slopes):l(z,cross.inputs[i])
    dot=add('VectorMath',-50,-1850,'DOT_PRODUCT')
    l(cross.outputs[0],dot.inputs[0]);l(base,dot.inputs[1])
    area=add('Math',160,-1850,'ABSOLUTE');l(dot.outputs[1],area.inputs[0])
    valid=add('Math',370,-1850,'GREATER_THAN');valid.inputs[1].default_value=math.sqrt(2.**-23)
    l(area.outputs[0],valid.inputs[0])
    gate=add('Math',580,-1850,'MULTIPLY')
    g.links.new(source.outputs[pin.name],gate.inputs[0]);g.links.new(valid.outputs[0],gate.inputs[1])
    g.links.new(gate.outputs[0],mix.inputs[0])
    g.links.new(coord.outputs['Generated'],mix.inputs[4])
    g.links.new(uv,mix.inputs[5])
    g.links.new(mix.outputs[1],dst)
    if any(not link.is_valid for link in g.links):
        raise ValueError('角向采样连接无效，请保留原组')


def _angle_copy(old, *, color_map=False):
    if old.get("xl_oc_revision")!="xl-curvature-contact-183" or old.library or old.animation_data or len([s for s in old.interface.items_tree if getattr(s,'in_out',None)=='OUTPUT']) not in (6,7):
        raise ValueError('需要本地六或七输出的切面首击组')
    _check_angle_source(old)
    g=old.copy()
    core=None
    try:
        g.use_fake_user=False
        out=next(n for n in g.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        pin=out.inputs['切面首击'].links[0].from_socket
        src=pin.node
        if src.type!='GROUP' or src.node_tree.library or src.node_tree.animation_data or sum(n.bl_idname=='ShaderNodeRaycast' for n in src.node_tree.nodes)!=24:
            raise ValueError('需要原生24射线切面首击')
        core=src.node_tree.copy()
        core.use_fake_user=False
        _angle_extend(core)
        _install_grid(core)
        core.name='切面角向扩散 · 24'
        g.interface.new_socket(name=KEY,in_out='OUTPUT',socket_type='NodeSocketFloat')
        epsilon_socket(g)
        source=g.nodes.new('NodeGroupInput');source.location=(src.location.x-350,src.location.y-900)
        branch=g.nodes.new('ShaderNodeGroup');branch.node_tree=core
        branch.location=(src.location.x,src.location.y-900)
        g.links.new(source.outputs[EPS],branch.inputs[EPS])
        for i,j in zip(src.inputs,branch.inputs):
            if i.is_linked:g.links.new(i.links[0].from_socket,j)
        # Keep the six/seven original outputs on their existing reversal control.
        side=g.interface.new_socket(name=SIDE,in_out='INPUT',socket_type='NodeSocketBool',
            description='仅影响角向扩散。反转法线时，开启只调换切面起点，关闭时同时翻转采样半球')
        side.default_value=True
        g.links.new(source.outputs[SIDE],branch.inputs['仅切面换侧'])
        offset=branch.inputs['偏移']
        if not offset.is_linked:raise ValueError('缺少偏移输入')
        floor=g.nodes.new('ShaderNodeClamp')
        floor.label='角向偏移 · OC 输入范围'
        floor.location=(branch.location.x-460,branch.location.y+290)
        floor.inputs[1].default_value=.00001
        floor.inputs[2].default_value=1.
        g.links.new(offset.links[0].from_socket,floor.inputs[0])
        g.links.new(floor.outputs[0],offset)
        spread=branch.inputs['扩散']
        if not spread.is_linked:raise ValueError('缺少扩散输入')
        bound=g.nodes.new('ShaderNodeMath');bound.operation='MINIMUM'
        bound.label='角向扩散 · OC 输入范围'
        bound.location=(branch.location.x-230,branch.location.y+290)
        bound.inputs[1].default_value=1.
        g.links.new(spread.links[0].from_socket,bound.inputs[0])
        g.links.new(bound.outputs[0],spread)
        radius=branch.inputs['半径']
        if not radius.is_linked:raise ValueError('缺少半径输入')
        minimum=g.nodes.new('ShaderNodeMath');minimum.operation='MAXIMUM'
        minimum.label='OC 半径下限 · 贴图前';minimum.location=(branch.location.x-350,branch.location.y-300)
        g.links.new(radius.links[0].from_socket,minimum.inputs[0])
        minimum.inputs[1].default_value=.0001
        # Texture values interpolate from the minimum reach to the full radius.
        mask=branch.inputs['半径贴图']
        if not mask.is_linked:raise ValueError('缺少半径贴图输入')
        strength=mask.links[0].from_socket
        if color_map:
            use=g.interface.new_socket(name=USE_RED,in_out='INPUT',socket_type='NodeSocketBool',
                description='只让角向扩散输出使用彩色半径图的红通道，关闭时使用原半径贴图')
            use.default_value=False
            rgb=g.interface.new_socket(name=COLOR,in_out='INPUT',socket_type='NodeSocketColor',
                description='接入已正确解码的颜色，使用红通道 0 到 1。仅在开启角向使用红通道后生效')
            rgb.default_value=(1.,1.,1.,1.)
            split=g.nodes.new('ShaderNodeSeparateColor');split.mode='RGB'
            split.location=(branch.location.x-800,branch.location.y-1050)
            g.links.new(source.outputs[COLOR],split.inputs[0])
            choose=g.nodes.new('ShaderNodeMix');choose.data_type='FLOAT'
            choose.location=(branch.location.x-460,branch.location.y-1050)
            g.links.new(source.outputs[USE_RED],choose.inputs[0])
            g.links.new(strength,choose.inputs[2]);g.links.new(split.outputs[0],choose.inputs[3])
            strength=choose.outputs[0]
        lerp=g.nodes.new('ShaderNodeMix');lerp.data_type='FLOAT';lerp.clamp_factor=True;lerp.location=(branch.location.x-180,branch.location.y-450)
        g.links.new(strength,lerp.inputs[0]);lerp.inputs[2].default_value=.00001
        g.links.new(minimum.outputs[0],lerp.inputs[3])
        enable=g.nodes.new('ShaderNodeMath');enable.operation='GREATER_THAN'
        enable.location=(branch.location.x-390,branch.location.y-630)
        g.links.new(strength,enable.inputs[0]);enable.inputs[1].default_value=0.
        effective=g.nodes.new('ShaderNodeMath');effective.operation='MULTIPLY'
        effective.location=(branch.location.x-180,branch.location.y-800)
        g.links.new(enable.outputs[0],effective.inputs[0]);g.links.new(lerp.outputs[0],effective.inputs[1])
        g.links.new(effective.outputs[0],radius)
        g.links.remove(mask.links[0]);mask.default_value=1.

        uv_pin=g.interface.new_socket(name=ACTIVE_UV,in_out='INPUT',socket_type='NodeSocketBool',
            description='仅影响角向扩散。使用活动渲染 UV，减轻纹理空间变化时的采样漂移。编辑、切换或重叠 UV 可能改变分布')
        uv_pin.default_value=False
        g.links.new(source.outputs[ACTIVE_UV],branch.inputs[ACTIVE_UV])
        fold=g.interface.new_socket(name=FOLD,in_out='INPUT',socket_type='NodeSocketBool',
            description='减轻低扩散下的凹槽发白。扩散不超过 0.25 时采用 16 个半球与 4 个切向采样，至 0.3125 恢复全部 8 个切向采样。连续弯面可能变暗。反转法线或非正偏移时旁路')
        fold.default_value=False
        g.links.new(source.outputs[FOLD],branch.inputs[FOLD])
        g.links.new(floor.inputs[0].links[0].from_socket,branch.inputs[_FOLD_OFFSET])
        g.links.new(branch.outputs['切面首击'],out.inputs[KEY])
        if any(not e.is_valid for e in g.links):raise ValueError('无效连接')
        g['xl_oc_revision']=COLOR_REV if color_map else ANGLE_REV
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        if core is not None:bpy.data.node_groups.remove(core)
        raise

ANGLE_OLD='_xl_angle_source_166'
ANGLE_STATE='_xl_angle_snapshot_166'
ANGLE_REV='xl-curvature-angle-166'


def _angle_current(tree, q):
    return bool(tree and tree.is_editable and q and q.type=='GROUP' and not q.mute
                and q.node_tree and q.node_tree.get('xl_oc_revision')==ANGLE_REV
                and ANGLE_OLD in q and ANGLE_STATE in q and q.outputs.get(KEY)
                and q.outputs.get('切面首击') and q.inputs.get(EPS))


def _angle_checked(q):
    old=q[ANGLE_OLD]
    current=q.node_tree
    if (not isinstance(old,bpy.types.ShaderNodeTree) or old.library or old.override_library
            or current.library or current.override_library or old.get('xl_oc_revision')!='xl-curvature-contact-183'):
        raise ValueError('原曲率组或角向组不可用')
    if any(g.animation_data or any(n.type=='GROUP' and n.node_tree and n.node_tree.animation_data
                                  for n in g.nodes) for g in (old,current)):
        raise ValueError('保留组内动画，请手动选择输出')
    _check_angle_source(old)
    _check_angle_source(current)
    if fingerprint(old) not in STOCK or snapshot(current,KEY)!=q[ANGLE_STATE]:
        raise ValueError('曲率组已编辑，请手动选择输出')
    return old


class XL_OT_contact_angle(bpy.types.Operator):
    bl_idname='node.xl_contact_angle'
    bl_label='添加角向扩散输出'
    bl_description='在六或七输出切面首击组的副本中添加最多 24 条射线的角向扩散。仅 Cycles，原输出和接线保留。半径贴图按 0 到 1 取值'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        _,q=active(context)
        return bool(XL_OT_contact_preview.poll(context) and len(q.outputs) in (6,7) and not q.inputs.get(SIDE)
                    and not q.inputs.get(EPS) and not q.outputs.get(KEY))

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        old=q.node_tree
        shell=None
        try:
            if any(k in q for k in (BACKUP,TOKEN,ANGLE_OLD,ANGLE_STATE)):
                raise ValueError('保留已有备份和自定义数据')
            if fingerprint(old) not in STOCK:
                raise ValueError('请使用未改动的六或七输出切面首击组')
            shell=_angle_copy(old)
            shell.name=old.name+' · 角向'
            state=snapshot(shell,KEY)
            q.node_tree=shell
            q[ANGLE_OLD]=old
            q[ANGLE_STATE]=state
        except Exception as exc:
            if shell is not None:
                if q.node_tree==shell:q.node_tree=old
                for k in (ANGLE_OLD,ANGLE_STATE):
                    if k in q:del q[k]
                extra=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
                core=extra.inputs[KEY].links[0].from_node.node_tree
                if not shell.users:bpy.data.node_groups.remove(shell)
                if not core.users:bpy.data.node_groups.remove(core)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}


class XL_OT_switch_angle(bpy.types.Operator):
    bl_idname='node.xl_switch_angle'
    bl_label='切换角向扩散与切面首击'
    bl_description='切换当前节点的全部直接接线。两种输出均在使用时请手动选择'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(_angle_current(tree,q) and q.outputs[KEY].is_linked!=q.outputs['切面首击'].is_linked)

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        source,target=q.outputs['切面首击'],q.outputs[KEY]
        if target.is_linked:source,target=target,source
        dest=[]
        try:
            _angle_checked(q)
            if any(not p.enabled or p.is_unavailable for p in (source,target)):
                raise ValueError('输出当前不可用')
            for edge in list(source.links):
                pin=edge.to_socket
                if (not edge.is_valid or edge.is_muted or edge.to_node.mute
                        or edge.to_node.type=='REROUTE' or pin.is_multi_input or not pin.enabled
                        or pin.is_unavailable or len(pin.links)!=1):
                    raise ValueError('存在静音、转接或特殊输入，已保留原连接')
                dest.append(pin)
            if target.link_limit and len(dest)>target.link_limit:
                raise ValueError('目标端口连接数不足')
            for pin in dest:_redirect(tree,target,pin)
        except Exception as exc:
            for pin in dest:
                if not pin.links or pin.links[0].from_socket!=source:tree.links.new(source,pin)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}


class XL_OT_restore_angle(bpy.types.Operator):
    bl_idname='node.xl_restore_angle'
    bl_label='恢复角向扩散前的曲率组'
    bl_description='先移除角向输出及新增输入的连线，将角向选项恢复为初始值，再恢复原组'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(_angle_current(tree,q) and not q.outputs[KEY].is_linked and not q.inputs[EPS].is_linked
                    and not (q.inputs.get(SIDE) and q.inputs[SIDE].is_linked)
                    and not (q.inputs.get(ACTIVE_UV) and q.inputs[ACTIVE_UV].is_linked)
                    and not (q.inputs.get(FOLD) and q.inputs[FOLD].is_linked))

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context);cur=q.node_tree
        try:
            old=_angle_checked(q)
            if cur.users!=1 or tree.animation_data:
                raise ValueError('节点组已共享或存在动画，请保留角向端口，改接切面首击')
            pin=q.inputs[EPS]
            if pin.default_value!=cur.interface.items_tree[EPS].default_value or pin.hide:
                raise ValueError('请先恢复角向射线容偏的默认设置')
            side=q.inputs.get(SIDE)
            if side and (side.is_linked or side.hide or side.default_value!=cur.interface.items_tree[SIDE].default_value):
                raise ValueError('请先断开「角向反转仅换侧」输入并恢复为开启')
            uv_pin=q.inputs.get(ACTIVE_UV)
            if uv_pin and (uv_pin.is_linked or uv_pin.hide or uv_pin.default_value):
                raise ValueError('请先断开并关闭「角向按活动UV采样」，再恢复原组')
            fold=q.inputs.get(FOLD)
            if fold and (fold.is_linked or fold.hide or fold.default_value):
                raise ValueError('请先断开并关闭「角向深褶增强」，再恢复原组')
            q.node_tree=old
            del q[ANGLE_STATE];del q[ANGLE_OLD]
        except Exception as exc:
            if q.node_tree!=cur:q.node_tree=cur
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}


def _color_sibling(node):
    tree=node.id_data
    if (node.type!='GROUP' or node.mute or not node.node_tree or tree.library or
        tree.override_library or not tree.is_editable or tree.bl_idname!='ShaderNodeTree'):
        raise ValueError('需要可编辑的本地原组')
    _color_animation(tree,node)
    if any(e.is_muted or not e.is_valid for p in node.inputs for e in p.links):
        raise ValueError('保留已静音或无效输入')
    old=node.node_tree
    selected=[z for z in tree.nodes if z.select]
    active=tree.nodes.active
    branch=None
    if fingerprint(old) not in STOCK:
        raise ValueError('请使用未修改的六或七输出切面首击组')
    group=_angle_copy(old,color_map=True)
    try:
        branch=tree.nodes.new('ShaderNodeGroup')
        branch.node_tree=group
        group.name=old.name+' · 彩色半径'
        branch.label='角向曲率 · 彩色半径'
        branch.parent=node.parent
        branch.location=(node.location.x,node.location.y-max(780.,node.dimensions.y+100.))
        branch.width=max(220.,node.width)
        _color_wire(tree,node,branch)
        pin=node.inputs['半径贴图']
        if pin.is_linked and pin.links[0].from_socket.type=='RGBA':
            color=pin.links[0].from_socket
            _color_capacity(color)
            edge=tree.links.new(color,branch.inputs[COLOR],verify_limits=False)
            if not edge.is_valid:raise ValueError('半径图颜色连接无效')
        return branch
    except Exception:
        if branch is not None:tree.nodes.remove(branch)
        nested=[n.node_tree for n in group.nodes if n.type=='GROUP' and n.inputs.get(EPS)]
        if not group.users:bpy.data.node_groups.remove(group)
        for sub in nested:
            if sub and not sub.users:bpy.data.node_groups.remove(sub)
        raise
    finally:
        for z in tree.nodes:z.select=z in selected
        tree.nodes.active=active

def _color_wire(tree,node,branch):
    for p in node.inputs:
        q=branch.inputs[p.name]
        if p.identifier!=q.identifier:raise ValueError('接口不匹配')
        if hasattr(p,'default_value'):q.default_value=p.default_value
        if p.is_linked:
            src=p.links[0].from_socket
            _color_capacity(src)
            edge=tree.links.new(src,q,verify_limits=False)
            if not edge.is_valid:raise ValueError('无效输入连接')

def _color_capacity(src):
    if len(src.links)>=src.link_limit:raise ValueError('上游连接数量达到上限')

def _color_animation(tree,node):
    data=tree.animation_data
    if not data:return
    if data.drivers or data.nla_tracks:
        raise ValueError('保留驱动或非线性动画的材质树')
    if not data.action:return
    prefix=node.path_from_id()
    for layer in data.action.layers:
        for strip in layer.strips:
            if strip.type!='KEYFRAME':
                raise ValueError('未知动作片段')
            for bag in strip.channelbags:
                for f in bag.fcurves:
                    path=f.data_path
                    if path.startswith(prefix+'.') or path.startswith(prefix+'['):
                        raise ValueError('原节点已有动画，不能用静态值复制')
                    if not path.startswith('nodes["'):
                        raise ValueError('保留非命名节点动画')
                    try:tree.path_resolve(path,False)
                    except (ValueError,TypeError,AttributeError):
                        raise ValueError('保留失效的动画路径') from None


class XL_OT_color_angle(bpy.types.Operator):
    bl_idname='node.xl_color_angle'
    bl_label='新建彩色半径副本'
    bl_description='原节点和下游保持不动。在下方添加独立角向曲率副本，共用输入接线。半径贴图直接接颜色时同步接入彩色口，红通道需手动开启'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        return XL_OT_contact_angle.poll(context)

    def execute(self,context):
        from .quick_tools import active,choose
        if not self.poll(context):return {'CANCELLED'}
        tree,node=active(context)
        try:
            branch=_color_sibling(node)
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        choose(tree,branch)
        self.report({'INFO'},'副本在原组下方，请将角向扩散输出接到材质')
        return {'FINISHED'}

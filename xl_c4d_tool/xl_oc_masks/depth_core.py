from .motion_check import stamp,intact
def build(source):
    import bpy
    assert source.get('xl_oc_revision')=='xl-noise-abs10-dent-hdr-4'
    rev='xl-box-space-9'
    for g in bpy.data.node_groups:
        if g.library is None and g.get('xl_oc_revision')==rev and intact(g):return g,False
    g=source.copy();g.name='XL_OC_四维方格分段散列';g['xl_oc_revision']=rev
    try:
        nodes=g.nodes;link=g.links.new
        white=[n for n in nodes if n.type=='TEX_WHITE_NOISE' and n.noise_dimensions=='4D']
        assert len(white)==4
        i=white[0].inputs['W'].links[0].from_node
        left=min(n.location.x for n in nodes)-500;bottom=min(n.location.y for n in nodes)-600
        def math(op,a,b=None):
            nonlocal left
            n=nodes.new('ShaderNodeMath');n.operation=op;n.location=(left,bottom);left+=200
            for j,v in enumerate((a,b)):
                if hasattr(v,'node'):link(v,n.inputs[j])
                elif v is not None:n.inputs[j].default_value=v
            return n.outputs[0]
        # Resolve the original four corner selectors before changing links.
        corners=[n.outputs[0].links[0].to_node for n in white]
        assert all(q.type=='MIX' for q in corners)
        row=corners[0].outputs[0].links[0].to_node
        if row.type!='MIX':row=next(a.to_node for a in corners[0].outputs[0].links if a.to_node.type=='MIX')
        grid=row.outputs[0].links[0].to_node
        mul=grid.outputs[0].links[0].to_node
        plus=mul.outputs[0].links[0].to_node
        assert grid.type=='MIX' and mul.operation=='MULTIPLY' and plus.operation=='ADD'
        t=i.outputs['时间']
        lo=math('FLOOR',t);hi=math('ADD',lo,1);w=math('SUBTRACT',t,lo)
        weight=math('INVERSE_SQRT',math('ADD',math('MULTIPLY',w,w),math('MULTIPLY',math('SUBTRACT',1,w),math('SUBTRACT',1,w))))
        split=nodes.new('ShaderNodeSeparateXYZ');split.location=(left,bottom-450)
        fraction=next(q for q in nodes if q.type=='VECT_MATH' and q.operation=='FRACTION' and q.inputs[0].links[0].from_node.type=='VECT_MATH')
        # Keep integer cell addresses separate from sub-cell coordinates.
        original=fraction.inputs[0].links[0].from_node
        position=original.inputs[0].links[0].from_socket
        shift=original.inputs[1].links[0].from_socket
        floor=next(e.to_node for e in original.outputs[0].links if e.to_node.operation=='FLOOR')
        def vec(op,a,b=None):
            nonlocal left
            q=nodes.new('ShaderNodeVectorMath');q.operation=op;q.location=(left,bottom);left+=200
            link(a,q.inputs[0])
            if b is not None:link(b,q.inputs[1])
            return q.outputs[0]
        split_seed=g.interface.new_socket(name='使用分段种子',in_out='INPUT',socket_type='NodeSocketBool')
        split_seed.default_value=False
        split_seed.description='启用后忽略原随机种子。高位乘 65536 加低位为有符号种子。分段图案与普通种子不同。'
        for title,minimum,maximum in [('种子高位',-32768,32767),('种子低位',0,65535)]:
            part=g.interface.new_socket(name=title,in_out='INPUT',socket_type='NodeSocketInt')
            part.min_value=minimum;part.max_value=maximum;part.default_value=0
        # Both 16-bit parts remain exact in shader floats. Use separate lattice axes.
        pair=nodes.new('ShaderNodeCombineXYZ')
        link(i.outputs['种子低位'],pair.inputs[0]);link(i.outputs['种子高位'],pair.inputs[1])
        # Hash both parts before conversion to bounded lattice offsets.
        hash_node=nodes.new('ShaderNodeTexWhiteNoise');hash_node.noise_dimensions='2D'
        link(pair.outputs[0],hash_node.inputs[0])
        spread=nodes.new('ShaderNodeVectorMath');spread.operation='SCALE'
        spread.inputs[3].default_value=65536.
        link(hash_node.outputs['Color'],spread.inputs[0])
        lattice=vec('FLOOR',spread.outputs[0])
        zero=math('MAXIMUM',math('ABSOLUTE',i.outputs['种子低位']),math('ABSOLUTE',i.outputs['种子高位']))
        keep=nodes.new('ShaderNodeVectorMath');keep.operation='SCALE'
        link(lattice,keep.inputs[0]);link(math('GREATER_THAN',zero,0),keep.inputs[3])
        selector=nodes.new('ShaderNodeMix');selector.data_type='VECTOR'
        link(i.outputs['使用分段种子'],selector.inputs[0]);link(shift,selector.inputs[4]);link(keep.outputs[0],selector.inputs[5])
        shift=selector.outputs[1]
        local=vec('ADD',position,vec('FRACTION',shift))
        address=vec('ADD',vec('FLOOR',local),vec('FLOOR',shift))
        opt=g.interface.new_socket(name='精细位移',in_out='INPUT',socket_type='NodeSocketBool')
        opt.default_value=False
        opt.description='减少大种子下细小位移的跳格。开启会改变部分采样，不能恢复超出浮点精度的种子。'
        precise=math('MAXIMUM',i.outputs['使用分段种子'],i.outputs['精细位移'])
        def choose(a,b):
            q=nodes.new('ShaderNodeMix');q.data_type='VECTOR'
            link(precise,q.inputs[0]);link(a,q.inputs[4]);link(b,q.inputs[5])
            return q.outputs[1]
        edges=list(floor.outputs[0].links)
        selected=choose(floor.outputs[0],address)
        for edge in edges:link(selected,edge.to_socket)
        link(choose(original.outputs[0],local),fraction.inputs[0])
        link(fraction.outputs[0],split.inputs[0])
        z=split.outputs[2]
        smooth=math('MULTIPLY',math('MULTIPLY',z,z),math('SUBTRACT',3,math('MULTIPLY',2,z)))
        factor=smooth
        inv=math('SUBTRACT',1,factor)
        norm=math('INVERSE_SQRT',math('ADD',math('MULTIPLY',inv,inv),math('MULTIPLY',factor,factor)))
        gain=math('MULTIPLY',weight,norm)
        bias=math('SUBTRACT',.5,math('MULTIPLY',.5,gain))
        for j,n in enumerate(white):
            target=n.outputs[0].links[0].to_socket
            link(lo,n.inputs['W']);b=nodes.new('ShaderNodeTexWhiteNoise');b.noise_dimensions='4D';b.location=(left,bottom-460*j)
            link(n.inputs[0].links[0].from_socket,b.inputs[0]);link(hi,b.inputs['W'])
            mix=nodes.new('ShaderNodeMix');mix.data_type='FLOAT';mix.location=(left+210,bottom-460*j)
            link(w,mix.inputs[0]);link(n.outputs[0],mix.inputs[2]);link(b.outputs[0],mix.inputs[3])
            left+=420
            offset=nodes.new('ShaderNodeVectorMath');offset.operation='ADD';offset.location=(left,bottom-430)
            link(n.inputs[0].links[0].from_socket,offset.inputs[0]);offset.inputs[1].default_value=(0.,0.,1.)
            upper=nodes.new('ShaderNodeMix');upper.data_type='FLOAT';upper.location=(left+440,bottom-500);link(w,upper.inputs[0])
            for k,time in enumerate((lo,hi)):
                sample=nodes.new('ShaderNodeTexWhiteNoise');sample.noise_dimensions='4D';sample.location=(left+210,bottom-430-k*360)
                link(offset.outputs[0],sample.inputs[0]);link(time,sample.inputs['W']);link(sample.outputs[0],upper.inputs[2+k])
            blend=nodes.new('ShaderNodeMix');blend.data_type='FLOAT';blend.location=(left+650,bottom-360)
            link(factor,blend.inputs[0]);link(mix.outputs[0],blend.inputs[2]);link(upper.outputs[0],blend.inputs[3])
            left+=860
            x=math('MULTIPLY_ADD',blend.outputs[0],gain);link(bias,x.node.inputs[2])
            link(x,target)
        for corner in corners:
            value=corner.inputs[3].links[0].from_socket
            for edge in list(corner.outputs[0].links):link(value,edge.to_socket)
        raw=plus.outputs[0]
        fold=math('ABSOLUTE',math('SUBTRACT',math('MULTIPLY',raw,2),1))
        m=nodes.new('ShaderNodeMix');m.data_type='FLOAT';m.location=(left,bottom);left+=220
        link(i.outputs['绝对值'],m.inputs[0]);link(raw,m.inputs[2]);link(fold,m.inputs[3])
        output=next(q for q in nodes if q.type=='GROUP_OUTPUT' and q.is_active_output)
        for j in (0,1):
            val=math('MULTIPLY',m.outputs[0],i.outputs['强度']);val.node.use_clamp=j==0
            link(val,output.inputs[j])
        parents={}
        for edge in g.links:parents.setdefault(edge.to_node,[]).append(edge.from_node)
        used=set()
        def visit(q):
            if q in used:return
            used.add(q)
            for parent in parents.get(q,()):visit(parent)
        visit(output)
        for q in list(nodes):
            if q not in used:nodes.remove(q)
        for socket in list(g.interface.items_tree):
            if socket.name in ('噪波类型','使用四维噪波','增益','频率倍增','八度'):g.interface.remove(socket)
        g.description='四维方格专用。深度和时间连续，格内图案不同于普通方格。'
        levels={};counts={}
        def level(q):
            if q not in levels:levels[q]=max([0]+[1+level(parent) for parent in parents.get(q,())])
            return levels[q]
        for q in nodes:
            col=level(q);q.location=(250*col,-490*counts.get(col,0));counts[col]=counts.get(col,0)+1
        stamp(g)
    except Exception:
        if not g.users:bpy.data.node_groups.remove(g)
        raise
    return g,True


def set_seed(node, value):
    if type(value) is not int or not -(1 << 31) <= value < (1 << 31):
        raise ValueError('种子须为有符号 32 位整数')
    high,low=divmod(value,65536)
    node.inputs['种子高位'].default_value=high
    node.inputs['种子低位'].default_value=low
    node.inputs['使用分段种子'].default_value=True


def clean_time(path,name):
    import bpy
    for g in bpy.data.node_groups:
        if g.library is None and g.get('xl_oc_revision')=='xl-box-space-9' and intact(g):return g,False
    with bpy.data.libraries.load(str(path),link=False) as (src,dst):
        if name not in src.node_groups:raise RuntimeError(name)
        dst.node_groups=[name]
    raw=dst.node_groups[0]
    raw.use_fake_user=False
    try:return build(raw)
    finally:
        if not raw.users:bpy.data.node_groups.remove(raw)

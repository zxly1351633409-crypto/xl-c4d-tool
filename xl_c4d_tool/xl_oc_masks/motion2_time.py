from .motion_check import intact, stamp
def build(source):
    import bpy
    assert source.get('xl_oc_revision')=='xl-noise-abs10-dent-hdr-4'
    rev='xl-box-time-14'
    for g in bpy.data.node_groups:
        if g.library is None and g.get('xl_oc_revision')==rev and intact(g):return g,False
    g=source.copy();g.name='XL_OC_噪波四维方格连续时间';g['xl_oc_revision']=rev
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
        t=i.outputs['时间']
        dent=next(n for n in nodes if n.type=='TEX_VORONOI' and n.voronoi_dimensions=='2D' and '凹痕' in n.label)
        split=nodes.new('ShaderNodeSeparateXYZ');split.location=(left-240,bottom)
        raw=dent.inputs[0].links[0].from_socket
        assert raw.node.operation=='ADD' and raw.node.inputs[1].links[0].from_node.label=='种子位移'
        pos=raw.node.inputs[0].links[0].from_socket
        opt=g.interface.new_socket(name='使用分段种子',in_out='INPUT',socket_type='NodeSocketBool')
        opt.description='适用方格与凹痕，二维和四维通用。启用后改用高低位快照，关闭恢复原种子。'
        for title,lo,hi in [('种子高位',-32768,32767),('种子低位',0,65535)]:
            pin=g.interface.new_socket(name=title,in_out='INPUT',socket_type='NodeSocketInt')
            pin.min_value=lo;pin.max_value=hi;pin.default_value=0
        pair=nodes.new('ShaderNodeCombineXYZ');pair.location=(left,bottom-1450)
        link(i.outputs['种子低位'],pair.inputs[0]);link(i.outputs['种子高位'],pair.inputs[1])
        h=nodes.new('ShaderNodeTexWhiteNoise');h.noise_dimensions='2D';h.location=(left+220,bottom-1450)
        link(pair.outputs[0],h.inputs[0])
        shift=nodes.new('ShaderNodeVectorMath');shift.operation='SCALE';shift.location=(left+450,bottom-1450)
        link(h.outputs['Color'],shift.inputs[0]);shift.inputs[3].default_value=256.
        add=nodes.new('ShaderNodeVectorMath');add.operation='ADD';add.location=(left+680,bottom-1450)
        link(pos,add.inputs[0]);link(shift.outputs[0],add.inputs[1])
        valid=math('MAXIMUM',math('ABSOLUTE',i.outputs['种子高位']),i.outputs['种子低位'])
        choose=nodes.new('ShaderNodeMix');choose.data_type='VECTOR';choose.location=(left+140,bottom-1450)
        link(math('GREATER_THAN',valid,0),choose.inputs[0]);link(pos,choose.inputs[4]);link(add.outputs[0],choose.inputs[5])
        left+=220
        use=i.outputs['使用分段种子']
        sel=nodes.new('ShaderNodeMix');sel.data_type='VECTOR';sel.location=(left,bottom-1450)
        link(use,sel.inputs[0]);link(raw,sel.inputs[4]);link(choose.outputs[1],sel.inputs[5]);link(sel.outputs[1],split.inputs[0])
        dents4=next(n for n in nodes if n.type=='TEX_VORONOI' and n.voronoi_dimensions=='4D' and '凹痕' in n.label)
        assert dents4.inputs[0].links[0].from_socket==raw
        link(sel.outputs[1],dents4.inputs[0])
        split.location=(left,bottom);left+=240
        x,y,z=split.outputs
        def shear(axis,driver,flip):
            nonlocal left
            # One field cell per complete spatial phase, time remains independent.
            driver=math("DIVIDE",driver,6.283185307179586)
            samples=[]
            for row in (0,1):
                vec=nodes.new('ShaderNodeCombineXYZ');vec.location=(left,bottom-row*650)
                link(driver,vec.inputs[int(flip)])
                if row:link(t,vec.inputs[1-int(flip)])
                noise=nodes.new('ShaderNodeTexNoise');noise.location=(left+200,bottom-row*650)
                noise.noise_dimensions='2D';noise.inputs['Scale'].default_value=1.
                noise.inputs['Detail'].default_value=0.
                link(vec.outputs[0],noise.inputs[0]);samples.append(noise.outputs['Fac'])
            left+=460
            delta=math('SUBTRACT',samples[1],samples[0])
            return math('ADD',axis,math('MULTIPLY',delta,2.))
        u=shear(x,y,False)
        v=shear(y,u,True)
        join=nodes.new('ShaderNodeCombineXYZ');join.location=(left,bottom);left+=230
        for a,j in zip((u,v,z),join.inputs):link(a,j)
        link(join.outputs[0],dent.inputs[0])
        gate=nodes.new('ShaderNodeMath');gate.operation='COMPARE';gate.location=(left,bottom-400)
        link(i.outputs['噪波类型'],gate.inputs[0]);gate.inputs[1].default_value=0.;gate.inputs[2].default_value=.1
        base=nodes.new('ShaderNodeMix');base.data_type='FLOAT';base.location=(left+250,bottom-400)
        link(gate.outputs[0],base.inputs[0]);link(t,base.inputs[2]);link(math('FLOOR',t),base.inputs[3])
        lo=base.outputs[0];hi=math('ADD',lo,1);w=math('SUBTRACT',t,lo)
        weight=math('INVERSE_SQRT',math('ADD',math('MULTIPLY',w,w),math('MULTIPLY',math('SUBTRACT',1,w),math('SUBTRACT',1,w))))
        bias=math('SUBTRACT',.5,math('MULTIPLY',.5,weight))
        # Route only Box through the already present temporal pair. Its flat
        # slice uses XY exclusively. Reuse the exact original 2D hash at W=0.
        flat=math('MULTIPLY',gate.outputs[0],math('SUBTRACT',1,i.outputs['使用四维噪波']))
        use_pair=math('MAXIMUM',i.outputs['使用四维噪波'],gate.outputs[0])
        use_zero=[math('MULTIPLY',flat,math('LESS_THAN',math('ABSOLUTE',v),.5)) for v in (lo,hi)]
        grid=next(a for a in nodes if a.type=='VECT_MATH' and a.operation=='FLOOR' and len(a.outputs[0].links)==4)
        fraction=next(a for a in nodes if a.type=='VECT_MATH' and a.operation=='FRACTION' and a.inputs[0].links[0].from_socket==raw)
        assert grid.inputs[0].links[0].from_socket==raw
        for q in (grid,fraction):link(sel.outputs[1],q.inputs[0])
        edges=list(grid.outputs[0].links)
        axes=nodes.new('ShaderNodeCombineXYZ');axes.location=(left,bottom-500)
        axes.inputs[0].default_value=axes.inputs[1].default_value=1.
        link(i.outputs['使用四维噪波'],axes.inputs[2])
        mask=nodes.new('ShaderNodeVectorMath');mask.operation='MULTIPLY';mask.location=(left+200,bottom-500)
        link(grid.outputs[0],mask.inputs[0]);link(axes.outputs[0],mask.inputs[1])
        for e in edges:link(mask.outputs[0],e.to_socket)
        left+=460
        # Normalize centered independent quadratic Bernstein samples. Keep W integers.
        half=math('ADD',lo,.5)
        u=math('SUBTRACT',1,w)
        coeff=[math('MULTIPLY',u,u),math('MULTIPLY',math('MULTIPLY',u,w),2),math('MULTIPLY',w,w)]
        sq=[math('MULTIPLY',c,c) for c in coeff]
        norm=math('INVERSE_SQRT',math('ADD',math('ADD',sq[0],sq[1]),sq[2]))
        # Each integer has one derivative field shared by the two adjacent intervals.
        # Rotating the middle coefficient preserves the squared length of the weights.
        nexthalf=math('ADD',hi,.5)
        angle=math('MULTIPLY',w,1.5707963267948966)
        c0=math('MULTIPLY',coeff[1],math('COSINE',angle))
        c1=math('MULTIPLY',coeff[1],math('SINE',angle))
        total=math('ADD',math('ADD',coeff[0],coeff[2]),math('SUBTRACT',c0,c1))
        offset=math('SUBTRACT',.5,math('MULTIPLY',.5,math('MULTIPLY',total,norm)))
        for j,n in enumerate(white):
            target=n.outputs[0].links[0].to_socket
            corner=target.node
            assert corner.type=='MIX' and target==corner.inputs[3]
            original=corner.inputs[2].links[0].from_socket
            link(use_pair,corner.inputs[0])
            link(lo,n.inputs['W']);b=nodes.new('ShaderNodeTexWhiteNoise');b.noise_dimensions='4D';b.location=(left,bottom-460*j)
            link(n.inputs[0].links[0].from_socket,b.inputs[0]);link(hi,b.inputs['W'])
            mix=nodes.new('ShaderNodeMix');mix.data_type='FLOAT';mix.location=(left+210,bottom-460*j)
            link(w,mix.inputs[0])
            for z,white_node in enumerate((n,b)):
                pick=nodes.new('ShaderNodeMix');pick.data_type='FLOAT';pick.location=(left,bottom-2150-z*370)
                link(use_zero[z],pick.inputs[0]);link(white_node.outputs[0],pick.inputs[2]);link(original,pick.inputs[3])
                link(pick.outputs[0],mix.inputs[2+z])
            left+=420
            x=math('MULTIPLY_ADD',mix.outputs[0],weight);link(bias,x.node.inputs[2])
            mid=nodes.new('ShaderNodeTexWhiteNoise');mid.noise_dimensions='4D';mid.location=(left,bottom-840)
            link(n.inputs[0].links[0].from_socket,mid.inputs[0]);link(half,mid.inputs['W'])
            nxt=nodes.new('ShaderNodeTexWhiteNoise');nxt.noise_dimensions='4D';nxt.location=(left+220,bottom-840)
            link(n.inputs[0].links[0].from_socket,nxt.inputs[0]);link(nexthalf,nxt.inputs['W'])
            a=math('MULTIPLY',coeff[0],mix.inputs[2].links[0].from_socket)
            for coef,src in [(c0,mid.outputs[0]),(math('MULTIPLY',c1,-1),nxt.outputs[0]),(coeff[2],mix.inputs[3].links[0].from_socket)]:
                a0=a;a=math('MULTIPLY_ADD',coef,src);link(a0,a.node.inputs[2])
            y=math('MULTIPLY_ADD',a,norm);link(offset,y.node.inputs[2])
            branch=nodes.new('ShaderNodeMix');branch.data_type='FLOAT';branch.location=(left,bottom);left+=230
            link(flat,branch.inputs[0]);link(x,branch.inputs[2]);link(y,branch.inputs[3]);link(branch.outputs[0],target)
    except Exception:
        if not g.users:bpy.data.node_groups.remove(g)
        raise
    stamp(g)
    return g,True

def clean_time(path,name):
    import bpy
    for g in bpy.data.node_groups:
        if g.library is None and g.get('xl_oc_revision')=='xl-box-time-14' and intact(g):return g,False
    with bpy.data.libraries.load(str(path),link=False) as (src,dst):
        if name not in src.node_groups:raise RuntimeError(name)
        dst.node_groups=[name]
    raw=dst.node_groups[0]
    raw.use_fake_user=False
    try:return build(raw)
    finally:
        if not raw.users:bpy.data.node_groups.remove(raw)

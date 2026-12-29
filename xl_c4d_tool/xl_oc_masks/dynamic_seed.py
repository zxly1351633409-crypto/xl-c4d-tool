import bpy
NAME = 'XL_OC_动态噪波独立种子'

def build():
    for group in bpy.data.node_groups:
        if group.library is None and group.bl_idname=='ShaderNodeTree' and group.name.split('.')[0]==NAME and group.get('xl_oc_revision')=='xl-dynamic-seed-axis-3':
            return group,False
    g = bpy.data.node_groups.new(NAME, 'ShaderNodeTree')
    g.description = '4D Noise 独立种子切片；零时图案不同于原二维噪波，非 OC 精确复现。'
    specs = [('向量（接入时启用）', 'NodeSocketVector', (0.0, 0.0, 0.0)), ('使用外部向量', 'NodeSocketBool', False), ('尺度', 'NodeSocketFloat', 1.0), ('随机种子', 'NodeSocketInt', 0), ('时间', 'NodeSocketFloat', 0.0), ('细节', 'NodeSocketFloat', 0.0), ('增益', 'NodeSocketFloat', 0.25), ('频率倍增', 'NodeSocketFloat', 2.1), ('绝对值', 'NodeSocketBool', False), ('强度', 'NodeSocketFloat', 1.0)]
    for name, typ, val in specs:
        x = g.interface.new_socket(name=name, in_out='INPUT', socket_type=typ)
        if name=='细节':
            x.min_value=0.
            x.max_value=15.
            x.description='增加分形层数后，增益和频率倍增开始生效'
        if name=='增益':
            x.min_value=0.
            x.max_value=1.
        if name=='频率倍增':x.min_value=0.
        if name=='时间':x.description='沿噪波第三轴连续采样，支持负值和关键帧。使用 XZ 平面。'
        if name=='随机种子':
            x.min_value=-32767
            x.max_value=32767
            x.description='第四维独立切片，限 ±32767。零种子也与原动态噪波不同。'
        x.default_value = val
    g.interface.new_socket(name='灰度', in_out='OUTPUT', socket_type='NodeSocketFloat')
    n = g.nodes
    l = g.links
    i = n.new('NodeGroupInput')
    o = n.new('NodeGroupOutput')
    geo = n.new('ShaderNodeNewGeometry')
    sel = n.new('ShaderNodeMix')
    sel.data_type = 'VECTOR'
    l.new(i.outputs['使用外部向量'], sel.inputs[0])
    l.new(geo.outputs['Position'], sel.inputs[4])
    l.new(i.outputs['向量（接入时启用）'], sel.inputs[5])
    sep = n.new('ShaderNodeSeparateXYZ')
    l.new(sel.outputs[1], sep.inputs[0])
    join = n.new('ShaderNodeCombineXYZ')
    l.new(sep.outputs['X'], join.inputs['X'])
    l.new(sep.outputs['Z'], join.inputs['Y'])
    l.new(sep.outputs['Y'], join.inputs['Z'])
    scale = n.new('ShaderNodeVectorMath')
    scale.operation = 'SCALE'
    l.new(join.outputs[0], scale.inputs[0])
    l.new(i.outputs['尺度'], scale.inputs[3])
    split = n.new('ShaderNodeSeparateXYZ')
    l.new(scale.outputs[0], split.inputs[0])
    xyz = n.new('ShaderNodeCombineXYZ')
    l.new(split.outputs['X'], xyz.inputs['X'])
    l.new(split.outputs['Y'], xyz.inputs['Y'])
    l.new(i.outputs['时间'], xyz.inputs['Z'])
    tex = n.new('ShaderNodeTexNoise')
    tex.noise_dimensions = '4D'
    lo = n.new('ShaderNodeMath')
    lo.operation = 'MAXIMUM'
    lo.inputs[1].default_value = -32767.
    l.new(i.outputs['随机种子'], lo.inputs[0])
    hi = n.new('ShaderNodeMath')
    hi.operation = 'MINIMUM'
    hi.inputs[1].default_value = 32767.
    l.new(lo.outputs[0], hi.inputs[0])
    l.new(hi.outputs[0], tex.inputs['W'])
    tex.inputs['Scale'].default_value = 0.87
    l.new(i.outputs['细节'], tex.inputs['Detail'])
    l.new(xyz.outputs[0], tex.inputs['Vector'])
    l.new(i.outputs['增益'], tex.inputs['Roughness'])
    l.new(i.outputs['频率倍增'], tex.inputs['Lacunarity'])

    def math(op, a, b, clamp=False):
        z = n.new('ShaderNodeMath')
        z.operation = op
        z.use_clamp = clamp
        for j, v in enumerate((a, b)):
            if hasattr(v, 'node'):
                l.new(v, z.inputs[j])
            elif v is not None:
                z.inputs[j].default_value = v
        return z.outputs[0]
    val = math('ADD', math('MULTIPLY', tex.outputs['Fac'], 0.53), 0.235)
    signed = math('MULTIPLY_ADD', val, 2.0)
    signed.node.inputs[2].default_value = -1.0
    fold = math('ABSOLUTE', signed, None)
    mix = n.new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    l.new(i.outputs['绝对值'], mix.inputs[0])
    l.new(val, mix.inputs[2])
    l.new(fold, mix.inputs[3])
    l.new(math('MULTIPLY', mix.outputs[0], i.outputs['强度'], True), o.inputs['灰度'])
    extra = g.interface.new_socket(name='高动态灰度', in_out='OUTPUT', socket_type='NodeSocketFloat')
    extra.description='保留强度放大后超过 1 的值。遮罩请使用首个灰度输出。'
    l.new(math('MULTIPLY', mix.outputs[0], i.outputs['强度']), o.inputs['高动态灰度'])
    g['xl_oc_revision']='xl-dynamic-seed-axis-3'
    arrange(g)
    return g,True

def arrange(g):
    levels={}
    def level(n):
        if n not in levels:
            levels[n]=max([0]+[level(l.from_node)+1 for i in n.inputs for l in i.links])
        return levels[n]
    counts={}
    for node in g.nodes:
        col=level(node)
        node.location=(235*col,-counts.get(col,0)*490)
        node.width=185
        counts[col]=counts.get(col,0)+1

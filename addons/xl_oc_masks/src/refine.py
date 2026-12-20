"""Shared local response for both branches of the XL procedural dirt group."""
from collections import defaultdict
from terms import thread
from local import profile
from stabilize import seal
from constants import GAINS

def apply(tree):
    existing = defaultdict(list)
    for node in tree.nodes:
        existing[node.label].append(node)
    def source(label, index=0):
        return existing[label][index].outputs[0]
    def occlusion(label):
        ao = existing[label][0].outputs['AO']
        return next(edge.to_node.outputs[0] for edge in ao.links if edge.to_node.label == '采样遮挡')
    # Form a small expression graph before emitting math nodes. Shared
    # terms are evaluated once and unused features never enter the material.
    def minus(a, b):
        return ('SUBTRACT', a, b)
    def prod(*args):
        term = args[0]
        for second in args[1:]:
            term = ('MULTIPLY', term, second)
        return term
    def step(a, b, slope):
        return ('RAMP', minus(a,b), slope)
    cache = {}
    def emit(term, title):
        if not isinstance(term, tuple):
            return term
        if term in cache:
            return cache[term]
        kind = term[0]
        node = tree.nodes.new('ShaderNodeMath')
        node.label = title
        node.operation = 'MULTIPLY' if kind == 'RAMP' else kind
        node.use_clamp = kind == 'RAMP'
        for i, part in enumerate(term[1:]):
            value = emit(part, title)
            if isinstance(value,(int,float)):
                node.inputs[i].default_value = value
            else:
                tree.links.new(value,node.inputs[i])
        cache[term] = node.outputs[0]
        return cache[term]
    def raw(side,scope,labels):
        return [occlusion(side+' · '+scope+' · '+lab) for lab in labels]
    variables = [existing['表面凹凸'][0].outputs['Pointiness'],source('棱面响应'),
                 *raw('外侧','全场',('极近','近','中','远')),
                 *raw('内侧','全场',('近','中','远')),
                 *raw('内侧','自身',('近','中','远')),
                 occlusion('外侧 · 自身 · 中'),source('分面接触'),source('近壁次数'),source('微结构厚度')]
    outputs = existing['保留空白表面']
    assert len(outputs) == 2
    for i, out in enumerate(outputs):
        fine = out.inputs[0].links[0].from_socket
        assert fine.node.label == '密接亮度稳定'
        whole = source(('联合细节','全场细面')[i])
        curve = prod(source('细弧响应'),source('平面与细弧'),source('连续线芯',i),source('细股内弧',i))
        value = 0.
        for func, name, key in ((seal,'薄壁采样补偿','seal'), (profile,'弧壁明暗','wall'), (thread,'纤维贴合','thread')):
            weights = GAINS[key]
            if not weights:
                continue
            features = func(step,prod,minus,fine,*variables,curve)
            result = 0.
            for feature, weight in weights.items():
                result = ('MULTIPLY_ADD',features[feature],weight,result)
            if key!='seal':
                result = ('MINIMUM',.112,('MAXIMUM',-.112,result))
            if key == 'wall':
                # Open flanks only receive relief while the medium inward
                # cone sees enough of the same surface. Limit leakage onto
                # convex edges unless that cone is almost fully covered.
                bend, outer, inner = variables[0], variables[5], variables[10]
                curved = prod(step(.542,bend,125),step(.39,outer,7))
                limit = minus(1.,prod(minus(1.,curved),step(.94,inner,12)))
                result = prod(result,step(inner,.422,15),limit)
            value = emit(('ADD',value,result),name)
        leaf = emit(('ADD',fine,prod(whole,value)),'内壁与交织细节')
        leaf.node.use_clamp=True
        tree.links.new(leaf,out.inputs[0])
    return len(tree.nodes)

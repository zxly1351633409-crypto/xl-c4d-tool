"""Reuse existing probes. Restrict traces to branches that can consume them."""
from collections import defaultdict
def apply(t):
    old=defaultdict(list)
    for n in t.nodes:old[n.label].append(n)
    def src(k,i=0):return old[k][i].outputs[0]
    def raw(k):
        return next(e.to_node.outputs[0] for e in old[k][0].outputs['AO'].links if e.to_node.label=='采样遮挡')
    seen={}
    def op(code,x,y,clamp=False):
        key=(code,x,y,clamp)
        if key in seen:return seen[key]
        n=t.nodes.new('ShaderNodeMath');n.operation=code;n.label='内壁接触范围';n.use_clamp=clamp
        for s,v in zip(n.inputs,(x,y)):
            if isinstance(v,(float,int)):s.default_value=v
            else:t.links.new(v,s)
        seen[key]=n.outputs[0]
        return n.outputs[0]
    def prod(*args):
        x=args[0]
        for y in args[1:]:x=op('MULTIPLY',x,y)
        return x
    def sub(x,y):return op('SUBTRACT',x,y)
    def step(x,y,k):
        if isinstance(x,(float,int)):x,y,k=y,x,-k
        if not isinstance(y,(float,int)):return op('MULTIPLY',sub(x,y),k,True)
        key=('RAMP',x,y,k)
        if key not in seen:
            n=t.nodes.new('ShaderNodeMapRange');n.label='内壁接触范围';n.clamp=True
            n.inputs[1].default_value=y;n.inputs[2].default_value=y+1./k
            t.links.new(x,n.inputs[0]);seen[key]=n.outputs[0]
        return seen[key]
    def inside_band(x,lo,hi):return prod(op('GREATER_THAN',x,lo),op('LESS_THAN',x,hi))
    def trim(n,k,weight):
        s=n.inputs[k]
        start=s.links[0].from_socket
        v=prod(start,weight)
        t.links.new(v,s)
    p=old['表面凹凸'][0].outputs['Pointiness']
    c=src('棱面响应')
    u,l,w,h=[raw('外侧 · 全场 · '+k)for k in ('极近','近','中','远')]
    a,b,far=[raw('内侧 · 全场 · '+k)for k in ('近','中','远')]
    y0,y1,y2=[raw('内侧 · 自身 · '+k)for k in ('近','中','远')]
    own=raw('外侧 · 自身 · 中')
    fac=src('分面接触');inside=src('近壁次数');micro=src('微结构厚度')
    both=prod(src('联合细节'),src('全场细面'))
    mixed=sub(1.,both)
    # Only the stepped groove needs the shortest self cone in all-object mode.
    slot=prod(inside_band(p,.456,.517),op('GREATER_THAN',u,.077),op('GREATER_THAN',l,.129),op('LESS_THAN',y1,.610))
    trim(old['外侧 · 自身 · 极近'][0],'Distance',op('MAXIMUM',mixed,slot))
    for k in ('近','远'):trim(old['外侧 · 自身 · '+k][0],'Distance',mixed)
    # Outside the active object mode only the local material contributes.
    for j in range(24):
        trim(old['外部射线 '+str(j+1)][0],2,src('仅其他物体'))
    # Far-side self rays are only needed on a curved lip in all-object
    # mode. Keep full reach in thickness, reverse and isolation modes.
    far_active=op('MAXIMUM',mixed,op('MAXIMUM',src('特殊暗区'),inside_band(p,.492,.545)))
    trim(old['内侧 · 自身 · 远'][0],'Distance',far_active)
    # Lateral rays only feed the plate response.
    plate=inside_band(p,.534,.567)
    for i in range(8):trim(old['板内侧向测距 %02d'%(i+1)][0],'Length',plate)
    for i,out in enumerate(old['保留空白表面']):
        whole=src(('联合细节','全场细面')[i])
        prev=out.inputs[0].links[0].from_socket
        f=src('密接亮度稳定',i)
        # A fully blocked inner wall and a narrow reflective lip can
        # both hide a missing ray. Guard the edge of the shallow bevel.
        cap=prod(step(p,.493,118),step(.523,p,121),step(y1,.882,13),step(y0,.846,11),step(y2,.89,10),step(.08,u,16),step(inside,.203,14),step(c,.20,11),step(w,.76,13),step(.359,l,11),step(own,.37,10),step(fac,.66,8),step(.70,f,9),sub(.88,f))
        slit=prod(step(p,.517,113),step(.544,p,120),step(y1,.91,18),step(y2,.89,10),step(.616,a,15),step(.633,y0,15),step(h,.847,13),step(micro,.244,11),step(inside,.31,11),step(w,.817,13),step(.40,own,10),step(l,.642,10),step(fac,.81,11),step(.920,f,19),sub(.947,f))
        extra=op('ADD',prod(.55,cap),prod(.37,slit))
        # Clamp rare shallow highlights where inward depth is solid but
        # the transverse cone missed the lip. Keep fully open plates intact.
        # Taper compensation before the underlying shoulder becomes dark.
        lip=prod(step(p,.517,180),step(.54,p,150),step(c,.61,7),step(y1,.793,14),step(y2,.912,15),step(u,.237,9),step(.604,u,14),step(.68,w,12),step(own,.385,12),step(y0,.282,12),step(.55,y0,11),step(.55,fac,16),step(.71,f,14),step(f,.562,26),sub(.735,f))
        wall=prod(step(p,.51,126),step(.54,p,124),step(fac,.85,16),step(y2,.91,14),step(.79,y1,14),step(w,.818,14),step(y0,.637,12),step(.154,inside,12),step(.896,f,19),sub(.916,f))
        extra=op('ADD',extra,op('ADD',prod(.574,lip),prod(.184,wall)))
        # The difference between outer and inner coverage separates
        # transverse fibres from broad shadows. Keep film settings intact.
        strand=prod(src('细弧响应'),src('平面与细弧'),src('连续线芯',i),src('细股内弧',i))
        gate=prod(strand,step(p,.552,130),step(.196,inside,9),step(h,.001,46),step(c,.12,8))
        weights=[-0.2313223, 0.0566, 0.0062224, -0.0279977, -0.081796, 0.0292528, 0.1101243, 0.1740627, -0.0904118, 0.0613919, -0.0712793, 0.117583, -0.2193079, -0.199664, -0.0943098, 0.015352, -0.0124787]
        terms=(c,u,l,w,h,a,b,y0,y1,own,fac,inside,micro,f,strand,prod(sub(p,.56),40.))
        score=weights[0]
        for v,weight in zip(terms,weights[1:]):
            nd=t.nodes.new('ShaderNodeMath');nd.operation='MULTIPLY_ADD';nd.label='纤维交叠对比'
            t.links.new(v,nd.inputs[0]);nd.inputs[1].default_value=weight
            if isinstance(score,float):nd.inputs[2].default_value=score
            else:t.links.new(score,nd.inputs[2])
            score=nd.outputs[0]
        extra=op('ADD',extra,prod(gate,op('MAXIMUM',-.088,op('MINIMUM',.088,score))))
        # Indirect light reaches a stepped plate through a different
        # cone from the one illuminating a curved open groove.
        plate=prod(step(p,.49,90),step(.547,p,116),step(.19,own,9),step(.49,w,7),step(b,.70,9),step(y1,.533,9),step(.32,inside,7),step(.407,c,5),step(sub(w,own),.021,12),step(.48,y0,8))
        groove=prod(step(p,.502,110),step(.552,p,125),step(.39,own,7),step(.44,w,6),step(.411,b,6),step(.455,y1,7),step(.21,inside,7),step(c,.28,5),step(.19,a,10))
        coeff=[0.0819838, -0.0165305, -0.3764673, -0.0742537, 0.2027409, -0.0560095, 0.1094987, 0.1288413, -0.2833514, -0.1312026, 0.1395746, 0.1155719, 0.0065738, 0.0001964, -0.1762508, -0.0273879, 0.0027086, 0.0021928, 0.0360841, -0.0064092, -0.0497167, 0.0149955, 0.1576072, -0.0228721, -0.0504585, 0.0411762, -0.0759126, 0.0315658, -0.0745507, -0.0899006, -0.0225724, 0.0029505]
        direction=(c,u,l,w,h,a,b,y0,y1,own,fac,inside,micro,f,prod(sub(p,.52),40.))
        transitions=0.
        for base,area in [(0,plate),(16,groove)]:
            shade=coeff[base]
            for v,weight in zip(direction,coeff[base+1:base+16]):
                nd=t.nodes.new('ShaderNodeMath');nd.operation='MULTIPLY_ADD';nd.label='侧壁的亮度过渡'
                t.links.new(v,nd.inputs[0]);nd.inputs[1].default_value=weight
                if isinstance(shade,float):nd.inputs[2].default_value=shade
                else:t.links.new(shade,nd.inputs[2])
                shade=nd.outputs[0]
            transitions=op('ADD',transitions,prod(shade,area))
        extra=op('ADD',extra,prod(step(.76,f,14),op('MAXIMUM',-.066,op('MINIMUM',.066,transitions))))
        value=op('ADD',prev,prod(whole,extra),True)
        value.node.label='内壁遮挡稳定'
        t.links.new(value,out.inputs[0])

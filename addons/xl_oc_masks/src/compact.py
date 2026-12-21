"""Compile single-input saturating affine ramps to native range nodes."""
from collections import defaultdict
def compact(t):
    parents={e.to_socket:e.from_socket for e in t.links}
    users=defaultdict(list)
    for e in t.links:users[e.from_socket].append(e.to_socket)
    def ramp(n):
        return n.type=='MATH' and n.use_clamp and n.operation=='MULTIPLY' and sum(i in parents for i in n.inputs[:2])==1
    remove=[]
    for n in list(t.nodes):
        if not ramp(n):continue
        x,y=n.inputs[:2]
        if y in parents:x,y=y,x
        k=y.default_value
        a=parents[x]
        if not k or len(users[a])!=1:continue
        b=a.node
        if b.type!='MATH' or b.operation!='SUBTRACT' or b.use_clamp:continue
        l,r=b.inputs[:2]
        if (l in parents)==(r in parents):continue
        if r in parents:k=-k;l,r=r,l
        start=r.default_value
        if abs(k)>500:continue
        m=t.nodes.new('ShaderNodeMapRange');m.label=n.label;m.clamp=True
        m.inputs[1].default_value=start;m.inputs[2].default_value=start+1/k
        t.links.new(parents[l],m.inputs[0])
        for dest in users[n.outputs[0]]:
            t.links.new(m.outputs[0],dest);parents[dest]=m.outputs[0]
        remove.extend([n,b])
    for n in remove:t.nodes.remove(n)
    print('COMPACT',len(remove)//2,flush=True)

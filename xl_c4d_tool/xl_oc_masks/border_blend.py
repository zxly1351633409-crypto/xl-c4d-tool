"""Relative-axis blend for the dedicated black-border output only."""
def patch_border(group):
    nodes=group.nodes
    link=group.links.new
    xyz=nodes['绝对法线']
    vec=xyz.inputs[0].links[0].from_socket
    half=nodes['混合半角'].outputs[0]
    dest=nodes['拆分三轴权重'].inputs[0]
    old=dest.links[0].from_socket
    x0=min(n.location.x for n in nodes)
    y0=min(n.location.y for n in nodes)-610
    def new(kind,col,row=0):
        n=nodes.new('ShaderNode'+kind)
        n.location=(x0+235*col,y0-310*row)
        return n
    def feed(s,v):
        if hasattr(v,'node'):link(v,s)
        elif s.type=='VECTOR':s.default_value=(v,)*3
        else:s.default_value=v
    def calc(kind,op,col,row,*args):
        n=new(kind,col,row)
        n.operation=op
        for s,v in zip(n.inputs,args):feed(s,v)
        return n.outputs[0]
    def vm(op,col,row,*args):return calc('VectorMath',op,col,row,*args)
    def math(op,col,row,*args):return calc('Math',op,col,row,*args)
    peak=new('CombineXYZ',1)
    for i in range(3):
        link(math('MAXIMUM',0,i,xyz.outputs[(i+1)%3],xyz.outputs[(i+2)%3]),peak.inputs[i])
    other=peak.outputs[0]
    diff=vm('SUBTRACT',2,0,vec,other)
    total=vm('ADD',2,1,vec,other)
    ratio=vm('DIVIDE',3,0,diff,total)
    q=vm('MULTIPLY',4,0,ratio,ratio)
    # Padé [2/2] of atan(x)/x in x², x=(a-b)/(a+b).
    def poly(row,a,b):
        inner=vm('MULTIPLY_ADD',5,row,q,a,b)
        return vm('MULTIPLY_ADD',6,row,q,inner,1.)
    num=poly(0,64/945,7/9)
    den=poly(1,5/21,10/9)
    angle=vm('MULTIPLY',8,0,ratio,vm('DIVIDE',7,0,num,den))
    hi=math('MAXIMUM',7,1,half,5e-13)
    lo=math('MULTIPLY',8,1,hi,-1.)
    smooth=new('MapRange',9)
    smooth.data_type='FLOAT_VECTOR'
    smooth.interpolation_type='SMOOTHSTEP'
    smooth.clamp=True
    for v,key in ((angle,'Vector'),(lo,'From_Min_FLOAT3'),(hi,'From_Max_FLOAT3')):
        link(v,next(s for s in smooth.inputs if s.identifier==key))
    pick=new('Mix',10)
    pick.data_type='VECTOR'
    pick.factor_mode='UNIFORM'
    link(math('GREATER_THAN',9,2,half,0.),pick.inputs[0])
    link(old,pick.inputs[4])
    link(next(s for s in smooth.outputs if s.identifier=='Vector'),pick.inputs[5])
    link(pick.outputs[1],dest)
    group['xl_border_blend']='pade22'
    if any(not l.is_valid for l in group.links):
        raise ValueError('独立黑边方向权重接线无效')

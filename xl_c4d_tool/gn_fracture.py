"""Author a local, editable Geometry Nodes tree. No dependency graph callbacks or baked pieces."""
import bpy

NAME = 'XL_破碎 2.0'
LEGACY = 'XL_破碎2.001（勉强算完成版）'
REV = 'GN104'

def wire(g, value, socket):
    if isinstance(value, bpy.types.NodeSocket):
        g.links.new(value, socket)
    elif value is not None:
        socket.default_value = value

class Graph:
    def __init__(self, g):
        self.g = g
        self.x, self.y = 0, 0
    def at(self,x,y=0):
        self.x,self.y=x,y
    def node(self,kind,label,*args,**props):
        if not kind.startswith(('FunctionNode','ShaderNode','NodeGroup')):
            kind='GeometryNode'+kind
        n=self.g.nodes.new(kind)
        n.label=label
        n.location=(self.x,self.y)
        n.width=182
        self.y-=340
        for k,v in props.items():setattr(n,k,v)
        for i,a in enumerate(args):
            if a is not None:wire(self.g,a,n.inputs[i])
        return n
    def math(self,op,a,b=None,label=''):
        return self.node('ShaderNodeMath',label or op,a,b,operation=op).outputs[0]
    def vec(self,op,a,b=None,label=''):
        n=self.node('ShaderNodeVectorMath',label or op,a,operation=op)
        if b is not None:wire(self.g,b,n.inputs[3 if op=='SCALE' else 1])
        return n.outputs[1 if op in ('DOT_PRODUCT','DISTANCE','LENGTH') else 0]
    def logic(self,op,a,b=None,label=''):
        return self.node('FunctionNodeBooleanMath',label or op,a,b,operation=op).outputs[0]
    def choose(self,typ,s,a,b,label):
        return self.node('Switch',label,s,a,b,input_type=typ).outputs[0]
    def join(self,a,b,label):
        n=self.node('JoinGeometry',label,a)
        wire(self.g,b,n.inputs[0])
        return n.outputs[0]
    def attr(self,geo,kind,name,field,domain='FACE'):
        return self.node('StoreNamedAttribute',name if isinstance(name,str) else '传递外壳 UV',geo,True,name,field,data_type=kind,domain=domain).outputs[0]

def _surface_stream(p, seed, count, pos):
    """Parallel prefix of an affine congruence. Positions hold exact 15+16 bit limbs.

    The first two entries are the seed and warm-up state. Each pass appends
    one translated copy of the current block, then squares the affine jump.
    No integer overflow, per-draw loop or precomputed sample data.
    """
    N,M=p.node,p.math
    def I(op,x,y,z=None):
        return N('FunctionNodeIntegerMath','序列整数运算',x,y,z,operation=op).outputs[0]
    def split(v):
        return I('MODULO',v,32768),I('DIVIDE',v,32768)
    def affine(a,x,b):
        # (a*x + b) mod 2^31. Each cross-product contains a 15-bit
        # factor. Reduce separately before summing; high*high only
        # contributes its parity at bit 30.
        l,h=a
        u,v=x
        t=I('MULTIPLY_ADD',l,u,b[0])
        c=I('DIVIDE',t,32768)
        one=I('MODULO',I('MULTIPLY_ADD',h,u,c),65536)
        two=I('MODULO',I('MULTIPLY_ADD',l,v,b[1]),65536)
        last=I('MULTIPLY',I('MODULO',h,2),I('MODULO',v,2))
        top=I('MULTIPLY_ADD',last,32768,I('ADD',one,two))
        return I('MODULO',t,32768),I('MODULO',top,65536)
    def combine(q):
        return N('ShaderNodeCombineXYZ','低十五位与高十六位',*q).outputs[0]
    def pack(q):
        return I('MULTIPLY_ADD',q[1],32768,q[0])
    p.at(-7600,-24000)
    cloud=N('Points','初始状态',1,combine(split(seed)),.00001).outputs[0]
    # Four tries per UV sample, plus up to 1024 raw hits and warm-up.
    amount=M('ADD',M('MULTIPLY',count,4.),1026.)
    passes=M('CEIL',M('LOGARITHM',amount,2.),label='按需倍增序列')
    p.at(-7330,-24000)
    start=N('RepeatInput','分段生成分位序列')
    p.at(-5450,-24000)
    end=N('RepeatOutput','分位序列')
    end.repeat_items.new('INT','倍率')
    end.repeat_items.new('INT','增量')
    start.pair_with_output(end)
    def geom(sockets):
        return next(t for t in sockets if t.type=='GEOMETRY')
    wire(p.g,passes,start.inputs['Iterations'])
    wire(p.g,cloud,geom(start.inputs))
    for key in ('倍率','增量'):
        start.inputs[key].default_value=69069
    p.at(-7060,-24000)
    a=split(start.outputs['倍率'])
    b=split(start.outputs['增量'])
    xy=N('ShaderNodeSeparateXYZ','分段状态',pos).outputs
    p.at(-6760,-24000)
    offset=combine(affine(a,(xy['X'],xy['Y']),b))
    old=geom(start.outputs)
    added=N('SetPosition','生成下一段',old,True,offset).outputs[0]
    p.at(-6460,-24000)
    stride=pack(affine(a,a,(0,0)))
    p.at(-6160,-24000)
    bias=pack(affine(a,b,b))
    p.at(-5830,-24000)
    wire(p.g,p.join(added,old,'保留前段顺序'),geom(end.inputs))
    wire(p.g,stride,end.inputs['倍率'])
    wire(p.g,bias,end.inputs['增量'])
    return geom(end.outputs)

def _stream_uv(p, stream, pos, index):
    # Split a 31-bit fraction so the upper 12 bits times a 12-bit
    # coarse mass are exactly representable in single precision.
    N,M=p.node,p.math
    at=M('ADD',index,2.,'跳过种子与预热')
    raw=N('SampleIndex','按序号读分位',stream,pos,at,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    halves=N('ShaderNodeSeparateXYZ','序列高低位',raw).outputs
    top=M('FLOOR',M('DIVIDE',halves['Y'],16.))
    rem=M('ADD',M('MULTIPLY',M('MODULO',halves['Y'],16.),32768.),halves['X'])
    return M('DIVIDE',top,4096.),M('DIVIDE',rem,2147483648.)

def _surface_cdf(p, ins, count, side, idx, pos, align, stream):
    """Draw from the full base-tile raster. No input-dependent random seed.

    The atlas stores inclusive mass within each row. A much smaller second
    table stores preceding rows, to bound float accumulation to 10*P terms.
    Search both tables from a small point cloud, never a grid per draw.
    """
    N,V,M,L=p.node,p.vec,p.math,p.logic
    def vec(x,y=0,z=0):
        return N('ShaderNodeCombineXYZ','组合数值',x,y,z).outputs[0]
    def lookup(geo,value,index):
        return N('SampleIndex','读取累计量',geo,value,index,data_type='FLOAT',domain='POINT').outputs[0]
    def uv(i):
        u=M('ADD',M('MODULO',i,side),.5)
        v=M('SUBTRACT',M('SUBTRACT',side,.5),M('FLOOR',M('DIVIDE',i,side)))
        return V('SCALE',vec(u,v),M('DIVIDE',1,side),'从图片顶行读取格心')
    p.at(-4900,-24000)
    size=M('MULTIPLY',side,side,'基础 UV 全格数')
    # Use the same Position field on the full grid and on ranked UV candidates.
    # The atlas is still lazy. Ordinary images need only the candidate samples.
    grid=N('Points','表面累计格',size,uv(idx),.00001).outputs[0]
    image=ins['图片']
    p.at(-4600,-24000)
    info=N('ImageInfo','读取像素尺寸',image)
    dims=vec(info.outputs['Width'],info.outputs['Height'],1.)
    cell=V('FLOOR',V('SCALE',pos,side),label='还原整数格号')
    ij=N('ShaderNodeSeparateXYZ','整数格坐标',cell).outputs
    den=M('MULTIPLY',side,2.,'双倍网格宽度')
    def pixel(axis,dim,x):
        # st = ((2*i+1)*width + side)/(2*side) - 1.
        # Exact center coincidences have zero remainder, even for non-power-
        # of-two textures. A real, arbitrarily faint neighbor is never cut off.
        p.at(x,-30100)
        odd=M('ADD',M('MULTIPLY',ij[axis],2.),1.)
        num=N('FunctionNodeIntegerMath','像素位置分子',odd,info.outputs[dim],side,operation='MULTIPLY_ADD').outputs[0]
        q=N('FunctionNodeIntegerMath','左侧像素加一',num,den,operation='DIVIDE').outputs[0]
        r=N('FunctionNodeIntegerMath','双线性权重余数',num,den,operation='MODULO').outputs[0]
        return M('SUBTRACT',q,1.),M('DIVIDE',r,den)
    x,fx=pixel('X','Width',-4600)
    y,fy=pixel('Y','Height',-4310)
    p.at(-4020,-30100)
    origin=vec(x,y)
    alphas=[]
    rgb_source=L('OR',align,ins['表面 sRGB 灰度'],'序列按原像素读取灰度')
    def corner(x,y):
        # Encode straight RGB *before* interpolation. The low sRGB segment
        # is a straight line from zero to the continuous branch intersection.
        p.at(-4310+280*(2*y+x),-24000)
        q=V('DIVIDE',V('ADD',origin,(x+.5,y+.5,0.)),dims)
        t=N('ImageTexture','原像素 %d %d'%(x,y),image,q,interpolation='Closest',extension='REPEAT')
        alphas.append(t.outputs['Alpha'])
        linear=V('DOT_PRODUCT',t.outputs['Color'],(.2126,.7152,.0722),'线性像素亮度')
        rgb=V('DIVIDE',t.outputs['Color'],t.outputs['Alpha'],'还原非预乘颜色')
        rgb=V('MINIMUM',V('MAXIMUM',rgb,(0.,)*3),(1.,)*3)
        cut=(.00313066844,)*3
        base=V('MAXIMUM',rgb,cut)
        root=V('POWER',base,(1./2.4,)*3,'逐通道幂')
        high=V('SUBTRACT',(1.,)*3,V('SCALE',V('SUBTRACT',(1.,)*3,root),1.055))
        encoded=V('MULTIPLY',high,V('DIVIDE',rgb,base),'原像素 sRGB')
        mean=V('DOT_PRODUCT',encoded,(1./3.,)*3,'三通道平均')
        return p.choose('FLOAT',rgb_source,linear,mean,'按选项读取像素')
    c=[corner(x,y) for y in range(2) for x in range(2)]
    p.at(-3140,-24000)
    def mix(a,b,k):
        return M('ADD',a,M('MULTIPLY',M('SUBTRACT',b,a),k))
    gray=mix(mix(c[0],c[1],fx),mix(c[2],c[3],fx),fy)
    p.at(-2860,-24000)
    gray=M('MINIMUM',M('MAXIMUM',gray,0.),1.)
    value=p.choose('FLOAT',ins['翻转'],gray,M('SUBTRACT',1.,gray),'反相累计权重')
    w=M('POWER',value,ins['灰度对比度'],'格子权重')
    row=M('FLOOR',M('DIVIDE',idx,side))
    prefix=N('AccumulateField','行内累计',w,row,data_type='FLOAT',domain='POINT')
    # Sum two smaller components to keep faint texels at the far end
    # of a long row. The old path keeps its exact arithmetic and order.
    p.at(-7570,-30700)
    # Each field consumer otherwise re-evaluates four image reads and
    # their colour conversions. Share one temporary value per grid point
    # inside this evaluation only. Keep ordinary sampling on its old path.
    sampled=N('CaptureAttribute','序列格权重只计算一次',grid,domain='POINT')
    sampled.capture_items.new('FLOAT','格权重')
    wire(p.g,w,sampled.inputs['格权重'])
    grid=p.choose('GEOMETRY',align,grid,sampled.outputs[0],'只在序列累计时暂存权重')
    w=p.choose('FLOAT',align,w,sampled.outputs['格权重'],'读取同一次计算的格权重')
    coarse=M('DIVIDE',M('FLOOR',M('MULTIPLY',w,4096.)),4096.)
    def accum(v,group,tag):
        return N('AccumulateField',tag,v,group,data_type='FLOAT',domain='POINT').outputs['Leading']
    fine=M('SUBTRACT',w,coarse)
    # Independent channels of one scan, with unchanged grouping and
    # addition order. The sum is still reconstructed after the scan.
    pair=N('AccumulateField','并行累计行内高位与余量',vec(coarse,fine),row,
           data_type='FLOAT_VECTOR',domain='POINT').outputs['Leading']
    parts=N('ShaderNodeSeparateXYZ','行内两项累计',pair).outputs
    sums=M('ADD',parts['X'],parts['Y'])
    active=p.choose('FLOAT',align,prefix.outputs['Leading'],sums,'分段累计只用于表面序列')
    p.at(-2870,-25200)
    atlas=N('SetPosition','存储每格累计值和权重',grid,True,vec(active,w,idx)).outputs[0]
    axes=N('ShaderNodeSeparateXYZ','查询位置和累计量',pos).outputs
    p.at(-2570,-24000)
    rows=N('Points','行索引',side,(0.,0.,0.),.00001).outputs[0]
    last=M('SUBTRACT',M('MULTIPLY',M('ADD',idx,1.),side),1.)
    mass=lookup(atlas,axes['X'],last)
    totals=N('AccumulateField','逐行累计',mass,0,data_type='FLOAT',domain='POINT')
    table=N('SetPosition','每行起始值和总重',rows,True,vec(totals.outputs['Trailing'],totals.outputs['Total'])).outputs[0]
    total=lookup(table,axes['Y'],0)
    p.at(-2280,-24000)
    rng=N('FunctionNodeRandomValue','与图片和精度无关的分位数',data_type='FLOAT')
    wire(p.g,idx,rng.inputs['ID'])
    wire(p.g,ins['随机种子'],rng.inputs['Seed'])
    draw=next(s for s in rng.outputs if s.enabled and s.type=='VALUE')
    q=M('MULTIPLY',M('MAXIMUM',draw,1.e-7),total,'选择累计位置')
    last=M('SUBTRACT',size,1.)
    queries=N('Points','重复格候补',M('MULTIPLY',count,4.),(0.,0.,0.),.00001).outputs[0]
    # Row offsets and query targets also stay split until subtraction.
    p.at(-7200,-30700)
    padded=N('Points','行首与末尾哨兵',M('ADD',side,1.),(0.,0.,0.),.00001).outputs[0]
    prev=lookup(atlas,axes['X'],M('SUBTRACT',M('MULTIPLY',idx,side),1.))
    whole=M('FLOOR',prev)
    sums=vec(accum(whole,0,'累计整部'),accum(M('SUBTRACT',prev,whole),0,'累计小数'))
    offsets=N('SetPosition','逐行分段前缀',padded,True,sums).outputs[0]
    p.at(-6870,-30700)
    major=lookup(offsets,axes['X'],side)
    minor=lookup(offsets,axes['Y'],side)
    big=M('MULTIPLY',M('FLOOR',M('DIVIDE',major,1024.)),1024.)
    p.at(-6540,-30700)
    hi,lo=_stream_uv(p,stream,pos,idx)
    lead=M('MULTIPLY',hi,big)
    p.at(-6230,-30700)
    rest=M('ADD',M('MULTIPLY',lo,major),M('MULTIPLY',hi,M('SUBTRACT',major,big)))
    rest=M('ADD',rest,M('MULTIPLY',M('ADD',hi,lo),minor))
    targets=N('SetPosition','完整分位阈值',queries,True,vec(lead,rest)).outputs[0]
    p.at(-2280,-26300)
    q=p.choose('FLOAT',align,q,0.,'序列阈值由分段表读取')
    queries=N('SetPosition','左右边界与目标值',queries,True,vec(0.,last,q)).outputs[0]
    # At most 1920^2 cells. Geometry carries the three search values.
    p.at(-1970,-24000)
    start=N('RepeatInput','二分搜索开始')
    p.at(-770,-24000)
    stop=N('RepeatOutput','得到格号')
    start.pair_with_output(stop)
    # Blender localizes the new repeat item's display name. This zone
    # carries exactly one geometry item, independent of the UI language.
    def repeat_geometry(sockets):
        (port,) = (s for s in sockets if s.type=='GEOMETRY')
        return port
    start.inputs['Iterations'].default_value=22
    wire(p.g,queries,repeat_geometry(start.inputs))
    p.at(-1680,-24000)
    a,b,target=axes['X'],axes['Y'],axes['Z']
    mid=M('FLOOR',M('MULTIPLY',M('ADD',a,b),.5),label='区间中点')
    r=M('FLOOR',M('DIVIDE',mid,side))
    end=M('ADD',lookup(table,axes['X'],r),lookup(atlas,axes['X'],mid),'到该格的总重')
    p.at(-1360,-24000)
    lower=M('LESS_THAN',end,target,'目标落在更后面')
    p.at(-1620,-26700)
    a0=M('SUBTRACT',lookup(offsets,axes['X'],r),lookup(targets,axes['X'],idx))
    a1=M('SUBTRACT',lookup(offsets,axes['Y'],r),lookup(targets,axes['Y'],idx))
    diff=M('ADD',M('ADD',a0,a1),lookup(atlas,axes['X'],mid))
    lower=p.choose('BOOLEAN',align,lower,M('LESS_THAN',diff,0.),'先相减再合并低位')
    p.at(-1360,-24680)
    left=p.choose('FLOAT',lower,a,M('ADD',mid,1.),'收紧左界')
    right=p.choose('FLOAT',lower,mid,b,'收紧右界')
    step=N('SetPosition','更新查询区间',repeat_geometry(start.outputs),True,vec(left,right,target))
    wire(p.g,step.outputs[0],repeat_geometry(stop.inputs))
    p.at(-460,-24000)
    rank=N('AccumulateField','同一格出现次序',1,a,data_type='INT',domain='POINT')
    first=M('LESS_THAN',rank.outputs['Leading'],1.5,'只用首次命中')
    valid=M('GREATER_THAN',lookup(atlas,axes['Y'],a),0.,'不使用黑格')
    keep=N('SeparateGeometry','有限候补并去重',repeat_geometry(stop.outputs),L('AND',first,valid),domain='POINT')
    # Four attempts per request may miss dim cells. Only if every positive
    # cell fits, append the missing ones after the existing draw order.
    p.at(-440,-27000)
    hits=keep.outputs[0]
    used=N('AttributeDomainSize','累计已取不同格数',hits,component='POINTCLOUD').outputs['Point Count']
    positive=M('GREATER_THAN',axes['Y'],0.,'累计表正权重')
    known=N('AttributeStatistic','累计表有效格总数',atlas,True,positive,domain='POINT',data_type='FLOAT').outputs['Sum']
    room=M('LESS_THAN',used,count,'抽取后仍有空位')
    fits=M('LESS_THAN',known,M('ADD',count,.5),'全部有效格可容纳')
    need=L('AND',fits,M('GREATER_THAN',known,used),'仍有未选中的有效格')
    finish=p.choose('BOOLEAN',room,False,need,'有空位才核对全格数量')
    p.at(-160,-27000)
    tail=N('SeparateGeometry','只取正权重格',atlas,positive,domain='POINT').outputs[0]
    positive_cells=tail
    tail=N('SetPosition','保留原格号',tail,True,vec(axes['Z'],0.)).outputs[0]
    # Graph.join adds the second multi-input link at the front in Blender.
    merged=p.join(tail,hits,'先随机命中再补未命中格')
    complete=N('SeparateGeometry','按原格号去重',merged,first,domain='POINT').outputs[0]
    chosen=p.choose('GEOMETRY',finish,hits,complete,'仅稀疏且可全选时补齐')
    p.at(150,-24000)
    drawn=N('SetPosition','累计抽到的 UV',chosen,True,uv(a)).outputs[0]
    # If four draws per request still collide, rank unique positive cells
    # without replacement. Bound the sort by the ordinary image trial budget.
    p.at(190,-27000)
    # Use the existing maximum pool (512 requests x 96 trials), even if
    # the user pinned a smaller candidate count for layout stability.
    small=M('LESS_THAN',known,512*96+.5,'限制稀疏候补排序量')
    refill=p.choose('BOOLEAN',room,False,L('AND',L('NOT',fits),small),'仅正格更多且累计未足')
    rng=N('FunctionNodeRandomValue','未命中格的加权随机次序',data_type='FLOAT')
    wire(p.g,M('ADD',axes['Z'],M('MULTIPLY',count,4.),'避开已用的抽取序号'),rng.inputs['ID'])
    wire(p.g,ins['随机种子'],rng.inputs['Seed'])
    u=next(s for s in rng.outputs if s.enabled and s.type=='VALUE')
    p.at(480,-27000)
    neglog=M('MULTIPLY',M('LOGARITHM',M('MAXIMUM',u,1.e-7),2.),-1.)
    score=M('DIVIDE',neglog,M('MAXIMUM',axes['Y'],1.e-30),'沿用当前累计格权重')
    # A monotone score prefix gives exactly the same first count cells as
    # a full weighted race. Stop at the first power-of-two bin which alone
    # contains count hits. Keep every earlier bin and all boundary ties.
    # Reject oversized prefixes before the sort, never truncate by row.
    p.at(170,-33300)
    bucket=M('FLOOR',M('LOGARITHM',M('MAXIMUM',score,1.e-30),2.),label='加权次序所在区间')
    bins=N('AccumulateField','各分数区间格数',1,bucket,data_type='INT',domain='POINT').outputs['Total']
    dense=M('GREATER_THAN',bins,M('SUBTRACT',count,.5),'本区间已足量')
    p.at(470,-33300)
    cut=N('AttributeStatistic','最前足量区间',positive_cells,dense,bucket,domain='POINT',data_type='FLOAT').outputs['Min']
    early=M('LESS_THAN',bucket,M('ADD',cut,.5),'完整保留前部区间及同分格')
    pool=N('SeparateGeometry','按全图分数缩小候选',positive_cells,early,domain='POINT').outputs[0]
    p.at(760,-33300)
    length=N('AttributeDomainSize','待排序前部格数',pool,component='POINTCLOUD').outputs['Point Count']
    safe=M('LESS_THAN',length,512*96+.5,'超预算拒绝排序')
    limited=p.choose('GEOMETRY',safe,None,pool,'大图只排完整且有界的候选')
    ranked=p.choose('GEOMETRY',small,limited,positive_cells,'原小池保持全部正格')
    p.at(480,-28800)
    order=N('SortElements','正格加权无放回候补',ranked,True,0,score,domain='POINT').outputs[0]
    p.at(760,-27000)
    extra=N('SetPosition','候补还原格心',order,True,uv(axes['Z'])).outputs[0]
    # Classify only contributing source texels. Filtered alpha alone would
    # mistake the edge of a binary cutout for a semitransparent source.
    p.at(-2900,-30700)
    def low_alpha(a,b,f):
        return p.choose('FLOAT',M('GREATER_THAN',f,0.),a,M('MINIMUM',a,b),'只检查参与插值的像素')
    a=low_alpha(alphas[0],alphas[1],fx)
    b=low_alpha(alphas[2],alphas[3],fx)
    p.at(-2630,-30700)
    least=low_alpha(a,b,fy)
    # XL compatibility guard: leave nearly opaque filtering alone if even
    # uniform white would lose less than one 8-bit sRGB code to this alpha.
    p.at(-2370,-30700)
    top=mix(alphas[0],alphas[1],fx)
    bottom=mix(alphas[2],alphas[3],fx)
    p.at(-2110,-30700)
    opacity=mix(top,bottom,fy)
    limit=((254./255.+.055)/1.055)**2.4
    # Fade from the straight RGB mean at half opacity to the legacy
    # filtered luminance at the compatibility limit, with zero end slopes.
    p.at(-1850,-30700)
    fade=N('ShaderNodeMapRange','半透明读色平滑过渡',opacity,.5,limit,1.,0.,
           interpolation_type='SMOOTHSTEP').outputs[0]
    solid=M('GREATER_THAN',least,0.)
    factor=p.choose('FLOAT',solid,0.,fade,'保留透明镂空边缘')
    alpha=p.choose('FLOAT',solid,0.,opacity,'镂空不参与近邻深度校正')
    overflow=p.choose('BOOLEAN',room,False,L('NOT',small),'累计不足且正格超排序上限')
    # A bounded look-ahead handles collisions. Only count through the
    # last accepted sample. Unused look-ahead cannot shift the depth stream.
    p.at(-130,-33900)
    numbered=N('SetPosition','记录抽取序号',repeat_geometry(stop.outputs),True,vec(axes['X'],idx)).outputs[0]
    unique=N('SeparateGeometry','序列首次命中',numbered,L('AND',first,valid),domain='POINT').outputs[0]
    first_n=N('SeparateGeometry','仅计请求内的命中',unique,M('LESS_THAN',idx,count),domain='POINT').outputs[0]
    last_id=N('AttributeStatistic','最后使用的序号',first_n,True,axes['Y'],domain='POINT',data_type='FLOAT').outputs['Max']
    consumed=M('ADD',last_id,1.,'深度起始序号')
    selected=N('SetPosition','序列实际格心',first_n,True,uv(axes['X'])).outputs[0]
    return drawn,value,refill,extra,(factor,gray),alpha,limit,overflow,selected,consumed

def _depth_slots(p, samples, fields, alpha, limit, gray, cell, idx):
    """Resolve only isolated near-ties on selected base cells.

    Depth slots are a permutation of the original ordinals. Keep selection
    intact, and never let a long tie chain shuffle a sheet.
    """
    N,M,L=p.node,p.math,p.logic
    p.at(-1150,-16100)
    score=fields['score']
    row=N('ShaderNodeCombineXYZ','分数、有效透明度、原色灰度',score,alpha,gray).outputs[0]
    before=M('SUBTRACT',idx,1)
    prev=N('SampleIndex','上一个入选格',samples,row,before,
           data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    prior=N('ShaderNodeSeparateXYZ','前格比较值',prev).outputs
    p.at(-860,-16100)
    # Different source tones: guard a near-tie only inside the corrected
    # alpha interval. Same tone: compare the pre-weight draws instead, so
    # an alpha edit cannot move the tolerance window along with the score.
    close=M('LESS_THAN',score,M('MULTIPLY',prior['X'],1.+1./255.),'相邻分数接近')
    a=M('MINIMUM',alpha,prior['Y'])
    band=L('AND',M('GREATER_THAN',a,.5),M('LESS_THAN',a,1.),'只看半透明过渡端')
    crossed=L('AND',close,M('LESS_THAN',a,limit),'过渡区相邻分数')
    p.at(-570,-16100)
    draw=fields['draw']
    other=N('SampleIndex','上一个原始抽样值',samples,draw,before,data_type='FLOAT',domain='POINT').outputs[0]
    # Two 1/255 relative uncertainty intervals, one for each draw.
    near=M('LESS_THAN',M('MAXIMUM',draw,other),M('MULTIPLY',M('MINIMUM',draw,other),1.+2./255.))
    changed=M('GREATER_THAN',M('ABSOLUTE',M('SUBTRACT',alpha,prior['Y'])),.5/255.,'忽略透明度舍入噪声')
    p.at(-570,-19100)
    same=M('LESS_THAN',M('ABSOLUTE',M('SUBTRACT',gray,prior['Z'])),1./255.,'原色灰度相差不足一码')
    eligible=p.choose('BOOLEAN',same,crossed,L('AND',near,changed),'同色只看原始抽样值')
    tie=L('AND',band,eligible,'入选格深度近邻')
    p.at(-280,-16100)
    group=N('AccumulateField','分开相邻竞赛区间',L('NOT',tie),0,data_type='INT',domain='POINT').outputs['Leading']
    run=N('AccumulateField','同区间点数',1,group,data_type='INT',domain='POINT').outputs
    pair=N('FunctionNodeCompare','仅独立两格',run['Total'],2,data_type='INT',operation='EQUAL').outputs[0]
    p.at(10,-16100)
    # Even 512 cells at 1920 squared fit in signed int32. A pair's
    # sum is below 2**23 so its midpoint is exactly representable.
    total=N('AccumulateField','同区间基础格号和',cell,group,data_type='INT',domain='POINT').outputs['Total']
    high=M('GREATER_THAN',cell,M('MULTIPLY',total,.5),'格号较大者取后一深度')
    slot=M('ADD',M('SUBTRACT',idx,run['Trailing']),high,'仅交换相邻深度编号')
    return p.choose('INT',pair,idx,slot,'保留其余入选顺序')

def _surface_hits(p, base, samples, ins, scale, pos, idx, slots, resolution, align, stream, consumed):
    """Map each selected base-tile UV to every triangle covering it.

    Each candidate/triangle pair is evaluated on one bounded mesh-line domain.
    Merge shared-edge duplicates before displacing by an independent depth draw.
    All evaluation stays inside GN, including overlapping islands and edit mode.
    """
    N,V,M,L=p.node,p.vec,p.math,p.logic
    p.at(-2740,-8000)
    legacy=N('Triangulate','按源网格三角面映射 UV',base).outputs[0]
    p.at(-3910,-10400)
    aligned_depth=L('AND',align,L('NOT',L('OR',ins['独立深度种子'],ins['稳定重叠深度'])),'显式深度设置优先')
    source=N('CaptureAttribute','保留原面编号',base,domain='FACE')
    source.capture_items.new('INT','源面')
    wire(p.g,idx,source.inputs['源面'])
    split=N('Triangulate','四边面沿首角划分',source.outputs[0])
    menu=split.inputs['Quad Method']
    menu.default_value='Fixed'
    fixed=split.outputs[0]
    tri=p.choose('GEOMETRY',align,legacy,fixed,'序列模式三角化')
    poly=N('SampleIndex','投射前的面序号',tri,source.outputs['源面'],None,data_type='INT',domain='FACE')
    p.at(-2740,-8340)
    faces=N('AttributeDomainSize','投射三角面数',tri,component='MESH').outputs['Face Count']
    amount=N('AttributeDomainSize','基础区有效 UV 数',samples,component='POINTCLOUD').outputs['Point Count']
    pairs=M('MULTIPLY',amount,faces,'UV 与面组合数')
    over=M('GREATER_THAN',pairs,262144,'防止大网格展开')
    budget=M('MINIMUM',pairs,262144,'限制中间几何')
    line=N('MeshLine','投射索引',M('MAXIMUM',1,budget)).outputs[0]
    p.at(-2470,-8000)
    fi=M('MODULO',idx,faces,'三角面编号')
    wire(p.g,fi,poly.inputs['Index'])
    si=M('FLOOR',M('DIVIDE',idx,faces),label='样点编号')
    query=N('SampleIndex','当前样点 UV',samples,pos,si,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    attribute=N('InputNamedAttribute','按名称读取投射 UV',ins['外表面 UV'],data_type='FLOAT_VECTOR').outputs[0]
    uv=[];co=[]
    for j in range(3):
        p.at(-2200+j*270,-8000)
        corner=N('CornersOfFace','三角面角点 '+str(j+1),idx,None,j).outputs['Corner Index']
        ci=N('SampleIndex','角点编号',tri,corner,fi,data_type='INT',domain='FACE').outputs[0]
        for field,out,label in ((attribute,uv,'角点 UV'),(pos,co,'角点局部位置')):
            out.append(N('SampleIndex',label,tri,field,ci,data_type='FLOAT_VECTOR',domain='CORNER').outputs[0])
    p.at(-1360,-8000)
    def cross_z(a,b):
        return N('ShaderNodeSeparateXYZ','有向面积',V('CROSS_PRODUCT',a,b)).outputs['Z']
    ab=V('SUBTRACT',uv[1],uv[0])
    ac=V('SUBTRACT',uv[2],uv[0])
    aq=V('SUBTRACT',query,uv[0])
    det=cross_z(ab,ac)
    p.at(-1080,-8000)
    u=M('DIVIDE',cross_z(aq,ac),det,'重心权重 B')
    v=M('DIVIDE',cross_z(ab,aq),det,'重心权重 C')
    p.at(-800,-8000)
    w=M('SUBTRACT',1,M('ADD',u,v),'重心权重 A')
    inside=M('GREATER_THAN',M('MINIMUM',M('MINIMUM',u,v),w),-1.e-7,'样点命中三角形')
    inside=L('AND',inside,M('GREATER_THAN',M('ABSOLUTE',det),1.e-12,'排除退化 UV'))
    p.at(-520,-8000)
    b=V('SUBTRACT',co[1],co[0])
    c=V('SUBTRACT',co[2],co[0])
    location=V('ADD',co[0],V('ADD',V('SCALE',b,u),V('SCALE',c,v)),'还原表面位置')
    p.at(-240,-8000)
    inward=V('NORMALIZE',V('CROSS_PRODUCT',c,b),label='三角面内法线')
    temp='_xl_uv_inward'
    # Preserve the pre-projection sample index through the shared-edge merge.
    sample_key='_xl_surface_sample'
    identity=N('SampleIndex','按原 UV 样点取深度编号',samples,slots,si,data_type='INT',domain='POINT').outputs[0]
    # Preserve the actual grid cell before projection. The depth slot
    # can be a permutation of the sample indices and is not a colour key.
    p.at(-2450,-17900)
    def capture(geo,value,label):
        n=N('CaptureAttribute',label,geo,domain='POINT')
        n.capture_items.new('VECTOR','格位')
        wire(p.g,value,n.inputs['格位'])
        return n.outputs[0],n.outputs['格位']
    grid=V('FLOOR',V('SCALE',query,resolution),label='投射前的基础格坐标')
    line,grid=capture(line,grid,'保留原始 UV 格')
    p.at(-3400,-12400)
    pair=N('ShaderNodeCombineXYZ','原三角与面号',fi,poly.outputs[0]).outputs[0]
    tagged,labels=capture(line,pair,'投射顺序')
    line=p.choose('GEOMETRY',align,line,tagged,'旧序列不存排序数据')
    ids=N('ShaderNodeSeparateXYZ','命中顺序',labels).outputs
    triangle_id,polygon_id=ids['X'],ids['Y']
    p.at(-240,-9020)
    line=p.attr(line,'INT',sample_key,identity,domain='POINT')
    line=p.attr(line,'FLOAT_VECTOR',temp,inward,domain='POINT')
    hits=N('MeshToPoints','保留全部 UV 岛命中',line,inside,location,.00001,mode='VERTICES').outputs[0]
    # The same surface point can hit both triangles of a quad. Each
    # hit advances the sequence. Keep the last projected occurrence,
    # pairing by physical position, never by a presumed UV diagonal.
    p.at(1800,-12400)
    raw=hits
    merged=N('MergeByDistance','合并共边同一位置',raw,True,None,.000003).outputs[0]
    nh=N('AttributeDomainSize','合并前三角命中量',raw,component='POINTCLOUD').outputs['Point Count']
    excess=N('Warning','序列投射预算',L('AND',align,M('GREATER_THAN',nh,1024)),
             '合并前命中超过 1024，请减少图片样点或重叠层。保留源网格。')
    raw=p.choose('GEOMETRY',excess.outputs[0],raw,None,'限制序列命中排序')
    gridxy=N('ShaderNodeSeparateXYZ','命中基础格',grid).outputs
    scan=M('SUBTRACT',gridxy['X'],M('MULTIPLY',gridxy['Y'],resolution))
    raster=N('SortElements','同面先上后下',raw,True,0,scan,domain='POINT').outputs[0]
    p.at(2090,-12400)
    raster=N('SortElements','按三角面分组',raster,True,0,triangle_id,domain='POINT').outputs[0]
    raster=N('SortElements','原面次序',raster,True,0,polygon_id,domain='POINT').outputs[0]
    slot=N('CaptureAttribute','合并前的深度次序',raster,domain='POINT')
    slot.capture_items.new('INT','深度次序')
    wire(p.g,idx,slot.inputs['深度次序'])
    match=N('SampleNearest','共边命中所在点',merged,pos,domain='POINT').outputs['Index']
    dup=N('AccumulateField','同一位置的最后一次',1,match,data_type='INT',domain='POINT').outputs
    final=N('FunctionNodeCompare','只保留最后一次命中',dup['Leading'],dup['Total'],data_type='INT',operation='EQUAL')
    last=N('SeparateGeometry','同位置不重复成片',slot.outputs[0],final.outputs[0],domain='POINT').outputs[0]
    hits=p.choose('GEOMETRY',align,merged,last,'按原面与格次序分配深度')
    p.at(40,-8000)
    p.at(40,-8000)
    direction=V('NORMALIZE',N('InputNamedAttribute','内移方向',temp,data_type='FLOAT_VECTOR').outputs[0])
    depth=N('FunctionNodeRandomValue','独立法向深度',data_type='FLOAT')
    p.at(1400,-8000)
    sample=N('InputNamedAttribute','基础 UV 样点序号',sample_key,data_type='INT').outputs[0]
    order=N('AccumulateField','同一 UV 的命中顺序',1,sample,data_type='INT',domain='POINT')
    # First hits keep the original single-sheet sequence. Reserve one full
    # 512-sample range per additional hit, after merging shared edges.
    rank=M('SUBTRACT',order.outputs['Leading'],1,'从零开始的命中次序')
    stable=M('ADD',sample,M('MULTIPLY',512,rank),'分层深度编号')
    key=p.choose('INT',ins['稳定重叠深度'],idx,stable,'保留旧序列或固定各样点深度')
    wire(p.g,key,depth.inputs['ID'])
    p.at(40,-8750)
    # Keep the legacy +1 sequence. Only the inward distance uses this switch.
    linked=M('ADD',ins['随机种子'],1,'沿用主种子加一')
    depth_seed=p.choose('INT',ins['独立深度种子'],linked,ins['深度随机种子'],'表面法向深度种子')
    wire(p.g,depth_seed,depth.inputs['Seed'])
    draw=next(s for s in depth.outputs if s.enabled and s.type=='VALUE')
    p.at(2820,-12700)
    high,low=_stream_uv(p,stream,pos,M('ADD',consumed,slot.outputs['深度次序'],'投射序号接续抽样'))
    draw=p.choose('FLOAT',aligned_depth,draw,M('ADD',high,low),'命中深度分位')
    limit=M('MULTIPLY',ins['表面深度'],scale,'深度转到归一空间')
    p.at(320,-8000)
    # A zero-depth pole would lie on its own support plane. Keep a small
    # inset and stop at the first back wall even on a very thin shell.
    eps=.00002
    ray=N('Raycast','量取法向内侧厚度',base,None,None,V('ADD',pos,V('SCALE',direction,eps)),direction,3.)
    safe=M('MINIMUM',limit,ray.outputs['Hit Distance'],'内移不越过下一层')
    # Keep the ray origin and wall tests unchanged. A separate inward
    # pole is already used for surface cells. Keep the original minimum
    # at zero depth. Positive draws use the existing wall clearance.
    move=L('AND',align,M('GREATER_THAN',limit,0.))
    floor=p.choose('FLOAT',move,eps,.000002,'序列内偏保留外壁间距')
    inset=M('MAXIMUM',floor,M('MULTIPLY',draw,safe),'对偶凸壳最小内偏')
    p.at(610,-8000)
    fits=L('AND',ray.outputs['Is Hit'],M('GREATER_THAN',ray.outputs['Hit Distance'],eps))
    fits=L('AND',fits,M('GREATER_THAN',V('DOT_PRODUCT',ray.outputs['Hit Normal'],direction),0))
    hits=N('SeparateGeometry','检查内侧空间',hits,fits,domain='POINT').outputs[0]
    # The evaluated hit order can depend on polygon storage. Canonicalize
    # only hits of the same sample, and only when stable depth is requested.
    p.at(1780,-8000)
    components=N('ShaderNodeSeparateXYZ','重叠层的局部坐标',pos).outputs
    ordered=hits
    for axis in 'XYZ':
        weight=M('MULTIPLY',components[axis],-1000000.,'局部 '+axis+' 降序')
        weight=M('ROUND',weight,label='容忍共面浮点误差')
        ordered=N('SortElements','同一样点按 '+axis+' 排层',ordered,True,sample,weight,domain='POINT').outputs[0]
    p.at(2050,-8000)
    hits=p.choose('GEOMETRY',ins['稳定重叠深度'],hits,ordered,'仅重叠深度采用空间顺序')
    p.at(2330,-8000)
    # Three small integer components stay exact in float shader attributes,
    # even for many layers. Layer one is the first accepted hit of a cell.
    layer=N('ShaderNodeCombineXYZ','同格命中层',0.,0.,order.outputs['Leading']).outputs[0]
    hits,key_field=capture(hits,V('ADD',grid,layer),'表面格与层的着色身份')
    p.at(610,-9020)
    multi=N('AttributeStatistic','同一 UV 最多命中层数',hits,True,order.outputs['Total'],domain='POINT',data_type='FLOAT').outputs['Max']
    hits=N('SetPosition','沿内法线随机采样',hits,True,None,V('SCALE',direction,inset)).outputs[0]
    remove=N('RemoveAttribute','移除临时方向',hits)
    remove.inputs['Name'].default_value=temp
    hits=N('RemoveAttribute','清理表面样点编号',remove.outputs[0],None,sample_key).outputs[0]
    p.at(890,-8000)
    total=N('AttributeDomainSize','投射后的点数',hits,component='POINTCLOUD').outputs['Point Count']
    many=N('Warning','重叠 UV 超限',M('GREATER_THAN',total,512),'表面命中超过 512 点，请减少样点或 UV 重叠。保留源网格。')
    empty=N('SeparateGeometry','空点源回退',samples,False,domain='POINT').outputs[0]
    hits=p.choose('GEOMETRY',many.outputs[0],hits,empty,'控制重叠展开')
    p.at(1170,-8000)
    info=N('ImageInfo','检查表面图片',ins['图片'])
    valid=L('AND',M('GREATER_THAN',info.outputs['Width'],0),M('GREATER_THAN',pairs,0))
    warn=N('Warning','表面投射预算',over,'样点与三角面数之积超过 262144，请降低数量或细分。保留源网格。')
    valid=L('AND',valid,L('NOT',warn.outputs[0]))
    return p.choose('GEOMETRY',valid,empty,hits,'无图、无命中或超限时回退'),multi,key_field



def _supported_hull(p, points, planes, pole, idx, pos, inward_face):
    # Only reached when the existing supported hull still folds inward.
    # A shared corner can lie close to a bisector but not be an extreme
    # point of this cell. Keep one original point per unambiguous triple.
    N,V,M,L=p.node,p.vec,p.math,p.logic
    def count(geo):
        return N('AttributeDomainSize','局部复核规模',geo,component='POINTCLOUD').outputs['Point Count']
    def sample(geo,i):
        return N('SampleIndex','复核原坐标',geo,pos,i,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    p.at(650,-53000)
    m=count(planes)
    need=M('MULTIPLY',count(points),m)
    fits=L('AND',M('LESS_THAN',m,1024.5),M('LESS_THAN',need,262144.5),'整片复核预算')
    fits=L('AND',fits,M('LESS_THAN',count(points),64.5),'仅复核小型折回单元')
    pairs=N('Points','原角点与支撑面对照',p.choose('INT',fits,0,need,'超限不展开'),(0.,0.,0.),.00001).outputs[0]
    p.at(930,-53000)
    ci=M('FLOOR',M('DIVIDE',idx,m))
    pi=M('MODULO',idx,m)
    x=sample(points,ci)
    h=sample(planes,pi)
    p.at(1210,-53000)
    # h.(x-pole) <= 1. Distances are in unit-diagonal space. This
    # stricter contact test never widens the original shared tolerance.
    eps=4.*2.**-23
    d=M('DIVIDE',M('SUBTRACT',V('DOT_PRODUCT',V('SUBTRACT',x,pole),h),1.),V('LENGTH',h),'与支撑面有向距离')
    touch=M('LESS_THAN',M('ABSOLUTE',d),eps,'紧贴约束')
    p.at(1490,-53000)
    order=N('AccumulateField','角点支撑数',touch,ci,data_type='INT',domain='POINT').outputs
    outside=N('AccumulateField','越出约束的次数',M('GREATER_THAN',d,eps),ci,data_type='INT',domain='POINT').outputs['Total']
    # Plane order is fixed. Three 10-bit indices, accumulated as ints.
    # Multiplication by powers of two is exact before the integer sum.
    power=M('MINIMUM',2,order['Trailing'])
    term=M('MULTIPLY',pi,M('POWER',1024.,power))
    p.at(1770,-53000)
    digit=p.choose('INT',L('AND',touch,M('LESS_THAN',order['Leading'],3.5)),0,term,'支撑面编号分位')
    key=N('AccumulateField','三个支撑面编号',digit,ci,data_type='INT',domain='POINT').outputs['Total']
    triple=N('FunctionNodeCompare','恰好三个支撑面',order['Total'],3,data_type='INT',operation='EQUAL').outputs[0]
    valid=L('AND',triple,M('LESS_THAN',outside,.5))
    token=p.choose('INT',valid,-1,key,'排除非顶点')
    p.at(2050,-53000)
    ids=N('SampleIndex','角点的支撑组合',pairs,token,M('MULTIPLY',idx,m),data_type='INT',domain='POINT').outputs[0]
    first=N('AccumulateField','相同组合只用原首点',1,ids,data_type='INT',domain='POINT').outputs['Leading']
    keep=L('AND',M('GREATER_THAN',ids,-.5),M('LESS_THAN',first,1.5))
    subset=N('SeparateGeometry','沿用原共享角点',points,keep,domain='POINT').outputs[0]
    p.at(2330,-53000)
    # A second float hull can fold even with the correct vertices.
    # Walk only the active planes and construct their boundary polygons.
    contact=L('AND',valid,touch)
    rank=N('AccumulateField','每个支撑面只取一次',contact,pi,data_type='INT',domain='POINT').outputs['Leading']
    cand=N('SetPosition','按序读取原平面',pairs,True,h).outputs[0]
    active=N('SeparateGeometry','候选有效面',cand,L('AND',contact,M('LESS_THAN',rank,1.5)),domain='POINT').outputs[0]
    n=count(active)
    limited=L('AND',M('GREATER_THAN',n,3.5),M('LESS_THAN',n,64.5),'限制局部面数')
    p.at(590,-57100)
    begin=N('ForeachGeometryElementInput','沿活动支撑面逐面封口')
    p.at(2530,-57100)
    end=N('ForeachGeometryElementOutput','汇合原角点多边形')
    begin.pair_with_output(end)
    end.domain='POINT'
    wire(p.g,active,begin.inputs['Geometry'])
    wire(p.g,limited,begin.inputs['Selection'])
    p.at(860,-57100)
    axis=sample(active,begin.outputs['Index'])
    residual=M('ABSOLUTE',M('SUBTRACT',V('DOT_PRODUCT',V('SUBTRACT',pos,pole),axis),1.))
    on=M('LESS_THAN',residual,M('MULTIPLY',V('LENGTH',axis),eps),'保留同一支撑面的角点')
    ring=N('SeparateGeometry','面上原角点',subset,on,domain='POINT').outputs[0]
    p.at(1140,-57100)
    normal=V('NORMALIZE',axis)
    vertical=M('GREATER_THAN',M('ABSOLUTE',V('DOT_PRODUCT',normal,(0.,0.,1.))),.9)
    ref=p.choose('VECTOR',vertical,(0.,0.,1.),(1.,0.,0.),'选择非平行方向')
    a=V('NORMALIZE',V('CROSS_PRODUCT',normal,ref))
    b=V('CROSS_PRODUCT',normal,a)
    p.at(1420,-57100)
    center=N('AttributeStatistic','面上角点均值',ring,True,pos,domain='POINT',data_type='FLOAT_VECTOR').outputs['Mean']
    v=V('SUBTRACT',pos,center)
    angle=M('ARCTAN2',V('DOT_PRODUCT',v,b),V('DOT_PRODUCT',v,a),'沿外法向逆时针排序')
    ordered=N('SortElements','保留面边界顺序',ring,True,0,angle,domain='POINT').outputs[0]
    p.at(1700,-57100)
    length=count(ring)
    poly=N('MeshCircle','只取多边形拓扑')
    wire(p.g,length,poly.inputs['Vertices'])
    if hasattr(poly,'fill_type'):
        poly.fill_type='NGON'
    else:
        poly.inputs['Fill Type'].default_value='N-Gon'
    face=N('SetPosition','还原精确共享角点',poly.outputs[0],True,sample(ordered,idx)).outputs[0]
    wire(p.g,p.choose('GEOMETRY',M('GREATER_THAN',length,2.5),None,face,'不足三点拒绝'),end.inputs['Generation_0'])
    p.at(2810,-57100)
    hull=N('MergeByDistance','仅缝合相同原角点',end.outputs['Generation_0'],True,None,1.e-8).outputs[0]
    dims=N('AttributeDomainSize','有效外壳面数',hull,component='MESH').outputs
    complete=N('FunctionNodeCompare','支撑面逐一对应',dims['Face Count'],n,data_type='INT',operation='EQUAL').outputs[0]
    intact=N('FunctionNodeCompare','保留所有有效顶点',dims['Point Count'],count(subset),data_type='INT',operation='EQUAL').outputs[0]
    p.at(3050,-57100)
    dist=N('Proximity','原角点距新外壳',hull,target_element='FACES').outputs['Distance']
    error=N('AttributeStatistic','复核原角点覆盖',points,True,dist,domain='POINT',data_type='FLOAT').outputs['Max']
    p.at(3330,-57100)
    safe=L('AND',L('AND',complete,intact),M('LESS_THAN',error,.000002,'原角点未偏离共享容差'))
    safe=L('AND',safe,L('NOT',inward_face(hull)),'复核外向与覆盖')
    return p.choose('GEOMETRY',fits,None,p.choose('GEOMETRY',L('AND',limited,safe),None,hull,'复核失败仍拒绝'),'复核超限仍拒绝')

def _intersect_planes(p, planes, pole, idx, pos, lo, hi):
    # Only evaluated on a failed, bounded, zero-gap convex image volume.
    # Each polar constraint a satisfies a . (x-pole) <= 1. The intersection
    # of a,b,c is pole + n/(a.n), n=(b-a) cross (c-a). Test ALL supports.
    N,V,M,L=p.node,p.vec,p.math,p.logic
    def at(i):
        p.at(-4750+290*i,-45500)
    def total(geo):
        return N('AttributeDomainSize','复算点数',geo,component='POINTCLOUD').outputs['Point Count']
    def vec(geo,i):
        return N('SampleIndex','按编号取向量',geo,pos,i,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    at(0)
    m=total(planes)
    m2=M('MULTIPLY',m,m)
    n=M('MINIMUM',M('MULTIPLY',m2,m),46656,'最多 36³ 个索引')
    i=M('FLOOR',M('DIVIDE',idx,m2))
    z=M('MODULO',idx,m2)
    j=M('FLOOR',M('DIVIDE',z,m))
    k=M('MODULO',z,m)
    at(1)
    ids=N('ShaderNodeCombineXYZ','三个支撑面编号',i,j,k).outputs[0]
    grid=N('Points','三平面组合',n,ids,.00001).outputs[0]
    once=L('AND',M('LESS_THAN',i,j),M('LESS_THAN',j,k),'每种组合仅求一次')
    grid=N('SeparateGeometry','保留有序三元组',grid,once,domain='POINT').outputs[0]
    at(2)
    index=N('ShaderNodeSeparateXYZ','还原面编号',pos).outputs
    a,b,c=(vec(planes,index[t]) for t in ('X','Y','Z'))
    normal=V('CROSS_PRODUCT',V('SUBTRACT',b,a),V('SUBTRACT',c,a),'对偶平面法向')
    at(3)
    den=V('DOT_PRODUCT',normal,a)
    good=M('GREATER_THAN',M('ABSOLUTE',den),0.,'排除平行组合')
    rel=V('SCALE',normal,M('DIVIDE',1.,den),'候选点相对基点')
    near=M('LESS_THAN',V('LENGTH',rel),1.000002,'实体内两点距离不超过对角线')
    cloud=N('SeparateGeometry','非退化且在距离范围内',grid,L('AND',good,near),domain='POINT').outputs[0]
    cloud=N('SetPosition','三平面候选交点',cloud,True,rel).outputs[0]
    at(4)
    # C(36,3) * 36 = 257040. Refuse an over-budget cell, never truncate it.
    need=M('MULTIPLY',total(cloud),m)
    pairs=N('Points','逐个核对支撑半空间',M('MINIMUM',need,262144),(0.,0.,0.),.00001).outputs[0]
    ci=M('FLOOR',M('DIVIDE',idx,m))
    ni=M('MODULO',idx,m)
    x=vec(cloud,ci)
    h=vec(planes,ni)
    at(5)
    sep=M('SUBTRACT',V('DOT_PRODUCT',x,h),1.)
    inside=M('LESS_THAN',sep,M('MULTIPLY',V('LENGTH',h),.000002),'按平面距离核验')
    misses=N('AccumulateField','每个交点未通过的平面数',L('NOT',inside),ci,data_type='INT',domain='POINT').outputs['Total']
    reject=N('SampleIndex','交点越界计数',pairs,misses,M('MULTIPLY',idx,m),data_type='INT',domain='POINT').outputs[0]
    at(6)
    fits=L('AND',M('LESS_THAN',m,36.5),M('LESS_THAN',need,262144.5))
    use=L('AND',fits,M('LESS_THAN',reject,.5),'所有半空间都通过')
    cloud=N('SeparateGeometry','交点在单元内',cloud,use,domain='POINT').outputs[0]
    restored=V('MINIMUM',hi,V('MAXIMUM',lo,V('ADD',pole,pos)))
    return N('SetPosition','恢复复算交点',cloud,True,restored).outputs[0]


def construct(g, image_builder):
    p=Graph(g)
    N,V,M,L=p.node,p.vec,p.math,p.logic
    def socket(name,typ,default=None,mn=None,mx=None,desc='',out=False):
        s=g.interface.new_socket(name=name,in_out='OUTPUT' if out else 'INPUT',socket_type='NodeSocket'+typ)
        if mn is not None:s.min_value=mn
        if mx is not None:s.max_value=mx
        if default is not None:s.default_value=default
        if hasattr(s,'force_non_field') and typ in {'Int','Float','Bool'}:s.force_non_field=True
        s.description=desc
        return s
    socket('几何数据','Geometry',out=True)
    socket('几何数据','Geometry')
    socket('碎块数量','Int',16,2,512,'体积为请求点数，表面为基础 UV 区样点数。实际数量取决于覆盖、重叠与合并')
    socket('随机种子','Int',38,0,1000000)
    socket('断缝宽度','Float',0.,0.,100.,'局部长度，断面各退一半。相邻种子过近时以间距的 45% 为上限').subtype='DISTANCE'
    socket('碎块缩放','Float',1.0,0.01,2.0,'平面凸壳绕块中心缩放，凹面和非共面壳绕种子缩放')
    socket('推开','Float',0.0,0,10,'平面凸壳按块中心推开，凹面和非共面壳按种子推开')
    socket('外表面 UV','String','UVMap',desc='按名称投射一套外表面 UV。切面不沿用外表面展UV')
    socket('断面材质','Material',desc='只赋予新切面，外表面使用原材质索引')
    socket('点源对象','Object',desc='开启外部点源后使用此网格的顶点，跟随相对变换')
    socket('外部点源','Bool',False,desc='使用体内顶点。没有至少两个有效点时显示源几何')
    socket('图片','Image')
    socket('图片驱动','Bool',False,desc='局部 XY 亮度控制体积点密度，纯黑无有效点时显示源几何')
    socket('采样精度','Int',96,8,192,'体积按每轴分格。表面每轴取十倍格数，累计抽样读取全格')
    socket('灰度偏移一格','Bool',False,desc='仅作默认 XY 平铺灰度贴图对照。采样读上一行，种子不位移')
    socket('翻转','Bool',False)
    socket('灰度对比度','Float',1.0,0.05,8)
    socket('减少薄板叠层','Bool',True,desc='仅图片体积点。将周围稀疏且 XY 重合的后续种子后移，优先避免大块水平断面。保留密集区域分层')
    socket('图片表面采样','Bool',False,desc='开启图片驱动后按外表面 UV 的 0–1 基础区投射。重叠可多次命中，缺 UV 或超限时保留源。外部点源优先')
    socket('表面深度','Float',.007,0.,100.,'仅图片表面采样。沿面法线随机内偏的局部最大距离，按厚度限制，零也保留极小内偏').subtype='DISTANCE'
    socket('稳定重叠深度','Bool',False,desc='按基础样点和局部空间顺序分配深度。重叠的零缝凸体补算共享交点。关闭沿用原顺序')
    socket('表面 sRGB 灰度','Bool',False,desc='仅图片表面采样。默认采样把线性亮度转 sRGB，累计抽样用 sRGB 原像素三通道均值。之后反相并应用对比度。关闭使用线性亮度')
    socket('独立深度种子','Bool',False,desc='仅图片表面采样。固定图片样点，单独改变沿法线的内偏距离。关闭时沿用主随机种子加一')
    socket('深度随机种子','Int',0,0,1000001,'开启独立深度种子后生效。换一个整数可重排表面深度范围内的内偏，数值大小不代表倾角')
    socket('修复重叠交点','Bool',False,desc='仅零缝凸体图片表面多重命中。补算共享交点，不改变种子或顺序。稳定重叠深度已自带补算。启用此项额外核验闭合、块数与总体积，异常时显示源')
    socket('表面累计抽样','Bool',False,desc='仅图片表面。原抽样有效 UV 格不足时才尝试全格累计，获得更多格才替换。替换可能改变位置，高精度较慢。控制基础格数量，不保证碎片数')
    socket('表面候选基数','Int',0,0,512,'XL 图片表面。0 跟随碎块数量。填当前数量可固定候选池，再增减碎块。1 按 2 算。有效格不足时可能少片或切换累计抽样，重叠 UV 可多次命中')
    socket('修复体积交点','Bool',False,desc='仅零缝封闭凸薄板的图片体积点。补算越出外壳或跨过相邻碎块分界面的异常交点，保留原种子。闭合、片数或体积检查失败时显示源网格')
    socket('体积稀疏补采','Bool',False,desc='仅图片体积、零缝凸薄板。原点不足且亮列不超过 512 时，按灰度从未用体积格补点。保留原点顺序，补入时核验体积交点。可用格不足时少片')
    socket('表面序列抽样','Bool',False,desc='图片表面按原像素 sRGB 三通道均值累计，按种子顺序抽取。取代普通、固定基数与补采。独立或稳定深度优先。不同面序、颜色管理或重复格可能有差异')
    p.at(-4800)
    ins=N('NodeGroupInput','上游网格与破碎参数').outputs
    source=ins['几何数据']
    p.at(-4500)
    src=N('RealizeInstances','读取上游实例',source).outputs[0]
    bb=N('BoundBox','上游网格范围',src)
    pos=N('InputPosition','局部位置').outputs[0]
    norm=N('InputNormal','面法向').outputs[0]
    idx=N('InputIndex','点序号').outputs[0]
    p.at(-4250)
    center=V('SCALE',V('ADD',bb.outputs['Min'],bb.outputs['Max'],'两角之和'),.5,'几何中心')
    diag=V('DISTANCE',bb.outputs['Min'],bb.outputs['Max'],'包围盒对角线')
    scale=M('DIVIDE',1,diag,'数值归一')
    p.at(-3980)
    def unit(x):
        return V('SCALE',V('SUBTRACT',x,center,'移到原点'),scale,'归一坐标')
    base=N('SetPosition','统一到局部单位空间',src,True,unit(pos)).outputs[0]
    bounds=N('BoundBox','点源范围',base)
    lo,hi=bounds.outputs['Min'],bounds.outputs['Max']
    p.at(-3670)
    count=M('MINIMUM',M('MAXIMUM',ins['碎块数量'],2,'最少两点'),512,'限制交互开销')
    factor=p.choose('FLOAT',ins['图片驱动'],12,96,'图片使用更多候选')
    # Only lock the ranked candidate pool. Sampling precision, UV projection,
    # the final truncation and the sparse rescue still use their own inputs.
    basis=count
    if image_builder:
        p.at(-4730,3000)
        surface=L('AND',ins['图片表面采样'],L('AND',ins['图片驱动'],L('NOT',ins['外部点源'])),'独立图片表面模式')
        p.at(-4450,3000)
        pin=ins['表面候选基数']
        pinned=L('AND',surface,M('GREATER_THAN',pin,0),'仅固定图片表面候选')
        p.at(-4170,3000)
        fixed=M('MINIMUM',M('MAXIMUM',pin,2),512,'限制候选池开销')
        p.at(-3890,3000)
        basis=p.choose('FLOAT',pinned,count,fixed,'跟随数量或固定候选池')
        p.at(-3670,-680)
    trials=M('MULTIPLY',basis,factor,'候选点总数')
    line=N('MeshLine','生成候选索引',trials)
    rand=N('FunctionNodeRandomValue','三维均匀采样',data_type='FLOAT_VECTOR')
    for key,v in [('Min',lo),('Max',hi),('ID',idx),('Seed',ins['随机种子'])]:wire(g,v,rand.inputs[key])
    p.at(-3420)
    p.at(-4400,-2790)
    span=V('SUBTRACT',hi,lo,'包围盒尺寸')
    grid_steps=M('MINIMUM',M('MAXIMUM',ins['采样精度'],8),192,'精度范围')
    values=V('DIVIDE',V('SUBTRACT',rand.outputs[0],lo),span,'归一化候选')
    p.at(-4100,-2790)
    lattice=V('FLOOR',V('SCALE',values,grid_steps),label='所在格子')
    midpoint=V('SCALE',V('ADD',lattice,(.5,.5,.5)),M('DIVIDE',1,grid_steps),'格心坐标')
    p.at(-3790,-2790)
    snapped=V('ADD',lo,V('MULTIPLY',span,midpoint),'归还局部范围')
    chosen=p.choose('VECTOR',ins['图片驱动'],rand.outputs[0],snapped,'图像使用三维格心采样')
    p.at(-3420)
    pts=N('MeshToPoints','包围盒体积点',line.outputs[0],True,chosen,.00001,mode='VERTICES').outputs[0]
    ref=N('ObjectInfo','外部点源 · 相对空间',ins['点源对象'],transform_space='RELATIVE').outputs['Geometry']
    raw=N('RealizeInstances','展开点源对象',ref).outputs[0]
    ext=N('MeshToPoints','对象顶点',raw,True,unit(pos),.00001,mode='VERTICES').outputs[0]
    p.at(-3160)
    candidates=p.choose('GEOMETRY',ins['外部点源'],pts,ext,'体积点或对象顶点')
    direction=(0.173,0.317,0.9326)
    ray=N('Raycast','仅保留实体内部的点',base,None,None,pos,direction,3.)
    inside=L('AND',ray.outputs['Is Hit'],M('GREATER_THAN',V('DOT_PRODUCT',ray.outputs['Hit Normal'],direction,'由内向外'),0.,'背面命中'),'命中且方向正确')
    p.at(-2900)
    distance=N('Proximity','排除贴面点',base,target_element='FACES').outputs['Distance']
    # Nearest-point distances on skinny triangles can include tangential error.
    # Only external sites need a smaller guard. Test the supporting plane too.
    p.at(-3760,-10400)
    triangles=N('Triangulate','点源边界三角面',base).outputs[0]
    nearest=N('SampleNearest','最近的边界三角面',triangles,pos,domain='FACE').outputs['Index']
    pp=N('SampleIndex','边界面内一点',triangles,pos,nearest,domain='FACE',data_type='FLOAT_VECTOR').outputs[0]
    pn=N('SampleIndex','三角面法线',triangles,norm,nearest,domain='FACE',data_type='FLOAT_VECTOR').outputs[0]
    p.at(-3490,-10400)
    to_site=V('SUBTRACT',pos,pp,'面内点到点源')
    height=M('ABSOLUTE',V('DOT_PRODUCT',to_site,pn,'沿法线测距'),label='消除狭长三角形的切向误差')
    valid_ext=M('GREATER_THAN',M('MINIMUM',height,distance),.000002,'外部点与边界分离')
    p.at(-2900)
    off_wall=p.choose('BOOLEAN',ins['外部点源'],M('GREATER_THAN',distance,.00001,'距表面有余量'),valid_ext,'仅外部点源使用法向距离')
    inside=L('AND',inside,off_wall,'有效点')
    valid=N('SeparateGeometry','排除体外点',candidates,inside,domain='POINT').outputs[0]
    if image_builder:
        valid=N('MergeByDistance','清理重复格心',valid,True,None,.000003).outputs[0]
        delta=N('ShaderNodeCombineXYZ','只移动亮度查询',0,M('DIVIDE',1,grid_steps),0).outputs[0]
        shift_lookup=p.choose('VECTOR',L('AND',ins['灰度偏移一格'],L('NOT',ins['翻转'])),(0,0,0),delta,'平铺亮度偏移')
        p.at(-4170,-8000)
        resolution=M('MULTIPLY',grid_steps,10,'每轴十倍精度的基础 UV 格')
        cell=V('FLOOR',V('SCALE',values,resolution),label='样点 UV 格')
        mid=V('SCALE',V('ADD',cell,(.5,.5,0)),M('DIVIDE',1,resolution),'UV 格心')
        p.at(-3890,-8000)
        flat_uv=V('MULTIPLY',mid,(1.,1.,0.),'基础 UV 平面')
        uv_pts=N('MeshToPoints','候选 UV',line.outputs[0],True,flat_uv,.00001,mode='VERTICES').outputs[0]
        uv_pts=N('MergeByDistance','合并重复 UV 样本',uv_pts,True,None,.000003).outputs[0]
        cloud=p.choose('GEOMETRY',surface,valid,uv_pts,'体积或表面候选')
        p.at(-3610,-8000)
        lower=p.choose('VECTOR',surface,lo,(0.,0.,0.),'基础 UV 下界')
        upper=p.choose('VECTOR',surface,hi,(1.,1.,1.),'基础 UV 上界')
        offset=p.choose('VECTOR',surface,shift_lookup,(0.,0.,0.),'行偏移仅用于体积')
        align=L('AND',surface,ins['表面序列抽样'],'仅图片表面启用序列')
        stream=_surface_stream(p,ins['随机种子'],count,pos)
        cdf,exact_value,refill,extra,partial_gray,alpha,limit,overflow,selected,consumed=_surface_cdf(p,ins,count,resolution,idx,pos,align,stream)
        p.at(-3360,-8000)
        encoded=L('AND',surface,ins['表面 sRGB 灰度'],'仅表面使用 sRGB 灰度')
        depth_fields={}
        weighted=image_builder(g,cloud,ins['图片'],ins['翻转'],ins['灰度对比度'],ins['随机种子'],lower,upper,node_x=-2900,node_y=-4500,lookup=offset,encoded=encoded,partial_gray=partial_gray,depth_fields=depth_fields)
        # Sparse XY columns can otherwise split a large patch along its thickness.
        # Leave dense columns, full volumes and explicit point sources untouched.
        p.at(-2450,-2660)
        axes=N('ShaderNodeSeparateXYZ','板面与厚度',span).outputs
        thickness=axes['Z']
        thin=M('LESS_THAN',thickness,M('MULTIPLY',.1,M('MINIMUM',axes['X'],axes['Y'])),'厚度小于短边一成')
        optimize=L('AND',thin,L('AND',ins['减少薄板叠层'],L('NOT',ins['外部点源'])),'只优化图片薄板')
        p.at(-2160,-2660)
        planar_pos=V('MULTIPLY',pos,(1.,1.,0.),'XY 投影')
        column=V('FLOOR',V('SCALE',V('DIVIDE',V('SUBTRACT',pos,lo),span),grid_steps),label='所在列')
        key=V('DOT_PRODUCT',column,(1.,256.,0.),'每列唯一编号')
        order=N('AccumulateField','同列点次序',1,key,data_type='INT',domain='POINT')
        repeat=M('GREATER_THAN',order.outputs['Leading'],1,'已有更高权重点')
        p.at(-1850,-2660)
        first=L('AND',M('LESS_THAN',idx,count),L('NOT',repeat),'首批各列首点')
        columns=N('SeparateGeometry','列位置',weighted,first,domain='POINT').outputs[0]
        columns=N('SetPosition','列在板面上的位置',columns,True,planar_pos).outputs[0]
        neighbor=N('IndexOfNearest','相邻列',pos)
        other_xy=N('FieldAtIndex','邻列坐标',pos,neighbor.outputs['Index'],data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        p.at(-1540,-2660)
        sparse=L('AND',neighbor.outputs['Has Neighbor'],M('GREATER_THAN',V('DISTANCE',pos,other_xy),M('MULTIPLY',4,thickness)),'最近邻列超过四倍板厚')
        hit=N('SampleNearest','对应列',columns,planar_pos,domain='POINT').outputs[0]
        isolated=N('SampleIndex','稀疏列判定',columns,sparse,hit,domain='POINT',data_type='BOOLEAN').outputs[0]
        p.at(-1230,-2660)
        later=L('AND',repeat,isolated,'仅推迟稀疏区的重复列')
        priority=M('ADD',idx,M('MULTIPLY',trials,later),'候补仍按原次序')
        ranked=N('SortElements','延后孤立叠层，点不足时仍可补回',weighted,True,0,priority,domain='POINT').outputs[0]
        weighted=p.choose('GEOMETRY',L('AND',optimize,L('NOT',surface)),weighted,ranked,'薄板防止大片分层')
        p.at(-2900,-1350)
        valid=p.choose('GEOMETRY',ins['图片驱动'],valid,weighted,'按图像灰度分布')
        p.at(-2560,-1600)
        # Compare unique positive base-tile candidates, before projection.
        # Nested geometry switches keep the full raster out of the common path.
        def point_count(geo,label):
            return N('AttributeDomainSize',label,geo,component='POINTCLOUD').outputs['Point Count']
        # Do not count a rounded-up black texel as a valid point. Retain
        # the legacy rank and use an exact zero test, not an intensity cutoff.
        requested=L('AND',surface,ins['表面累计抽样'],'仅图片表面可补采')
        p.at(-2490,-15900)
        support=M('GREATER_THAN',exact_value,0.,'格心有真实权重')
        filtered=N('SeparateGeometry','仅保留有效图片格',valid,support,domain='POINT').outputs[0]
        valid=p.choose('GEOMETRY',requested,valid,filtered,'补采前核对有效格')
        p.at(-2560,-1600)
        available=point_count(valid,'原抽样有效格数')
        insufficient=M('LESS_THAN',available,count,'原抽样不足请求数')
        p.at(-2220,-1800)
        larger=M('GREATER_THAN',point_count(cdf,'累计抽样有效格数'),available,'有更多不同格')
        improve=p.choose('BOOLEAN',insufficient,False,larger,'足量时不计算累计格')
        sparse_used=p.choose('BOOLEAN',requested,False,improve,'只在能补足更多格时替换')
        ordinary=valid
        valid=p.choose('GEOMETRY',sparse_used,ordinary,cdf,'保留完整的原候选分支')
        # Append to the actual winner, including when the ordinary list won.
        # Lazy gates leave the atlas dormant when disabled or already full.
        p.at(-2090,-16100)
        # Above the sort limit both lists already have positive, weighted
        # cells. Reuse the runner-up in its own order, never sort the atlas.
        other=p.choose('GEOMETRY',sparse_used,cdf,ordinary,'保留另一支已抽到的格')
        tail=p.choose('GEOMETRY',overflow,extra,other,'超预算时仅复用已有候补')
        combined=p.join(tail,valid,'原命中优先再接候补')
        xy=N('ShaderNodeSeparateXYZ','去重格坐标',V('FLOOR',V('SCALE',pos,resolution))).outputs
        p.at(-1780,-16100)
        cell_id=M('ADD',xy['X'],M('MULTIPLY',xy['Y'],resolution),'基础格唯一编号')
        seq=N('AccumulateField','保留最早一次命中',1,cell_id,data_type='INT',domain='POINT').outputs['Leading']
        unique=N('SeparateGeometry','追加时不重复格心',combined,M('LESS_THAN',seq,1.5),domain='POINT').outputs[0]
        # Evaluate this union only when both counts are below the request:
        # at most 2 * (512 - 1) cells. Only try a bounded score prefix
        # when this union fails. Keep the actual winner before any additions.
        p.at(-1760,-16700)
        enough=M('GREATER_THAN',point_count(unique,'两支去重后格数'),M('SUBTRACT',count,.5))
        locked=L('AND',encoded,L('AND',ins['稳定重叠深度'],L('NOT',sparse_used)))
        p.at(-2050,-17300)
        complete=M('GREATER_THAN',point_count(extra,'完整分数候补数'),M('SUBTRACT',count,.5))
        covered=p.choose('BOOLEAN',enough,complete,True,'两支足量时不计算额外候补')
        rescue=p.choose('BOOLEAN',overflow,False,covered,'超限时只补可满足的请求')
        p.at(-1760,-17650)
        need=p.choose('BOOLEAN',insufficient,False,L('OR',refill,rescue),'普通与累计均不足')
        top_up=p.choose('BOOLEAN',requested,False,need,'只为已开启的表面补采追加')
        preserve=p.choose('BOOLEAN',top_up,False,L('AND',locked,overflow),'超限补足时保留普通稳定深度')
        p.at(-1470,-17400)
        extend=p.choose('BOOLEAN',overflow,False,L('NOT',enough),'仅超限且两支合并不足')
        reserve=p.join(extra,valid,'原胜出名单在前再接加权候补')
        dedup=N('SeparateGeometry','排除原名单占用格',reserve,M('LESS_THAN',seq,1.5),domain='POINT').outputs[0]
        filled=p.choose('GEOMETRY',extend,unique,dedup,'不足时仅追加未占的正格')
        p.at(-1470,-16100)
        valid=p.choose('GEOMETRY',top_up,valid,filled,'只补原有空位')
        sparse_used=L('OR',sparse_used,top_up,'追加候补沿用补采几何保护')
        p.at(-1160,-17550)
        valid=p.choose('GEOMETRY',align,valid,selected,'按序列选取表面格')
        sparse_used=p.choose('BOOLEAN',align,sparse_used,True,'序列模式沿用闭合与体积检查')
    p.at(-2560)
    seeds=N('SeparateGeometry','截取请求点数',valid,M('LESS_THAN',idx,count,'点数上限'),domain='POINT').outputs[0]
    if image_builder:
        # Compute near-tie pairs on the untouched ordinary prefix. The
        # first appended sample must not join or split the last old pair.
        p.at(-1420,-16900)
        domain=p.choose('GEOMETRY',preserve,seeds,ordinary,'只在原名单内计算深度交换')
        slots=_depth_slots(p,domain,depth_fields,alpha,limit,partial_gray[1],cell_id,idx)
        p.at(40,-16800)
        prior=N('SampleIndex','按原序号读稳定深度',domain,slots,idx,data_type='INT',domain='POINT').outputs[0]
        prefix=p.choose('INT',M('LESS_THAN',idx,available),idx,prior,'新增点只用后续深度编号')
        p.at(300,-16100)
        enabled=L('AND',ins['稳定重叠深度'],L('AND',encoded,L('NOT',sparse_used)),'仅稳定表面 sRGB 普通命中')
        slots=p.choose('INT',enabled,idx,slots,'关闭或补采沿用原深度编号')
        slots=p.choose('INT',preserve,slots,prefix,'复用普通前缀和新增深度序号')
        slots=p.choose('INT',align,slots,idx,'序列使用格的原抽取次序')
        mapped,multi,key_field=_surface_hits(p,base,seeds,ins,scale,pos,idx,slots,resolution,align,stream,consumed)
        p.at(-2560,-340)
        seeds=p.choose('GEOMETRY',surface,seeds,mapped,'使用图片表面点')
    seeds=N('MergeByDistance','移除重合种子',seeds,True,None,.00001).outputs[0]
    centroid=N('AttributeStatistic','外壳顶点均值',base,True,pos,data_type='FLOAT_VECTOR',domain='POINT').outputs['Mean']
    p.at(-3960,1740)
    adj=N('InputMeshEdgeNeighbors','相邻面数').outputs[0]
    angle=N('InputMeshEdgeAngle','有符号夹角').outputs['Signed Angle']
    islands=N('InputMeshIsland','孤岛数量').outputs['Island Count']
    p.at(-3650,1740)
    bad=M('GREATER_THAN',M('ABSOLUTE',M('SUBTRACT',adj,2)),0,'检测开口及非流形边')
    closed=N('AttributeStatistic','开放边检测',base,True,bad,domain='EDGE',data_type='FLOAT').outputs['Max']
    p.at(-3350,1740)
    negative=N('AttributeStatistic','最小夹角',base,True,angle,domain='EDGE',data_type='FLOAT').outputs['Min']
    groups=N('AttributeStatistic','独立壳体数量',base,True,islands,domain='POINT',data_type='FLOAT').outputs['Max']
    single=L('AND',M('LESS_THAN',groups,1.5),M('GREATER_THAN',groups,.5),'单一壳体')
    p.at(-3020,1740)
    good=L('AND',single,L('AND',M('GREATER_THAN',negative,-.0001),L('NOT',closed)),'封闭凸体')
    # A bent quad is not a support plane. Clip its actual tessellated surface.
    planar=N('InputMeshFaceIsPlanar','原面共面检查',.000002).outputs[0]
    flat=N('AttributeStatistic','全部原面共面',base,True,planar,domain='FACE',data_type='FLOAT').outputs['Min']
    good=L('AND',good,M('GREATER_THAN',flat,.5),'只在平面凸壳使用支撑面')
    if image_builder:
        p.at(-3890,-39000)
        volume=L('AND',ins['图片驱动'],L('NOT',L('OR',surface,ins['外部点源'])),'仅图片体积点')
        eligible=L('AND',thin,L('AND',good,L('NOT',M('GREATER_THAN',ins['断缝宽度'],0))),'零缝封闭凸薄板')
        p.at(-3460,-39000)
        volume_check=L('AND',ins['修复体积交点'],L('AND',volume,eligible),'核验图片体积交点')
        # A sparse image can have many valid depth sites but only a few
        # hits in the bounded random pool. Enumerate P² columns first. Only
        # positive columns need depth samples, never an unbounded P³ raster.
        p.at(-4700,-41000)
        room=M('LESS_THAN',point_count(seeds,'已选体积点数'),count,'体积原点不足')
        spacing=M('GREATER_THAN',M('DIVIDE',thickness,grid_steps),.00001,'深度格距大于合并距离')
        enable=L('AND',ins['体积稀疏补采'],L('AND',spacing,L('AND',volume,eligible)))
        need=p.choose('BOOLEAN',enable,False,room,'仅检查请求补采的体积点')
        p.at(-4400,-41000)
        nxy=M('MULTIPLY',grid_steps,grid_steps,'体积列数')
        ix=M('MODULO',idx,grid_steps,'列横坐标')
        iy=M('FLOOR',M('DIVIDE',idx,grid_steps),label='列纵坐标')
        inv=M('DIVIDE',1,grid_steps,'格距比例')
        def centers(x,y,z):
            address=N('ShaderNodeCombineXYZ','体积格号',x,y,z).outputs[0]
            uvw=V('SCALE',V('ADD',address,(.5,.5,.5)),inv)
            return V('ADD',lo,V('MULTIPLY',span,uvw),'局部体积格心')
        p.at(-4100,-41000)
        grid=N('Points','每列取一次图片亮度',nxy,centers(ix,iy,0),.00001).outputs[0]
        positive=M('GREATER_THAN',depth_fields['volume_weight'],0.,'沿用体积正权重')
        lit=N('SeparateGeometry','有效亮列',grid,positive,domain='POINT').outputs[0]
        p.at(-3800,-41000)
        nc=point_count(lit,'可用亮列数')
        fits=L('AND',M('GREATER_THAN',nc,0),M('LESS_THAN',nc,512.5),'最多展开 512 列')
        run=p.choose('BOOLEAN',need,False,fits,'原点足量时跳过扫描')
        limited=p.choose('GEOMETRY',run,None,lit,'超限不展开深度格')
        layers=N('DuplicateElements','按实际精度遍历 Z 格',limited,True,grid_steps,domain='POINT')
        p.at(-3500,-41000)
        col=N('ShaderNodeSeparateXYZ','亮列格号',column).outputs
        site=centers(col['X'],col['Y'],layers.outputs['Duplicate Index'])
        grid=N('SetPosition','亮列内的体积候补',layers.outputs[0],True,site).outputs[0]
        grid=N('SeparateGeometry','只补实体内离壁的格心',grid,inside,domain='POINT').outputs[0]
        p.at(-3200,-41000)
        tail=N('SortElements','沿用灰度加权竞赛',grid,True,0,depth_fields['volume_race'],domain='POINT').outputs[0]
        combined=p.join(tail,seeds,'原体积点在前，候补在后')
        # Unique integer key for each (x,y,z), exact in float for P <= 192.
        token=V('DOT_PRODUCT',column,(1.,256.,65536.),'体积格唯一编号')
        seq=N('AccumulateField','保留原种子及未用格',1,token,data_type='INT',domain='POINT').outputs['Leading']
        distinct=N('SeparateGeometry','同列允许不同深度',combined,M('LESS_THAN',seq,1.5),domain='POINT').outputs[0]
        p.at(-2900,-41000)
        # Preserve the complete legacy prefix, including any repeated columns.
        # Demote only NEW isolated stacks when thin-plate protection is on.
        original=point_count(seeds,'原编号区间')
        nearest=N('SampleNearest','对应亮列',lit,planar_pos,domain='POINT').outputs[0]
        alone=N('SampleIndex','亮列稀疏判定',lit,sparse,nearest,domain='POINT',data_type='BOOLEAN').outputs[0]
        new=L('NOT',M('LESS_THAN',idx,original))
        defer=L('AND',new,L('AND',repeat,alone),'仅延后新增的孤立叠层')
        p.at(-2600,-41000)
        priority=M('ADD',idx,M('MULTIPLY',131072,defer),'保留两组内次序')
        safer=N('SortElements','补采也尊重薄板叠层偏好',distinct,True,0,priority,domain='POINT').outputs[0]
        # Keep GN123's exact sequence of weights. A global unseen-first
        # partition would promote faint pixels past arbitrary bright ones.
        # Sort temporarily to give each distinct float its own integer ID.
        def remember(geo,value,label):
            cap=N('CaptureAttribute',label,domain='POINT')
            cap.capture_items.new('INT',label)
            wire(g,geo,cap.inputs[0])
            wire(g,value,cap.inputs[label])
            return cap.outputs[0],cap.outputs[label]
        p.at(-4630,-44200)
        legacy=safer
        tagged,slot=remember(legacy,idx,'原体积候补编号')
        delay=L('AND',new,repeat,'只延后新增重复列')
        rank=M('ADD',idx,M('MULTIPLY',131072,delay),'同权新列在前')
        tagged,rank=remember(tagged,rank,'记录同权优先次序')
        weight=depth_fields['volume_weight']
        by_weight=N('SortElements','相同权重相邻',tagged,True,0,weight,domain='POINT').outputs[0]
        prev=N('FieldAtIndex','前一项权重',weight,M('SUBTRACT',idx,1),data_type='FLOAT',domain='POINT').outputs[0]
        p.at(-4340,-44200)
        change=M('GREATER_THAN',weight,prev,'不同权重分组')
        group=N('AccumulateField','权重组号',change,0,data_type='INT',domain='POINT').outputs['Leading']
        marked,group_id=remember(by_weight,group,'固定权重组')
        p.at(-4050,-44200)
        # Grouped sorting packs groups. Map the j-th item of each weight
        # back to that weight's j-th original slot, never into another tone.
        ordered=N('SortElements','每组原编号顺序',marked,True,group_id,slot,domain='POINT').outputs[0]
        covered=N('SortElements','同权候补先取未用列',marked,True,group_id,rank,domain='POINT').outputs[0]
        target=N('SampleIndex','同权对应原编号',ordered,slot,idx,domain='POINT',data_type='INT').outputs[0]
        safer=N('SortElements','还原跨权重次序',covered,True,0,target,domain='POINT').outputs[0]
        p.at(-3760,-44200)
        # Within a weight, moving first occurrences up can only replace
        # repeats with new columns. No tail entry promoted? Keep all IDs.
        promoted=L('NOT',M('LESS_THAN',slot,count),label='来自原截断线之后')
        gain=N('AttributeStatistic','确有新列进入请求数',safer,M('LESS_THAN',idx,count),
               promoted,domain='POINT',data_type='FLOAT').outputs['Max']
        safer=p.choose('GEOMETRY',M('GREATER_THAN',gain,0.),legacy,safer,'无新列时原编号不变')
        p.at(-2600,-42360)
        ranked=p.choose('GEOMETRY',optimize,distinct,safer,'体积候补顺序')
        result=N('SeparateGeometry','补到请求总数为止',ranked,M('LESS_THAN',idx,count),domain='POINT').outputs[0]
        p.at(-2300,-41000)
        more_cells=M('GREATER_THAN',point_count(result,'补采后总点数'),original)
        added=p.choose('BOOLEAN',run,False,more_cells,'只在实际增加时替换')
        seeds=p.choose('GEOMETRY',added,seeds,result,'保留原体积点或补足空位')
        volume_check=L('OR',volume_check,added,'有新增点时沿用体积交点保护')
    p.at(-2560,-1300)
    size=N('AttributeDomainSize','有效种子数',seeds,component='POINTCLOUD').outputs['Point Count']
    more=M('GREATER_THAN',size,1,'至少两点')
    p.at(-2710,1700)
    larger=N('SetPosition','放大包围盒用于凹面裁切',bounds.outputs[0],True,V('SCALE',pos,1.03)).outputs[0]
    hull_source=p.choose('GEOMETRY',good,larger,base,'凸体用原始切面，凹体用包围盒')
    # Solve the dual at the unmodified volume pole on the old branch.
    # Zero-gap surface cells share one pool of corners. Different cells can
    # recover different corners of the same almost-coplanar hull facet.
    def polar(index, surface_pass=False, extra=None):
        def place(x,y=0):
            p.at(x,y-19000 if extra is not None else y-11900 if surface_pass else y)
        origin=N('SampleIndex','当前种子坐标',seeds,pos,index,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        place(-1690)
        if extra is not None:
            # The original shared pool can lose a corner on near-coplanar
            # dual facets. A second interior pole changes the conditioning
            # without moving a seed, the box or any Voronoi plane.
            place(-2280,-2450)
            known=owned(extra,origin)
            mean=N('AttributeStatistic','已核角点均值',known,True,pos,data_type='FLOAT_VECTOR',domain='POINT').outputs['Mean']
            number=N('AttributeDomainSize','已核交点数',known,component='POINTCLOUD').outputs['Point Count']
            safe=V('SCALE',V('SUBTRACT',mean,origin),.75,'单元内第二基点')
            shift=p.choose('VECTOR',M('GREATER_THAN',number,0),(0,0,0),safe,'无已知交点时使用种子')
            place(-1690)
        d=V('SUBTRACT',pos,origin,'种子相对坐标')
        sq=V('DOT_PRODUCT',d,d,'间距平方')
        if extra is None:
            nearest_sq=N('AttributeStatistic','相邻点最短距离平方',seeds,M('GREATER_THAN',sq,1e-12),sq,data_type='FLOAT',domain='POINT').outputs['Min']
            place(-1900,-1790)
            radius=M('MULTIPLY',M('SQRT',nearest_sq),.23,'安全内移范围')
            if not surface_pass:
                along=V('SUBTRACT',centroid,origin,'朝向内部')
                step=M('MINIMUM',V('LENGTH',along),radius,'不越过相邻切面')
                place(-1620,-1790)
                shift=V('SCALE',V('NORMALIZE',along),step,'数值基点偏移')
            else:
                place(-1840,-3200)
                normal=N('SampleNearestSurface','最近外壁法线',base,norm,None,origin,data_type='FLOAT_VECTOR').outputs[0]
                down=V('SCALE',normal,-1.,'沿法线朝内')
                wall=N('Raycast','向内量取厚度',base,None,None,origin,down,3.)
                cap=M('MINIMUM',radius,M('MULTIPLY',wall.outputs['Hit Distance'],.45))
                shift=V('SCALE',down,cap,'浅表种子基点内移')
        pole=V('ADD',origin,shift,'稳定的内部基点')
        place(-1330,-1740)
        width=M('MULTIPLY',ins['断缝宽度'],scale,'归一化缝宽')
        length=M('SQRT',sq,label='种子间距')
        limited=M('MINIMUM',width,M('MULTIPLY',length,.45),'防止短边翻折')
        place(-1070,-1740)
        retreat=M('SUBTRACT',sq,M('MULTIPLY',limited,length),'平行内退')
        den=M('SUBTRACT',retreat,M('MULTIPLY',2,V('DOT_PRODUCT',d,shift)),'切面相对新基点')
        mid=V('SCALE',d,M('DIVIDE',2,den,'中垂面倒距'),'种子中垂面')
        place(-1410)
        plane=V('DOT_PRODUCT',V('SUBTRACT',pos,pole),norm,'外壳支撑面距离')
        outer=V('SCALE',norm,M('DIVIDE',1,plane,'平面倒距'),'外表面法向约束')
        place(-1150)
        shell=N('MeshToPoints','外壳约束 · 凸体',hull_source,True,outer,.00001,mode='FACES').outputs[0]
        other=N('SeparateGeometry','排除种子自身',seeds,M('GREATER_THAN',sq,1e-12,'非零距离'),domain='POINT').outputs[0]
        # The field is evaluated on positions, independent of reindexing here.
        other=N('SetPosition','内切面约束',other,True,mid).outputs[0]
        place(-850)
        planes=p.join(shell,other,'外表面和内切面')
        place(-830,-1720)
        extents=N('BoundBox','按轴平衡对偶约束',planes)
        extent=V('MAXIMUM',V('ABSOLUTE',extents.outputs['Min']),V('ABSOLUTE',extents.outputs['Max']),'各轴最大约束')
        balanced=N('SetPosition','消除薄板长宽比偏差',planes,True,V('DIVIDE',pos,extent)).outputs[0]
        place(-830,30)
        dual=N('ConvexHull','有效平面 · 对偶凸包',balanced).outputs[0]
        dist=V('DOT_PRODUCT',pos,norm,'面到对偶原点的距离')
        place(-570)
        target=V('ADD',pole,V('DIVIDE',V('SCALE',norm,M('DIVIDE',1,dist,'反解交点距离'),'切面交点偏移'),extent,'恢复各轴尺度'),'恢复交点坐标')
        unbounded=target
        target=p.choose('VECTOR',good,target,V('MINIMUM',hi,V('MAXIMUM',lo,target)),'限制浮点交点到源包围盒')
        vertices=N('MeshToPoints','由对偶面生成交点',dual,True,target,.00001,mode='FACES').outputs[0]
        if extra is not None:
            # Near-coplanar dual facets can give different diagonals in a
            # different frame. H = I - 2 uu^T, u = (1,1,1)/sqrt(3), H^2 = I.
            # Only change the hull's frame, never the half-spaces or sites.
            p.at(-1850,-33000)
            dot=V('DOT_PRODUCT',pos,(2./3.,)*3,'坐标沿对角线的两倍投影')
            flip=V('SUBTRACT',pos,dot,'自逆正交反射')
            rotated=N('SetPosition','换基计算同一批约束',balanced,True,flip).outputs[0]
            p.at(-1570,-33000)
            aux=N('ConvexHull','补充对偶凸包',rotated).outputs[0]
            back=N('SetPosition','还原对偶空间',aux,True,flip).outputs[0]
            retry=N('MeshToPoints','补充同一组平面的交点',back,True,target,.00001,mode='FACES').outputs[0]
            p.at(-1290,-33000)
            both=p.join(vertices,retry,'保留原交点与换基交点')
            vertices=p.choose('GEOMETRY',sparse_convex,vertices,both,'仅补采凸体使用第二坐标系')
        # A nearly degenerate dual facet can put its inverse arbitrarily far
        # away. Clamping that to a box corner creates a closed but overlapping
        # cell. Measure the excursion before clamping, in unit-diagonal space.
        escaped=None
        if image_builder and not surface_pass and extra is None:
            p.at(-2850,-39000)
            drift=V('DISTANCE',unbounded,target,'交点超出包围盒的距离')
            worst=N('AttributeStatistic','单元最大越界距离',dual,True,drift,domain='FACE',data_type='FLOAT').outputs['Max']
            escaped=M('GREATER_THAN',worst,.000002,'超出共享交点容差')
        return origin,vertices,escaped,planes,pole

    if image_builder:
        p.at(-2420,-11900)
        gather=N('ForeachGeometryElementInput','遍历表面点')
        p.at(-280,-11900)
        collected=N('ForeachGeometryElementOutput','汇集所有交点')
        gather.pair_with_output(collected)
        collected.domain='POINT'
        wire(g,seeds,gather.inputs['Geometry'])
        _,corners,_,_,_=polar(gather.outputs['Index'],True)
        wire(g,corners,collected.inputs['Generation_0'])
        p.at(20,-11900)
        outer_pts=N('MeshToPoints','加入原壳顶点',hull_source,True,pos,.00001,mode='VERTICES').outputs[0]
        pool=p.join(collected.outputs['Generation_0'],outer_pts,'相邻单元共享候选顶点')
        nearest=N('SampleNearest','共享角点最近种子',seeds,pos,domain='POINT').outputs[0]
        owner=N('SampleIndex','最近种子位置',seeds,pos,nearest,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        pool=p.attr(pool,'FLOAT','_xl_cell_dist',V('DISTANCE',pos,owner),domain='POINT')
        def owned(cloud,seed):
            shortest=N('InputNamedAttribute','共享角点最近距离','_xl_cell_dist',data_type='FLOAT').outputs[0]
            excess=M('SUBTRACT',V('DISTANCE',pos,seed),shortest)
            matches=M('LESS_THAN',excess,.000002,'保留本单元与共边交点')
            return N('SeparateGeometry','分配共用角点',cloud,matches,domain='POINT').outputs[0]

        # Re-share the added corners so both sides receive the same candidates.
        # The lazy switch bypasses this pass unless recovery is requested.
        p.at(-2810,-18300)
        sparse_convex=L('AND',good,sparse_used,'实际补采的凸体')
        sparse_convex=L('OR',sparse_convex,volume_check,'补采或体积共用交点保护')
        p.at(-2530,-19000)
        again=N('ForeachGeometryElementInput','重叠层补算')
        p.at(-280,-19000)
        recovered=N('ForeachGeometryElementOutput','收集补算交点')
        again.pair_with_output(recovered)
        recovered.domain='POINT'
        wire(g,seeds,again.inputs['Geometry'])
        _,more_corners,_,_,_=polar(again.outputs['Index'],extra=pool)
        wire(g,more_corners,recovered.inputs['Generation_0'])
        p.at(20,-19000)
        extra=p.attr(recovered.outputs['Generation_0'],'FLOAT','_xl_cell_dist',V('DISTANCE',pos,owner),domain='POINT')
        all_corners=p.join(pool,extra,'补齐共享角点')
        overlap=L('AND',good,M('GREATER_THAN',multi,1),'凸体多重命中')
        request=L('OR',ins['稳定重叠深度'],ins['修复重叠交点'],'保留旧补算或单独补算')
        repair=L('AND',overlap,request,'重叠凸体补算请求')
        # Even a single UV sheet can have nearly coincident corners after
        # sparse recovery. Reuse the existing second pole and its checks.
        repair=L('OR',repair,sparse_convex,'重叠或稀疏交点补算')
        pool=p.choose('GEOMETRY',repair,pool,all_corners,'重叠时使用双基点')
        p.at(300,-11900)
        shared=L('AND',surface,L('NOT',M('GREATER_THAN',ins['断缝宽度'],0)),'表面无间隙时共用交点')
        # Carry an accepted mesh unchanged. No new interfaces or sampling.
        p.at(-3250,5100)
        shell_count=N('AttributeDomainSize','外壳平面数量',base,component='MESH').outputs['Face Count']
        bounded=M('LESS_THAN',M('ADD',size,shell_count),37.5,'种子之外的支撑面总数至多 36')
        allow=L('AND',volume_check,bounded,'仅小型体积校验允许重试')
        loops=p.choose('INT',allow,1,2,'失败时最多补算一次')
        p.at(-2550,5100)
        attempt=N('RepeatInput','保留首轮或补算一次')
        p.at(5420,5100)
        finish=N('RepeatOutput','通过原保护的求解结果')
        attempt.pair_with_output(finish)
        finish.repeat_items.new('BOOLEAN','本轮合格')
        def port(sockets,kind):
            (match,)=(s for s in sockets if s.type==kind)
            return match
        wire(g,loops,attempt.inputs['Iterations'])
        port(attempt.inputs,'BOOLEAN').default_value=False
        accepted=port(attempt.outputs,'BOOLEAN')
        previous=port(attempt.outputs,'GEOMETRY')
        p.at(-2510,4200)
        again=M('GREATER_THAN',port(attempt.outputs,'INT'),0.,'首轮保护失败后的复算')
        active=L('NOT',accepted,label='首轮通过时跳过逐片计算')
    p.at(-2200)
    start=N('ForeachGeometryElementInput','逐点计算切面')
    p.at(3320)
    end=N('ForeachGeometryElementOutput','合并独立碎块')
    start.pair_with_output(end)
    end.domain='POINT'
    wire(g,seeds,start.inputs['Geometry'])
    if image_builder:
        wire(g,active,start.inputs['Selection'])
    p.at(-1950)
    index=start.outputs['Index']
    origin,vertices,escaped,planes,pole=polar(index)
    if image_builder:
        p.at(-440,-3300)
        selected=owned(pool,origin)
        # |x-A| - |x-B| < eps only bounds the bisector distance by
        # eps * |x-A| / |B-A| on the wrong side. Test nearby sites in
        # signed plane distance. Farther sites already satisfy that bound.
        p.at(-2850,-36000)
        reach=N('AttributeStatistic','最远候选角点距离',selected,True,V('DISTANCE',pos,origin),domain='POINT',data_type='FLOAT').outputs['Max']
        near=L('AND',M('GREATER_THAN',V('DISTANCE',pos,origin),0.),M('LESS_THAN',V('DISTANCE',pos,origin),reach))
        neighbors=N('SeparateGeometry','需复核的相邻种子',seeds,near,domain='POINT').outputs[0]
        p.at(-2570,-36000)
        nc=point_count(neighbors,'邻居数量')
        nv=point_count(selected,'候选交点数量')
        step=M('MAXIMUM',nc,1.)
        pairs=M('MULTIPLY',nv,step,'仅复核当前单元')
        over=M('GREATER_THAN',pairs,262144,'单元复核预算')
        p.at(-2290,-36000)
        work=N('Points','角点与近邻组合',M('MINIMUM',pairs,262144),(0.,0.,0.),.00001).outputs[0]
        ci=M('FLOOR',M('DIVIDE',idx,step),label='复核交点编号')
        ni=M('MODULO',idx,step,'近邻编号')
        p.at(-2010,-36000)
        x=N('SampleIndex','待读取的交点',selected,pos,ci,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        q=N('SampleIndex','相邻约束种子',neighbors,pos,ni,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        delta=V('SUBTRACT',q,origin)
        p.at(-1730,-36000)
        offset=V('SUBTRACT',V('SUBTRACT',x,origin),V('SCALE',delta,.5))
        sep=V('DOT_PRODUCT',offset,V('NORMALIZE',delta),'交点到中分面有向距离')
        beyond=M('GREATER_THAN',sep,.000002,'近邻切面越界')
        p.at(-1450,-36000)
        nbad=N('AccumulateField','每个角点的越界次数',beyond,ci,data_type='INT',domain='POINT').outputs['Total']
        failed=N('SampleIndex','取越界次数',work,nbad,M('MULTIPLY',idx,step),data_type='INT',domain='POINT').outputs[0]
        accept=L('AND',L('NOT',over),M('LESS_THAN',failed,.5),'超限交给原闭合与块数保护')
        cleaned=N('SeparateGeometry','排除近邻越界交点',selected,accept,domain='POINT').outputs[0]
        p.at(-1170,-36000)
        checked=p.choose('GEOMETRY',M('GREATER_THAN',nc,0.),selected,cleaned,'远处种子不必复核')
        selected=p.choose('GEOMETRY',sparse_convex,selected,checked,'仅补采凸体核验近邻')
        p.at(-440,-3640)
        selected=N('RemoveAttribute','移除临时距离',selected,None,'_xl_cell_dist').outputs[0]
        p.at(-2500,-39000)
        # Box clamping cannot detect a corner inside the plate but across
        # another cell's bisector. Reuse the nearest-site field on the raw
        # corners. Self matches have zero displacement and zero signed error.
        p.at(-2790,-45500)
        toward=V('SUBTRACT',owner,origin,'当前交点最近种子的相对位置')
        off_mid=V('SUBTRACT',V('SUBTRACT',pos,origin),V('SCALE',toward,.5))
        p.at(-2480,-45500)
        signed=V('DOT_PRODUCT',off_mid,V('NORMALIZE',toward),'原交点越过最近中分面的距离')
        excess=N('AttributeStatistic','单元内最大中分面越界',vertices,True,signed,domain='POINT',data_type='FLOAT').outputs['Max']
        p.at(-2170,-45500)
        crossed=M('GREATER_THAN',excess,.000002,'原交点超出共享角点容差')
        retry=p.choose('BOOLEAN',volume_check,False,L('OR',escaped,crossed),'仅补算越界的体积单元')
        # Dense stacks can cross a bisector without leaving the outer box.
        # When adding sites, always rebuild from verified shared corners.
        reuse=L('OR',shared,L('OR',retry,added),'表面零缝、体积越界或稀疏补采')
        p.at(-440,-3980)
        vertices=p.choose('GEOMETRY',reuse,vertices,selected,'共享角点替代异常交点')

        exact=_intersect_planes(p,planes,pole,idx,pos,lo,hi)
        p.at(-440,-4340)
        vertices=p.choose('GEOMETRY',again,vertices,exact,'失败才枚举三平面交点')
    p.at(-280)
    unique=N('MergeByDistance','消除共面重复交点',vertices,True,None,.000003).outputs[0]
    cell=N('ConvexHull','硬边封闭碎块',unique).outputs[0]
    if image_builder:
        # A nearly coplanar, interior point can survive a float hull and
        # fold a small cap triangle back into the cell. In a convex piece
        # each true vertex is either a source vertex or on a bisector.
        # Only retry a visibly inward hull on the shared zero-gap branch.
        p.at(660,-48900)
        def inward_face(mesh):
            d=V('DOT_PRODUCT',V('SUBTRACT',pos,origin),norm,'面到内部种子的符号距离')
            nearest=N('AttributeStatistic','最小外向距离',mesh,True,d,domain='FACE',data_type='FLOAT').outputs['Min']
            return M('LESS_THAN',nearest,0.,'检查折回面')
        check=L('AND',align,L('AND',shared,good),'仅序列零缝凸体')
        bad_cap=p.choose('BOOLEAN',check,False,inward_face(cell),'折回才重建')
        p.at(950,-48900)
        other_sites=N('SeparateGeometry','排除当前种子',seeds,M('GREATER_THAN',V('DISTANCE',pos,origin),1.e-6),domain='POINT').outputs[0]
        nearest=N('SampleNearest','最近的其他种子',other_sites,pos,domain='POINT').outputs[0]
        adjacent=N('SampleIndex','相邻种子坐标',other_sites,pos,nearest,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        delta=M('SUBTRACT',V('DISTANCE',pos,adjacent),V('DISTANCE',pos,origin))
        # A 2e-6 normalized plane tolerance permits up to twice
        # that difference in the two distances. Never move an input.
        cut=M('LESS_THAN',delta,.000004,'保留中分面交点')
        p.at(1240,-48900)
        corner=N('Proximity','距原板顶点',base,target_element='POINTS').outputs['Distance']
        real=L('OR',cut,M('LESS_THAN',corner,.000003),'保留原始顶点')
        supported=N('SeparateGeometry','仅删除无支撑内点',unique,real,domain='POINT').outputs[0]
        retry=N('ConvexHull','一次重建折回凸片',supported).outputs[0]
        p.at(1530,-48900)
        recovered_cell=_supported_hull(p,supported,planes,pole,idx,pos,inward_face)
        p.at(1530,-48900)
        result=p.choose('GEOMETRY',inward_face(retry),retry,recovered_cell,'仍折回才复核支撑面')
        cell=p.choose('GEOMETRY',bad_cap,cell,result,'其余沿用原凸包')
    p.at(80)
    p.at(80)
    near=N('Proximity','原始表面距离',base,target_element='FACES').outputs['Distance']
    inner=M('GREATER_THAN',near,0.00001,'识别内切面')
    part=p.attr(cell,'INT','xl_piece_id',index)
    part=p.attr(part,'FLOAT_VECTOR','xl_seed',V('ADD',center,V('SCALE',origin,diag,'源尺寸'),'种子位置'))
    part=p.attr(part,'BOOLEAN','xl_inner',inner)
    p.at(400)
    mat=N('InputMaterialIndex','原表面材质编号').outputs[0]
    slot=N('SampleNearestSurface','外表面材质',base,mat,data_type='INT').outputs[0]
    part=p.attr(part,'INT','_xl_input_slot',slot)
    # Sample a tiny step toward the face centre to disambiguate UV seams.
    p.at(600,-1800)
    uv=N('InputNamedAttribute','读取源 UV',ins['外表面 UV'],data_type='FLOAT_VECTOR')
    fc=N('FieldOnDomain','原面中心',pos,data_type='FLOAT_VECTOR',domain='FACE').outputs[0]
    probe=V('ADD',pos,V('SCALE',V('SUBTRACT',fc,pos),.001),'向内避开共边')
    p.at(900,-1800)
    uvp=N('SampleNearestSurface','角点 UV',base,uv.outputs[0],None,probe,data_type='FLOAT_VECTOR').outputs[0]
    uvc=N('SampleNearestSurface','面心 UV',base,uv.outputs[0],None,fc,data_type='FLOAT_VECTOR').outputs[0]
    # A very thin side can lose a seam corner to an adjacent cap even after
    # the inset. Keep the old sample unless a short, normal-aligned ray
    # confirms a different exterior face at the same normalized position.
    p.at(1150,-4000)
    face_n=N('FieldOnDomain','外角所属面的法线',norm,data_type='FLOAT_VECTOR',domain='FACE').outputs[0]
    picked=N('SampleNearestSurface','最近面的法线',base,face_n,None,probe,data_type='FLOAT_VECTOR').outputs[0]
    mismatch=M('LESS_THAN',V('DOT_PRODUCT',face_n,picked),.999,'最近面朝向不符')
    cut_face=N('InputNamedAttribute','排除切面','xl_inner',data_type='BOOLEAN').outputs[0]
    retry=L('AND',L('NOT',cut_face),mismatch,'仅复核外角')
    p.at(1400,-4000)
    start=V('ADD',probe,V('SCALE',face_n,.001),'从外侧入射')
    ray=N('Raycast','沿所属面法线复核 UV',base,uv.outputs[0],None,start,V('SCALE',face_n,-1.),.002,data_type='FLOAT_VECTOR')
    aligned=M('GREATER_THAN',V('DOT_PRODUCT',face_n,ray.outputs['Hit Normal']),.9999,'命中朝向一致')
    p.at(1650,-4000)
    close=M('LESS_THAN',V('DISTANCE',ray.outputs['Hit Position'],probe),.00001,'仅接受原表面附近')
    valid_hit=L('AND',ray.outputs['Is Hit'],L('AND',close,aligned))
    uvp=p.choose('VECTOR',L('AND',retry,valid_hit),uvp,ray.outputs['Attribute'],'仅改错面角点')
    p.at(1930,-4000)
    ux=V('SCALE',V('SUBTRACT',uvp,V('SCALE',uvc,.001)),1/.999,'还原边界 UV')
    p.at(1180,-1800)
    part=p.attr(part,'FLOAT2','UVMap',ux,domain='CORNER')
    p.at(760)
    limits=N('BoundBox','单块包围盒',part)
    pivot=V('SCALE',V('ADD',limits.outputs['Min'],limits.outputs['Max'],'单块两角'),.5,'单块中心')
    p.at(1080)
    local=V('SCALE',V('SUBTRACT',pos,pivot,'相对单块中心'),ins['碎块缩放'],'绕中心缩放')
    offset=V('SCALE',pivot,M('ADD',1,ins['推开'],'分离比例'),'沿块中心推开')
    p.at(1420)
    final=V('ADD',center,V('SCALE',V('ADD',local,offset,'分离结果'),diag,'恢复大小'),'还原局部坐标')
    part=N('SetPosition','可动画的实时分离',part,True,final).outputs[0]
    p.at(1790)
    raw_cell=p.attr(cell,'INT','xl_piece_id',index)
    branch=p.choose('GEOMETRY',good,raw_cell,part,'精确外壳或待求交单元')
    wire(g,branch,end.inputs['Generation_0'])
    p.at(3620)
    parts=end.outputs['Generation_0']
    if image_builder:
        # Check the unjoined output before inheriting materials. Normalize the
        # input and output identically. Face area * signed support sums to 3V.
        p.at(3750,3300)
        unit_parts=N('SetPosition','同尺度检查碎块',parts,True,unit(pos)).outputs[0]
        def statistic(geo,domain,field,reduction,label):
            return N('AttributeStatistic',label,geo,True,field,domain=domain,data_type='FLOAT').outputs[reduction]
        area=N('InputMeshFaceArea','校验面面积').outputs[0]
        triple=M('MULTIPLY',area,V('DOT_PRODUCT',pos,norm),'有向体积贡献')
        p.at(4040,3300)
        ref=statistic(base,'FACE',triple,'Sum','原体积三倍')
        actual=statistic(unit_parts,'FACE',triple,'Sum','碎块总体积三倍')
        goal=M('MULTIPLY',ref,M('POWER',ins['碎块缩放'],3),'计入已有缩放')
        p.at(4330,3300)
        residual=M('ABSOLUTE',M('SUBTRACT',actual,goal))
        volume_ok=M('LESS_THAN',residual,M('MULTIPLY',goal,.0003),'总体积误差小于万分之三')
        p.at(4620,3300)
        n=statistic(unit_parts,'POINT',islands,'Max','核对独立块数')
        count_ok=M('LESS_THAN',M('ABSOLUTE',M('SUBTRACT',n,size)),.5,'逐种子有独立块')
        open_edge=statistic(unit_parts,'EDGE',bad,'Max','检测缺失或多余邻面')
        p.at(4910,3300)
        ok=L('AND',volume_ok,L('AND',count_ok,L('NOT',open_edge)))
        enabled=L('AND',shared,ins['修复重叠交点'],'零缝表面独立请求')
        guard=p.choose('BOOLEAN',enabled,False,overlap,'其他路径跳过投射检查')
        guard=L('OR',guard,L('AND',shared,sparse_convex),'补采时同样核验零缝结果')
        p.at(4940,4600)
        guard=L('OR',guard,L('AND',shared,L('AND',good,pinned)),'固定候选池核验零缝凸体')
        guard=L('OR',guard,volume_check,'体积交点也需闭合、块数与体积通过')
        p.at(5160,4300)
        passed=p.choose('BOOLEAN',guard,True,ok,'原检查关闭时保持旧路径')
        success=p.choose('BOOLEAN',accepted,passed,True,'首轮合格无需再检查')
        keep=p.choose('GEOMETRY',accepted,parts,previous,'原结果合格直接沿用')
        wire(g,success,port(finish.inputs,'BOOLEAN'))
        wire(g,keep,port(finish.inputs,'GEOMETRY'))
        parts=port(finish.outputs,'GEOMETRY')
        ok=port(finish.outputs,'BOOLEAN')
        p.at(3620)
    packed_parts=parts
    marked=p.attr(parts,'BOOLEAN','_xl_new_cell',True,'POINT')
    joined=p.join(marked,p.attr(src,'BOOLEAN','_xl_new_cell',False,'POINT'),'继承上游材质槽')
    keep=N('InputNamedAttribute','只保留新几何','_xl_new_cell',data_type='BOOLEAN').outputs[0]
    parts=N('SeparateGeometry','移除临时原网格',joined,keep,domain='POINT').outputs[0]
    p.at(3900)
    sid=N('InputNamedAttribute','外壁材质编号','_xl_input_slot',data_type='INT').outputs[0]
    inner_mask=N('InputNamedAttribute','切面选择','xl_inner',data_type='BOOLEAN').outputs[0]
    parts=N('SetMaterialIndex','外壁继承材质',parts,True,sid).outputs[0]
    parts=N('SetMaterial','只给内切面赋材质',parts,inner_mask,ins['断面材质']).outputs[0]
    p.at(4160)
    for key in ['_xl_input_slot','_xl_new_cell']:
        parts=N('RemoveAttribute','清理临时属性',parts,None,key).outputs[0]
    # Join brings back the source UV name but leaves its new corners zero.
    # Only mirror UVMap when the sole actual corner UV still matches the input.
    if hasattr(bpy.types,'GeometryNodeGetAttributeNames'):
        p.at(4150,-5800)
        def uv_names(mesh):
            return N('GetAttributeNames','仅角点二维向量',mesh,True,'2D Vector',True,'Face Corner').outputs[0]
        names=uv_names(src)
        count_uv=N('ListLength','上游 UV 层数',names,data_type='STRING').outputs[0]
        single=N('FunctionNodeCompare','仅一套 UV',count_uv,1,data_type='INT',operation='EQUAL').outputs[0]
        p.at(4400,-5800)
        name=N('ListGetItem','实际 UV 名',names,0,socket_type='STRING').outputs[0]
        same=N('FunctionNodeCompare','匹配所选 UV',name,ins['外表面 UV'],data_type='STRING',operation='EQUAL').outputs[0]
        out_count=N('ListLength','确认原名层和 UVMap 均存在',uv_names(parts),data_type='STRING').outputs[0]
        dual=N('FunctionNodeCompare','排除缺层和属性冲突',out_count,2,data_type='INT',operation='EQUAL').outputs[0]
        p.at(4660,-5800)
        mirror=p.choose('BOOLEAN',single,False,L('AND',same,dual),'只同步单一原名层')
        projected=N('InputNamedAttribute','已有角点投射','UVMap',data_type='FLOAT_VECTOR').outputs[0]
        copied=p.attr(parts,'FLOAT2',name,projected,domain='CORNER')
        parts=p.choose('GEOMETRY',mirror,parts,copied,'保留 UVMap 并同步原名')
        p.at(4160,-680)
    if image_builder:
        p.at(5250,3300)
        warn=N('Warning','补算结果保护',L('NOT',ok),'交点补算后闭合、块数或体积检查未通过。已保留源网格。')
        checked=p.choose('GEOMETRY',warn.outputs[0],parts,source,'补算异常保留源')
        parts=p.choose('GEOMETRY',guard,parts,checked,'保留未开启时的原路径')
        p.at(4160,-680)
    result=p.choose('GEOMETRY',more,source,parts,'点数不足时保留源几何')
    p.at(4400)
    # For concave inputs, intersect two spatially packed meshes once, not per piece.
    def packed(index):
        x=M('MODULO',index,8,'列')
        y=M('MODULO',M('FLOOR',M('DIVIDE',index,8)),8,'行')
        z=M('FLOOR',M('DIVIDE',index,64),label='层')
        return V('SCALE',N('ShaderNodeCombineXYZ','打包坐标',x,y,z).outputs[0],1.5,'片间安全距离')
    p.at(3440,-2100)
    tags=N('InputNamedAttribute','读取单元编号','xl_piece_id',data_type='INT').outputs[0]
    displacement=packed(tags)
    p.at(3740,-2090)
    cells=N('SetPosition','分离切割单元',packed_parts,True,None,displacement).outputs[0]
    # Preserve face provenance through intersection, including non-planar bevel corners.
    cells=p.attr(cells,'BOOLEAN','xl_inner',True)
    shell_faces=p.attr(base,'BOOLEAN','xl_inner',False)
    base_inst=N('GeometryToInstance','动态源实例',shell_faces).outputs[0]
    copies=N('DuplicateElements','匹配点数',base_inst,True,size,domain='INSTANCE')
    p.at(4020,-2100)
    move=packed(copies.outputs['Duplicate Index'])
    p.at(4310,-2100)
    cloud=N('TranslateInstances','分离源实例',copies.outputs[0],True,move,False).outputs[0]
    shells=N('RealizeInstances','打包原几何',cloud).outputs[0]
    cut=N('MeshBoolean','凹面 · 整批一次求交',None,cells,operation='INTERSECT',solver='MANIFOLD')
    wire(g,shells,cut.inputs[1])
    p.at(4620,-2100)
    xyz=V('FLOOR',V('ADD',V('SCALE',pos,1/1.5),(.5,.5,.5)),label='解包坐标')
    piece=V('DOT_PRODUCT',xyz,(1.,8.,64.),'还原编号')
    inlocal=V('SUBTRACT',pos,V('SCALE',xyz,1.5),'恢复原位')
    p.at(4930,-2100)
    cr=p.attr(cut.outputs[0],'INT','xl_piece_id',piece)
    cr=N('SetPosition','复原各单元',cr,True,inlocal).outputs[0]
    cr=N('SetMaterial','凹面断面材质',cr,inner_mask,ins['断面材质']).outputs[0]
    p.at(5230,-2100)
    seed=N('SampleIndex','读取生成点',seeds,pos,tags,data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
    cr=p.attr(cr,'FLOAT_VECTOR','xl_seed',V('ADD',center,V('SCALE',seed,diag)))
    spread=V('SCALE',seed,M('ADD',1,ins['推开']))
    p.at(5530,-2100)
    offset=V('SCALE',V('SUBTRACT',pos,seed),ins['碎块缩放'])
    back=V('ADD',center,V('SCALE',V('ADD',offset,spread),diag),'还原局部大小')
    cr=N('SetPosition','按块分离',cr,True,back).outputs[0]
    p.at(5860,-2100)
    nfaces=N('AttributeDomainSize','原面数',base,component='MESH').outputs['Face Count']
    heavy=M('GREATER_THAN',M('MULTIPLY',nfaces,size),350000,'凹体工作量保护')
    faces=N('AttributeDomainSize','结果面数',cr,component='MESH').outputs['Face Count']
    empty=M('LESS_THAN',faces,4,'空结果保护')
    p.at(6200,-2100)
    cr=p.choose('GEOMETRY',empty,cr,source,'求交无效时保留原状')
    warn=N('Warning','凹面工作量提示',heavy,'曲面模型过密，请降低碎块数量或简化上游。已保留源网格。')
    cr=p.choose('GEOMETRY',warn.outputs[0],cr,source,'控制实时开销')
    p.at(6550)
    over=M('GREATER_THAN',M('MULTIPLY',nfaces,size),2000000,'限制高面数实时计算')
    limit=N('Warning','高密度提示',over,'网格过密，请先降低上游细分或碎块数量。保留原始几何。')
    result=p.choose('GEOMETRY',limit.outputs[0],result,source,'高密度保护')
    result=p.choose('GEOMETRY',good,cr,result,'按上游形状实时选择算法')
    p.at(6830)
    insufficient=N('Warning','点源提示',L('NOT',more),'有效点不足两个，请检查点源、图片亮度、UV 覆盖及采样精度。已显示上游几何。')
    result=p.choose('GEOMETRY',insufficient.outputs[0],result,source,'点数不足时保留源几何')
    invalid=N('Warning','网格提示',closed,'需要封闭网格。检测到开放边，已保留源几何。')
    result=p.choose('GEOMETRY',invalid.outputs[0],result,source,'开放网格保留源几何')
    if image_builder:
        p.at(7100,-2200)
        # Attach only to real surface fragments. Do not tag source returns,
        # replace an upstream key, or publish an averaged key for merged sites.
        name='xl_surface_key'
        existing=N('InputNamedAttribute','上游同名属性',name,data_type='FLOAT_VECTOR').outputs['Exists']
        ids=N('InputNamedAttribute','实际分片序号','xl_piece_id',data_type='INT').outputs
        reserved=statistic(src,'FACE',L('OR',existing,ids['Exists']),'Max','保留已有分片命名')
        emitted=statistic(result,'FACE',ids['Exists'],'Max','仅标记真实输出')
        p.at(7380,-2200)
        intact=N('FunctionNodeCompare','排除重合并点',point_count(mapped,'表面原始种子数'),
                 size,data_type='INT',operation='EQUAL').outputs[0]
        valid=L('AND',intact,L('AND',emitted,L('NOT',reserved)))
        mark=p.choose('BOOLEAN',surface,False,valid,'仅成功的图片表面破碎')
        p.at(7660,-2200)
        key=N('SampleIndex','分片对应的格与层',seeds,key_field,ids['Attribute'],
              data_type='FLOAT_VECTOR',domain='POINT').outputs[0]
        marked=p.attr(result,'FLOAT_VECTOR',name,key)
        result=p.choose('GEOMETRY',mark,result,marked,'按格着色，保留原选择编号')
        p.at(7950)
    N('NodeGroupOutput','几何节点实时输出',result)
    # Keep every operation directly editable in the generated .blend.
    for n in g.nodes:
        if n.label in ('ADD','SUBTRACT','MULTIPLY','DIVIDE','SQRT','LENGTH','NORMALIZE','DOT_PRODUCT','GREATER_THAN','LESS_THAN','ABSOLUTE','MINIMUM','MAXIMUM','FLOOR','NOT','AND'):
            n.label=''
    g.description='纯几何节点动态破碎。封闭网格，支持图片、外部点源与可动画的推开。切面属性 xl_inner，分片属性 xl_piece_id。'
    g.is_modifier=True
    # GN104 is the public shelf's compatibility key. Old groups stay intact.
    g['xl_volume_bisector_revision']='GN128'
    g['xl_volume_column_revision']='GN125'
    g['xl_volume_sparse_revision']='GN123'
    g['xl_volume_retry_revision']='GN124'
    g['xl_volume_corner_revision']='GN122'
    g['xl_sparse_corner_revision']='GN113'
    g['xl_live_fracture_revision']=REV
    g['xl_surface_sampling_revision']='GN105'
    g['xl_surface_depth_revision']='GN106'
    g['xl_surface_gray_revision']='GN107'
    g['xl_surface_seed_revision']='GN108'
    g['xl_surface_repair_revision']='GN108R'
    g['xl_surface_cdf_revision']='GN109'
    g['xl_surface_sparse_revision']='GN110'
    g['xl_surface_reserve_revision']='GN129'
    g['xl_surface_prefix_revision']='GN130'
    g['xl_surface_rank_revision']='GN131'
    g['xl_surface_stream_revision']='GN133'
    g['xl_surface_hull_revision']='GN136'
    g['xl_surface_pool_revision']='GN111'
    g['xl_surface_grid_revision']='GN112'
    return g

def build():
    from .gn_image_points import build_image_points
    old=bpy.data.node_groups.get(NAME)
    if old:
        if old.get('xl_live_fracture_revision')==REV and old.bl_idname=='GeometryNodeTree':
            return old
        raise RuntimeError('已存在同名的其他节点组，请先为其改名。原组未更改')
    g=bpy.data.node_groups.new(NAME,'GeometryNodeTree')
    try:
        return construct(g,build_image_points)
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

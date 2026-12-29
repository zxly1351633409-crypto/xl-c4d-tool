"""XL 3.5.135 creation-time extension. Never rewrite an existing stack or source graph."""
import bpy
import math

VERSION='scatter-xl19-id353'
TAG='xl_scatter_extension'
ROOTS=('顶点分布','边分布','面分布','随机分布','体积分布','完整系统')
TYPES={'B':'Bool','I':'Int','F':'Float','V':'Vector','G':'Geometry','S':'String','M':'Menu','O':'Object','R':'Rotation'}
Z=(0.,0.,1.)
def src(p):return p.links[0].from_socket
def socket(tree,key,kind,default=None,lo=None,hi=None,desc='',panel=None,out=False):
    io=tree.interface
    p=io.new_socket(name=key,in_out='OUTPUT' if out else 'INPUT',socket_type='NodeSocket'+TYPES[kind],parent=panel)
    if lo is not None:p.min_value=lo
    if hi is not None:p.max_value=hi
    if default is not None:p.default_value=default
    if desc:p.description=desc
    if not out and kind in 'BIFV' and panel is not None:p.force_non_field=True
    return p

class Graph:
    """Build new nodes in separate columns, outside the stock frames."""
    def __init__(self,t):
        self.t=t
        self.start=min([n.location.y for n in t.nodes if not n.parent]+[0])-1100
        self.all=[];self.x={}
    def new(self,key,label='',**attrs):
        n=self.t.nodes.new(key)
        for k,v in attrs.items():setattr(n,k,v)
        if label:n.label=label
        self.all.append(n)
        return n
    def layout(self):
        used=set(self.all)
        rows={}
        def depth(n):
            if n not in used:return -1
            if n not in self.x:
                self.x[n]=0
                self.x[n]=max((depth(l.from_node)+1 for p in n.inputs for l in p.links),default=0)
            return self.x[n]
        for n in self.all:
            d=depth(n);n.location=(-1300+265*d,self.start-rows.get(d,0))
            height=185+26*sum(p.enabled and not p.is_unavailable and not p.hide for p in list(n.inputs)+list(n.outputs))
            rows[d]=rows.get(d,0)+height
            n.width=195
    def put(self,p,v):
        if isinstance(v,bpy.types.NodeSocket):self.t.links.new(v,p)
        elif v is not None:p.default_value=v
    def wire(self,n,items):
        for k,v in items.items():
            if v is not None:self.put(n.inputs[k],v)
        return n
    def fn(self,typ,items,out=0,label='',**attrs):
        return self.wire(self.new(typ,label,**attrs),items).outputs[out]
    def math(self,op,a,b=None):
        return self.fn('ShaderNodeMath',{0:a,1:b},operation=op)
    def boolean(self,op,a,b=None):
        return self.fn('FunctionNodeBooleanMath',{0:a,1:b},operation=op)
    def sw(self,typ,s,a,b,label=''):
        return self.fn('GeometryNodeSwitch',{0:s,1:a,2:b},label=label,input_type=typ)
    def menu(self,name,items,typ='INT'):
        n=self.new('GeometryNodeMenuSwitch',name,data_type=typ)
        n.enum_items.clear()
        for key,v in items:n.enum_items.new(key)
        for i,(_,v) in enumerate(items):self.put(n.inputs[i+1],v)
        self.put(n.inputs[0],self.inputs[name])
        n.active_index=0
        self.t.interface.items_tree[name].default_value=items[0][0]
        return n.outputs[0]
    def attr(self,name,typ='FLOAT'):
        return self.fn('GeometryNodeInputNamedAttribute',{'Name':name},data_type=typ)
    def store(self,geo,name,value,typ,domain='POINT'):
        return self.fn('GeometryNodeStoreNamedAttribute',{'Geometry':geo,'Name':name,'Value':value},data_type=typ,domain=domain,label=name)
    def count(self,pts):
        return self.fn('GeometryNodeAttributeDomainSize',{0:pts},'Point Count',component='POINTCLOUD')
    def sub(self,tree,inp,label):
        return self.wire(self.new('GeometryNodeGroup',label,node_tree=tree),inp).outputs
    def start_io(self):
        self.inputs=self.new('NodeGroupInput','散布参数').outputs
        self.output=next(n for n in self.t.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        return self.inputs
    def group(self,key,spec,make):
        for t in bpy.data.node_groups:
            if t.get(TAG)==VERSION and t.get('xl_scatter_core')==key and not t.library:return t
        t=bpy.data.node_groups.new('XL_散布 · '+key,'GeometryNodeTree')
        for k,typ in spec:socket(t,k,typ[-1],out=typ.startswith('>'))
        c=Graph(t);c.new('NodeGroupOutput')
        make(c,c.start_io());c.layout()
        t['xl_scatter_core']=key;t[TAG]=VERSION
        return t
    def send(self,key,value):self.put(self.output.inputs[key],value)
    def replace(self,links,value):
        for to in links:self.put(to,value)

def density(c,p):
    area=c.fn('GeometryNodeInputMeshFaceArea',{})
    total=c.fn('GeometryNodeAttributeStatistic',{'Geometry':p['几何数据'],'Attribute':area},'Sum',data_type='FLOAT',domain='FACE')
    # Native random/Poisson proposals. Limit expected work irrespective of mesh area.
    count=c.math('MINIMUM',c.math('MAXIMUM',p['目标数量'],0),200000)
    budget=c.math('MINIMUM',c.math('ADD',c.math('MULTIPLY',count,p['采样倍率']),64),1200000)
    d=c.math('DIVIDE',budget,total)
    c.send('候选密度',c.sw('FLOAT',c.math('GREATER_THAN',count,0),0.,d))

def trim(c,p):
    n=c.count(p['点'])
    target=c.math('MINIMUM',c.math('MAXIMUM',p['目标数量'],0),200000)
    rand=c.fn('FunctionNodeRandomValue',{'Seed':p['种子']},'Value',data_type='FLOAT')
    ordered=c.fn('GeometryNodeSortElements',{'Geometry':p['点'],'Sort Weight':rand},domain='POINT',label='避免按面顺序截断')
    over=c.math('GREATER_THAN',n,target)
    cut=c.fn('FunctionNodeCompare',{'A':c.fn('GeometryNodeInputIndex',{}),'B':target},data_type='INT',operation='GREATER_EQUAL')
    kept=c.fn('GeometryNodeDeleteGeometry',{'Geometry':ordered,'Selection':cut},domain='POINT')
    c.send('点',c.sw('GEOMETRY',c.boolean('AND',p['按数量'],over),p['点'],kept,'间距与有效区域优先'))

def rotation(c,p):
    # Align from the specified up direction towards the surface by a fraction of the angle.
    size=c.fn('ShaderNodeVectorMath',{0:p['向上']},'Value',operation='LENGTH')
    up=c.sw('VECTOR',c.math('GREATER_THAN',size,1e-7),Z,p['向上'])
    start=c.fn('FunctionNodeAlignRotationToVector',{'Vector':up,'Factor':1.},axis='Z')
    base=c.fn('FunctionNodeAlignRotationToVector',{'Rotation':start,'Vector':p['法线'],'Factor':p['强度']},axis='Z')
    c.send('旋转',base)
    fix=c.fn('FunctionNodeAlignRotationToVector',{'Vector':p['模型轴'],'Factor':1.},axis='Z')
    c.send('轴修正',c.fn('FunctionNodeInvertRotation',{0:fix}))

def setup(g,kind):
    full=kind=='完整系统';surface=full or kind=='随机分布';volume=kind=='体积分布'
    def panel(name,fold=True):return g.t.interface.new_panel(name=name,default_closed=fold)
    def add(k,t,d=None,lo=None,hi=None,note=''):
        return socket(g.t,k,t,d,lo,hi,note,box)
    if surface:
        box=panel('表面分布',False)
        add('按数量','B',False,note='按有效区域生成目标数量。关闭时沿用密度和原数量上限。')
        add('目标数量','I',100,0,200000,'间距与遮罩优先，实际点数在减量与相机剔除之前统计。')
        add('采样倍率','I',8,2,64,'遮罩很小时调高。候选点预算上限约 120 万。')
        add('启用法线阈值','B',False,note='按载体局部 +Z 与表面法线的夹角筛选，与朝向基准独立。外部点位绕过筛选。')
        add('法线最小角','F',0.,0.,math.pi,'0° 朝上，90° 侧面，180° 朝下。下限大于上限时不生成点。').subtype='ANGLE'
        add('法线最大角','F',math.pi,0.,math.pi,'包含边界。与已有遮罩取交集。').subtype='ANGLE'
        add('阈值后补足','B',False,note='默认先生成目标数量，再剔除超出角度的点。开启时在允许区域内尝试补足，最小间距优先。')
        socket(g.t,'有效点数','I',desc='剔除、负载和预览减量之前的点数',out=True)
    if not volume:
        box=panel('朝向与模型轴')
        add('朝向基准','M',note='沿用时使用原对齐法线开关；其余模式由法线强度控制。')
        add('自定义向上','V',Z,note='载体局部坐标，零向量回退到局部 Z。')
        add('模型朝上轴','M')
        add('法线强度','F',0.,0.,1.,'0 保持基准方向，1 完全贴合法线。').subtype='FACTOR'
    box=panel('独立随机变换')
    add('独立种子','B',False,note='开启后分别控制原随机缩放和随机旋转。模型使用原集合种子。')
    add('缩放种子','I',11,0,2147483647);add('旋转种子','I',19,0,2147483647)
    add('随机倾斜','F',0.,0.,math.pi/2,'在两个局部水平轴上施加有限随机倾斜。').subtype='ANGLE'
    if full:
        box=panel('遮罩与域影响')
        add('权重来源','M',note='复用原顶点组或纹理配置。阈值开关独立控制硬裁剪。')
        add('域属性名','S','ScatterMask',note='填写上游 XL 域写入的浮点属性名称。')
        add('权重影响密度','B',False,note='按权重抽样，0 排除，1 保留。开启按数量时优先补足。')
        for k,d,lo,hi in [('缩放',1.,0.,100.),('高度',0.,-10000.,10000.),('转角',0.,-2*math.pi,2*math.pi),('法线',1.,0.,1.)]:
            for end in ['黑端','白端']:
                v=add(end+k,'F',d,lo,hi)
                if k=='转角':v.subtype='ANGLE'
        box=panel('外部与冻结点位')
        add('使用外部点位','B',False,note='读取本地空间点位，跳过表面采样和分布遮罩。')
        add('使用点位变换','B',True,note='CSV 使用文件旋转与缩放。冻结分布关闭此项，可继续调整实例。')
        add('点位物体','O',note='由矩阵 CSV 或冻结生成的点网格。')
    return g.start_io()

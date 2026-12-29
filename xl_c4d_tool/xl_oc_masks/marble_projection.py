"""Optional native-node wiring for XL Marble. No material or object migration."""
import bpy
from .animated_inputs import has_animation
from . import marble_rest, marble_pair, marble_order, marble_gray, marble_color

ORDERS = [(order, order, '按 OC 的 '+order+' 顺序旋转') for order in ('YXZ','XYZ','XZY','YZX','ZXY','ZYX')]
PAIRS = [('YXZ_YXZ','YXZ → YXZ','默认顺序'),('ZYX_YZX','ZYX → YZX','先投影，再纹理'),('YZX_XYZ','YZX → XYZ','先投影，再纹理')]


def available(tree, node):
    if not node or not tree or not node.node_tree:
        return False
    xyz=node.inputs.get('坐标')
    enable=node.inputs.get('使用外接坐标')
    if not xyz or not enable or xyz.is_linked or enable.is_linked:
        return False
    return not has_animation(tree,{s.path_from_id('default_value') for s in (xyz,enable)})


def source_socket(ctx, tree, space):
    world=space in {'WORLD','REST_WORLD'}
    if not space.startswith('REST'):
        return 2 if world else 0
    mat=next((m for m in bpy.data.materials if m.node_tree==tree),None)
    if not mat:
        raise ValueError('静止投影需在材质顶层接入，不能推断嵌套组的使用者')
    users=[o for o in bpy.data.objects if any(s.material==mat for s in o.material_slots)]
    if not users or any(ctx.view_layer.objects.get(o.name)!=o for o in users):
        raise ValueError('请确认材质使用者均在当前视图层中，再接入静止位置')
    try:
        pin=marble_rest.source_index(users,ctx.evaluated_depsgraph_get(),True,world)
    except (ValueError,RuntimeError,ReferenceError):
        raise ValueError('共享材质需要所有网格都有有效的 rest_position 点向量') from None
    if pin not in (1,3):
        raise ValueError('缺少 rest_position，请先启用静止位置属性或选用当前位置')
    return pin


class XL_OT_marble_projection(bpy.types.Operator):
    bl_idname='node.xl_marble_projection'
    bl_label='大理石投影'
    bl_description='接入可编辑的坐标和变换组。已有动画、驱动及接线会保留'
    bl_options={'REGISTER','UNDO'}
    mode:bpy.props.EnumProperty(name='操作',items=[
        ('SINGLE','单段变换','设置旋转顺序，接入大理石坐标'),
        ('PAIR','投影与纹理双变换','依次应用两段逆变换'),
        ('GRAY','添加灰度缩放保护','独立放置，手动连接反相后的灰度及缩放向量'),
        ('COLOR','添加颜色缩放保护','独立放置，手动连接最终漫反射颜色及缩放向量')])
    space:bpy.props.EnumProperty(name='坐标源',items=[
        ('OBJECT','物体','当前位置'),('WORLD','世界','将当前位置转换为 OC 世界轴向'),
        ('REST_OBJECT','静止物体','需要 rest_position 点向量'),('REST_WORLD','静止世界','需要 rest_position 点向量')])
    order:bpy.props.EnumProperty(name='旋转顺序',items=ORDERS)
    pair:bpy.props.EnumProperty(name='投影 → 纹理',items=PAIRS)

    def invoke(self,ctx,event):
        from .quick_tools import active
        t,n=active(ctx)
        if not n:return {'CANCELLED'}
        self.target=(t.as_pointer(),n.as_pointer())
        return ctx.window_manager.invoke_props_dialog(self,width=330)

    def draw(self,ctx):
        lay=self.layout
        lay.prop(self,'mode')
        if self.mode in {'GRAY','COLOR'}:
            lay.label(text='独立放置，保留原有连线',icon='INFO')
            lay.label(text='连接最终值和对应的缩放向量')
        else:
            lay.prop(self,'space')
            lay.prop(self,'order' if self.mode=='SINGLE' else 'pair')
            if self.space.startswith('REST'):
                lay.label(text='所有材质使用者均需静止位置属性',icon='INFO')
            lay.label(text='仅接入空闲且无动画的坐标输入')

    def execute(self,ctx):
        from .quick_tools import active,index,remember,restore,origin,choose
        from . import asset
        t,n=active(ctx)
        if index(n) not in (7,17) or t.bl_idname!='ShaderNodeTree' or not t.is_editable:
            return {'CANCELLED'}
        if getattr(self,'target',None) not in (None,(t.as_pointer(),n.as_pointer())):
            self.report({'WARNING'},'节点选择已变化，请重新选择')
            return {'CANCELLED'}
        attach=self.mode in {'PAIR','SINGLE'}
        if attach and not available(t,n):
            self.report({'WARNING'},'坐标已有连接、动画或驱动，保留原设置')
            return {'CANCELLED'}
        saved=remember(t)
        enable=n.inputs.get('使用外接坐标')
        prior=enable.default_value if attach else None
        x,y=origin(n)
        def group(g,dx,dy):
            if g==t or g.contains_tree(t):
                raise ValueError('无法在组内接入自身')
            new=t.nodes.new('ShaderNodeGroup')
            new.node_tree=g
            new.width=245
            new.location=x+dx,y+dy
            return new
        try:
            if attach:
                pin=source_socket(ctx,t,self.space)
                source=group(marble_rest.build()[0],-605,0)
                if self.mode=='PAIR':
                    mapping=marble_pair.build(*self.pair.split('_'))[0]
                else:
                    mapping=asset(19)[0] if self.order=='YXZ' else marble_order.build(self.order)[0]
                tr=group(mapping,-305,0)
                if len(source.outputs)!=4 or len(tr.inputs)!=(7 if self.mode=='PAIR' else 4) or not tr.outputs:
                    raise ValueError('同名投影组接口已变化，已保留原接线')
                a=t.links.new(source.outputs[pin],tr.inputs[0])
                b=t.links.new(tr.outputs[0],n.inputs['坐标'])
                if not a.is_valid or not b.is_valid:
                    raise ValueError('投影组接线无效')
                enable.default_value=True
                choose(t,tr)
            else:
                g=(marble_gray if self.mode=='GRAY' else marble_color).build()[0]
                guard=group(g,325,-230)
                choose(t,guard)
        except Exception as err:
            if attach and enable.default_value!=prior:enable.default_value=prior
            restore(t,*saved)
            self.report({'WARNING'},str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


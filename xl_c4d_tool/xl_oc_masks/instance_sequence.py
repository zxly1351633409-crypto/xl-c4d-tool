"""Optional paired nodes for two levels of nested instances. Never auto-rewire."""
import bpy

SEQUENCE = 'xl_instance_sequence'


def sequence_group(name):
    g = bpy.data.node_groups.new('XL_两层实例顺序', 'GeometryNodeTree')
    try:
        for direction in ('INPUT','OUTPUT'):
            g.interface.new_socket(name='几何数据',in_out=direction,socket_type='NodeSocketGeometry')
        def add(kind,x,y):
            node=g.nodes.new(kind)
            node.location=(x,y)
            node.width=185
            return node
        start=add('NodeGroupInput',-540,0)
        real=add('GeometryNodeRealizeInstances',-290,0)
        real.inputs['Realize All'].default_value=False
        real.inputs['Depth'].default_value=1
        real.label='仅展开外层'
        seq=add('GeometryNodeStoreNamedAttribute',0,0)
        seq.domain='INSTANCE'
        seq.data_type='INT'
        seq.inputs['Name'].default_value=name
        ref=add('GeometryNodeInputInstanceReference',-540,-270)
        idx=add('GeometryNodeAccumulateField',-290,-270)
        idx.data_type='INT'
        idx.domain='INSTANCE'
        idx.inputs['Value'].default_value=1
        idx.label='每种实例引用单独计数'
        g.links.new(ref.outputs[0],idx.inputs['Group ID'])
        end=add('NodeGroupOutput',280,0)
        g.links.new(start.outputs[0],real.inputs[0])
        g.links.new(real.outputs[0],seq.inputs[0])
        g.links.new(idx.outputs['Trailing'],seq.inputs['Value'])
        g.links.new(seq.outputs[0],end.inputs[0])
        g['xl_two_level_sequence']=1
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise


def coordinate_group(base,name):
    if not base or base.bl_idname!='ShaderNodeTree' or base.get('xl_oc_revision')!='xl-instance-1':
        raise ValueError('请选择 XL 实例图像坐标组')
    names={s.name for s in base.interface.items_tree if s.item_type=='SOCKET'}
    if not {'图像宽度','图像高度','坐标'}<=names:
        raise ValueError('实例坐标接口不匹配')
    g=base.copy()
    try:
        reads=[n for n in g.nodes if n.type=='ATTRIBUTE' and n.attribute_name=='xl_instance_id' and n.attribute_type=='INSTANCER']
        if len(reads)!=1:
            raise ValueError('缺少唯一实例编号读取节点')
        reads[0].attribute_name=name
        g.name='XL_OC_两层实例顺序坐标'
        g.use_fake_user=False
        g['xl_two_level_sequence']=1
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise


def _source(ctx):
    from . import tree
    t=tree(ctx)
    n=t.nodes.active if t else None
    if not n or not n.select or n.type!='GROUP' or not n.node_tree:
        return None
    if n.node_tree.get('xl_oc_revision')!='xl-instance-1' or n.node_tree.get('xl_two_level_sequence'):
        return None
    return n if n.inputs.get('图像宽度') and n.inputs.get('图像高度') and n.outputs.get('坐标') else None


def append_pair(src,geo):
    import uuid
    if not geo or geo.bl_idname!='GeometryNodeTree' or not geo.is_editable or geo.library:
        raise ValueError('请指定本地可编辑的几何节点树')
    if geo.users>1:
        raise ValueError('几何节点树有多处使用，请先建立单用户副本')
    if not src or not src.id_data.is_editable or any(s.is_linked for s in src.inputs):
        raise ValueError('仅支持未接入动态参数的原实例图像坐标')
    from .animated_inputs import has_animation
    if has_animation(src.id_data, {s.path_from_id('default_value') for s in src.inputs if hasattr(s,'default_value')}):
        raise ValueError('坐标输入带有动画或驱动，已保留原节点')
    name=SEQUENCE+'_'+uuid.uuid4().hex
    from .animation_copy import isolate_actions, discard_unused
    groups=[]
    created=[]
    placed=[]
    states=[(tree,tree.nodes.active,[x for x in tree.nodes if x.select]) for tree in (geo,src.id_data)]
    try:
        groups.append(sequence_group(name))
        groups.append(coordinate_group(src.node_tree,name))
        isolate_actions(src.node_tree, groups[-1], created)
        for i,(tree,active,_) in enumerate(states):
            n=tree.nodes.new(('GeometryNodeGroup','ShaderNodeGroup')[i])
            placed.append(n)
            n.node_tree=groups[i]
            n.width=255
            n.label=('两层实例 · 展开外层','顺序贴图 · 接纹理矢量')[i]+' · '+name[-6:]
            n.location=(max((o.location.x+o.width for o in tree.nodes if o!=n and not o.parent),default=0)+100,0)
            if i:
                for socket,original in zip(n.inputs,src.inputs):
                    if hasattr(socket,'default_value'):
                        socket.default_value=original.default_value
        return tuple(placed)
    except Exception:
        for n in reversed(placed):
            n.id_data.nodes.remove(n)
        for g in reversed(groups):
            if not g.users:
                bpy.data.node_groups.remove(g)
        discard_unused(created)
        raise
    finally:
        for tree,active,selected in states:
            for node in tree.nodes:
                node.select=node in selected
            tree.nodes.active=active


class XL_OT_instance_sequence(bpy.types.Operator):
    bl_idname='node.xl_instance_sequence_pair'
    bl_label='追加两层实例顺序节点'
    bl_description='向指定几何树与当前材质各加一个未连接节点。仅用于两层嵌套，接入单层可能变为网格'
    bl_options={'UNDO'}
    geometry_name:bpy.props.StringProperty(name='几何节点树',options={'SKIP_SAVE'})
    source_token:bpy.props.StringProperty(options={'SKIP_SAVE','HIDDEN'})

    @classmethod
    def poll(cls,ctx):
        return _source(ctx) is not None

    def invoke(self,ctx,event):
        self.source_token=str(_source(ctx).as_pointer())
        self.geometry_name=''
        return ctx.window_manager.invoke_props_dialog(self,width=400)

    def draw(self,ctx):
        self.layout.prop_search(self,'geometry_name',bpy.data,'node_groups')
        self.layout.label(text='仅用于两层嵌套。接入单层可能变为网格。',icon='ERROR')
        self.layout.label(text='按当前顺序编号，重排后颜色可变。原接线保留。')
        self.layout.label(text='手动连接几何输出前的节点及纹理矢量输入。')

    def execute(self,ctx):
        source=_source(ctx)
        choices=[g for g in bpy.data.node_groups if g.name==self.geometry_name]
        if not source or (self.source_token and self.source_token!=str(source.as_pointer())) or len(choices)!=1:
            self.report({'WARNING'},'请确认原坐标节点与唯一目标几何树')
            return {'CANCELLED'}
        try:
            pair=append_pair(source,choices[0])
        except Exception as error:
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        self.report({'INFO'},'已追加未接线节点，配对标记 '+pair[0].label[-6:])
        return {'FINISHED'}


def draw_sequence(layout,ctx):
    if _source(ctx):
        layout.operator('node.xl_instance_sequence_pair',icon='NODETREE')

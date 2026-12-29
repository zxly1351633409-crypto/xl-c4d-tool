"""Isolated UI candidate for shader78. Blender runtime validation pending."""
import bpy
try:
    from . import shader78 as sampler
except ImportError:
    import shader78 as sampler

class XL78_Source(bpy.types.PropertyGroup):
    image: bpy.props.PointerProperty(name='图像', type=bpy.types.Image)
    count: bpy.props.IntProperty(name='点数', default=8, min=1, max=10000)
    seed: bpy.props.IntProperty(name='种子', default=0)
    mode: bpy.props.EnumProperty(name='分布', items=[('SURFACE','表面',''),('VOLUME','体积','')])
    count_mode: bpy.props.EnumProperty(name='表面点数',items=[('TOTAL','总数（兼容）',''),('PER_TILE','每 UV tile','')],default='TOTAL')
    grid_sampling: bpy.props.BoolProperty(name='灰度格点（实验）',description='按灰度加权选取不同格点，表面每 UV 区块计数，体积按局部包围盒总数。非 C4D 同种子复刻',default=False)
    grid_rule: bpy.props.EnumProperty(name='格点规则', items=[
        ('LEGACY','XL95 兼容','体积按最长轴设定精度，表面按每个已占用 UV 区块独立采样'),
        ('AXIS_BASE','分轴体积 / 基础 UV','参考 2023 位图实测。体积各轴独立等分，表面只投射基础 UV 区间。随机序列由 XL 生成')],
        default='LEGACY')
    precision: bpy.props.IntProperty(name='采样精度',description='勾选格点后控制网格密度，关闭时控制候选次数上限',default=64,min=1,max=150)
    depth: bpy.props.FloatProperty(name='表面采样深度',default=0.,min=0.,subtype='DISTANCE')
    projection: bpy.props.EnumProperty(name='体积投影',items=[('LEGACY','最近表面 UV（79兼容）',''),('BOUNDS_XY','包围盒 XY 沿局部 Z','')],default='LEGACY')
    offset_u: bpy.props.FloatProperty(name='U 位置',default=0.)
    offset_v: bpy.props.FloatProperty(name='V 位置',default=0.)
    length_u: bpy.props.FloatProperty(name='U 长度',default=1.)
    length_v: bpy.props.FloatProperty(name='V 长度',default=1.)
    tile: bpy.props.BoolProperty(name='平铺',default=True)
    channel: bpy.props.EnumProperty(name='通道', items=[('LUMINANCE','亮度',''),('R','红',''),('G','绿',''),('B','蓝',''),('A','透明度','')])
    invert: bpy.props.BoolProperty(name='反相',default=False)

class XL78_Settings(bpy.types.PropertyGroup):
    enabled: bpy.props.BoolProperty(default=False)
    source: bpy.props.PointerProperty(name='被破碎对象',type=bpy.types.Object)
    entries: bpy.props.CollectionProperty(type=XL78_Source)

def settings(context):
    obj=context.object
    return obj.xl78_shader_sources if obj and obj.type=='MESH' and obj.xl78_shader_sources.enabled else None

class XL78_Create(bpy.types.Operator):
    bl_idname='object.xl78_create_shader_source'
    bl_label='创建图像点源'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return bool(context.object and context.object.type=='MESH' and not context.object.xl78_shader_sources.enabled)
    def execute(self,context):
        source=context.object
        mesh=bpy.data.meshes.new('XL 图像点源')
        obj=None
        try:
            obj=bpy.data.objects.new('XL 图像点源',mesh)
            context.collection.objects.link(obj)
            obj.matrix_world=source.matrix_world.copy()
            cfg=obj.xl78_shader_sources
            cfg.enabled=True
            cfg.source=source
            cfg.entries.add()
            for selected in context.selected_objects:
                selected.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active=obj
            return {'FINISHED'}
        except Exception as exc:
            if obj: bpy.data.objects.remove(obj,do_unlink=True)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}

class XL78_Edit(bpy.types.Operator):
    bl_idname='object.xl78_edit_shader_sources'
    bl_label='编辑图像点源'
    bl_options={'REGISTER','UNDO'}
    action: bpy.props.EnumProperty(items=[('ADD','添加',''),('REMOVE','删除','')])
    index: bpy.props.IntProperty(default=0)
    @classmethod
    def poll(cls,context):return settings(context) is not None
    def execute(self,context):
        cfg=settings(context)
        if self.action=='ADD':
            cfg.entries.add()
        elif len(cfg.entries)>1 and 0<=self.index<len(cfg.entries):
            cfg.entries.remove(self.index)
        else:
            self.report({'ERROR'},'至少保留一个图像点源')
            return {'CANCELLED'}
        return {'FINISHED'}

class XL78_Generate(bpy.types.Operator):
    bl_idname='object.xl78_generate_shader_sources'
    bl_label='生成或更新图像点源'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return settings(context) is not None
    def execute(self,context):
        obj=context.object
        cfg=settings(context)
        source=cfg.source
        if not obj.is_editable or obj.data.users!=1 or len(obj.users_scene)!=1:
            self.report({'ERROR'},'点源不可写或被共享，请先独立对象与网格')
            return {'CANCELLED'}
        if not source or source.type!='MESH' or source==obj:
            self.report({'ERROR'},'请选择有效的被破碎网格')
            return {'CANCELLED'}
        try:
            specs=[]
            for c in cfg.entries:
                if not c.image:raise ValueError('请选择每个点源的图像')
                specs.append(dict(image=c.image,count=c.count,seed=c.seed,mode=c.mode,channel=c.channel,invert=c.invert,projection=c.projection,count_mode=c.count_mode,depth=c.depth,grid_sampling=c.grid_sampling,grid_rule=c.grid_rule,precision=c.precision,offset_u=c.offset_u,offset_v=c.offset_v,length_u=c.length_u,length_v=c.length_v,tile=c.tile))
            points=sampler.generate(source,specs)
            mesh=bpy.data.meshes.new('XL 图像点源数据')
            try:
                mesh.from_pydata(points,[],[])
                mesh.update()
                old=obj.data
                old_matrix=obj.matrix_world.copy()
                try:
                    obj.matrix_world=source.matrix_world.copy()
                    obj.data=mesh
                    if any(s['grid_sampling'] and (len(points)>80 or s['grid_rule']=='AXIS_BASE') for s in specs):
                        # Preserve lattice symmetries before float32 vertex storage.
                        # The engine revalidates every component after manual edits.
                        from ..voronoi_mesh import preserve_seed_precision
                        preserve_seed_precision(obj,[tuple(map(float,p)) for p in points])
                    elif 'xl_seed_local64' in obj:
                        del obj['xl_seed_local64']
                except Exception:
                    obj.data=old
                    obj.matrix_world=old_matrix
                    raise
            except Exception:
                if mesh.users==0:bpy.data.meshes.remove(mesh)
                raise
            if old.users==0:bpy.data.meshes.remove(old)
            self.report({'INFO'},f'已生成 {len(points)} 个点')
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}

class XL78_Panel(bpy.types.Panel):
    bl_label='图像破碎点源'
    bl_idname='VIEW3D_PT_xl78_shader_sources'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='XL 破碎'
    @classmethod
    def poll(cls,context):return bool(context.object and context.object.type=='MESH')
    def draw(self,context):
        layout=self.layout
        cfg=settings(context)
        if cfg is None:
            layout.operator('object.xl78_create_shader_source')
            return
        layout.prop(cfg,'source')
        for i,entry in enumerate(cfg.entries):
            box=layout.box()
            row=box.row()
            row.label(text=f'图像点源 {i+1}')
            op=row.operator('object.xl78_edit_shader_sources',text='',icon='X')
            op.action='REMOVE';op.index=i
            box.prop(entry,'image')
            row=box.row(align=True);row.prop(entry,'count');row.prop(entry,'seed')
            box.prop(entry,'grid_sampling')
            box.prop(entry,'precision')
            box.prop(entry,'mode')
            if entry.grid_sampling:
                box.prop(entry,'grid_rule')
                normalized=entry.grid_rule=='AXIS_BASE'
                box.label(text='2–500 点 · 种子须非负')
                if entry.mode=='VOLUME':
                    box.label(text='包围盒总数 · 局部 XY 沿 Z')
                    if normalized:
                        box.label(text='X / Y / Z 各按精度等分')
                        box.label(text='薄层近点可能合并，留意合并距离')
                    box.label(text='体外点可能不成片')
                else:
                    if normalized:
                        box.label(text='取样一次，投到基础 UV 0–1')
                        box.label(text='重叠可增点，空白可减点')
                        box.label(text='UV 每轴格数约为精度 × 10')
                    else:box.label(text='每 UV 区块计数 · 合计 ≤ 500')
                    box.prop(entry,'depth')
            elif entry.mode=='VOLUME':box.prop(entry,'projection')
            else:
                box.prop(entry,'count_mode')
                box.prop(entry,'depth')
            row=box.row(align=True);row.prop(entry,'offset_u');row.prop(entry,'offset_v')
            row=box.row(align=True);row.prop(entry,'length_u');row.prop(entry,'length_v')
            box.prop(entry,'tile')
            row=box.row(align=True);row.prop(entry,'channel');row.prop(entry,'invert')
        op=layout.operator('object.xl78_edit_shader_sources',text='添加图像点源',icon='ADD')
        op.action='ADD'
        layout.operator('object.xl78_generate_shader_sources',icon='FILE_REFRESH')
        layout.label(text='外部点源 ≤ 500 · 碎片数可能更少',icon='INFO')
        layout.label(text='超过 32 点仅限支持快裁的凸体')
        layout.label(text='需单 UV、无修改器')
        layout.label(text='81–500 点限低面凸体 · 见静态切割')

CLASSES=(XL78_Source,XL78_Settings,XL78_Create,XL78_Edit,XL78_Generate,XL78_Panel)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.Object.xl78_shader_sources=bpy.props.PointerProperty(type=XL78_Settings)
def unregister():
    del bpy.types.Object.xl78_shader_sources
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)


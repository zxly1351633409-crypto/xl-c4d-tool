"""Local CSV and freeze operations for the existing XL full scatter. No load handlers."""
import bpy,csv,math
from pathlib import Path
from mathutils import Matrix
from bpy.props import StringProperty
from .utils.modifier_inputs import set_modifier_input,get_modifier_input,field_driven
from .scatter_upgrade import TAG,VERSION

COLUMNS=tuple(f'm{r}{c}' for r in range(4) for c in range(4))
BINDINGS=('点位物体','使用点位变换','使用外部点位')

ID='xl_instance_id'
RGBA=('r','g','b','a')
MAX_ID=16777215

def read_matrices(path):
    return [v[:3] for v in _records(path)]

def _records(path,legacy=False):
    """Explicit XL CSV v1: local space, row-major affine 4x4, translation in last column."""
    rows=[];seen=set()
    with open(path,newline='',encoding='utf-8-sig') as f:
        reader=csv.DictReader(f,strict=True)
        names=reader.fieldnames or []
        extra=set(names)-set(COLUMNS)
        if (len(names)!=len(set(names)) or not set(COLUMNS)<=set(names)
            or extra not in (set(),{ID},set(RGBA),{ID,*RGBA})):
            raise ValueError('需要 m00 … m33，可选 xl_instance_id 和完整 r,g,b,a')
        if legacy and extra:raise ValueError('旧散布组只支持 16 列矩阵，请新建增强组')
        for row in reader:
            if len(rows)>=200000:raise ValueError('文件超过 200000 条点位上限')
            try:
                if None in row or None in row.values():raise ValueError('列数错误')
                ident=None
                if ID in extra:
                    token=row[ID].strip()
                    if not token.isascii() or not token.isdecimal() or int(token)>MAX_ID:
                        raise ValueError('编号范围 0 至 16777215，仅接受十进制整数')
                    ident=int(token)
                    if ident in seen:raise ValueError('重复编号')
                    seen.add(ident)
                color=None
                if 'r' in extra:
                    raw=[row[k].strip() for k in RGBA]
                    if any(raw):
                        if not all(raw):raise ValueError('颜色四列须全部填写或全部留空')
                        color=tuple(float(v) for v in raw)
                        if not all(math.isfinite(v) and 0<=v<=1 for v in color):
                            raise ValueError('线性 RGBA 每通道须在 0 至 1')
                a=[float(row[c]) for c in COLUMNS]
                if not all(math.isfinite(x) and abs(x)<1e12 for x in a):raise ValueError('存在无效值或超范围值')
                if any(abs(x-y)>1e-7 for x,y in zip(a[12:],(0,0,0,1))):raise ValueError('末行应为 0,0,0,1')
                m=Matrix([a[i:i+4] for i in range(0,16,4)])
                loc,rot,scale=m.decompose()
                if min(abs(x) for x in scale)<1e-8:raise ValueError('退化缩放')
                back=Matrix.LocRotScale(loc,rot,scale)
                if max(abs(m[r][c]-back[r][c])/max(1.,abs(scale[c])) for r in range(3) for c in range(3))>1e-5:
                    raise ValueError('矩阵含剪切，无法还原为旋转与缩放')
                rows.append((tuple(loc),tuple(rot.to_euler()),tuple(scale),ident,color))
            except (ValueError,TypeError,OverflowError) as exc:
                raise ValueError(f'第 {reader.line_num} 行无法读取 · {exc}') from exc
    if not rows:raise ValueError('CSV 没有有效点位')
    return rows

def csv_mesh(path,legacy=False):
    records=_records(path,legacy)
    mesh=bpy.data.meshes.new('XL · '+Path(path).stem)
    try:
        mesh.from_pydata([v[0] for v in records],[],[])
        for i,key in [(1,'xl_rotation'),(2,'xl_scale')]:
            attr=mesh.attributes.new(key,'FLOAT_VECTOR','POINT')
            attr.data.foreach_set('vector',[x for item in records for x in item[i]])
        if not legacy:
            if records[0][3] is not None:
                mesh.attributes.new(ID,'INT','POINT').data.foreach_set('value',[v[3] for v in records])
            mesh.attributes.new('xl_instance_color','FLOAT_COLOR','POINT').data.foreach_set(
                'color',[x for v in records for x in (v[4] or (0.,0.,0.,0.))])
            mesh.attributes.new('xl_instance_color_valid','FLOAT','POINT').data.foreach_set(
                'value',[float(v[4] is not None) for v in records])
        mesh.update()
        return mesh
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise

def target(ctx,modname,tree,node):
    if modname:
        owner=ctx.active_object
        slot=owner.modifiers.get(modname) if owner else None
        group=getattr(slot,'node_group',None)
    else:
        owner=bpy.data.node_groups.get(tree)
        slot=owner.nodes.get(node) if owner else None
        group=getattr(slot,'node_tree',None)
    if not group or not owner.is_editable or group.get(TAG) not in (VERSION,'scatter-xl19-v1') or group.get('xl_scatter_base')!='XL_散布_完整系统':
        raise ValueError('请重新选择可编辑的 XL 完整散布')
    def io(key,v=...):
        if modname:
            ident=group.interface.items_tree[key].identifier
            if field_driven(slot,ident):raise ValueError('点位输入已由属性控制')
            return get_modifier_input(slot,ident) if v is ... else set_modifier_input(slot,ident,v)
        p=slot.inputs[key]
        if p.is_linked:raise ValueError('点位输入已连接，请先处理原连线')
        if v is ...:return p.default_value
        p.default_value=v
    return owner,slot,group,io

def freeze_mesh(ctx,owner,slot,group):
    """Tap the pre-culling point stream on temporary data, preserving the authored graph."""
    tmp=ctx.active_object
    direct=isinstance(slot,bpy.types.NodesModifier)
    if not tmp:raise ValueError('请激活散布所在物体')
    if direct:modname=slot.name
    else:
        roots=[m for m in tmp.modifiers if m.type=='NODES' and m.node_group==owner]
        if len(roots)!=1:raise ValueError('冻结需要选中唯一顶层几何节点修改器中的散布节点')
        modname=roots[0].name
    clone=tmp.copy()
    groups=[]
    try:
        ctx.scene.collection.objects.link(clone)
        clone.hide_render=True
        mod=clone.modifiers[modname]
        for later in list(clone.modifiers)[list(clone.modifiers).index(mod)+1:]:
            later.show_viewport=False
        mod.show_viewport=True
        tap=group.copy();groups.append(tap)
        output=next(n for n in tap.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
        stream=next(n for n in tap.nodes if n.get('xl_points_tap'))
        convert=tap.nodes.new('GeometryNodePointsToVertices')
        tap.links.new(stream.outputs[0],convert.inputs['Points'])
        tap.links.new(convert.outputs[0],output.inputs['几何数据'])
        if direct:mod.node_group=tap
        else:
            wrapper=owner.copy();groups.insert(0,wrapper)
            node=wrapper.nodes[slot.name];node.node_tree=tap
            end=next(n for n in wrapper.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
            wrapper.links.new(node.outputs['几何数据'],next(p for p in end.inputs if p.type=='GEOMETRY'))
            mod.node_group=wrapper
        clone.update_tag()
        ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get()
        obj=clone.evaluated_get(deps)
        if not obj.data or not hasattr(obj.data,'vertices') or not len(obj.data.vertices):
            raise ValueError('没有可冻结的点位')
        if len(obj.data.vertices)>200000:raise ValueError('冻结点数上限为 200000')
        mesh=bpy.data.meshes.new_from_object(obj,preserve_all_data_layers=True,depsgraph=deps)
        mesh.name='XL · 冻结分布'
        return mesh
    finally:
        bpy.data.objects.remove(clone,do_unlink=True)
        for t in groups:
            if not t.users or t.users==int(t.use_fake_user):bpy.data.node_groups.remove(t)

def _point_digest(mesh):
    from array import array
    from hashlib import sha256
    if mesh.library or mesh.override_library or mesh.shape_keys or mesh.animation_data or mesh.materials or mesh.edges or mesh.polygons or mesh.keys():
        return ''
    h=sha256()
    for a in sorted(mesh.attributes,key=lambda a:a.name):
        fmt={'FLOAT_VECTOR':('f',3,'vector'),'FLOAT_COLOR':('f',4,'color'),
             'INT':('i',1,'value'),'FLOAT':('f',1,'value'),'BOOLEAN':('b',1,'value')}.get(a.data_type)
        if not fmt:return ''
        code,width,prop=fmt
        values=array(code,[0])*(width*len(a.data))
        if values:a.data.foreach_get(prop,values)
        h.update(repr((a.name,a.domain,a.data_type,len(a.data))).encode())
        h.update(values)
    return h.hexdigest()


def _csv_stamp(owner,slot,obj,path):
    # A copied, renamed, edited or re-bound carrier is no longer our private buffer.
    import os
    from hashlib import sha256
    signature=_point_digest(obj.data)
    if not signature:return ''
    key=(owner.name,slot.name,obj.name,obj.data.name,os.path.normcase(os.path.abspath(bpy.path.abspath(str(path)))),signature)
    return sha256(repr(key).encode()).hexdigest()


def _private_csv(ctx,owner,slot,obj,path):
    if not obj or obj.type!='MESH' or obj.get('xl_points_source')!='CSV' or not obj.get('xl_csv_stamp'):return False
    if (obj.users!=2 or obj.data.users!=1 or obj.library or obj.override_library or obj.mode!='OBJECT'
        or obj.parent or obj.children or obj.animation_data or obj.constraints or obj.modifiers or obj.vertex_groups
        or not obj.hide_render or obj.users_collection!=(ctx.scene.collection,) or not obj.hide_get()
        or obj.matrix_world.is_identity is False or set(obj.keys())!={'xl_csv_file','xl_csv_stamp','xl_points_source'}):
        return False
    if bpy.data.user_map(subset={obj})[obj]!={ctx.scene,owner}:return False
    return obj.get('xl_csv_file')==str(path) and obj['xl_csv_stamp']==_csv_stamp(owner,slot,obj,path)



def apply(ctx,modname='',tree='',node='',path=None):
    owner,slot,group,io=target(ctx,modname,tree,node)
    previous={k:io(k) for k in BINDINGS}
    legacy=group.get(TAG)!=VERSION
    ext=previous['使用外部点位']
    if not path and ext and legacy:raise ValueError('请先切回表面分布')
    current=previous['点位物体']
    reuse=path and _private_csv(ctx,owner,slot,current,path)
    mesh=csv_mesh(path,legacy) if path else freeze_mesh(ctx,owner,slot,group)
    use_transform=bool(path or (ext and previous['使用点位变换']))
    if reuse:
        old=current.data
        stamp=current['xl_csv_stamp']
        try:
            current.data=mesh
            current['xl_csv_stamp']=_csv_stamp(owner,slot,current,path)
            io('使用点位变换',True)
            io('使用外部点位',True)
            owner.update_tag()
        except Exception:
            current.data=old
            current['xl_csv_stamp']=stamp
            for k,v in previous.items():io(k,v)
            if not mesh.users:bpy.data.meshes.remove(mesh)
            raise
        if not old.users:bpy.data.meshes.remove(old)
        return current
    obj=None
    try:
        obj=bpy.data.objects.new(mesh.name,mesh)
        ctx.scene.collection.objects.link(obj)
        obj.hide_render=True;obj.hide_set(True)
        obj['xl_points_source']='CSV' if path else '冻结'
        if path:
            obj['xl_csv_file']=str(path)
            obj['xl_csv_stamp']=_csv_stamp(owner,slot,obj,path)
        for k,v in zip(BINDINGS,(obj,use_transform,True)):io(k,v)
        owner.update_tag()
        return obj
    except Exception:
        for k,v in previous.items():io(k,v)
        if obj:bpy.data.objects.remove(obj,do_unlink=True)
        if not mesh.users:bpy.data.meshes.remove(mesh)
        raise

class XL_OT_scatter_points(bpy.types.Operator):
    bl_idname='object.xl_scatter_points'
    bl_label='XL 散布点位'
    bl_description='导入 XL 4×4 本地矩阵，或冻结相机剔除与视口减量之前的完整点位。关闭使用外部点位即可恢复。'
    bl_options={'REGISTER','UNDO'}
    modifier_name:StringProperty(options={'SKIP_SAVE'})
    tree_name:StringProperty(options={'SKIP_SAVE'})
    node_name:StringProperty(options={'SKIP_SAVE'})
    owner_name:StringProperty(options={'SKIP_SAVE'})
    action:StringProperty(default='FREEZE',options={'SKIP_SAVE'})
    filepath:StringProperty(subtype='FILE_PATH',options={'SKIP_SAVE'})
    filter_glob:StringProperty(default='*.csv',options={'HIDDEN'})
    def invoke(self,ctx,event):
        if self.action=='CSV':
            ctx.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        return self.execute(ctx)
    def execute(self,ctx):
        try:
            if self.owner_name and (not ctx.active_object or self.owner_name!=ctx.active_object.name):raise ValueError('活动对象已变化')
            if self.action=='CSV' and not self.filepath:raise ValueError('请选择矩阵 CSV')
            if self.action not in ('CSV','FREEZE'):raise ValueError('未知点位操作')
            obj=apply(ctx,self.modifier_name,self.tree_name,self.node_name,self.filepath if self.action=='CSV' else None)
            self.report({'INFO'},f'已绑定 {len(obj.data.vertices)} 个本地点位')
            return {'FINISHED'}
        except (OSError,ValueError,RuntimeError,AttributeError,TypeError,KeyError,StopIteration,csv.Error) as exc:
            self.report({'ERROR'},str(exc) or '点位操作失败')
            return {'CANCELLED'}

def register():bpy.utils.register_class(XL_OT_scatter_points)
def unregister():bpy.utils.unregister_class(XL_OT_scatter_points)

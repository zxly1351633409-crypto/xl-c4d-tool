"""Import explicit centimetre coordinates for the active XL Basic Field carrier."""
import json
from pathlib import Path
import bpy
from bpy_extras.io_utils import ImportHelper
from . import radial_source_link as source

def _unique(items):
    out={}
    for key,val in items:
        if key in out:raise ValueError('文件中有重复的字段')
        out[key]=val
    return out

def read_input(path,case_id):
    path=Path(path)
    if path.suffix.lower()!='.json' or not path.is_file():raise ValueError('请选择径向坐标 JSON 文件')
    with path.open('rb') as f:
        raw=f.read(16*1024*1024+1)
    if len(raw)>16*1024*1024:raise ValueError('坐标文件超过 16 MiB')
    obj=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_unique)
    if not isinstance(obj,dict):raise ValueError('缺少坐标记录')
    rows=obj.get('cases',[obj])
    if not isinstance(rows,list) or not all(isinstance(t,dict) for t in rows):
        raise ValueError('坐标记录格式错误')
    selected=[t for t in rows if not case_id or t.get('id')==case_id]
    if len(selected)!=1:raise ValueError('请指定文件中唯一的记录 ID')
    row=selected[0]
    if type(row.get('id')) is not str or not row['id'].strip() or type(row.get('use_none_controller')) is not bool:
        raise ValueError('缺少来源 ID 或控制器标记')
    # Only original positions and transforms are passed into the evaluator.
    return dict(positions_cm=row['points_local'],relative_cm=row['owner_to_controller']['rows'],
                owner_cm=row['owner']['mg']['rows'],revision=row['id'],
                controller_cm=None if row['use_none_controller'] else row['field_controller']['mg']['rows'])

def new_carrier(context, fields, kind):
    """Preserve the source affine frame, including shear, before mesh conversion."""
    from mathutils import Matrix
    from . import radial_source_math as math_source
    coords = [math_source.bl(v) for v in fields["positions_cm"]]
    owner_pose = math_source.pose(fields["owner_cm"])
    ctrl_pose = None if fields["controller_cm"] is None else math_source.pose(fields["controller_cm"])
    math_source.bind_source(fields["positions_cm"], fields["relative_cm"], fields["owner_cm"],
                            fields["controller_cm"], revision=fields["revision"], owner=owner_pose,
                            controller=ctrl_pose, positions=coords)
    objects = []
    selected = list(context.selected_objects)
    prev = context.view_layer.objects.active
    geometry = None
    def create(name, data=None):
        obj = bpy.data.objects.new(name, data)
        objects.append(obj)
        context.collection.objects.link(obj)
        return obj
    try:
        name = fields["revision"][:42]
        space = create(name+" · C4D 坐标")
        space.empty_display_size = 0.05
        if kind == "POLY":
            geometry = bpy.data.curves.new(name, "CURVE")
            geometry.dimensions = "3D"
            poly = geometry.splines.new("POLY")
            poly.points.add(len(coords)-1)
            for pt, xyz in zip(poly.points, coords, strict=True):
                pt.co = (*xyz, 1.0)
        elif kind == "POINTS":
            geometry = bpy.data.meshes.new(name)
            geometry.from_pydata(coords, [], [])
            geometry.update()
        else:
            raise ValueError("未知坐标载体类型")
        owner = create(name, geometry)
        owner.parent = space
        owner.matrix_parent_inverse = Matrix(owner_pose)
        ctrl = None
        if ctrl_pose is not None:
            ctrl = create(name+" · 径向域")
            ctrl.empty_display_size = 0.15
            ctrl.parent = space
            ctrl.matrix_parent_inverse = Matrix(ctrl_pose)
        context.view_layer.update()
        source.retain_import(owner, ctrl, **fields)
        for ob in selected:
            ob.select_set(False)
        owner.select_set(True)
        context.view_layer.objects.active = owner
        context.view_layer.update()
        if context.active_object != owner:
            raise ValueError("载体所在集合不可选")
        return owner
    except Exception:
        for ob in reversed(objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        if geometry is not None and geometry.users == 0:
            library = bpy.data.curves if kind == "POLY" else bpy.data.meshes
            library.remove(geometry)
        for ob in selected:
            ob.select_set(True)
        context.view_layer.objects.active = prev
        raise

class OBJECT_OT_xl_radial_coordinates(bpy.types.Operator,ImportHelper):
    bl_idname='object.xl_radial_coordinates'
    bl_label='导入径向原始坐标'
    bl_description='在添加基础域前选择原始厘米坐标 JSON，或刷新当前对象已绑定的径向坐标。不会从现有几何推算原值'
    bl_options={'REGISTER','UNDO'}
    filename_ext='.json'
    filter_glob:bpy.props.StringProperty(default='*.json',options={'HIDDEN'})
    case_id:bpy.props.StringProperty(name='记录 ID',description='文件有多条记录时填写唯一的 ID')
    controller_name:bpy.props.StringProperty(name='域控制器',description='使用世界坐标时留空')
    target_mode:bpy.props.EnumProperty(name='导入到',items=[
        ('AUTO','自动','有可用载体时校准该对象，否则新建点载体'),
        ('EXISTING','当前载体','核对现有网格或折线的点序与变换'),
        ('POINTS','新建点载体','保留原始点序和变换，不导入多边形'),
        ('POLY','新建开放折线','按坐标点序生成一条开放折线')],default='AUTO')
    @classmethod
    def poll(cls,context):
        return context.mode=='OBJECT' and context.collection is not None and context.collection.library is None
    @staticmethod
    def suitable(obj):
        return obj is not None and obj.type in {'MESH','CURVE'} and obj.mode=='OBJECT' and obj.library is None and obj.data.library is None
    def draw(self,context):
        self.layout.prop(self,'case_id')
        self.layout.prop(self,'target_mode')
        if self.target_mode in {'AUTO','EXISTING'} and self.suitable(context.active_object):
            self.layout.prop_search(self,'controller_name',context.scene,'objects',text='域控制器')
        else:
            self.layout.label(text='将保留原始坐标和变换，不导入面',icon='INFO')
        self.layout.label(text='添加基础域时自动绑定坐标',icon='INFO')
    def execute(self,context):
        obj=context.active_object
        try:
            fields=read_input(bpy.path.abspath(self.filepath),self.case_id.strip())
            target=self.target_mode
            if target=='AUTO':
                target='EXISTING' if self.suitable(obj) else 'POINTS'
            if target!='EXISTING':
                if self.controller_name:raise ValueError('新建时将使用文件内的控制器，请清空手动选择')
                new_carrier(context,fields,target)
                self.report({'INFO'},'已新建载体并保留原始坐标。添加基础域时自动绑定')
                return {'FINISHED'}
            if not self.suitable(obj):raise ValueError('请选中可编辑的网格或曲线')
            controller=context.scene.objects.get(self.controller_name) if self.controller_name else None
            if controller==obj or (self.controller_name and controller is None) or ((controller is None)!=(fields['controller_cm'] is None)):
                raise ValueError('域控制器与文件不符，请核对选择')
            if source.DATA in obj and obj.get(source.CONTROLLER)!=controller:
                raise ValueError('刷新需沿用原域控制器')
            source.retain_import(obj,controller,**fields)
        except (OSError,TypeError,KeyError,IndexError,ValueError,OverflowError,RuntimeError,RecursionError,AttributeError) as exc:
            self.report({'ERROR'},f'未导入径向坐标，请核对记录、点序与变换 ({exc})')
            return {'CANCELLED'}
        self.report({'INFO'},'已保存径向坐标，已有导入层已刷新。新建基础域时自动绑定')
        return {'FINISHED'}

"""Opt-in static Voronoi for the XL shelf. Preserves both existing GN routes."""
import uuid
import bpy, bmesh, math, random
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from . import voronoi_mesh as engine

ROOT = 'XL_精确破碎'
DEFAULT_MATERIAL = 'XL 破碎内面'

def _visibility_scope(context):
    # A collection instance can itself contain nested instances. Walk each
    # collection once per scene, including children below the instanced root.
    instanced = {}
    for scene in bpy.data.scenes:
        stack = [obj.instance_collection for obj in scene.objects
                 if obj.instance_type == 'COLLECTION' and obj.instance_collection]
        seen = set()
        while stack:
            col = stack.pop()
            if col in seen:
                continue
            seen.add(col)
            instanced.setdefault(col, scene.name)
            stack.extend(col.children)
            stack.extend(o.instance_collection for o in col.objects
                         if o.instance_type == 'COLLECTION' and o.instance_collection)
    # Eye toggles do not exclude an object from rendering.
    included = {}
    for layer in context.scene.view_layers:
        if layer == context.view_layer:
            continue
        stack = [layer.layer_collection]
        while stack:
            node = stack.pop()
            if not node.exclude:
                included.setdefault(node.collection, layer.name)
                stack.extend(node.children)
    return instanced, included


def _isolate_batch(context, parts, private):
    parent = context.collection
    parent.children.link(private)
    for layer in context.scene.view_layers:
        if layer == context.view_layer:
            continue
        stack = [layer.layer_collection]
        while stack:
            node = stack.pop()
            if node.collection == private:
                node.exclude = True
            else:
                stack.extend(node.children)
    for part in parts:
        private.objects.link(part)
        parent.objects.unlink(part)
    context.view_layer.update()


def _check_render(context, obj, target, action, scope=None):
    # hide_set is per view layer. hide_render applies to the object in all scenes.
    if obj.hide_render == target:
        return
    instanced, included = scope if scope is not None else _visibility_scope(context)
    for col in obj.users_collection:
        if col in instanced:
            raise ValueError(f'场景「{instanced[col]}」通过集合实例使用「{obj.name}」，'
                             f'{action}会改变实例渲染，请先独立对象或集合')
        if col in included:
            raise ValueError(f'视图层「{included[col]}」也包含「{obj.name}」，{action}会改变其渲染。'
                             '请在该层排除相应集合，或保持渲染状态不变')
    other = next((scene for scene in obj.users_scene if scene != context.scene), None)
    if other:
        raise ValueError(f'「{obj.name}」也用于场景「{other.name}」，{action}会改变该场景的渲染可见性。'
                         '请先将对象按场景独立，或保持当前渲染状态')


def _set_visibility(obj, hidden, render):
    if obj.hide_get() != hidden:
        obj.hide_set(hidden)
    if obj.hide_render != render:
        obj.hide_render = render


def _check_destination(context, scope):
    collection = context.collection
    if collection in scope[0]:
        raise ValueError(f'场景「{scope[0][collection]}」通过集合实例使用输出集合，请切换到独立集合')
    for scene in bpy.data.scenes:
        if scene == context.scene:
            continue
        if collection == scene.collection or collection in scene.collection.children_recursive:
            raise ValueError(f'输出集合「{collection.name}」也用于场景「{scene.name}」，'
                             '请在大纲视图激活仅属于当前场景的集合')


class XL_OT_restore_fracture_source(bpy.types.Operator):
    """Restore the visibility state recorded on an active fracture fragment."""
    bl_idname='object.xl_restore_fracture_source'
    bl_label='恢复破碎源对象可见性'
    isolate_batch: bpy.props.BoolProperty(default=False,options={'HIDDEN','SKIP_SAVE'})
    @classmethod
    def description(cls,context,properties):
        if properties.isolate_batch:
            return '恢复并选中源对象，隐藏这一批碎块（不删除），可撤销'
        return '只恢复源对象可见性，保留现有碎块状态'

    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return bool(context.object and context.object.get('_xl_fracture_source'))
    def execute(self,context):
        fragment=context.object;source=fragment.get('_xl_fracture_source')
        if source is None or context.view_layer.objects.get(source.name)!=source:
            self.report({'ERROR'},'源对象不在当前视图层');return {'CANCELLED'}
        hidden = bool(fragment.get('_xl_fracture_previous_hidden', False))
        render = bool(fragment.get('_xl_fracture_previous_render_hidden', False))
        if self.isolate_batch and fragment.get('_xl_voronoi_batch'):
            try:
                _restore_batch(context, fragment, source, hidden, render)
            except Exception as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
            self.report({'INFO'}, '已恢复源对象，本批碎块已隐藏保留')
            return {'FINISHED'}
        try:
            _check_render(context, source, render, '恢复源对象')
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        _set_visibility(source, hidden, render)
        self.report({'INFO'},'已恢复源对象之前的可见状态')
        return {'FINISHED'}

def register():
    bpy.utils.register_class(XL_OT_restore_fracture_source)

def unregister():
    bpy.utils.unregister_class(XL_OT_restore_fracture_source)

def draw(op, context):
    lay = op.layout
    if not op.voronoi_static:
        lay.prop(op, 'group_name')
        return
    if op.voronoi_rebuild:
        lay.label(text='从源网格重建整批，旧碎块将隐藏保留', icon='FILE_REFRESH')
    else:
        lay.label(text='从活动网格生成独立碎块，保留源对象', icon='MOD_EXPLODE')
    lay.prop_search(op, 'voronoi_points', bpy.data, 'objects')
    if op.voronoi_points:
        point = bpy.data.objects.get(op.voronoi_points)
        if point and point.type == 'MESH':
            count = len(point.data.vertices)
            lay.label(text=f'{count} 个原始顶点，允许 1 至 {engine.MAX_EXTERNAL} 个', icon='INFO' if 1 <= count <= engine.MAX_EXTERNAL else 'ERROR')
            if count > 80:
                lay.label(text='高点数需单 UV 无修改器凸体，最多 %d 个三角或四边面' % engine.dense_face_limit(count))
        else:
            lay.label(text='请选择网格点源或清空自动取点', icon='ERROR')
    if not op.voronoi_points:
        row = lay.row(align=True)
        row.prop(op, 'voronoi_count')
        row.prop(op, 'voronoi_seed')
    lay.prop_search(op, 'voronoi_material', bpy.data, 'materials')
    lay.prop(op, 'voronoi_gap')
    lay.label(text=f'两侧总间隙 {2 * op.voronoi_gap:.6g}，合并近点或空片会减少片数')
    lay.prop(op, 'voronoi_merge')
    lay.prop(op, 'voronoi_tangent')
    lay.prop(op, 'voronoi_hide')

def _check_solid(bm, name):
    if not bm.faces:
        raise ValueError(f'「{name}」没有可破碎的面，请选择闭合实体')
    edges = sum(not e.is_manifold for e in bm.edges)
    if edges:
        raise ValueError(f'「{name}」计算修改器后有 {edges} 条非流形边，请封口、加厚或修复重叠面后再破碎')

def interior_sites(context, source, count, seed):
    """Sample the evaluated local solid. Require odd parity along two rays."""
    ob = source.evaluated_get(context.evaluated_depsgraph_get())
    mesh = ob.to_mesh()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        _check_solid(bm, source.name)
        lo, hi = (Vector([func(v.co[k] for v in bm.verts) for k in range(3)]) for func in (min,max))
        tree = BVHTree.FromBMesh(bm)
    finally:
        bm.free()
        ob.to_mesh_clear()
    step = (hi-lo).length * 2.e-6
    if step <= 0 or not math.isfinite(step):
        raise ValueError('源网格尺寸无效')
    def odd(p, direction):
        for n in range(256):
            q, normal, face, distance = tree.ray_cast(p, direction)
            if q is None:
                return n % 2 == 1
            if distance < step or abs(normal.dot(direction)) < 1.e-5:
                return False
            p = q + direction * step
        return False
    directions = [Vector(d).normalized() for d in ((1., .327, .217), (-.519, .741, -.423))]
    rng = random.Random(seed)
    sites = []
    for _ in range(max(512, count * 512)):
        p = Vector([rng.uniform(a,b) for a,b in zip(lo,hi)])
        if all(odd(p,d) for d in directions):
            sites.append(tuple(p))
            if len(sites) == count:
                return sites
    raise ValueError('实体内有效采样不足，请指定点源网格')

def remove_piece(part):
    mesh = part.data
    bpy.data.objects.remove(part, do_unlink=True)
    if mesh and not mesh.users:
        bpy.data.meshes.remove(mesh)

_FIELDS = ('count', 'seed', 'gap', 'merge', 'tangent', 'hide')


def _batch_key(batch):
    return '_xl_voronoi_members_' + batch


def _verified_members(context, active, source):
    batch = active['_xl_voronoi_batch']
    size = active.get('_xl_voronoi_size')
    if '_xl_voronoi_slot' not in active:
        raise ValueError('旧版碎块没有批内编号，请恢复源对象后重新破碎')
    if not isinstance(batch, str) or len(batch) != 32 or type(size) is not int or not 1 <= size <= engine.MAX_EXTERNAL:
        raise ValueError('批次信息损坏，请恢复源对象后重新破碎')
    registry = context.scene.get(_batch_key(batch))
    if not hasattr(registry, 'get') or len(registry) != size:
        raise ValueError('当前场景缺少原始批次记录，请恢复源对象后重新破碎')
    members = [obj for obj in context.scene.objects if obj.get('_xl_voronoi_batch') == batch]
    if len(members) != size:
        raise ValueError('批次有缺失或重复碎块，请恢复完整批次或从源重新破碎')
    seen = set()
    for obj in members:
        slot = obj.get('_xl_voronoi_slot')
        if (type(slot) is not int or not 0 <= slot < size or slot in seen
                or obj.get('_xl_voronoi_size') != size or obj.get('_xl_fracture_source') != source
                or obj.type != 'MESH' or registry.get(str(slot)) != obj):
            raise ValueError('批内编号重复、缺失或原件已被替换，保留当前碎块，请从源重新破碎')
        if not obj.is_editable or context.view_layer.objects.get(obj.name) != obj:
            raise ValueError('原始碎块只读或不在当前视图层，已取消重建')
        seen.add(slot)
    if active not in members:
        raise ValueError('请选中当前场景中的原始碎块')
    return [(o, o.hide_get(), o.hide_render) for o in members]


def _restore_batch(context, fragment, source, hidden, render):
    if (context.mode != 'OBJECT' or not source.is_editable or hidden
            or source.hide_select or source.hide_viewport or not fragment.select_get()):
        raise ValueError('请在物体模式选中本批碎块，确认源对象可见且可选')
    previous = _verified_members(context, fragment, source)
    if any(part == source for part, _, _ in previous):
        raise ValueError('源对象与批次冲突，未更改可见性')
    scope = _visibility_scope(context)
    _check_render(context, source, render, '恢复源对象', scope)
    for part, _, _ in previous:
        _check_render(context, part, True, '收起本批碎块', scope)
    selected = list(context.selected_objects)
    before = (source.hide_get(), source.hide_render)
    try:
        _set_visibility(source, False, render)
        context.view_layer.update()
        if not source.visible_get():
            raise ValueError('源对象所在集合不可见，已保留本批碎块')
        for obj in selected:
            obj.select_set(False)
        source.select_set(True)
        context.view_layer.objects.active = source
        if not source.select_get():
            raise ValueError('无法选中源对象，已保留本批碎块')
        for part, _, _ in previous:
            _set_visibility(part, True, True)
        context.view_layer.update()
        if not source.visible_get() or any(not p.hide_get() or not p.hide_render for p, _, _ in previous):
            raise ValueError('切换可见性失败，已恢复原状态')
    except Exception:
        for part, h, r in previous:
            _set_visibility(part, h, r)
        source.select_set(False)
        _set_visibility(source, *before)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = fragment
        raise


def load_settings(op, active):
    if not active or not active.get('_xl_voronoi_batch') or not active.get('_xl_fracture_source'):
        raise ValueError('请选中保留源对象的 Voronoi 碎块')
    if '_xl_voronoi_slot' not in active:
        raise ValueError('旧版碎块没有批内编号，请恢复源对象后重新破碎')
    for key in _FIELDS:
        name = 'voronoi_' + key
        if not op.properties.is_property_set(name):
            setattr(op, name, active['_xl_voronoi_' + key])
    for key in ('points', 'material'):
        name = 'voronoi_' + key
        if not op.properties.is_property_set(name):
            ref = active.get('_xl_voronoi_' + key)
            # Keep missing manual references explicit until the user replaces or clears them.
            fallback = active.get('_xl_voronoi_' + key + '_name', '')
            setattr(op, name, ref.name if ref else ('已移除 · ' + fallback if fallback else ''))


def select_parts(context, source, parts, op, active, points, inside):
    batch = uuid.uuid4().hex
    hidden = source.hide_get()
    render = source.hide_render
    if op.voronoi_rebuild:
        hidden = bool(active['_xl_fracture_previous_hidden'])
        render = bool(active['_xl_fracture_previous_render_hidden'])
    for slot, part in enumerate(parts):
        part['_xl_voronoi_slot'] = slot
        part['_xl_fracture_source'] = source
        part['_xl_fracture_previous_hidden'] = hidden
        part['_xl_fracture_previous_render_hidden'] = render
        part['_xl_voronoi_batch'] = batch
        part['_xl_voronoi_size'] = len(parts)
        for key in _FIELDS:
            part['_xl_voronoi_' + key] = getattr(op, 'voronoi_' + key)
        for key, ref in (('points', points if op.voronoi_points else None), ('material', inside)):
            if ref:
                part['_xl_voronoi_' + key] = ref
                part['_xl_voronoi_' + key + '_name'] = ref.name
    _set_visibility(source, op.voronoi_hide or hidden, op.voronoi_hide or render)
    for ob in list(context.selected_objects):
        ob.select_set(False)
    for part in parts:
        part.select_set(True)
    context.view_layer.objects.active = parts[0]
    if set(context.selected_objects) != set(parts):
        raise ValueError('当前集合不可选，请切换到可见、可选的工作集合')

def run(op, context):
    source = active = context.active_object
    previous = []
    if op.group_name != ROOT or not source or source.type != 'MESH' or not source.select_get():
        op.report({'ERROR'}, '请先选中要破碎的活动网格')
        return {'CANCELLED'}
    saved = list(context.selected_objects)
    hidden, render = source.hide_get(), source.hide_render
    before = {o.as_pointer() for o in bpy.data.objects}
    tmp = mesh = created = None
    selection_changed = False
    pending_key = None
    private = None
    try:
        context.view_layer.update()
        if op.voronoi_rebuild:
            load_settings(op, active)
            source = active['_xl_fracture_source']
            if context.view_layer.objects.get(source.name) != source or source.type != 'MESH':
                raise ValueError('源网格不在当前视图层')
            hidden, render = source.hide_get(), source.hide_render
            previous = _verified_members(context, active, source)
        scope = _visibility_scope(context)
        _check_destination(context, scope)
        prior_render = bool(active['_xl_fracture_previous_render_hidden']) if previous else render
        _check_render(context, source, op.voronoi_hide or prior_render, '调整源对象', scope)
        for old, _, _ in previous:
            _check_render(context, old, True, '隐藏旧碎块', scope)
        if not math.isfinite(source.matrix_world.determinant()) or abs(source.matrix_world.determinant()) < 1.e-12:
            raise ValueError('源对象的变换不可逆')
        if op.voronoi_points:
            points = bpy.data.objects.get(op.voronoi_points)
            if points is None:
                raise ValueError(f'找不到点源「{op.voronoi_points}」，请重新选择或留空自动取点')
            if points == source:
                raise ValueError('点源与破碎对象相同，请另选网格或留空自动取点')
            if points.type != 'MESH':
                raise ValueError(f'点源「{points.name}」不是网格，请改选网格对象')
            count = len(points.data.vertices)
            if not 1 <= count <= engine.MAX_EXTERNAL:
                raise ValueError(f'点源「{points.name}」有 {count} 个原始顶点，请保留 1 至 {engine.MAX_EXTERNAL} 个或留空自动取点')
            ev = source.evaluated_get(context.evaluated_depsgraph_get())
            bm = bmesh.new()
            try:
                bm.from_mesh(ev.data)
                _check_solid(bm, source.name)
            finally:
                bm.free()
        else:
            sites = interior_sites(context, source, op.voronoi_count, op.voronoi_seed)
            mesh = bpy.data.meshes.new('_XL_points')
            mesh.from_pydata(sites, [], [])
            mesh.update()
            tmp = bpy.data.objects.new('_XL_points', mesh)
            context.collection.objects.link(tmp)
            tmp.matrix_world = source.matrix_world
            points = tmp
        inside = bpy.data.materials.get(op.voronoi_material or DEFAULT_MATERIAL)
        if inside is None:
            if op.voronoi_material:
                raise ValueError('指定的内部材质不存在')
            created = inside = bpy.data.materials.new(DEFAULT_MATERIAL)
        context.view_layer.update()
        parts = engine.generate(source, points, inside, op.voronoi_gap, op.voronoi_merge, op.voronoi_tangent)
        if not parts:
            if op.voronoi_gap > 0:
                raise ValueError(f'未生成碎块，当前间隙半宽为 {op.voronoi_gap:.6g}，请先设为 0 再检查点源')
            raise ValueError('未生成碎块，请检查点源坐标或留空自动取点')
        unassigned = sum(int(part.data.get('_xl_fixed_uv_unresolved_faces',0)) for part in parts)
        if unassigned:
            op.report({'WARNING'}, f'{unassigned} 个外表面未唯一匹配源三角面，保留布尔 UV')
        missing_colors = sum(int(p.data.get('_xl_color_unresolved', 0)) for p in parts)
        if missing_colors:
            op.report({'WARNING'}, '部分外表面无法安全匹配源颜色属性，请检查碎块颜色')
        if context.collection in scope[1]:
            private = bpy.data.collections.new('XL Voronoi · ' + context.view_layer.name)
            _isolate_batch(context, parts, private)
        selection_changed = True
        select_parts(context, source, parts, op, active, points, inside)
        # A copied fragment also copies its slot. Keep an independent record of
        # original object identities on the scene, surviving renames and reloads.
        key = _batch_key(parts[0]['_xl_voronoi_batch'])
        if key in context.scene:
            raise ValueError('批次标识冲突，已取消生成')
        pending_key = key
        context.scene[key] = {str(i): obj for i, obj in enumerate(parts)}
        for old, _, _ in previous:
            _set_visibility(old, True, True)
        op.report({'INFO'}, f'输入 {len(points.data.vertices)} 点，生成 {len(parts)} 个独立碎块，已保留源网格')
        return {'FINISHED'}
    except Exception as exc:
        if pending_key and pending_key in context.scene:
            del context.scene[pending_key]
        for ob in list(bpy.data.objects):
            if ob.as_pointer() not in before and ob.get('xl_clip_path'):
                remove_piece(ob)
        if private is not None:
            bpy.data.collections.remove(private, do_unlink=True)
        if selection_changed:
            _set_visibility(source, hidden, render)
            for old, was_hidden, was_render in previous:
                _set_visibility(old, was_hidden, was_render)
            for ob in saved:
                ob.select_set(True)
            context.view_layer.objects.active = active
        op.report({'ERROR'}, str(exc))
        return {'CANCELLED'}
    finally:
        if tmp is not None:
            bpy.data.objects.remove(tmp, do_unlink=True)
        if mesh is not None and not mesh.users:
            bpy.data.meshes.remove(mesh)
        if created is not None and not created.users:
            bpy.data.materials.remove(created)

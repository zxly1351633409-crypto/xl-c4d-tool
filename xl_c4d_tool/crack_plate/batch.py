"""Scene-owned thin-plate batches. Stage first, unlink reversibly, then retire."""
import uuid

from ..voronoi import _visibility_scope

TOKEN = '_xl_plate_active'
PART = '_xl_plate_part'
OWNER = '_xl_plate_source'
SLOT = '_xl_plate_slot'
BATCH = '_xl_plate_batch'
KEY = '_xl_plate_registry_'


def require(test, message):
    if not test:
        raise ValueError(message)


def exclusive(ctx, src):
    require(ctx.mode == 'OBJECT', '请切回物体模式')
    require(src and src.type == 'MESH' and src.is_editable and not src.override_library,
            '请选择当前场景中可编辑的本地源面')
    require(ctx.scene.is_editable and not ctx.scene.override_library
            and ctx.view_layer.objects.get(src.name) == src
            and tuple(src.users_scene) == (ctx.scene,), '源面跨场景共享或不在当前视图层')
    require(not any(k in src for k in (PART, OWNER, '_xl_fracture_source',
                '_xl_voronoi_batch', 'xl_imgcrack_owner', 'xl_imgcrack_id')),
            '请选择独立矩形源面，不能接管其他破碎批次')
    # hide_render is object wide. Never change other layers or collection instances.
    instances, layers = _visibility_scope(ctx)
    require(not any(c in instances or c in layers for c in src.users_collection),
            '源面也用于其他视图层或集合实例，请先独立')
    require(len(ctx.scene.view_layers) == 1, '薄板切割暂仅支持单视图层场景')
    require(not getattr(ctx.space_data, 'local_view', None), '请先退出局部视图')
    return instances


def current(ctx, src, data):
    instances = exclusive(ctx, src)
    sc = ctx.scene
    token = src.get(TOKEN)
    if TOKEN not in src:
        require(not any(k.startswith(KEY) and getattr(sc[k], 'get', lambda *_: None)('source') == src
                        for k in sc.keys()), '源面缺少批次标识，原始记录已保留')
        require(not any(c.get(OWNER) == src for c in data.collections)
                and not any(o.get(OWNER) == src for o in data.objects),
                '源面仍有未登记的碎片集合，请先核对归属')
        return None
    require(isinstance(token, str) and len(token) == 32
            and all(x in '0123456789abcdef' for x in token), '源面批次标记无效')
    key = KEY + token
    record = sc.get(key)
    require(hasattr(record, 'get') and record.get('source') == src
            and record.get('schema') == 1 and record.get('token') == token,
            '当前场景没有对应的原始批次登记')
    require(not any(s != sc and key in s for s in data.scenes),
            '其他场景也有这份批次登记，已保留')
    col, n = record.get('collection'), record.get('count')
    require(type(n) is int and 2 <= n <= 128 and col and col.get(BATCH) == token
            and col.get(OWNER) == src and col.is_editable and not col.override_library
            and not col.use_fake_user and not col.children and len(col.objects) == n
            and sc.collection.children.get(col.name) == col and col not in instances,
            '碎片集合被移走、共享或增删过，已保留')
    require(not any(c != col and (c.get(BATCH) == token or c.get(OWNER) == src
                    or c.children.get(col.name) == col) for c in data.collections),
            '碎片集合有副本或额外父集合，已保留')
    require(not any(s != sc and col in s.collection.children_recursive for s in data.scenes),
            '碎片集合跨场景共享，已保留')
    require(all(record.get(k) in (0, 1) for k in ('hidden', 'render')), '原始可见性记录不完整')
    objects, meshes = record.get('objects'), record.get('meshes')
    require(all(hasattr(r, 'get') and len(r) == n for r in (objects, meshes)),
            '原始对象或网格登记缺失')
    parts = []
    for i in range(n):
        ob, me = objects.get(str(i)), meshes.get(str(i))
        require(ob and me and ob.type == 'MESH' and ob.data == me
                and ob.get(PART) == token and ob.get(OWNER) == src and ob.get(SLOT) == i
                and ob.is_editable and not ob.override_library and me.is_editable
                and not ob.use_fake_user and not me.use_fake_user
                and col.objects.get(ob.name) == ob and tuple(ob.users_collection) == (col,)
                and tuple(ob.users_scene) == (sc,)
                and ctx.view_layer.objects.get(ob.name) == ob
                and not ob.modifiers and not ob.constraints and not ob.parent
                and not ob.animation_data and not me.animation_data and not me.shape_keys,
                '碎片已被替换、共享、关联或修改，已保留')
        parts.append((ob, me))
    owned = {ob for ob, me in parts}
    require(len(owned) == n and len({me for ob, me in parts}) == n
            and {ob for ob in data.objects if ob.get(PART) == token} == owned,
            '检测到重复标记或缺失的原始碎片')
    # Registry pointers are intentional users. Other object dependencies are not.
    # user_map returns sets. An extra pointer owned by the SAME scene is invisible
    # in those sets, so also check the link + registry reference budget.
    require(col.users <= 2 and all(ob.users <= 2 and me.users <= 2 for ob,me in parts),
            '存在额外场景引用，已保留原始批次')
    users = data.user_map(subset={col, *owned, *(me for ob, me in parts)})
    require(not (users.get(col, set()) - {sc, sc.collection}), '批次集合仍被外部引用')
    for ob, me in parts:
        require(not (users.get(ob, set()) - {col, sc})
                and not (users.get(me, set()) - {ob, sc}), '碎片或网格仍被外部引用')
    return dict(key=key, token=token, collection=col, parts=parts,
                hidden=bool(record['hidden']), render=bool(record['render']))


class Stage:
    """References are added at allocation time, including incompletely built IDs."""
    def __init__(self, data):
        self.data = data
        self.token = uuid.uuid4().hex
        self.collection = None
        self.objects = []
        self.meshes = []

    def begin(self, src):
        col = self.collection = self.data.collections.new('XL 图像裂纹 · 薄板')
        col[BATCH], col[OWNER] = self.token, src

    def mesh(self):
        me = self.data.meshes.new('XL 薄板碎片')
        self.meshes.append(me)
        return me

    def append(self, me, src):
        ob = self.data.objects.new('XL 薄板碎片', me)
        self.objects.append(ob)
        ob[PART], ob[OWNER], ob[SLOT] = self.token, src, len(self.objects) - 1
        self.collection.objects.link(ob)
        ob.matrix_world = src.matrix_world.copy()

    def record(self, src, cfg, hidden, render):
        require(2 <= len(self.objects) <= 128 and len(self.objects) == len(self.meshes)
                == len(self.collection.objects), '未生成完整碎片批次')
        r = dict(schema=1, token=self.token, source=src, collection=self.collection,
                 count=len(self.objects), hidden=int(hidden), render=int(render),
                 image=cfg.xl89_image, depth=float(cfg.xl89_depth), mode=cfg.xl92_mode,
                 has_guide=int(cfg.xl89_guide is not None),
                 objects={str(i):o for i,o in enumerate(self.objects)},
                 meshes={str(i):m for i,m in enumerate(self.meshes)})
        if cfg.xl89_guide is not None:
            r['guide'] = cfg.xl89_guide
        if cfg.xl92_mode == 'PHOTO':
            for role in ('skeleton', 'short', 'long'):
                curve = getattr(cfg,'xl92_' + role)
                if curve is not None:
                    r[role] = curve
        return r


def retire(data, col, objects, meshes):
    """Post-commit collection of detached IDs only. Never global-unlink an object."""
    if col is not None:
        if col.users or col.children or set(col.objects) - set(objects):
            return '集合仍有引用，保留离线数据'
        # Detached and unreferenced. Disarm links before any disposal can fail.
        for obj in objects:
            if OWNER in obj:
                del obj[OWNER]
        if OWNER in col:
            del col[OWNER]
        for obj in objects:
            if col.objects.get(obj.name) == obj:
                col.objects.unlink(obj)
        data.collections.remove(col, do_unlink=False)
    pending = 0
    for group, ids in ((data.objects, objects), (data.meshes, meshes)):
        for item in ids:
            if item.users:
                pending += 1
            else:
                group.remove(item, do_unlink=False)
    return f'{pending} 个数据块仍有引用，已保留' if pending else ''


def switch(ctx, src, old, stage, record):
    """No destructive cleanup before the last reversible change succeeds."""
    sc, root = ctx.scene, ctx.scene.collection.children
    before = (src.hide_get(), src.hide_render)
    active, selected = ctx.view_layer.objects.active, tuple(ctx.selected_objects)
    new_key = KEY + stage.token if stage else None
    if new_key:
        require(new_key not in sc, '新批次标识冲突')
    require(old or stage, '未找到本源的碎片批次')
    try:
        if stage:
            sc[new_key] = record
            root.link(stage.collection)
            ctx.view_layer.update()
            require(all(ctx.view_layer.objects.get(o.name) == o for o in stage.objects),
                    '新批次在当前视图层不可用')
            src[TOKEN] = stage.token
            src.hide_set(True)
            src.hide_render = True
        else:
            src.hide_set(old['hidden'])
            src.hide_render = old['render']
            del src[TOKEN]
        if old:
            root.unlink(old['collection'])
            # Final operation. No writes that could fail between this and return.
            del sc[old['key']]
    except Exception as problem:
        errors = []
        def undo(fn):
            try:
                fn()
            except Exception as exc:
                errors.append(str(exc))
        if old:
            col = old['collection']
            if root.get(col.name) != col:
                undo(lambda: root.link(col))
            undo(lambda: src.__setitem__(TOKEN, old['token']))
        elif TOKEN in src:
            undo(lambda: src.__delitem__(TOKEN))
        if stage and root.get(stage.collection.name) == stage.collection:
            undo(lambda: root.unlink(stage.collection))
        if new_key and new_key in sc:
            undo(lambda: sc.__delitem__(new_key))
        undo(ctx.view_layer.update)
        undo(lambda: src.hide_set(before[0]))
        undo(lambda: setattr(src, 'hide_render', before[1]))
        for ob in selected:
            undo(lambda obj=ob: obj.select_set(True))
        undo(lambda: setattr(ctx.view_layer.objects, 'active', active))
        if errors:
            raise RuntimeError(f'{problem}。回滚异常，保留引用供检查：{errors}') from problem
        raise


def apply(ctx, src, data, build=None):
    old = current(ctx, src, data)
    stage = Stage(data) if build else None
    try:
        record = None
        if stage:
            stage.begin(src)
            build(stage)
            hidden = old['hidden'] if old else src.hide_get()
            render = old['render'] if old else src.hide_render
            record = stage.record(src, ctx.scene, hidden, render)
        switch(ctx, src, old, stage, record)
    except Exception as failure:
        if stage:
            try:
                note = retire(data, stage.collection, stage.objects, stage.meshes)
            except Exception as exc:
                note = str(exc)
            if note:
                raise RuntimeError(f'{failure}。暂存清理待核对：{note}') from failure
        raise
    # A disposal failure cannot invalidate the new batch or trigger its removal.
    note = ''
    if old:
        try:
            note = retire(data, old['collection'], [p[0] for p in old['parts']],
                          [p[1] for p in old['parts']])
        except Exception as exc:
            note = f'旧批次已脱离场景，清理待核对：{exc}'
    return len(stage.objects) if stage else 0, note

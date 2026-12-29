"""XL image fracture for the existing modifier browser. Local XY plates only."""
from . import contour93, batch, crack_photo92 as photo, crack_vector91 as vector
from collections import deque
import hashlib
import math
import time

import bpy
import bmesh
import numpy as np
from bpy.props import PointerProperty, IntProperty, FloatProperty, EnumProperty, BoolProperty

TITLE = '图像裂纹切割（薄板）'


def matches(text):
    return text in {'破碎','破碎 2.0','裂纹','图像裂纹','薄板','图像裂纹切割',TITLE,'crack','裂纹照片'}


def draw(layout, context, expanded=False):
    if expanded:
        body = layout.box()
        body.label(text=TITLE,icon='MOD_EXPLODE')
    else:
        header, body = layout.panel('xl_plate_cut_settings',default_closed=True)
        header.label(text=TITLE,icon='MOD_EXPLODE')
    if body is not None:
        draw_controls(body,context)


def source_bounds(src):
    if not src or src.type!='MESH' or src.modifiers or src.data.shape_keys:
        raise ValueError('仅支持无修改器、无形态键的局部 XY 矩形面')
    mesh = src.data
    if (len(mesh.vertices)!=4 or len(mesh.edges)!=4 or len(mesh.polygons)!=1
            or len(mesh.polygons[0].vertices)!=4 or len(mesh.color_attributes) or len(mesh.uv_layers)>1):
        raise ValueError('仅支持四边单面、至多一个 UV，无色层')
    if src.vertex_groups or any(not a.is_internal and not a.is_required and a.name!='sharp_face' and a.name not in
            {uv.name for uv in mesh.uv_layers} for a in mesh.attributes):
        raise ValueError('请使用无附加属性和顶点组的矩形面')
    coords = np.array([v.co[:] for v in mesh.vertices])
    x0,y0,z = coords.min(axis=0).tolist()
    x1,y1,z1 = coords.max(axis=0).tolist()
    if (not np.isfinite(coords).all() or min(x1-x0,y1-y0)<1e-6 or z1-z>1e-6
            or abs(src.matrix_world.to_3x3().determinant())<1e-12
            or set(map(tuple,coords[:,:2]))!={(x0,y0),(x1,y0),(x1,y1),(x0,y1)}
            or any(np.count_nonzero(coords[e.vertices[0],:2]!=coords[e.vertices[1],:2])!=1
                   for e in mesh.edges)):
        raise ValueError('源面需要是局部 XY 轴对齐的非退化矩形')
    axes = [a.normalized() for a in src.matrix_world.to_3x3().col]
    if not math.isfinite(src.matrix_world.determinant()) or any(
            abs(axes[i].dot(axes[j])) > 1.e-5 for i,j in ((0,1),(0,2),(1,2))):
        raise ValueError('源面含剪切或无效变换，请先应用变换')
    return x0,x1,y0,y1,z


def check_source(ctx,src):
    batch.exclusive(ctx,src)


def bind_manual(sc,ctx):
    sc.xl_plate_guide_source = sc.xl89_source if sc.xl89_guide else None
    sc.xl_plate_guide_image = sc.xl89_image if sc.xl89_guide else None


def guide_mismatch(sc):
    return sc.xl89_guide is not None and (sc.xl_plate_guide_source != sc.xl89_source
                                          or sc.xl_plate_guide_image != sc.xl89_image)


def read_paths(obj,ctx,src,bounds,shape):
    if obj is None:
        return []
    if (obj.type!='CURVE' or obj.modifiers or obj.data.shape_keys or obj.mode!='OBJECT'
            or obj.users_scene[:]!= (ctx.scene,) or obj.data.users!=1 or obj.library):
        raise ValueError('请使用本场景独占、无修改器的多段线或贝塞尔曲线，完成编辑后回到物体模式')
    h,w = shape
    x0,x1,y0,y1,_ = bounds
    matrix = src.matrix_world.inverted() @ obj.matrix_world
    paths = []
    budget = 0
    if len(obj.data.splines)>6000:
        raise ValueError('曲线数量超限')
    for sp in obj.data.splines:
        if sp.type=='POLY':
            if len(sp.points)>60000:
                raise ValueError('导线控制点过多')
            coords = (pt.co.to_3d() for pt in sp.points)
        elif sp.type=='BEZIER':
            from mathutils.geometry import interpolate_bezier
            points = list(sp.bezier_points)
            steps = min(64,max(sp.resolution_u,12))
            if len(points)*steps>60000:
                raise ValueError('贝塞尔曲线控制点过多')
            if sp.use_cyclic_u and points:
                points.append(points[0])
            coords = [points[0].co] if points else []
            for a,b in zip(points,points[1:]):
                coords.extend(interpolate_bezier(a.co,a.handle_right,b.handle_left,b.co,steps+1)[1:])
        else:
            raise ValueError('仅支持多段线 POLY 或贝塞尔曲线')
        pts = []
        for co in coords:
            p = matrix @ co
            pts.append((round((p.x-x0)/(x1-x0)*(w-1)),round((y1-p.y)/(y1-y0)*(h-1))))
        if sp.type=='POLY' and sp.use_cyclic_u and len(pts)>2:
            pts.append(pts[0])
        budget += len(pts)+sum(max(abs(x-u),abs(y-v)) for (x,y),(u,v) in zip(pts,pts[1:]))
        if budget>500000:
            raise ValueError('导线跨度过大，已安全取消')
        paths.append(pts)
    return paths


def new_curve(ctx,src,bounds,shape,name,paths,color):
    x0,x1,y0,y1,z = bounds
    h,w = shape
    cu = bpy.data.curves.new(name,'CURVE')
    obj = None
    try:
        cu.dimensions = '3D'
        for path in paths:
            sp = cu.splines.new('POLY')
            sp.points.add(len(path)-1)
            sp.points.foreach_set('co',[v for x,y in path for v in
                    (x0+x/(w-1)*(x1-x0),y1-y/(h-1)*(y1-y0),z,1.)])
        obj = bpy.data.objects.new(name,cu)
        obj.parent = src
        obj.show_in_front = True
        obj.hide_render = True
        obj.color = (*color,1.)
        ctx.scene.collection.objects.link(obj)
        return obj
    except Exception:
        discard_guide(ctx,obj,cu)
        raise


LAYERS = (('skeleton','检测线',(.05,.8,.4)),('short','短桥',(1.,.8,.04)),('long','长桥',(1.,.28,.03)))


def inputs(ctx):
    sc = ctx.scene
    src = sc.xl89_source
    check_source(ctx,src)
    bounds = source_bounds(src)
    img = sc.xl89_image
    if img and img.source=='FILE' and not img.packed_file:
        import os
        if not os.path.isfile(bpy.path.abspath(img.filepath,library=img.library)):
            raise ValueError('原图文件缺失，请重新指定或打包图像')
    is_photo = sc.xl92_mode=='PHOTO'
    gray = photo.read_gray(img,is_photo)
    if is_photo:
        center = None if sc.xl92_auto else (sc.xl92_u,sc.xl92_v)
        network = sc.xl93_pattern=='NETWORK' or (sc.xl93_pattern=='AUTO'
                   and np.mean(gray[::3,::3]>=160)>.075 and not sc.xl92_long)
        if network:
            r = contour93.network_image(gray,sc.xl89_resolution,sc.xl92_short_max,sc.xl93_floor)
        else:
            r = photo.detect(gray,sc.xl89_resolution,center,sc.xl92_short_max,
                             sc.xl92_gap if sc.xl92_extend else 0,sc.xl92_edge if sc.xl92_extend else 0)
        key = hashlib.sha256(r['gray'].tobytes())
        key.update(repr((bounds,r['gray'].shape,r['center'],r['short'],r['long'])).encode())
        r['signature'] = key.hexdigest()
    else:
        r = dict(observed=gray,gray=gray.astype(np.uint8)*255)
    return sc,src,bounds,r


def layers(ctx):
    sc,src,bounds,r = inputs(ctx)
    observed = r['observed']
    shape = observed.shape
    inferred = []
    if sc.xl92_mode=='PHOTO':
        for key,_,_ in LAYERS:
            ob = getattr(sc,'xl92_'+key)
            if ob:
                if ob.get('xl92_signature')!=r['signature'] or ob.parent!=src or ob.get('xl92_kind')!=key:
                    raise ValueError('建议线与图像、参数或源面不匹配，请先解除旧建议引用')
                paths = read_paths(ob,ctx,src,bounds,shape)
                lines = photo.raster(shape,paths)
            elif key=='skeleton':
                continue
            else:
                lines = photo.raster(shape,r[key])
            if key=='skeleton':
                observed = photo.edited_observation(observed,r['skeleton'],lines)
            else:
                inferred.append(lines)
    else:
        inferred = [np.zeros(shape,bool)]*2
    if guide_mismatch(sc):
        raise ValueError('源面或图像已切换，请清空后重新指定手动补线')
    guide = sc.xl89_guide
    if guide and (guide.get('xl92_kind') or (guide.get('xl92_guide') and guide.parent!=src)):
        raise ValueError('请选择本源的独立补线')
    manual = photo.guide_mask(shape,read_paths(guide,ctx,src,bounds,shape),sc.xl92_width)
    return bounds,r,(observed,*inferred,manual)


def partition(mask,minimum,target,parts,gray):
    h,w = mask.shape
    labels = np.full((h,w),-1,np.int32)
    sizes = []
    q = deque()
    for y in range(h):
        for x in range(w):
            if mask[y,x] or labels[y,x]>=0:
                continue
            k = len(sizes)
            labels[y,x] = k
            q.append(y*w+x)
            n = 0
            while q:
                p = q.popleft()
                yy,xx = divmod(p,w)
                n += 1
                for y2,x2 in ((yy-1,xx),(yy+1,xx),(yy,xx-1),(yy,xx+1)):
                    if 0<=y2<h and 0<=x2<w and not mask[y2,x2] and labels[y2,x2]<0:
                        labels[y2,x2] = k
                        q.append(y2*w+x2)
            sizes.append(n)
    keep,natural,available = contour93.choose_cells(labels,sizes,minimum,target,parts)
    if len(keep)<2:
        raise ValueError('未闭合出两个区域，请连接裂线或补至板边')
    # Retain the same row-major tie break as the original pixel partition.
    picked = np.isin(labels, list(keep))
    labels[~picked] = -1
    if not picked.all():
        border = picked & photo.dilate(~picked)
        q.extend(np.flatnonzero(border).tolist())
    while q:
        p = q.popleft()
        yy,xx = divmod(p,w)
        k = labels[yy,xx]
        for y2,x2 in ((yy-1,xx),(yy+1,xx),(yy,xx-1),(yy,xx+1)):
            if 0<=y2<h and 0<=x2<w and labels[y2,x2]<0:
                labels[y2,x2] = k
                q.append(y2*w+x2)
    if (labels<0).any():
        raise ValueError('存在未分配区域')
    wanted = min(target or natural,128)
    if wanted<2:
        raise ValueError('没有足够的可用区域')
    return contour93.merge(labels,parts,gray,wanted),natural,available


def mesh_from_region(mesh,src,bounds,positions,faces):
    mesh.from_pydata(positions,[],faces)
    mesh.update()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        volume = bm.calc_volume(signed=True)
        if (not math.isfinite(volume) or volume<=0 or any(not e.is_manifold for e in bm.edges)
                or any(not v.is_manifold for v in bm.verts)):
            raise ValueError('碎片未闭合或体积无效，已取消')
    finally:
        bm.free()
    uv = mesh.uv_layers.new(name='局部XY投影')
    idx = np.empty(len(mesh.loops),np.int32)
    mesh.loops.foreach_get('vertex_index',idx)
    xy = np.array(positions)[:,:2]
    xy = (xy-[bounds[0],bounds[2]])/[bounds[1]-bounds[0],bounds[3]-bounds[2]]
    uv.data.foreach_set('uv',xy[idx].astype(np.float32).reshape(-1))
    material = src.data.polygons[0].material_index
    if (src.material_slots and material >= len(src.material_slots)) or (
            not src.material_slots and material != 0):
        raise ValueError('源面材质槽无效')
    for slot in src.material_slots:
        mesh.materials.append(slot.material)
    if material:
        mesh.polygons.foreach_set('material_index',np.full(len(mesh.polygons),material,np.int32))
    return volume


def build(ctx,stage):
    start = time.perf_counter()
    sc = ctx.scene
    if sc.xl93_target==1:
        raise ValueError('破碎至少 2 片，0 为自动')
    src = sc.xl89_source
    bounds,r,parts = layers(ctx)
    detected = time.perf_counter()
    shape = r['gray'].shape
    scale = max(shape)/1000 if sc.xl92_mode=='PHOTO' else 1.
    labels,natural,available = partition(photo.dilate(np.logical_or.reduce(parts)),
                                         max(4,round(100*scale**2)),sc.xl93_target,parts,r['gray'])
    transitions = np.count_nonzero(labels[1:]!=labels[:-1])+np.count_nonzero(labels[:,1:]!=labels[:,:-1])
    if transitions>65000:
        raise ValueError('边界过密，建议精简照片或蒙版')
    segmented = time.perf_counter()
    error = sc.xl93_error*max(shape)/1000 if sc.xl92_mode=='PHOTO' or sc.xl93_mask_fit else 0.
    vertices,regions,info = contour93.triangulate(labels,error)
    built = time.perf_counter()
    col = stage.collection
    col['xl92_mode'] = sc.xl92_mode
    col['xl93_input'] = ('交错亮线' if r.get('network') else '撞击放射') if sc.xl92_mode=='PHOTO' else '蒙版'
    col['xl93_target'] = sc.xl93_target
    col['xl93_actual'] = len(regions)
    col['xl93_natural'] = natural
    col['xl93_candidates'] = available
    col['xl93_error_px'] = info.get('fitted_limit',0.)
    col['xl93_max_area_change'] = info.get('max_relative',0.)
    col['xl93_fit_passes'] = info.get('passes',0)
    col['xl93_original_edges'] = info['boundary_edges']
    col['xl92_labels'] = hashlib.sha256(labels.tobytes()).hexdigest()
    volumes = []
    for triangles in regions.values():
        positions,faces = vector.region_mesh_data(vertices,triangles,bounds,shape[::-1],sc.xl89_depth)
        mesh = stage.mesh()
        volumes.append(mesh_from_region(mesh,src,bounds,positions,faces))
        stage.append(mesh,src)
    expected = (bounds[1]-bounds[0])*(bounds[3]-bounds[2])*sc.xl89_depth
    if not math.isfinite(expected) or expected<=0 or abs(math.fsum(volumes)-expected)>expected*1e-5:
        raise ValueError('网格体积偏差超限，保留原批次')
    col['xl_detect_seconds'] = detected-start
    col['xl_segmentation_seconds'] = segmented-detected
    col['xl_graph_seconds'] = info['graph_seconds']
    col['xl_triangulation_seconds'] = info['triangulation_seconds']
    col['xl_mesh_seconds'] = time.perf_counter()-built


def discard_guide(ctx,obj,curve):
    if obj is not None:
        root = ctx.scene.collection.objects
        if root.get(obj.name) == obj:
            root.unlink(obj)
        if not obj.users:
            bpy.data.objects.remove(obj,do_unlink=False)
    if not curve.users:
        bpy.data.curves.remove(curve,do_unlink=False)


class CrackAction:
    bl_options = {'REGISTER','UNDO'}

    def execute(self,context):
        try:
            message = self.action(context)
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        self.report({'INFO'},message)
        return {'FINISHED'}


class XL92Suggest(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.suggest'
    bl_label = '转为可编辑建议线'
    bl_description = '分离检测线、推断短桥、推断长桥。选中相应对象按 Tab 编辑，退出编辑模式后重建'

    def action(self,ctx):
        sc,src,bounds,r = inputs(ctx)
        if sc.xl92_mode!='PHOTO' or any(getattr(sc,'xl92_'+key) for key,_,_ in LAYERS):
            raise ValueError('仅用于照片。已有建议线时请先解除引用，原曲线会保留')
        made = []
        try:
            for key,title,color in LAYERS:
                paths = photo.paths_from_skeleton(r[key]) if key=='skeleton' else r[key]
                if not paths:
                    continue
                obj = new_curve(ctx,src,bounds,r['gray'].shape,'XL '+title,paths,color)
                made.append((key,obj,obj.data))
                obj['xl92_signature'] = r['signature']
                obj['xl92_kind'] = key
                setattr(sc,'xl92_'+key,obj)
        except Exception:
            for role,obj,curve in reversed(made):
                if getattr(sc,'xl92_'+role)==obj:
                    setattr(sc,'xl92_'+role,None)
                discard_guide(ctx,obj,curve)
            raise
        return '已创建可编辑曲线；选中曲线按 Tab 编辑后重建'


class XL92Detach(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.detach'
    bl_label = '解除建议引用，保留原曲线'
    bl_description = '恢复图像自动计算。旧曲线留在场景中，可手动隐藏或删除'

    def action(self,ctx):
        for key,_,_ in LAYERS:
            setattr(ctx.scene,'xl92_'+key,None)
        return '原建议曲线保留在场景中，已恢复自动计算'


class XL89Guide(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.create_guide'
    bl_label = '新建手动补线'
    bl_description = '新建空白补线曲线。从局部顶视图进入编辑模式，按住 Ctrl 右键放置控制点'

    def action(self,ctx):
        sc = ctx.scene
        src = sc.xl89_source
        check_source(ctx,src)
        bounds = source_bounds(src)
        if sc.xl89_guide:
            raise ValueError('已有补线，请编辑或先解除引用')
        if not sc.xl89_image:
            raise ValueError('请先选择裂纹图像')
        active,selected = ctx.view_layer.objects.active,tuple(ctx.selected_objects)
        obj = new_curve(ctx,src,bounds,(2,2),'XL 手动补线',[],(.95,.05,.75))
        try:
            obj['xl92_guide'] = True
            sc.xl89_guide = obj
            for item in selected:
                item.select_set(False)
            obj.select_set(True)
            ctx.view_layer.objects.active = obj
        except Exception:
            if sc.xl89_guide==obj:
                sc.xl89_guide = None
            discard_guide(ctx,obj,obj.data)
            for item in selected:
                item.select_set(True)
            ctx.view_layer.objects.active = active
            raise
        return '已选中空白补线。Tab 编辑，Ctrl 右键加点'


class XL92Select(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.select_curve'
    bl_label = '选中曲线'
    kind: EnumProperty(items=[(k,title,'') for k,title,_ in LAYERS]+[('guide','手动补线','')])

    def action(self,ctx):
        obj = getattr(ctx.scene,'xl89_guide' if self.kind=='guide' else 'xl92_'+self.kind)
        if (ctx.mode!='OBJECT' or not obj or obj.type!='CURVE'
                or obj.users_scene[:]!= (ctx.scene,) or ctx.view_layer.objects.get(obj.name)!=obj):
            raise ValueError('请选择当前场景独占且可见的曲线')
        for item in ctx.selected_objects:
            item.select_set(False)
        obj.hide_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
        return '按 Tab 编辑，退出编辑后重建'


class XL89Preview(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.preview'
    bl_label = '预览检测与补线'
    bl_description = '预览彩色线网，不产生碎片。绿为检测，黄为短桥，橙为长桥，紫为手工补线'

    def action(self,ctx):
        sc = ctx.scene
        _,r,parts = layers(ctx)
        h,w = r['gray'].shape
        preview = bpy.data.images.new('XL 裂纹线网预览',width=w,height=h,alpha=True)
        try:
            pix = np.ones((h,w,4),dtype=np.float32)
            pix[:,:,:3] = r['gray'][:,:,None]*(.65/255)
            for mask,color in zip(parts,((.08,.94,.5),(1.,.88,.06),(1.,.38,.02),(1.,.08,.76))):
                pix[mask,:3] = color
            if r.get('center') is not None:
                x,y = r['center']
                pix[max(0,y-4):y+5,x,:3] = 1
                pix[y,max(0,x-4):x+5,:3] = 1
                preview['xl92_uv'] = (x/(w-1),1-y/(h-1))
            preview.pixels.foreach_set(np.ascontiguousarray(pix[::-1]).reshape(-1))
            preview.update()
            preview.pack()
            preview['xl92_preview'] = True
            previous = sc.xl89_preview
            sc.xl89_preview = preview
        except Exception:
            bpy.data.images.remove(preview)
            raise
        if previous and previous.get('xl92_preview') and previous.users==0 and not previous.library:
            try:
                bpy.data.images.remove(previous,do_unlink=False)
            except RuntimeError:
                self.report({'WARNING'},'旧预览仍在使用，已保留')
        return '请在图像编辑器查看 '+preview.name


class XL89Generate(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.generate'
    bl_label = '生成 / 重建薄板碎片'

    def action(self,ctx):
        n,note = batch.apply(ctx,ctx.scene.xl89_source,bpy.data,lambda stage:build(ctx,stage))
        if note:
            self.report({'WARNING'},note)
        wanted = ctx.scene.xl93_target
        if wanted>n:
            self.report({'WARNING'},'目标 %d 块，可用裂纹只支持 %d 块。可补画导线或改用点源。'%(wanted,n))
        return '目标 %s，实际生成 %d 块闭合碎片'%(wanted or '自动',n)


class XL89Restore(CrackAction,bpy.types.Operator):
    bl_idname = 'xl89.restore'
    bl_label = '恢复源面'

    def action(self,ctx):
        src = ctx.scene.xl89_source
        _,note = batch.apply(ctx,src,bpy.data)
        if note:
            self.report({'WARNING'},note)
        return '源面已恢复，编辑曲线保留'


def curve_row(layout,sc,key):
    attr = 'xl89_guide' if key=='guide' else 'xl92_'+key
    row = layout.row(align=True)
    row.prop(sc,attr)
    if getattr(sc,attr):
        row.operator('xl89.select_curve',text='',icon='RESTRICT_SELECT_OFF').kind = key


def draw_controls(layout,context):
    sc = context.scene
    layout.label(text='局部 XY 矩形单面 · 黑底亮裂纹')
    layout.prop(sc,'xl89_source')
    if context.mode != 'OBJECT':
        layout.label(text='退出编辑模式后重建',icon='INFO')
        return
    if not sc.xl89_source:
        return
    if 'xl_imgcrack_id' in sc.xl89_source:
        layout.label(text='实验批次需先在旧版恢复',icon='ERROR')
        return
    layout.prop(sc,'xl92_mode',expand=True)
    layout.template_ID(sc,'xl89_image',open='image.open')
    if sc.xl92_mode=='PHOTO':
        box = layout.box()
        box.prop(sc,'xl89_resolution')
        box.prop(sc,'xl92_short_max')
        box.prop(sc,'xl93_pattern')
        if sc.xl93_pattern!='IMPACT':
            box.prop(sc,'xl93_floor')
            box.label(text='交错亮线不做放射延伸')
        if sc.xl93_pattern!='NETWORK':
            box.prop(sc,'xl92_extend')
        if sc.xl92_extend and sc.xl93_pattern!='NETWORK':
            box.prop(sc,'xl92_auto')
            if not sc.xl92_auto:
                box.prop(sc,'xl92_u')
                box.prop(sc,'xl92_v')
            box.prop(sc,'xl92_gap')
            box.prop(sc,'xl92_edge')
        box.label(text='桥长按长边 1000 像素计')
        box.label(text='推断可能漏接或误接，可手工修正')
    else:
        layout.label(text='蒙版按原尺寸读取，不推断补线')
    layout.operator('xl89.preview',icon='IMAGE_DATA')
    if sc.xl89_preview:
        layout.prop(sc,'xl89_preview')
        uv = sc.xl89_preview.get('xl92_uv')
        if uv and sc.xl92_mode=='PHOTO':
            layout.label(text='上次预览中心 U %.4f  V %.4f'%tuple(uv))
    layout.label(text='绿 检测  ·  黄 短桥  ·  橙 长桥  ·  紫 补线')
    if sc.xl92_mode=='PHOTO':
        layout.operator('xl89.suggest')
        for key,_,_ in LAYERS:
            curve_row(layout,sc,key)
        if any(getattr(sc,'xl92_'+key) for key,_,_ in LAYERS):
            layout.operator('xl89.detach')
    curve_row(layout,sc,'guide')
    if not sc.xl89_guide:
        layout.operator('xl89.create_guide')
    else:
        layout.prop(sc,'xl92_width')
        if guide_mismatch(sc):
            layout.label(text='源面或图像已换，请重选补线',icon='ERROR')
    layout.label(text='Tab 编辑曲线，回物体模式后重建')
    layout.prop(sc,'xl89_depth')
    box = layout.box()
    box.prop(sc,'xl93_target')
    box.label(text='0 自动 · 2 至 128 按裂纹调整')
    if sc.xl92_mode=='MASK':
        box.prop(sc,'xl93_mask_fit')
    if sc.xl92_mode=='PHOTO' or sc.xl93_mask_fit:
        box.prop(sc,'xl93_error')
        box.label(text='0 保留像素边 · 按长边 1000 计')
    token = sc.xl89_source.get(batch.TOKEN)
    record = sc.get(batch.KEY+token) if isinstance(token,str) else None
    if hasattr(record,'get'):
        col = record.get('collection')
        if isinstance(col,bpy.types.Collection):
            wanted = col.get('xl93_target') or '自动'
            actual = len(col.objects)
            box.label(text='上次%s · 目标 %s / 实际 %d'%(col.get('xl93_input',''),wanted,actual))
            if isinstance(wanted,int) and wanted>actual:
                box.label(text='裂纹不足，可补画导线',icon='INFO')
    layout.label(text='共用源面材质 · 不继承原 UV',icon='INFO')
    layout.label(text='限单视图层，源面最多一套 UV')
    layout.label(text='局部 XY 投影，侧壁 UV 重合')
    active = batch.TOKEN in sc.xl89_source
    if active:
        layout.label(text='重建与恢复会移除本批碎片',icon='INFO')
    row = layout.row(align=True)
    make = row.row(align=True)
    make.enabled = sc.xl89_image is not None and not guide_mismatch(sc)
    make.operator('xl89.generate',text='重建碎片' if active else '生成碎片',icon='MOD_EXPLODE')
    if active:
        row.operator('xl89.restore',icon='LOOP_BACK')


def source_poll(sc, obj):
    return (obj.type == 'MESH' and batch.PART not in obj and 'xl_imgcrack_owner' not in obj
            and '_xl_fracture_source' not in obj and tuple(obj.users_scene) == (sc,))


def guide_poll(sc, obj):
    return obj.type == 'CURVE' and tuple(obj.users_scene) == (sc,)


def properties():
    return dict(
        xl93_pattern=EnumProperty(name='线网类型',items=[
            ('AUTO','自动判断','密集亮区采用交错亮线，其他使用撞击放射'),
            ('IMPACT','撞击放射','使用原有暗裂纹与径向补桥'),
            ('NETWORK','交错亮线','适合密集高亮裂纹，不做径向补桥')],default='AUTO'),
        xl93_floor=IntProperty(name='交错亮线下限',default=115,min=32,max=245),
        xl93_target=IntProperty(name='目标片数',description='0 自动，2–128 按裂纹证据合并或保留更细的闭合区。不会凭空补切',default=0,min=0,max=128),
        xl93_error=FloatProperty(name='折线误差（像素）',description='同一段边界仅拟合一次，固定交点和板角。0 关闭',default=2.5,min=0,max=6,precision=2),
        xl93_mask_fit=BoolProperty(name='蒙版也拟合折线',default=False),
        xl89_source=PointerProperty(name='源矩形面',type=bpy.types.Object,poll=source_poll),
        xl89_image=PointerProperty(name='裂纹图像',type=bpy.types.Image),
        xl89_preview=PointerProperty(name='线网预览',type=bpy.types.Image),
        xl_plate_guide_source=PointerProperty(type=bpy.types.Object,options={'HIDDEN'}),
        xl_plate_guide_image=PointerProperty(type=bpy.types.Image,options={'HIDDEN'}),
        xl89_guide=PointerProperty(name='手动补线',type=bpy.types.Object,poll=guide_poll,update=bind_manual),
        xl89_resolution=IntProperty(name='照片长边上限',default=1000,min=128,max=1200),
        xl89_depth=FloatProperty(name='板厚',default=.05,min=.00001),
        xl92_mode=EnumProperty(name='输入',items=[('MASK','黑白蒙版','保持原尺寸，不推断'),
            ('PHOTO','裂纹照片','局部亮度识别，允许编辑推断线')],default='MASK'),
        xl92_auto=BoolProperty(name='估计撞击中心',default=True),
        xl92_u=FloatProperty(name='中心 U（左至右）',default=.5,min=0,max=1,precision=4),
        xl92_v=FloatProperty(name='中心 V（下至上）',default=.5,min=0,max=1,precision=4),
        xl92_extend=BoolProperty(name='允许有图像依据的长桥',default=True),
        xl92_short_max=IntProperty(name='短桥上限',default=12,min=0,max=32),
        xl92_gap=IntProperty(name='内部缺口上限',default=90,min=0,max=200),
        xl92_edge=IntProperty(name='延伸至板边上限',default=150,min=0,max=300),
        xl92_width=IntProperty(name='补线宽度（像素）',default=1,min=1,max=2),
        **{'xl92_'+k:PointerProperty(name=t,type=bpy.types.Object,poll=guide_poll) for k,t,_ in LAYERS})


OPERATORS = (XL89Guide,XL92Select,XL92Suggest,XL92Detach,XL89Preview,XL89Generate,XL89Restore)
_registered = []
_props = []


def register():
    if _registered or any(hasattr(bpy.types.Scene,key) for key in properties()):
        raise RuntimeError('已存在裂纹切割入口，请勿重复注册')
    try:
        for cls in OPERATORS:
            bpy.utils.register_class(cls)
            _registered.append(cls)
        for key,prop in properties().items():
            setattr(bpy.types.Scene,key,prop)
            _props.append(key)
    except Exception:
        unregister()
        raise


def unregister():
    while _props:
        delattr(bpy.types.Scene,_props.pop())
    while _registered:
        bpy.utils.unregister_class(_registered.pop())


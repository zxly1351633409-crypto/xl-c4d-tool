"""Independent image-weighted point source for XL Voronoi.
Volume weights use the UV of the nearest evaluated surface triangle.
"""
import bpy, bmesh, random, math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from .uvtiles import tiles_for_triangles, channel_value

def sample_uv(point, lo, hi):
    if hi.x <= lo.x or hi.y <= lo.y:
        raise ValueError('包围盒 XY 尺寸无效')
    return ((point.x-lo.x)/(hi.x-lo.x), (point.y-lo.y)/(hi.y-lo.y))

def map_uv(coords, offset=(0.,0.), length=(1.,1.), tile=True):
    if any(not math.isfinite(v) for v in (*coords,*offset,*length)) or any(abs(v)<1e-12 for v in length):
        raise ValueError('纹理位置或长度无效')
    u,v=((coords[i]-offset[i])/length[i] for i in range(2))
    if tile:return (u%1,v%1)
    if u<0 or v<0 or u>=1 or v>=1:return None
    return u,v

def generate(source, configs):
    if not configs or sum(int(c['count']) for c in configs) > 10000:
        raise ValueError('点源总数必须为 1 至 10000')
    ev = source.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get())
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        if not bm.faces or any(not e.is_manifold for e in bm.edges):
            raise ValueError('源网格必须闭合')
        tree=BVHTree.FromBMesh(bm)
        lo=Vector([min(v.co[k] for v in bm.verts) for k in range(3)])
        hi=Vector([max(v.co[k] for v in bm.verts) for k in range(3)])
        step=(hi-lo).length*2e-6
        if step<=0: raise ValueError('源网格尺寸无效')
        mesh.calc_loop_triangles()
        tris=list(mesh.loop_triangles)
        uv=mesh.uv_layers.active
        if not uv and any(c.get('mode','SURFACE')=='SURFACE' or (not c.get('grid_sampling') and c.get('projection','LEGACY')=='LEGACY') for c in configs): raise ValueError('源网格缺少活动 UV')
        areas=[t.area for t in tris]
        if not sum(areas): raise ValueError('源网格面积为零')
        def parity(p,d):
            for n in range(256):
                q, normal, face, dist=tree.ray_cast(p,d)
                if q is None: return n%2==1
                if dist<step or abs(normal.dot(d))<1e-5:return False
                p=q+d*step
            return False
        dirs=[Vector(d).normalized() for d in ((1,.327,.217),(-.519,.741,-.423))]
        def project(p):
            # Find closest triangle directly. UV seams follow the selected triangle.
            from mathutils.geometry import closest_point_on_tri, barycentric_transform
            best=None
            for t in tris:
                a,b,c=(mesh.vertices[i].co for i in t.vertices)
                q=closest_point_on_tri(p,a,b,c)
                dist=(q-p).length_squared
                if best is None or dist<best[0]:
                    u=[uv.data[i].uv for i in t.loops]
                    v=barycentric_transform(q,a,b,c,Vector((u[0].x,u[0].y,0)),Vector((u[1].x,u[1].y,0)),Vector((u[2].x,u[2].y,0)))
                    best=(dist,(v.x,v.y))
            return best[1]
        allpoints=[]
        for spec in configs:
            count=int(spec['count'])
            if count<1:raise ValueError('每个点源数量至少为 1')
            image=spec['image']; width,height=image.size
            if width<1 or height<1 or not image.has_data:raise ValueError('图像没有像素数据')
            grid=bool(spec.get('grid_sampling')); channels=image.channels
            if not grid:pixels=list(image.pixels[:])
            if channels<3:raise ValueError('图像通道不足')
            mode=spec.get('mode','SURFACE');channel=spec.get('channel','LUMINANCE')
            if mode not in ('SURFACE','VOLUME') or channel not in ('LUMINANCE','R','G','B','A'):raise ValueError('点源模式或通道无效')
            depth=float(spec.get('depth',0.))
            if not math.isfinite(depth) or depth<0:raise ValueError('采样深度无效')
            base_uv=grid and mode=='SURFACE' and spec.get('grid_rule')=='AXIS_BASE'
            tile_mode=mode=='SURFACE' and not base_uv and (grid or spec.get('count_mode','TOTAL')=='PER_TILE')
            occupied=tiles_for_triangles([[tuple(uv.data[i].uv) for i in t.loops] for t in tris],max_tiles=1000) if tile_mode else []
            if tile_mode and (not occupied or count*len(occupied)+len(allpoints)>10000):raise ValueError('各 UV tile 点数总和超过 10000 或 UV 无面积')
            target=count*len(occupied) if tile_mode else count
            if grid:
                if not base_uv and len(allpoints)+target>500:raise ValueError('格点模式全部图源合计最多 500 点')
                from .grid94 import generate as grid_generate
                samples=grid_generate(spec,mesh,tris,uv,occupied,lo,hi)
                if len(allpoints)+len(samples)>500:raise ValueError('全部点源投射后合计最多 500 点')
                allpoints.extend(samples)
                continue
            quota={t:0 for t in occupied}
            precision=int(spec.get('precision',64))
            if not 1<=precision<=150:raise ValueError('采样精度必须为 1 至 150')
            rng=random.Random(int(spec.get('seed',0)))
            points=[]
            for attempt in range(min(10000000,max(4096,target*precision*64))):
                if mode=='SURFACE':
                    tri=rng.choices(tris,weights=areas,k=1)[0]
                    r=math.sqrt(rng.random()); s=rng.random()
                    weights=(1-r,r*(1-s),r*s)
                    p=sum((mesh.vertices[i].co*w for i,w in zip(tri.vertices,weights)),Vector())
                    coords=sum((uv.data[i].uv*w for i,w in zip(tri.loops,weights)),Vector((0,0)))
                else:
                    p=Vector([rng.uniform(a,b) for a,b in zip(lo,hi)])
                    if not all(parity(p,d) for d in dirs):continue
                    coords=sample_uv(p,lo,hi) if spec.get('projection','LEGACY')=='BOUNDS_XY' else project(p)
                tile_key=(math.floor(coords[0]),math.floor(coords[1])) if tile_mode else None
                if tile_mode and (tile_key not in quota or quota[tile_key]>=count):continue
                mapped=map_uv(coords, (spec.get('offset_u',0.),spec.get('offset_v',0.)), (spec.get('length_u',1.),spec.get('length_v',1.)),spec.get('tile',True))
                if mapped is None:continue
                u,v=mapped
                x=min(width-1,max(0,int(u*width)));y=min(height-1,max(0,int(v*height)))
                i=(y*width+x)*channels
                rgb=pixels[i:i+channels]
                # Blender exposes alpha_mode NONE for images without alpha.
                has_alpha=channels>3 and getattr(image,'alpha_mode','STRAIGHT')!='NONE' and image.depth not in (8,24,48,96)
                value=channel_value(rgb,channel,has_alpha)
                if spec.get('invert',False):value=1-value
                if rng.random()<max(0,min(1,value)):
                    if mode=='SURFACE' and depth:
                        p=p-tri.normal*(rng.random()*depth)
                    points.append(tuple(p))
                    if tile_mode:quota[tile_key]+=1
                    if len(points)==target:break
            if len(points)!=target:raise ValueError('白区采样不足，请检查图像、UV 或点数')
            if len(allpoints)+len(points)>10000:raise ValueError('点源总数超过 10000')
            allpoints.extend(points)
        if len(allpoints)>500 and any(s.get('grid_sampling') for s in configs):raise ValueError('格点模式全部图源合计最多 500 点')
        return allpoints
    finally:
        bm.free()
        bpy.data.meshes.remove(mesh)

def make_point_object(source, configs, name='XL 图像破碎点源'):
    points=generate(source,configs)
    mesh=bpy.data.meshes.new(name)
    try:
        mesh.from_pydata(points,[],[]);mesh.update()
        obj=bpy.data.objects.new(name,mesh)
        try:
            bpy.context.collection.objects.link(obj)
            obj.matrix_world=source.matrix_world.copy()
            return obj
        except Exception:
            bpy.data.objects.remove(obj,do_unlink=True)
            raise
    except Exception:
        if not mesh.users:bpy.data.meshes.remove(mesh)
        raise

class XL_OT_image_voronoi_points(bpy.types.Operator):
    bl_idname='object.xl_image_voronoi_points'
    bl_label='图像破碎点源'
    bl_options={'REGISTER','UNDO'}
    image_name: bpy.props.StringProperty(name='图像')
    count: bpy.props.IntProperty(name='点数',default=8,min=1,max=32)
    seed: bpy.props.IntProperty(name='随机种子',default=0)
    mode: bpy.props.EnumProperty(name='分布',items=[('SURFACE','表面',''),('VOLUME','体积','')])
    channel: bpy.props.EnumProperty(name='通道',items=[('LUMINANCE','亮度',''),('R','红',''),('G','绿',''),('B','蓝',''),('A','透明度','')])
    invert: bpy.props.BoolProperty(name='反相',default=False)
    @classmethod
    def poll(cls,context):
        return bool(context.object and context.object.type=='MESH')
    def invoke(self,context,event):
        return context.window_manager.invoke_props_dialog(self)
    def draw(self,context):
        self.layout.prop_search(self,'image_name',bpy.data,'images')
        for key in ('count','seed','mode','channel','invert'):
            self.layout.prop(self,key)
    def execute(self,context):
        image=bpy.data.images.get(self.image_name)
        if image is None:
            self.report({'ERROR'},'请选择有效图像')
            return {'CANCELLED'}
        try:
            obj=make_point_object(context.object,[dict(image=image,count=self.count,seed=self.seed,mode=self.mode,channel=self.channel,invert=self.invert)])
        except (ValueError,RuntimeError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        self.report({'INFO'},f'已创建点源「{obj.name}」')
        return {'FINISHED'}

def register():
    bpy.utils.register_class(XL_OT_image_voronoi_points)

def unregister():
    bpy.utils.unregister_class(XL_OT_image_voronoi_points)



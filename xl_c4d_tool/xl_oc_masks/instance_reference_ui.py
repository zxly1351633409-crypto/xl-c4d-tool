"""Explicit Octane instance-image tools. No Octane dependency or global handlers."""
import bpy
from bpy.props import StringProperty
from pathlib import Path


def source_warning(image):
    if image is None or image.source != 'FILE' or image.packed_file or image.packed_files:
        return ''
    path = image.filepath_raw
    if path.startswith('//') and not (image.library or bpy.data.filepath):
        return '工程尚未保存，无法核对相对路径'
    try:
        if not path or not Path(bpy.path.abspath(path, library=image.library)).is_file():
            return '外部图片路径不可用，缓存可能仅在本次会话有效'
    except (OSError, ValueError, RuntimeError):
        return '无法核对外部图片路径'
    return ''



def target(ctx):
    from . import tree
    t = tree(ctx)
    node = t.nodes.active if t else None
    if node and node.select and node.bl_idname == 'OctaneInstanceColor':
        return node
    return None


def describe(node):
    im = node.image
    if im is None:
        return '未绑定参考图，可手动补图'
    warning = source_warning(im)
    if warning:
        return f'{im.name} · {warning}，保留原绑定'
    if min(im.size) <= 0:
        return '已绑定但图片不可用，请检查原文件。保留现有绑定'
    return f'{im.name} · {im.size[0]}×{im.size[1]} · {im.colorspace_settings.name}'


def _verify(node, image):
    if node.image != image:
        raise RuntimeError('参考图绑定读回失败')


def bind_missing_image(node, image):
    if node.bl_idname != 'OctaneInstanceColor' or not node.id_data.is_editable:
        raise ValueError('请选择可编辑的 OC 实例颜色节点')
    if node.image is not None:
        raise ValueError('已有绑定，保留原图')
    warning = source_warning(image)
    if warning:
        raise ValueError(warning)
    if not image or image.source not in {'FILE', 'GENERATED'} or min(image.size) <= 0:
        raise ValueError('请选择可用的静态图片或生成图像')
    try:
        node.image = image
        _verify(node, image)
    except Exception:
        node.image = None
        raise


class XL_OT_instance_check(bpy.types.Operator):
    bl_idname = 'node.xl_instance_reference_check'
    bl_label = '检查 OC 实例参考图'
    bl_description = '只读取活动实例颜色节点的图像、尺寸和色彩空间'

    @classmethod
    def poll(cls, ctx):
        return target(ctx) is not None

    def execute(self, ctx):
        self.report({'INFO'}, describe(target(ctx)))
        return {'FINISHED'}


class XL_OT_instance_fill(bpy.types.Operator):
    bl_idname = 'node.xl_instance_reference_fill'
    bl_label = '补入 OC 实例参考图'
    bl_description = '手动选择已有图片，仅补入空节点，保留现有绑定和渲染设置'
    bl_options = {'UNDO'}
    image_name: StringProperty(name='参考图', options={'SKIP_SAVE'})
    token: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, ctx):
        n = target(ctx)
        return n is not None and n.image is None

    def invoke(self, ctx, event):
        self.token = str(target(ctx).as_pointer())
        self.image_name = ''
        return ctx.window_manager.invoke_props_dialog(self)

    def draw(self, ctx):
        self.layout.prop_search(self, 'image_name', bpy.data, 'images')

    def execute(self, ctx):
        n = target(ctx)
        try:
            if not n or (self.token and self.token != str(n.as_pointer())):
                raise ValueError('活动节点已改变，请重新选择')
            images = [im for im in bpy.data.images if im.name == self.image_name]
            if len(images) != 1:
                raise ValueError('请指定唯一的已有图片')
            bind_missing_image(n, images[0])
        except Exception as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


CLASSES = (XL_OT_instance_check, XL_OT_instance_fill)


def draw_reference(layout, ctx):
    n = target(ctx)
    if n is None:
        return
    col = layout.column(align=True)
    col.operator_context = 'INVOKE_DEFAULT'
    col.operator(XL_OT_instance_check.bl_idname)
    if n.image is None:
        col.operator(XL_OT_instance_fill.bl_idname)

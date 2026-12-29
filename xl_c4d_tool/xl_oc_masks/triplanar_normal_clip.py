"""Optional neutral CLIP fill for opaque, linear tangent normal maps. Requires XL 145."""
import bpy
from .triplanar_rgba import build_rgba, remove_rgba


def build_normal_clip(tree, source, asset_loader):
    """Generate a new RGBA instance with an extra encoded normal color, never rewire old nodes."""
    if not source or source.type != 'TEX_IMAGE' or not source.image:
        raise ValueError('请选中不透明的法线贴图')
    image = source.image
    if source.extension != 'CLIP' or source.interpolation not in {'Closest', 'Linear'}:
        raise ValueError('请使用裁剪边界和线性或最近邻插值')
    if image.source not in {'FILE', 'GENERATED'} or not image.colorspace_settings.is_data:
        raise ValueError('仅支持非彩色静态法线贴图')
    # Packed images can stay lazy after reopening. Query dimensions first,
    # without reloading the image or discarding edits to a shared buffer.
    if min(image.size) <= 0 or not image.has_data or image.channels != 4:
        raise ValueError('图片未载入或通道格式不支持')
    # Alpha must measure only the sampler footprint. Never infer opacity from
    # an arbitrary packed channel, or alter the shared image alpha mode.
    if image.depth not in (24, 48, 96):
        import numpy as np
        count = len(image.pixels)
        if not count or count > 4096*4096*4:
            raise ValueError('含 Alpha 的法线图超过本工具的 16 兆像素校验范围')
        data = np.empty(count, dtype=np.float32)
        image.pixels.foreach_get(data)
        if not np.all(data[3::4] == 1.0):
            raise ValueError('Alpha 包含数据，请使用不透明的法线图')
        del data
    result = build_rgba(tree, source, asset_loader)
    try:
        node = result['node']
        group = node.node_tree
        out = next(n for n in group.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output)
        rgb = out.inputs['颜色'].links[0].from_socket
        coverage = out.inputs['Alpha'].links[0].from_socket
        out.location = (2040, 0)
        residual = group.nodes.new('ShaderNodeVectorMath')
        residual.operation = 'SUBTRACT'
        residual.label = '图外覆盖率'
        residual.location = (1410, -670)
        residual.inputs[0].default_value = (1,1,1)
        group.links.new(coverage, residual.inputs[1])
        fill = group.nodes.new('ShaderNodeVectorMath')
        fill.operation = 'MULTIPLY_ADD'
        fill.location = (1710, -380)
        fill.label = '图外补平坦法线'
        fill.inputs[1].default_value = (.5,.5,1)
        group.links.new(residual.outputs[0], fill.inputs[0])
        group.links.new(rgb, fill.inputs[2])
        group.interface.new_socket(name='法线颜色', in_out='OUTPUT', socket_type='NodeSocketColor')
        group.links.new(fill.outputs[0],out.inputs['法线颜色'])
        node.label = '三平面 · 裁剪法线颜色'
        result.update(output=node.outputs['颜色'],alpha=node.outputs['Alpha'],normal_color=node.outputs['法线颜色'])
        return result
    except Exception:
        remove_rgba(tree, result)
        raise


class XL_OT_triplanar_normal_clip(bpy.types.Operator):
    """仅适用于不透明的非彩色法线图。图外补平坦法线，输出编码颜色，需另接法线转换"""
    bl_idname = 'node.xl_triplanar_normal_clip'
    bl_label = '三平面 · 裁剪法线颜色'
    bl_options = {'REGISTER','UNDO'}

    def execute(self, context):
        from . import asset
        from .quick_tools import active, origin_below, choose
        tree, source = active(context)
        if not tree or not source:
            self.report({'WARNING'}, '请选中法线图像节点')
            return {'CANCELLED'}
        selected = [n for n in tree.nodes if n.select]
        result = None
        try:
            xy = origin_below(tree, list(tree.nodes), source)
            result = build_normal_clip(tree, source, asset)
            result['node'].location = xy
            choose(tree, result['node'])
        except Exception as exc:
            if result:
                remove_rgba(tree, result)
            for node in tree.nodes:
                node.select = node in selected
            tree.nodes.active = source
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

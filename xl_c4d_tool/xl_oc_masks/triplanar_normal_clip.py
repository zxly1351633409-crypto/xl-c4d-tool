"""Optional neutral CLIP fill for opaque, linear tangent normal maps. Requires XL 145."""
import bpy
from .triplanar_rgba import build_rgba, remove_rgba


def _hard_output(group, out, result):
    # For opaque linear CLIP, RGB / coverage restores the clamped edge
    # texel. Test U and V geometrically, including two-edge corners.
    link=group.links.new
    base=out.inputs['颜色'].links[0].from_node
    def new(kind,x,y):
        n=group.nodes.new('ShaderNode'+kind)
        n.location=(x,y)
        return n
    mix=new('Group',1860,-1520)
    from .border_blend import patch_border
    private=base.node_tree.copy()
    result['loaded_groups'].insert(-1,private)
    private.name='XL_黑边法线方向混合'
    private.use_fake_user=False
    if private.asset_data:private.asset_clear()
    patch_border(private)
    mix.node_tree=private
    mix.label='黑边法线混合'
    for key in ('坐标空间','混合角度'):
        link(base.inputs[key].links[0].from_socket,mix.inputs[key])
    for i,axis in enumerate('XYZ'):
        y=-1390-i*580
        tex=base.inputs['正'+axis+'纹理'].links[0].from_node
        uv=tex.inputs['Vector'].links[0].from_socket
        sub=new('VectorMath',420,y)
        sub.operation='SUBTRACT'
        sub.inputs[1].default_value=(.5,.5,0)
        link(uv,sub.inputs[0])
        ab=new('VectorMath',620,y)
        ab.operation='ABSOLUTE'
        link(sub.outputs[0],ab.inputs[0])
        sep=new('SeparateXYZ',820,y)
        link(ab.outputs[0],sep.inputs[0])
        peak=new('Math',1020,y)
        peak.operation='MAXIMUM'
        link(sep.outputs[0],peak.inputs[0])
        link(sep.outputs[1],peak.inputs[1])
        inside=new('Math',1220,y)
        inside.operation='LESS_THAN'
        inside.inputs[1].default_value=.5
        link(peak.outputs[0],inside.inputs[0])
        scale=new('Math',1420,y)
        scale.operation='DIVIDE'
        link(inside.outputs[0],scale.inputs[0])
        link(tex.outputs['Alpha'],scale.inputs[1])
        result=new('VectorMath',1620,y)
        result.operation='SCALE'
        link(tex.outputs[0],result.inputs[0])
        link(scale.outputs[0],result.inputs[3])
        for sign in '正负':
            link(result.outputs[0],mix.inputs[sign+axis+'纹理'])
    group.interface.new_socket(name='黑边法线颜色',in_out='OUTPUT',socket_type='NodeSocketColor')
    out.location.x=2220
    link(mix.outputs['颜色'],out.inputs['黑边法线颜色'])
    group['xl_hard_border']=1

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
        group['xl_clip_normal'] = 1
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
        _hard_output(group, out, result)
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

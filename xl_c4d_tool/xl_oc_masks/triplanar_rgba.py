"""Opt-in RGBA projection for XL 3.5.144. Run in an UNDO operator."""
import bpy
from .triplanar_wiring import build_triplanar_from_image


def remove_rgba(tree, result):
    for node in reversed(result['nodes']):
        if node.id_data == tree:
            tree.nodes.remove(node)
    for group in reversed(result['loaded_groups']):
        if group.users == 0:
            bpy.data.node_groups.remove(group)


def build_rgba(tree, source, asset_loader):
    """Create one independent instance. No existing links are redirected."""
    if not tree or tree.bl_idname != 'ShaderNodeTree' or not tree.is_editable:
        raise ValueError('需要可编辑着色节点树')
    if not source or source not in tree.nodes.values() or source.bl_idname != 'ShaderNodeTexImage' or not source.image:
        raise ValueError('请选中带图片的图像纹理')
    if source.image.source not in {'FILE','GENERATED'}:
        raise ValueError('仅支持静态图片或生成图像')
    result = dict(nodes=[], loaded_groups=[])
    group = bpy.data.node_groups.new('XL_三平面贴图_RGBA', 'ShaderNodeTree')
    result['loaded_groups'].append(group)
    try:
        def load(index):
            asset, fresh = asset_loader(index)
            if fresh and asset:
                result['loaded_groups'].insert(0, asset)
            if not asset or asset == tree or asset.contains_tree(tree):
                raise ValueError('缺失节点组或递归接线')
            return asset, False

        proxy = group.nodes.new('ShaderNodeTexImage')
        for attr in ('image', 'interpolation', 'extension', 'label'):
            setattr(proxy, attr, getattr(source, attr))
        base = build_triplanar_from_image(group, proxy, load)
        group.nodes.remove(proxy)
        color, projection = base['triplanar'], base['projection']
        alpha = group.nodes.new('ShaderNodeGroup')
        alpha.node_tree = color.node_tree
        alpha.label = '透明度混合'
        alpha.location = (1100, -530)
        inp = group.nodes.new('NodeGroupInput')
        inp.location = (-120, 230)
        out = group.nodes.new('NodeGroupOutput')
        out.location = (1480, 0)
        link = group.links.new
        for item in projection.node_tree.interface.items_tree:
            if item.item_type != 'SOCKET' or item.in_out != 'INPUT':
                continue
            if item.name == '坐标空间':
                continue
            socket = group.interface.new_socket(name=item.name, in_out='INPUT', socket_type=item.socket_type)
            socket.from_socket(projection, projection.inputs[item.name])
            link(inp.outputs[item.name], projection.inputs[item.name])
        for key in ('混合角度','坐标空间'):
            original = color.inputs[key]
            socket = group.interface.new_socket(name=key, in_out='INPUT', socket_type=next(i.socket_type for i in color.node_tree.interface.items_tree if i.item_type=="SOCKET" and i.identifier==original.identifier))
            socket.from_socket(color, original)
            socket.default_value = original.default_value
            for target in (color,alpha,projection) if key == '坐标空间' else (color,alpha):
                link(inp.outputs[key], target.inputs[key])
        for axis, image in zip('XYZ',base['images']):
            image.width = 240
            for sign in '正负':
                link(image.outputs['Alpha'], alpha.inputs[sign+axis+'纹理'])
        for name, kind, node in [('颜色','NodeSocketColor',color),('Alpha','NodeSocketFloat',alpha)]:
            group.interface.new_socket(name=name, in_out='OUTPUT', socket_type=kind)
            link(node.outputs['颜色'],out.inputs[name])
        node=tree.nodes.new('ShaderNodeGroup')
        result['nodes'].append(node)
        node.node_tree=group
        node.location=(source.location.x+340,source.location.y)
        node.width=260
        node.label='三平面 · '+source.image.name
        result.update(node=node, output=node.outputs['颜色'], alpha=node.outputs['Alpha'])
        return result
    except Exception:
        remove_rgba(tree,result)
        raise



class XL_OT_triplanar_rgba(bpy.types.Operator):
    """使用同一投影和混合角度输出颜色与 Alpha，保留原图和原有接线"""
    bl_idname = 'node.xl_triplanar_rgba'
    bl_label = '三平面贴图（含 Alpha）'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import asset
        from .instance_image_helper import image_dimensions
        from .quick_tools import active, remember, choose, origin_below
        tree, source = active(context)
        if not source or source.type != 'TEX_IMAGE' or not source.image:
            self.report({'WARNING'}, '请选中带图片的图像纹理节点')
            return {'CANCELLED'}
        before, _, selection, active_node = remember(tree)
        result = None
        try:
            image_dimensions(source.image)
            xy = origin_below(tree, before, source)
            result = build_rgba(tree, source, asset)
            result['node'].location = xy
            choose(tree, result['node'])
        except Exception as exc:
            if result is not None:
                remove_rgba(tree, result)
            for node in before:
                node.select = node in selection
            tree.nodes.active = active_node
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

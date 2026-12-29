"""Isolated helper: create instance-image mapping without rewiring the source."""
import bpy

def image_dimensions(image):
    if image is None:
        raise ValueError('所选图像纹理没有图片')
    width, height = (int(image.size[0]), int(image.size[1]))
    if width <= 0 or height <= 0:
        raise ValueError('图片尺寸为零，无法创建实例坐标')
    return width, height

def add_instance_image(tree, source_node, asset_loader):
    """Return (coordinate_node, image_node); loader is existing asset(idx)->(group,fresh)."""
    if tree is None or tree.bl_idname != 'ShaderNodeTree' or not tree.is_editable:
        raise ValueError('需要可编辑的着色器节点树')
    if source_node is None or source_node.id_data != tree or source_node.bl_idname != 'ShaderNodeTexImage':
        raise ValueError('请选择当前节点树中的图像纹理')
    width, height = image_dimensions(source_node.image)
    created=[];group=None;fresh=False
    try:
        group,fresh=asset_loader(12)
        if group is None or group == tree or group.contains_tree(tree):
            raise ValueError('实例图像坐标组不可用')
        coord=tree.nodes.new('ShaderNodeGroup');created.append(coord);coord.node_tree=group
        coord.inputs['图像宽度'].default_value=width;coord.inputs['图像高度'].default_value=height
        tex=tree.nodes.new('ShaderNodeTexImage');created.append(tex);tex.image=source_node.image
        tex.interpolation='Closest';tex.extension='EXTEND'
        coord.location=(source_node.location.x,source_node.location.y-350)
        tex.location=(source_node.location.x+330,source_node.location.y-350)
        tree.links.new(coord.outputs['坐标'],tex.inputs['Vector'])
        return coord,tex
    except Exception:
        for node in reversed(created):tree.nodes.remove(node)
        if fresh and group is not None and group.users==0 and group.library is None:
            bpy.data.node_groups.remove(group)
        raise

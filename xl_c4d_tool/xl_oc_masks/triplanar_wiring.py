"""Isolated XL triplanar wiring helper. Call from an operator with {'UNDO'}.

asset_loader(index) returns (node_group, was_created), like xl_oc_masks.asset.
No registration, UI, image mutation, or rewiring of existing nodes is performed.
"""

def build_triplanar_from_image(tree, source, asset_loader):
    if tree is None or getattr(tree, 'bl_idname', None) != 'ShaderNodeTree':
        raise ValueError('需要材质着色节点树')
    if source is None or source not in tree.nodes.values() or source.bl_idname != 'ShaderNodeTexImage' or source.image is None:
        raise ValueError('请选中带图片的图像纹理节点')
    if source.image.source != 'FILE' and source.image.source != 'GENERATED':
        raise ValueError('仅支持静态文件或生成图像')
    created=[]; loaded=[]
    try:
        for idx in (8,3):
            group,is_new=asset_loader(idx)
            if group is None: raise RuntimeError('XL 节点组不可用')
            if is_new: loaded.append(group)
            node=tree.nodes.new('ShaderNodeGroup');created.append(node);node.node_tree=group
        projection,tri=created;projection.label='三平面投影';tri.label='三平面混合'
        projection.location=(source.location.x+300,source.location.y)
        tri.location=(source.location.x+1100,source.location.y)
        for i,axis in enumerate('XYZ'):
            image=tree.nodes.new('ShaderNodeTexImage');created.append(image)
            image.label=axis+' 轴 · '+source.label;image.image=source.image
            image.interpolation=source.interpolation;image.extension=source.extension
            image.projection='FLAT';image.location=(source.location.x+650,source.location.y-i*300)
            tree.links.new(projection.outputs[axis+'投影向量'],image.inputs['Vector'])
            for sign in '正负':tree.links.new(image.outputs['Color'],tri.inputs[sign+axis+'纹理'])
        projection.inputs['坐标空间'].default_value=0;tri.inputs['坐标空间'].default_value=0
        return {'projection':projection,'triplanar':tri,'images':created[2:],'nodes':created,'loaded_groups':loaded,'output':tri.outputs['颜色']}
    except Exception:
        for node in reversed(created):
            if node.id_data == tree: tree.nodes.remove(node)
        import bpy
        for group in reversed(loaded):
            if group.users==0: bpy.data.node_groups.remove(group)
        raise


def remove_triplanar_wiring(tree, result):
    """Remove only nodes returned by this invocation; optionally unused loaded groups."""
    for node in reversed(result['nodes']):
        if node.id_data == tree: tree.nodes.remove(node)
    import bpy
    for group in reversed(result.get('loaded_groups', [])):
        if group.users==0: bpy.data.node_groups.remove(group)

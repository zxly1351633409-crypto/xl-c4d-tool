from .animated_inputs import has_animation


def has_axis_animation(tree, coord, enabled, axis):
    paths = {enabled.path_from_id('default_value')}
    if axis != 'WORLD' and coord.is_linked:
        mapping = coord.links[0].from_node
        if mapping.type == 'MAPPING' and mapping.get('xl_wood_axis'):
            paths.add(mapping.inputs['Rotation'].path_from_id('default_value'))
    return has_animation(tree, paths)

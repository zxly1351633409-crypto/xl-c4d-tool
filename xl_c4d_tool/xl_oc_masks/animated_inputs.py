"""Read-only inspection of existing action slots, NLA clips and drivers."""


def _clips(strips):
    for strip in strips:
        if strip.type == 'META':
            yield from _clips(strip.strips)
        elif strip.type == 'CLIP' and strip.action:
            yield strip


def has_animation(tree, paths):
    data = tree.animation_data
    if not data:
        return False
    if any(curve.data_path in paths for curve in data.drivers):
        return True
    bindings = [data] if data.action else []
    for track in data.nla_tracks:
        bindings.extend(_clips(track.strips))
    for binding in bindings:
        slot = binding.action_slot
        if slot is None:
            continue
        for layer in binding.action.layers:
            for strip in layer.strips:
                if strip.type != 'KEYFRAME':
                    continue
                bag = strip.channelbag(slot)
                if bag and any(curve.data_path in paths for curve in bag.fcurves):
                    return True
    return False



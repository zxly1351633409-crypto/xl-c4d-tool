"""Detach only animation data still shared by an original group and its copy."""
import bpy


def _bindings(animation):
    if not animation:
        return
    if animation.action:
        yield animation

    def walk(strips):
        for strip in strips:
            if strip.type == 'CLIP' and strip.action:
                yield strip
            elif strip.type == 'META':
                yield from walk(strip.strips)

    for track in animation.nla_tracks:
        yield from walk(track.strips)


def isolate_actions(original, duplicate, created):
    """Call on the final unassigned copy. Preserve repeated strips and action slots."""
    source = original.animation_data
    if not source:
        return
    if source.use_tweak_mode:
        raise ValueError('请先退出非线性动画微调模式')
    target = duplicate.animation_data
    owners = list(_bindings(source))
    bindings = list(_bindings(target))
    if len(owners) != len(bindings):
        raise ValueError('复制后动画片段数不同，保留原组')
    originals = {owner.action for owner in owners}
    copies = {}
    for binding in bindings:
        action = binding.action
        if action not in originals:
            continue
        slot_id = binding.action_slot.identifier if binding.action_slot else None
        if action not in copies:
            copy = action.copy()
            created.append(copy)
            copy.use_fake_user = False
            copies[action] = copy
        copy = copies[action]
        binding.action = copy
        # Assigning an action may automatically activate a formerly unbound slot.
        if slot_id is None:
            binding.action_slot = None
        else:
            slot = next((s for s in copy.slots if s.identifier == slot_id), None)
            if not slot:
                raise ValueError('无法匹配原动画槽，保留原组')
            binding.action_slot = slot
        if (binding.action != copy or (binding.action_slot.identifier if binding.action_slot else None) != slot_id):
            raise ValueError('动画绑定未保留，保留原组')


def discard_unused(created):
    for action in created:
        if action.users == 0:
            bpy.data.actions.remove(action)

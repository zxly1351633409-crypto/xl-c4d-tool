"""Load the current XL asset from the original material assistant button."""


def create_oc_falloff_group():
    from ..xl_oc_masks import asset

    group, _ = asset(1)
    return group

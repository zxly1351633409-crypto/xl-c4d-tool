"""Verify the native libraries in a clean Blender process. Does not save a file."""
import hashlib
import json
from pathlib import Path

import bpy
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild import graph_id

def validate(root):
    expected = json.loads((root / 'results.json').read_bytes())
    for item in (root / 'SHA256SUMS').read_text('utf-8').splitlines():
        digest, relative = item.split('  ', 1)
        path = (root / relative).resolve()
        assert root in path.parents and hashlib.sha256(path.read_bytes()).hexdigest() == digest, relative
    for folder, file, count in (('', 'XL_Dirt_17.blend', 1), ('xl_oc_masks', 'XL_OC_Assets.blend', 9)):
        with bpy.data.libraries.load(str(root / folder / file), link=False) as (src, dst):
            names = [name for name in src.node_groups if name.startswith('XL_OC_')]
            assert len(names) == count and 'XL_OC_污渍' in names
            dst.node_groups = list(names)
        group = dst.node_groups[names.index('XL_OC_污渍')]
        assert group['xl_oc_revision'] == 'oc2027.1-r17'
        assert not group.library and not group.animation_data
        assert graph_id(group) == expected['structure'], file
        assert all(n.type != 'UNDEFINED' for g in dst.node_groups for n in g.nodes)
        print(file, count, 'groups checked')

    expected = json.loads((root / 'falloff_results.json').read_bytes())
    for path in [root / 'XL_Falloff_18.blend', root / 'xl_oc_masks' / 'XL_OC_Assets.blend']:
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            assert 'XL_OC_衰减' in src.node_groups
            dst.node_groups = ['XL_OC_衰减']
        group = dst.node_groups[0]
        assert group['xl_oc_revision'] == 'oc2027.1-r18'
        assert graph_id(group) == expected['structure']
        switch = next(n for n in group.nodes if n.bl_idname == 'GeometryNodeMenuSwitch')
        assert [i.name for i in switch.enum_items] == ['视角', '方向 90°', '方向 180°']
        print(path.name, 'falloff checked')

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    validate(root)

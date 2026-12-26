"""Rebuild the editable Falloff Map on Blender 5.3."""
from pathlib import Path
import json
import sys
import bpy

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from masks import fall
from polish import layout
from rebuild import graph_id


def rebuild(output):
    if output.exists() or output.suffix.lower() != '.blend':
        raise ValueError('Choose a new .blend file')
    group = fall()
    layout(group)
    group['xl_oc_revision'] = 'oc2027.1-r18'
    group.default_group_node_width = 286
    group.asset_mark()
    group.asset_data.description = group.description
    expected = json.loads((ROOT / 'falloff_results.json').read_bytes())
    assert graph_id(group) == expected['structure']
    bpy.data.libraries.write(str(output), {group}, fake_user=True, compress=True)
    return group


if __name__ == '__main__':
    rebuild(Path(sys.argv[sys.argv.index('--') + 1]).resolve())

"""C4D 节点组资产库与目录数据。"""

from __future__ import annotations

import json
import os

import bpy

from .library_catalog import enrich_item, grouped_items
from .paths import CATALOGS_DIR, NODE_LIBRARIES_DIR


ASSET_BLEND = str(NODE_LIBRARIES_DIR / "c4d_node_library.blend")
MANIFEST_PATH = str(CATALOGS_DIR / "node_groups.json")

_manifest_cache = None
_group_revision_cache = {}
GROUP_REVISION_KEY = "xl_c4d_tool_asset_revision"

# Appending a root node tree does not reliably preserve ID-only metadata on
# referenced dependencies. These are implementation details of the public
# symmetry asset and must remain private and persistent in the destination file.
_PRIVATE_DEPENDENCY_NAMES = {
    "XL_对称_平面双实例核心_3_5_5",
    "XL_对称_单物体固定中心核心_3_5_7",
    "XL_对称_参考核心_20260620",
}


def _normalize_private_dependencies(root_group):
    """Restore private dependency invariants after Blender appends an asset."""
    if root_group is None:
        return
    for node in root_group.nodes:
        dependency = getattr(node, "node_tree", None)
        if dependency is None or dependency.name not in _PRIVATE_DEPENDENCY_NAMES:
            continue
        dependency["xl_private_core"] = True
        dependency.use_fake_user = True
        if dependency.asset_data is not None:
            dependency.asset_clear()


def _resolve_asset_blend():
    """返回 3.5.9 规范目录中的可移植节点资产库。"""
    if os.path.isfile(ASSET_BLEND):
        return ASSET_BLEND
    raise FileNotFoundError(
        "节点资产库未随插件完整安装。请确认 ZIP 内的 "
        f"assets/node_libraries 文件夹没有被过滤；已检查：{ASSET_BLEND}"
    )


def _asset_contains_group(asset_blend, group_name):
    """Read the asset index before touching a stale group in the user file."""
    try:
        with bpy.data.libraries.load(asset_blend, link=False) as (source, _target):
            return group_name in source.node_groups
    except (OSError, RuntimeError) as exc:
        raise RuntimeError(f"无法读取节点资产库 {asset_blend}：{exc}") from exc


def load_modifier_manifest(force=False):
    global _manifest_cache, _group_revision_cache
    if _manifest_cache is not None and not force:
        return _manifest_cache
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8") as stream:
            payload = json.load(stream)
        raw_items = payload.get("groups", [])
        _manifest_cache = [enrich_item(item) for item in raw_items]
        _group_revision_cache = {
            item["name"]: item["revision"]
            for item in raw_items
            if item.get("name") and item.get("revision")
        }
    except (OSError, ValueError, TypeError):
        _manifest_cache = []
        _group_revision_cache = {}
    return _manifest_cache


def expected_group_revision(group_name):
    load_modifier_manifest()
    return _group_revision_cache.get(group_name)


def _unique_backup_name(group_name):
    stem = f"{group_name} [旧版备份]"
    if bpy.data.node_groups.get(stem) is None:
        return stem
    index = 2
    while bpy.data.node_groups.get(f"{stem} {index}") is not None:
        index += 1
    return f"{stem} {index}"



# Cone support identity baseline from independently reviewed Source53.
_CONE_SUPPORT_BASELINE = [{'basis': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
  'face_count': 1,
  'mesh': {'attributes': {'.corner_edge': {'data_type': 'INT', 'domain': 'CORNER', 'values': [1, 2, 0]},
                          '.corner_vert': {'data_type': 'INT', 'domain': 'CORNER', 'values': [0, 1, 2]},
                          '.edge_verts': {'data_type': 'INT32_2D',
                                          'domain': 'EDGE',
                                          'values': [[0, 2], [0, 1], [1, 2]]},
                          '.select_edge': {'data_type': 'BOOLEAN', 'domain': 'EDGE', 'values': [True, True, True]},
                          '.select_poly': {'data_type': 'BOOLEAN', 'domain': 'FACE', 'values': [True]},
                          '.select_vert': {'data_type': 'BOOLEAN', 'domain': 'POINT', 'values': [True, True, True]},
                          'cone_dynamic_corner': {'data_type': 'INT', 'domain': 'POINT', 'values': [0, 1, 2]},
                          'position': {'data_type': 'FLOAT_VECTOR',
                                       'domain': 'POINT',
                                       'values': [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]},
                          'sharp_face': {'data_type': 'BOOLEAN', 'domain': 'FACE', 'values': [True]}},
           'corner_normals': [[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]],
           'edges': [{'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [0, 2]},
                     {'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [0, 1]},
                     {'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [1, 2]}],
           'faces': [{'hide': False,
                      'loop_indices': [0, 1, 2],
                      'material_index': 0,
                      'normal': [0.0, 0.0, 1.0],
                      'select': True,
                      'smooth': False,
                      'vertices': [0, 1, 2]}],
           'has_custom_normals': False,
           'materials': [],
           'vertex_normals': [[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]],
           'vertices': [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]},
  'mesh_writable': {'asset_data': None,
                    'auto_texspace': True,
                    'radial_symmetry': [1, 1, 1],
                    'remesh_mode': 'VOXEL',
                    'remesh_voxel_adaptivity': 0.0,
                    'remesh_voxel_size': 0.10000000149011612,
                    'tag': False,
                    'texco_mesh': None,
                    'texspace_location': [0.0, 0.0, 0.0],
                    'texspace_size': [1.0, 1.0, 1.0],
                    'texture_mesh': None,
                    'use_auto_texspace': True,
                    'use_extra_user': False,
                    'use_fake_user': False,
                    'use_mirror_topology': False,
                    'use_mirror_vertex_groups': True,
                    'use_mirror_x': False,
                    'use_mirror_y': False,
                    'use_mirror_z': False,
                    'use_paint_bone_selection': True,
                    'use_paint_mask': False,
                    'use_paint_mask_vertex': False,
                    'use_remesh_fix_poles': False,
                    'use_remesh_preserve_attributes': True,
                    'use_remesh_preserve_volume': True,
                    'uv_layer_clone': None,
                    'uv_layer_clone_index': 0,
                    'uv_layer_stencil': None,
                    'uv_layer_stencil_index': 0},
  'node': 'Object Info',
  'object_writable': {'active_material': None,
                      'active_material_index': 0,
                      'active_selection_set': 0,
                      'active_shape_key_index': 0,
                      'add_rest_position_attribute': False,
                      'asset_data': None,
                      'color': [1.0, 1.0, 1.0, 1.0],
                      'data': {'name': 'cone_dynamic_tri_template_mesh', 'rna_type': 'Mesh'},
                      'delta_location': [0.0, 0.0, 0.0],
                      'delta_rotation_euler': [0.0, 0.0, 0.0],
                      'delta_rotation_quaternion': [1.0, 0.0, 0.0, 0.0],
                      'delta_scale': [1.0, 1.0, 1.0],
                      'dimensions': [0.0, 0.0, 0.0],
                      'display_bounds_type': 'BOX',
                      'display_type': 'TEXTURED',
                      'empty_display_size': 1.0,
                      'empty_display_type': 'PLAIN_AXES',
                      'empty_image_depth': 'DEFAULT',
                      'empty_image_offset': [0.0, 0.0],
                      'empty_image_side': 'DOUBLE_SIDED',
                      'hide_probe_plane': False,
                      'hide_probe_sphere': False,
                      'hide_probe_volume': False,
                      'hide_render': True,
                      'hide_select': True,
                      'hide_surface_pick': False,
                      'hide_viewport': False,
                      'instance_collection': None,
                      'instance_faces_scale': 1.0,
                      'instance_type': 'NONE',
                      'is_holdout': False,
                      'is_shadow_catcher': False,
                      'lightgroup': '',
                      'location': [0.0, 0.0, 0.0],
                      'lock_location': [False, False, False],
                      'lock_rotation': [False, False, False],
                      'lock_rotation_w': False,
                      'lock_rotations_4d': True,
                      'lock_scale': [False, False, False],
                      'matrix_basis': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'matrix_local': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'matrix_parent_inverse': [[1.0, 0.0, 0.0, 0.0],
                                                [0.0, 1.0, 0.0, 0.0],
                                                [0.0, 0.0, 1.0, 0.0],
                                                [0.0, 0.0, 0.0, 1.0]],
                      'matrix_world': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'parent': None,
                      'parent_bone': '',
                      'parent_bone_head_tail_factor': 1.0,
                      'parent_type': 'OBJECT',
                      'parent_vertices': [0, 0, 0],
                      'pass_index': 0,
                      'rotation_axis_angle': [0.0, 0.0, 1.0, 0.0],
                      'rotation_euler': [0.0, 0.0, 0.0],
                      'rotation_mode': 'XYZ',
                      'rotation_quaternion': [1.0, 0.0, 0.0, 0.0],
                      'scale': [1.0, 1.0, 1.0],
                      'shadow_terminator_geometry_offset': 0.10000000149011612,
                      'shadow_terminator_normal_offset': 0.0,
                      'shadow_terminator_shading_offset': 0.0,
                      'show_all_edges': False,
                      'show_axis': False,
                      'show_bounds': False,
                      'show_empty_image_only_axis_aligned': False,
                      'show_empty_image_orthographic': True,
                      'show_empty_image_perspective': True,
                      'show_in_front': False,
                      'show_instancer_for_render': True,
                      'show_instancer_for_viewport': True,
                      'show_name': False,
                      'show_only_shape_key': False,
                      'show_texture_space': False,
                      'show_transparent': False,
                      'show_wire': False,
                      'tag': False,
                      'track_axis': 'POS_Y',
                      'up_axis': 'Z',
                      'use_camera_lock_parent': False,
                      'use_empty_image_alpha': False,
                      'use_extra_user': False,
                      'use_fake_user': False,
                      'use_grease_pencil_lights': False,
                      'use_instance_faces_scale': False,
                      'use_instance_vertices_rotation': False,
                      'use_mesh_mirror_x': False,
                      'use_mesh_mirror_y': False,
                      'use_mesh_mirror_z': False,
                      'use_parent_final_indices': False,
                      'use_shape_key_edit_mode': False,
                      'use_simulation_cache': True,
                      'visible_camera': True,
                      'visible_diffuse': True,
                      'visible_glossy': True,
                      'visible_raycast': True,
                      'visible_shadow': True,
                      'visible_transmission': True,
                      'visible_volume_scatter': True},
  'parent_inverse': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
  'vertex_count': 3,
  'world': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]},
 {'basis': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
  'face_count': 1,
  'mesh': {'attributes': {'.corner_edge': {'data_type': 'INT', 'domain': 'CORNER', 'values': [1, 2, 3, 0]},
                          '.corner_vert': {'data_type': 'INT', 'domain': 'CORNER', 'values': [0, 1, 2, 3]},
                          '.edge_verts': {'data_type': 'INT32_2D',
                                          'domain': 'EDGE',
                                          'values': [[0, 3], [0, 1], [1, 2], [2, 3]]},
                          '.select_edge': {'data_type': 'BOOLEAN',
                                           'domain': 'EDGE',
                                           'values': [True, True, True, True]},
                          '.select_poly': {'data_type': 'BOOLEAN', 'domain': 'FACE', 'values': [True]},
                          '.select_vert': {'data_type': 'BOOLEAN',
                                           'domain': 'POINT',
                                           'values': [True, True, True, True]},
                          'cone_dynamic_corner': {'data_type': 'INT', 'domain': 'POINT', 'values': [0, 1, 2, 3]},
                          'position': {'data_type': 'FLOAT_VECTOR',
                                       'domain': 'POINT',
                                       'values': [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]},
                          'sharp_face': {'data_type': 'BOOLEAN', 'domain': 'FACE', 'values': [True]}},
           'corner_normals': [[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]],
           'edges': [{'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [0, 3]},
                     {'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [0, 1]},
                     {'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [1, 2]},
                     {'hide': False, 'seam': False, 'select': True, 'sharp': False, 'vertices': [2, 3]}],
           'faces': [{'hide': False,
                      'loop_indices': [0, 1, 2, 3],
                      'material_index': 0,
                      'normal': [0.0, 0.0, 1.0],
                      'select': True,
                      'smooth': False,
                      'vertices': [0, 1, 2, 3]}],
           'has_custom_normals': False,
           'materials': [],
           'vertex_normals': [[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]],
           'vertices': [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]},
  'mesh_writable': {'asset_data': None,
                    'auto_texspace': True,
                    'radial_symmetry': [1, 1, 1],
                    'remesh_mode': 'VOXEL',
                    'remesh_voxel_adaptivity': 0.0,
                    'remesh_voxel_size': 0.10000000149011612,
                    'tag': False,
                    'texco_mesh': None,
                    'texspace_location': [0.0, 0.0, 0.0],
                    'texspace_size': [1.0, 1.0, 1.0],
                    'texture_mesh': None,
                    'use_auto_texspace': True,
                    'use_extra_user': False,
                    'use_fake_user': False,
                    'use_mirror_topology': False,
                    'use_mirror_vertex_groups': True,
                    'use_mirror_x': False,
                    'use_mirror_y': False,
                    'use_mirror_z': False,
                    'use_paint_bone_selection': True,
                    'use_paint_mask': False,
                    'use_paint_mask_vertex': False,
                    'use_remesh_fix_poles': False,
                    'use_remesh_preserve_attributes': True,
                    'use_remesh_preserve_volume': True,
                    'uv_layer_clone': None,
                    'uv_layer_clone_index': 0,
                    'uv_layer_stencil': None,
                    'uv_layer_stencil_index': 0},
  'node': 'Object Info.001',
  'object_writable': {'active_material': None,
                      'active_material_index': 0,
                      'active_selection_set': 0,
                      'active_shape_key_index': 0,
                      'add_rest_position_attribute': False,
                      'asset_data': None,
                      'color': [1.0, 1.0, 1.0, 1.0],
                      'data': {'name': 'cone_dynamic_quad_template_mesh', 'rna_type': 'Mesh'},
                      'delta_location': [0.0, 0.0, 0.0],
                      'delta_rotation_euler': [0.0, 0.0, 0.0],
                      'delta_rotation_quaternion': [1.0, 0.0, 0.0, 0.0],
                      'delta_scale': [1.0, 1.0, 1.0],
                      'dimensions': [0.0, 0.0, 0.0],
                      'display_bounds_type': 'BOX',
                      'display_type': 'TEXTURED',
                      'empty_display_size': 1.0,
                      'empty_display_type': 'PLAIN_AXES',
                      'empty_image_depth': 'DEFAULT',
                      'empty_image_offset': [0.0, 0.0],
                      'empty_image_side': 'DOUBLE_SIDED',
                      'hide_probe_plane': False,
                      'hide_probe_sphere': False,
                      'hide_probe_volume': False,
                      'hide_render': True,
                      'hide_select': True,
                      'hide_surface_pick': False,
                      'hide_viewport': False,
                      'instance_collection': None,
                      'instance_faces_scale': 1.0,
                      'instance_type': 'NONE',
                      'is_holdout': False,
                      'is_shadow_catcher': False,
                      'lightgroup': '',
                      'location': [0.0, 0.0, 0.0],
                      'lock_location': [False, False, False],
                      'lock_rotation': [False, False, False],
                      'lock_rotation_w': False,
                      'lock_rotations_4d': True,
                      'lock_scale': [False, False, False],
                      'matrix_basis': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'matrix_local': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'matrix_parent_inverse': [[1.0, 0.0, 0.0, 0.0],
                                                [0.0, 1.0, 0.0, 0.0],
                                                [0.0, 0.0, 1.0, 0.0],
                                                [0.0, 0.0, 0.0, 1.0]],
                      'matrix_world': [[1.0, 0.0, 0.0, 0.0],
                                       [0.0, 1.0, 0.0, 0.0],
                                       [0.0, 0.0, 1.0, 0.0],
                                       [0.0, 0.0, 0.0, 1.0]],
                      'parent': None,
                      'parent_bone': '',
                      'parent_bone_head_tail_factor': 1.0,
                      'parent_type': 'OBJECT',
                      'parent_vertices': [0, 0, 0],
                      'pass_index': 0,
                      'rotation_axis_angle': [0.0, 0.0, 1.0, 0.0],
                      'rotation_euler': [0.0, 0.0, 0.0],
                      'rotation_mode': 'XYZ',
                      'rotation_quaternion': [1.0, 0.0, 0.0, 0.0],
                      'scale': [1.0, 1.0, 1.0],
                      'shadow_terminator_geometry_offset': 0.10000000149011612,
                      'shadow_terminator_normal_offset': 0.0,
                      'shadow_terminator_shading_offset': 0.0,
                      'show_all_edges': False,
                      'show_axis': False,
                      'show_bounds': False,
                      'show_empty_image_only_axis_aligned': False,
                      'show_empty_image_orthographic': True,
                      'show_empty_image_perspective': True,
                      'show_in_front': False,
                      'show_instancer_for_render': True,
                      'show_instancer_for_viewport': True,
                      'show_name': False,
                      'show_only_shape_key': False,
                      'show_texture_space': False,
                      'show_transparent': False,
                      'show_wire': False,
                      'tag': False,
                      'track_axis': 'POS_Y',
                      'up_axis': 'Z',
                      'use_camera_lock_parent': False,
                      'use_empty_image_alpha': False,
                      'use_extra_user': False,
                      'use_fake_user': False,
                      'use_grease_pencil_lights': False,
                      'use_instance_faces_scale': False,
                      'use_instance_vertices_rotation': False,
                      'use_mesh_mirror_x': False,
                      'use_mesh_mirror_y': False,
                      'use_mesh_mirror_z': False,
                      'use_parent_final_indices': False,
                      'use_shape_key_edit_mode': False,
                      'use_simulation_cache': True,
                      'visible_camera': True,
                      'visible_diffuse': True,
                      'visible_glossy': True,
                      'visible_raycast': True,
                      'visible_shadow': True,
                      'visible_transmission': True,
                      'visible_volume_scatter': True},
  'parent_inverse': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
  'vertex_count': 4,
  'world': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]}]

def _cone_atom(value):
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, bpy.types.ID):
        return {"rna_type": value.bl_rna.identifier, "name": value.name}
    try:
        return [_cone_atom(v) for v in value]
    except TypeError:
        raise ValueError("unsupported baseline value")

def _cone_known_values(obj, expected):
    return {k: _cone_atom(getattr(obj, k)) for k in expected}

def _cone_mesh_signature(mesh):
    attrs = {}
    for a in mesh.attributes:
        values = []
        for value in a.data:
            for key in ("value", "vector", "color", "byte_color"):
                if hasattr(value, key):
                    values.append(_cone_atom(getattr(value, key)))
                    break
            else:
                raise ValueError("unsupported mesh attribute")
        attrs[a.name] = {"data_type": a.data_type, "domain": a.domain, "values": values}
    return {"vertices": [list(v.co) for v in mesh.vertices],
            "vertex_normals": [list(v.normal) for v in mesh.vertices],
            "edges": [{"vertices": list(e.vertices), "seam": e.use_seam, "sharp": e.use_edge_sharp, "hide": e.hide, "select": e.select} for e in mesh.edges],
            "faces": [{"vertices": list(f.vertices), "loop_indices": list(f.loop_indices), "material_index": f.material_index, "smooth": f.use_smooth, "hide": f.hide, "select": f.select, "normal": list(f.normal)} for f in mesh.polygons],
            "corner_normals": [list(n.vector) for n in mesh.corner_normals],
            "attributes": attrs, "materials": [m.name if m else None for m in mesh.materials],
            "has_custom_normals": mesh.has_custom_normals}

def _normalize_new_cone_supports(group, existing_object_ptrs):
    targets = []
    for baseline in _CONE_SUPPORT_BASELINE:
        node = group.nodes.get(baseline["node"])
        if node is None or node.bl_idname != "GeometryNodeObjectInfo":
            return
        sockets = [s for s in node.inputs if s.identifier == "Object"]
        if len(sockets) != 1 or not isinstance(sockets[0].default_value, bpy.types.Object):
            return
        obj = sockets[0].default_value
        if obj.as_pointer() in existing_object_ptrs or obj.type != "MESH" or obj.library or obj.data.library:
            return
        if len(obj.data.vertices) != baseline["vertex_count"] or len(obj.data.polygons) != baseline["face_count"]:
            return
        try:
            expected_obj = dict(baseline["object_writable"])
            expected_obj["hide_select"] = False  # append/autoselect actual effect
            expected_obj["data"] = {"rna_type": "Mesh", "name": obj.data.name}
            if _cone_known_values(obj, expected_obj) != expected_obj:
                return
            if _cone_known_values(obj.data, baseline["mesh_writable"]) != baseline["mesh_writable"]:
                return
            if _cone_mesh_signature(obj.data) != baseline["mesh"]:
                return
            if obj.parent is not None or [list(r) for r in obj.matrix_world] != baseline["world"] or [list(r) for r in obj.matrix_basis] != baseline["basis"] or [list(r) for r in obj.matrix_parent_inverse] != baseline["parent_inverse"]:
                return
            memberships = list(obj.users_collection)
            if len(memberships) != 1 or obj.name not in memberships[0].objects:
                return
            targets.append((obj, memberships, obj.hide_select))
        except (AttributeError, TypeError, ValueError, RuntimeError):
            return
    if len(targets) != 2 or targets[0][0] == targets[1][0]:
        return
    changed = []
    try:
        for obj, memberships, old_hide in targets:
            changed.append((obj, memberships, old_hide))
            for collection in memberships:
                collection.objects.unlink(obj)
            obj.hide_select = True
    except Exception:
        for obj, memberships, old_hide in reversed(changed):
            for collection in memberships:
                if obj.name not in collection.objects:
                    collection.objects.link(obj)
            obj.hide_select = old_hide
        raise



# Narrow fresh-Figure transaction baseline: Source56 Main independently reviewed 35 objects.
_FIGURE_REVISION = "20261214-figure-sections-v1383"
_FIGURE_COLLECTION = "__PRIVATE_116_Figure_seed_collection"
_FIGURE_SPEC = {'__PRIVATE_116_Figure_seed_00': {'digest': '172d368750e8c2938e42b69af7cae7b298218f273df1f3129580a9a9b1cbcb9b', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_01': {'digest': 'af5e639176d62891a957322f16b38a7934aaebb209f66da6de809bafd2ae7730', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_02': {'digest': 'e4722e18d2cb04d93bb2e626460bb5ded8c34c371f61a1a6660fc573d241703b', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_03': {'digest': '1837a8b76d8a28c8cb4a9e852a94a7bb602708ea7a6670ca4b763f5c5df3777e', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_04': {'digest': '980e2286d3920d2528ad8de7ed66c1bfb446787ab6e3bc9c4bb776e79fa4306c', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_05': {'digest': 'b0d390f624fc32d6bc65cf3c82a81456e28b74bcea4142ece2d92973d48485dc', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_06': {'digest': 'ae866c28ce7ef6b00098798b6119585aaa8b55e10011734843318c5cdd5cb246', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_07': {'digest': '8ee5f6fe4d9d2757df848dfc1e7a29f20f0a12102948557cf013c8b9e0f500c6', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_08': {'digest': 'e42912f422bc3df2bd25e1bae26ff13b95b41ef0d57daea2a560c08abc74ce7f', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_09': {'digest': '716ce5c4d0eab4224c95108097cd91fe8c16b205bc3ae5a7aae1159dc94e8b20', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_10': {'digest': '53f1d8d364c9dff477a634984e38e1a8edc623addc41dcef3679d2f6910f0202', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_11': {'digest': '2692552683943b8ce4083fab6720d6ac27e0f05a943a4a299c14c89b7c80ca85', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_12': {'digest': '60551dae4ffc626170e1034e44b0324b6f46d1fb7600880efb0d8da533f9f44d', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_13': {'digest': '0136aaf301aa247228b25d3d3bdb2b6e32c29b2515f944fba482cc1d6c49916b', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_14': {'digest': '369e807cf6f1d28573aedc4c8b88b766182aeebbb70ea4ca5928b401c2687019', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_15': {'digest': 'c44109e2b1623666b3bff84f32ad551bf7c76d84904eebba3fd744c6e77bfa51', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_16': {'digest': 'd6622c7dae10817c429e21d669830ee0de2be4e2fb203de4f666475c7ed57a4a', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_17': {'digest': '93c1f97cb5942e061e07791ed23325759d38728c6d22e0d06724f1677737fe64', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_18': {'digest': '24510c8e19b4ef9783490be23ccb35202151883c7331e7c2d39bbdf70389cd63', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_19': {'digest': '1b519627e78a22fbdd8bded97ee667139bb9118c16f030887943884a09c29b6b', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_20': {'digest': '5fc12a4d844e8ff0e8c7f0fa2c640512af4347c33b8d4edb1184518bbdb08ab3', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_21': {'digest': 'c31f277688b444e32743a910511bdac94fb40b5273caa4ac878fe90c52fa1cfc', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_22': {'digest': '1cbe83adbced05c523f11486878ae1484044821ea6ef87b369ce863905c3dbd9', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_23': {'digest': 'e7b5f4fbd8c2b8e7f3ab00888e6775b3b6c2a9aedc948298446f18a4f1636fc9', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_24': {'digest': '295ecf40df60296f1ee8ad6532b4b0e2e84c5292559ba3d37c687ea467bec48d', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_25': {'digest': '8570dc12987524c79c7f521bbd9754c8a40c7ade3ff46e5b360068f3c3f15da5', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_26': {'digest': '95a43de9ff08999e179a18fa76d1edf1793492bc03986ec1860a3459591059cc', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_27': {'digest': '64c752fe1e5a4cd3f5b5c68af53e80a1736c7220a3ef980a6dfe5c64e72c8160', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_28': {'digest': 'ac0af4502872e74231dce1e726f27f99ae1b71a05d4df7a1a7820024382077da', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_29': {'digest': '15eeb7c34face6807c887b0556f9340a5f24da150907cdc37e97915408a70676', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_30': {'digest': '90becad1ef98ac5ecbe77267783fd209dbbcfe1aa5296afece58e5cd2569630e', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_31': {'digest': '088a119e5041de2b4a6d4813c15adb2831e9c450cd016f4fe4308e3fde76c879', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_32': {'digest': '0163a906f61891786c8d0ffc49d25042aa4e4b07c5a186230d5950954ac434fe', 'type': 'EMPTY', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': None, 'mods': []}, '__PRIVATE_116_Figure_seed_33': {'digest': '48c6e42b310660181d78d057e01bb083fefb31e79de7f669be08bf61656f3344', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}, '__PRIVATE_116_Figure_seed_34': {'digest': '2534c8ff34c1bbf0f9ba6a609b31ab0f488d34bc50a759f68c059f25283119fb', 'type': 'MESH', 'obj': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'data', 'parent', 'parent_type', 'parent_vertices', 'parent_bone', 'parent_bone_head_tail_factor', 'use_parent_final_indices', 'use_camera_lock_parent', 'track_axis', 'up_axis', 'active_material', 'active_material_index', 'location', 'rotation_quaternion', 'rotation_axis_angle', 'rotation_euler', 'rotation_mode', 'scale', 'dimensions', 'delta_location', 'delta_rotation_euler', 'delta_rotation_quaternion', 'delta_scale', 'lock_location', 'lock_rotation', 'lock_rotation_w', 'lock_rotations_4d', 'lock_scale', 'matrix_world', 'matrix_local', 'matrix_basis', 'matrix_parent_inverse', 'empty_display_type', 'empty_display_size', 'empty_image_offset', 'empty_image_depth', 'show_empty_image_perspective', 'show_empty_image_orthographic', 'show_empty_image_only_axis_aligned', 'use_empty_image_alpha', 'empty_image_side', 'add_rest_position_attribute', 'pass_index', 'color', 'use_simulation_cache', 'hide_viewport', 'hide_select', 'hide_render', 'hide_probe_volume', 'hide_probe_sphere', 'hide_probe_plane', 'hide_surface_pick', 'show_instancer_for_render', 'show_instancer_for_viewport', 'visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow', 'is_holdout', 'is_shadow_catcher', 'visible_raycast', 'instance_type', 'use_instance_vertices_rotation', 'use_instance_faces_scale', 'instance_faces_scale', 'instance_collection', 'display_type', 'show_bounds', 'display_bounds_type', 'show_name', 'show_axis', 'show_texture_space', 'show_wire', 'show_all_edges', 'use_grease_pencil_lights', 'show_transparent', 'show_in_front', 'show_only_shape_key', 'use_shape_key_edit_mode', 'active_shape_key_index', 'use_mesh_mirror_x', 'use_mesh_mirror_y', 'use_mesh_mirror_z', 'lightgroup', 'shadow_terminator_normal_offset', 'shadow_terminator_geometry_offset', 'shadow_terminator_shading_offset', 'active_selection_set'], 'runtime_diagnostics': ['is_runtime_data']}, 'data': {'stable': ['use_fake_user', 'use_extra_user', 'tag', 'asset_data', 'texture_mesh', 'uv_layer_clone', 'uv_layer_clone_index', 'uv_layer_stencil', 'uv_layer_stencil_index', 'remesh_voxel_size', 'remesh_voxel_adaptivity', 'use_remesh_fix_poles', 'use_remesh_preserve_volume', 'use_remesh_preserve_attributes', 'remesh_mode', 'use_mirror_x', 'use_mirror_y', 'use_mirror_z', 'use_mirror_vertex_groups', 'radial_symmetry', 'texco_mesh', 'use_auto_texspace', 'use_mirror_topology', 'use_paint_bone_selection', 'use_paint_mask', 'use_paint_mask_vertex', 'auto_texspace', 'texspace_location', 'texspace_size'], 'runtime_diagnostics': ['is_runtime_data']}, 'mods': [{'name': 'height_hypothesis', 'type': 'NODES', 'writable': {'stable': ['show_viewport', 'show_render', 'show_in_editmode', 'show_on_cage', 'show_expanded', 'is_active', 'use_pin_to_last', 'use_apply_on_spline', 'node_group', 'bake_directory', 'bake_target', 'show_group_selector', 'show_manage_panel', 'open_output_attributes_panel', 'open_manage_panel', 'open_bake_panel', 'open_named_attributes_panel', 'open_bake_data_blocks_panel', 'open_warnings_panel'], 'runtime_diagnostics': []}}]}}

def _figure_atom(value):
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    # IDPropertyGroup must preserve values, not merely its iterable keys.
    if hasattr(value, "items") and value.__class__.__name__ in {"IDPropertyGroup", "IDPropertyArray"}:
        try:
            return {str(key): _figure_atom(item) for key, item in value.items()}
        except (AttributeError, TypeError):
            pass
    if hasattr(value, "to_dict"):
        try:
            return {str(key): _figure_atom(item) for key, item in value.to_dict().items()}
        except (AttributeError, TypeError):
            pass
    if hasattr(value, "bl_rna") and value.bl_rna.identifier == "AssetMetaData":
        return {
            "rna_type": "AssetMetaData",
            "author": str(value.author),
            "description": str(value.description),
            "copyright": str(value.copyright),
            "license": str(value.license),
            "catalog_id": str(value.catalog_id),
            "catalog_simple_name": str(value.catalog_simple_name),
            "tags": sorted(str(tag.name) for tag in value.tags),
        }
    if isinstance(value, bpy.types.ID):
        return {"rna_type": value.bl_rna.identifier, "name": value.name}
    if hasattr(value, "bl_rna"):
        return {
            "rna_type": value.bl_rna.identifier,
            "name": getattr(value, "name", None),
        }
    if hasattr(value, "to_tuple"):
        return [_figure_atom(item) for item in value.to_tuple()]
    try:
        return [_figure_atom(item) for item in value]
    except TypeError:
        return str(value)

def _figure_writable(value, schema):
    result = {"stable": {}, "runtime_diagnostics": {}}
    for category in ("stable", "runtime_diagnostics"):
        for key in schema[category]:
            prop = value.bl_rna.properties.get(key)
            if prop is None or prop.is_readonly:
                raise ValueError("Figure known property unavailable: " + key)
            raw = getattr(value, key)
            result[category][key] = sorted(str(x) for x in raw) if prop.type == "ENUM" and getattr(prop, "is_enum_flag", False) else _figure_atom(raw)
    return result

def _figure_attr_value(value):
    for key in ("value", "vector", "color", "byte_color", "quaternion", "matrix"):
        if hasattr(value, key):
            return _figure_atom(getattr(value, key))
    raise ValueError("unsupported Figure attribute datum")

def _figure_mesh(m, schema):
    if len(m.materials):
        raise ValueError("unexpected Figure material")
    attrs = {a.name: {"data_type": a.data_type, "domain": a.domain, "values": [_figure_attr_value(x) for x in a.data]} for a in sorted(m.attributes, key=lambda a: a.name)}
    return {"name": m.name, "writable_rna": _figure_writable(m, schema), "has_custom_normals": m.has_custom_normals, "vertices": [_figure_atom(v.co) for v in m.vertices], "vertex_normals": [_figure_atom(v.normal) for v in m.vertices], "edges": [{"vertices": list(e.vertices), "seam": e.use_seam, "sharp": getattr(e,"use_edge_sharp",False), "hide": e.hide, "select": e.select} for e in m.edges], "faces": [{"vertices": list(f.vertices), "loop_indices": list(f.loop_indices), "material_index": f.material_index, "smooth": f.use_smooth, "hide": f.hide, "select": f.select, "normal": _figure_atom(f.normal)} for f in m.polygons], "corner_normals": [_figure_atom(n.vector) for n in m.corner_normals], "attributes": attrs, "materials": []}

def _figure_object_value(obj, schema):
    if obj.type != schema["type"] or len(obj.modifiers) != len(schema["mods"]):
        raise ValueError("Figure object/modifier schema mismatch")
    mods = []
    for m, expected in zip(obj.modifiers, schema["mods"]):
        if m.name != expected["name"] or m.type != expected["type"] or m.type != "NODES" or m.node_group is None:
            raise ValueError("Figure modifier identity mismatch")
        typed = []
        for socket in m.node_group.interface.items_tree:
            if getattr(socket,"item_type",None)=="SOCKET" and socket.in_out=="INPUT":
                value = "explicit_geometry_no_rna" if socket.socket_type=="NodeSocketGeometry" else _figure_atom(getattr(m.properties.inputs,socket.identifier).value)
                typed.append({"identifier":socket.identifier,"name":socket.name,"socket_type":socket.socket_type,"value":value})
        mods.append({"name":m.name,"type":m.type,"writable":_figure_writable(m,expected["writable"]),"typed":typed,"root":m.node_group.name})
    if (obj.data is None) != (schema["data"] is None):
        raise ValueError("Figure data schema mismatch")
    data = None if obj.data is None else _figure_writable(obj.data,schema["data"])
    custom = None if obj.data is None else {str(k):_figure_atom(obj.data[k]) for k in obj.data.keys()}
    return {"type":obj.type,"writable":_figure_writable(obj,schema["obj"]),"custom":{str(k):_figure_atom(obj[k]) for k in obj.keys()},"matrix_world":[[float(v) for v in r] for r in obj.matrix_world],"matrix_basis":[[float(v) for v in r] for r in obj.matrix_basis],"matrix_parent_inverse":[[float(v) for v in r] for r in obj.matrix_parent_inverse],"parent":None if obj.parent is None else obj.parent.name,"data":data,"data_custom":custom,"raw_mesh":_figure_mesh(obj.data,schema["data"]) if obj.type=="MESH" else None,"modifiers":mods}

def _figure_scene_edges():
    collections = {}; objects = {}; child_edges = set(); object_edges = set(); scenes = {s.as_pointer() for s in bpy.data.scenes}
    todo=[s.collection for s in bpy.data.scenes]
    while todo:
        col=todo.pop();ptr=col.as_pointer()
        if ptr in collections: continue
        collections[ptr]=col
        for child in col.children:
            child_edges.add((ptr,child.as_pointer()));todo.append(child)
        for obj in col.objects:
            objects[obj.as_pointer()]=obj;object_edges.add((ptr,obj.as_pointer()))
    return {"scenes":scenes,"collections":collections,"objects":objects,"child_edges":child_edges,"object_edges":object_edges}

def _figure_snapshot_before():
    return {"scene":_figure_scene_edges(),"objects":{x.as_pointer() for x in bpy.data.objects},"meshes":{x.as_pointer() for x in bpy.data.meshes},"collections":{x.as_pointer() for x in bpy.data.collections}}

def _figure_make_plan(before, after, new_objects, seed_ptr, content_ok):
    if not content_ok or len(new_objects)!=35 or new_objects & before["objects"] or seed_ptr in before["collections"]:
        raise ValueError("Figure identity or content preflight failed")
    old=before["scene"];now=after
    if old["scenes"]!=now["scenes"] or not old["child_edges"]<=now["child_edges"] or not old["object_edges"]<=now["object_edges"]:
        raise ValueError("pre-existing Scene links changed")
    added_child=now["child_edges"]-old["child_edges"];added_obj=now["object_edges"]-old["object_edges"]
    plan=[]
    for parent,child in sorted(added_child):
        if parent in old["collections"] and child==seed_ptr:plan.append(("child",parent,child))
        elif parent==seed_ptr:raise ValueError("unexpected Figure seed child")
        else:raise ValueError("unclassified new Scene collection edge")
    for parent,obj in sorted(added_obj):
        if parent==seed_ptr and obj in new_objects:continue
        if parent in old["collections"] and obj in new_objects:plan.append(("object",parent,obj))
        else:raise ValueError("unclassified new Scene object edge")
    return plan

def _figure_apply_plan(plan, collections, objects, validate=None):
    changed=[]
    try:
        for kind,parent,target in plan:
            col=collections[parent];value=collections[target] if kind=="child" else objects[target]
            changed.append((kind,col,value))
            (col.children if kind=="child" else col.objects).unlink(value)
        if validate is not None:
            validate()
    except Exception as original:
        failures=[]
        for kind,col,value in reversed(changed):
            try:
                links=col.children if kind=="child" else col.objects
                if not any(x.as_pointer()==value.as_pointer() for x in links):links.link(value)
            except Exception as failure:failures.append(repr(failure))
        if failures:raise RuntimeError("Figure unlink failed; rollback failed: "+repr(failures)) from original
        raise

def _normalize_new_figure_supports(group, before):
    import hashlib
    node=group.nodes.get("Collection Info")
    if node is None or node.bl_idname!="GeometryNodeCollectionInfo":raise ValueError("Figure CollectionInfo missing")
    sockets=[s for s in node.inputs if s.identifier=="Collection"]
    if len(sockets)!=1 or not isinstance(sockets[0].default_value,bpy.types.Collection):raise ValueError("Figure collection target invalid")
    seed=sockets[0].default_value;members=list(seed.objects)
    if seed.name!=_FIGURE_COLLECTION or seed.library or list(seed.children) or [x.name for x in members]!=list(_FIGURE_SPEC):raise ValueError("Figure collection identity mismatch")
    objects={x.as_pointer():x for x in members};newptr=set(objects)
    if len(objects)!=35 or {x.as_pointer() for x in bpy.data.objects}-before["objects"]!=newptr or {x.as_pointer() for x in bpy.data.collections}-before["collections"]!={seed.as_pointer()}:raise ValueError("Figure newly appended IDs differ")
    meshes=[x.data for x in members if x.type=="MESH"];newmesh={x.as_pointer() for x in meshes}
    if len(meshes)!=29 or len(newmesh)!=29 or newmesh & before["meshes"] or {x.as_pointer() for x in bpy.data.meshes}-before["meshes"]!=newmesh:raise ValueError("Figure new mesh identity mismatch")
    for obj in members:
        if obj.library or (obj.data is not None and obj.data.library):raise ValueError("linked Figure data")
        value=_figure_object_value(obj,_FIGURE_SPEC[obj.name]);data=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')
        if hashlib.sha256(data).hexdigest()!=_FIGURE_SPEC[obj.name]["digest"]:raise ValueError("Figure support content mismatch: "+obj.name)
    after=_figure_scene_edges();plan=_figure_make_plan(before,after,newptr,seed.as_pointer(),True)
    member_ids=[x.as_pointer() for x in members];member_data=[None if x.data is None else x.data.as_pointer() for x in members]
    all_objects={x.as_pointer() for x in bpy.data.objects};all_meshes={x.as_pointer() for x in bpy.data.meshes};all_collections={x.as_pointer() for x in bpy.data.collections}
    def validate():
        current=_figure_scene_edges();previous=before["scene"]
        if current["scenes"]!=previous["scenes"] or set(current["collections"])!=set(previous["collections"]) or current["child_edges"]!=previous["child_edges"] or current["object_edges"]!=previous["object_edges"] or set(current["objects"])!=set(previous["objects"]):
            raise ValueError("Figure Scene link postcondition failed")
        if [x.as_pointer() for x in seed.objects]!=member_ids or list(seed.children) or [None if x.data is None else x.data.as_pointer() for x in members]!=member_data:
            raise ValueError("Figure seed membership or data postcondition failed")
        if {x.as_pointer() for x in bpy.data.objects}!=all_objects or {x.as_pointer() for x in bpy.data.meshes}!=all_meshes or {x.as_pointer() for x in bpy.data.collections}!=all_collections:
            raise ValueError("Figure ID inventory postcondition failed")
    # Plan is complete before mutation; all endpoints remain physical references.
    _figure_apply_plan(plan,after["collections"],objects,validate)
    return {"planned":plan,"seed":seed.as_pointer(),"members":len(members)}

def with_scene_selection(context, loader, *args, **kwargs):
    """Keep Blender's native append and support cleanup, then restore object selection.

    Node edits have their own independent selection. Scope the guard to the
    synchronous load so later changes in the modal session are never overwritten.
    """
    layer = context.view_layer
    active = layer.objects.active
    selected = set(getattr(context, "selected_objects", ()) or ())
    try:
        return loader(*args, **kwargs)
    finally:
        current = set(getattr(context, "selected_objects", ()) or ())
        for obj in current.symmetric_difference(selected):
            try:
                if layer.objects.get(obj.name) == obj:
                    obj.select_set(obj in selected, view_layer=layer)
            except (RuntimeError, ReferenceError):
                continue
        try:
            if layer.objects.active != active and (active is None or layer.objects.get(active.name) == active):
                layer.objects.active = active
        except (RuntimeError, ReferenceError):
            pass


def evaluated_guide_valid(guide, *, every=False):
    """Only consult the evaluated curve component for generated paths.

    An empty editable Curve may carry an XL spline generator. Mesh output from
    an extrusion is not a path. Never force a depsgraph rebuild during draw.
    """
    if guide is None or guide.type != 'CURVE' or not any(
            m.type == 'NODES' and m.show_viewport and m.node_group for m in guide.modifiers):
        return False
    try:
        depsgraph = bpy.context.view_layer.depsgraph
        obj = guide.evaluated_get(depsgraph)
        geometry = obj.evaluated_geometry()
        curves = geometry.curves
        if curves is None or not len(curves.curves):
            return False
        return (all if every else any)(len(s.points) >= 2 for s in curves.curves)
    except (AttributeError, RuntimeError, ReferenceError):
        return False


def ensure_node_group(group_name):
    """返回本地节点组；不存在时从随插件附带的资产文件追加。"""
    if group_name == "XL_破碎 2.0":
        from ..gn_fracture import build
        return build()
    expected_revision = expected_group_revision(group_name)
    group = bpy.data.node_groups.get(group_name)
    if group is not None and (
        not expected_revision or group.get(GROUP_REVISION_KEY) == expected_revision
    ):
        _normalize_private_dependencies(group)
        return group
    if group_name == "XL_散布_完整系统" and group is not None:
        # Reject a name collision before appending or renaming any data block.
        from ..operators.scatter_legacy_migration import known_legacy
        if not known_legacy(group):
            raise RuntimeError("同名散布节点与已验证旧版不同，已保留原节点和修改器")
    asset_blend = (str(NODE_LIBRARIES_DIR / 'basic_v5527.blend') if group_name=='XL_基础域' else
                   str(NODE_LIBRARIES_DIR / 'loft_v6360.blend') if group_name=='XL_放样' else
                   str(NODE_LIBRARIES_DIR / 'melt_v165.blend') if group_name=='XL_融化' else
                   str(NODE_LIBRARIES_DIR / 'extrude_v8619.blend') if group_name=='XL_挤压' else
                   str(NODE_LIBRARIES_DIR / 'fields_v1550.blend') if group_name in ('XL_步进域', 'XL_时间域', 'XL_图像域', 'XL_声音域', 'XL_对象邻近域', 'XL_随机域') else
                   str(NODE_LIBRARIES_DIR / 'extras_v1559.blend') if group_name in ('XL_贝塞尔曲面', 'XL_运动文本', 'XL_融球', 'XL_置换', 'XL_浮雕', 'XL_膨胀') else
                   str(NODE_LIBRARIES_DIR / 'cloners_v1467.blend') if group_name in ('XL_克隆_沿样条', 'XL_克隆_对象') else
                   str(NODE_LIBRARIES_DIR / 'honey_v8440.blend') if group_name=='XL_克隆_蜂窝' else
                   str(NODE_LIBRARIES_DIR / 'figure_v1383.blend') if group_name=='C4D_人形素体' else
                   str(NODE_LIBRARIES_DIR / 'primitives_v1390.blend') if group_name in ('C4D_圆柱', 'C4D_胶囊', 'C4D_油罐', 'C4D_管', 'C4D_圆环') else
                   str(NODE_LIBRARIES_DIR / 'cone_v1396.blend') if group_name in ('C4D_圆锥',) else
                   str(NODE_LIBRARIES_DIR / 'curves_v1403.blend') if group_name in ('C4D_样条_弧形', 'C4D_样条_花形', 'C4D_样条_螺旋') else
                   str(NODE_LIBRARIES_DIR / 'fields_v1410.blend') if group_name in ('XL_域修改_钳制', 'XL_域修改_反转', 'XL_域修改_量化', 'XL_域修改_映射范围', 'XL_域修改_色板') else
                   str(NODE_LIBRARIES_DIR / 'radial_v8447.blend') if group_name=='XL_克隆_放射' else
                   str(NODE_LIBRARIES_DIR / 'cloners_v1454.blend') if group_name in ('XL_克隆_线性', 'XL_克隆_网格') else
                   str(NODE_LIBRARIES_DIR / 'compat_v2908.blend') if group_name in ('C4D_样条_齿轮', 'XL_克隆镜像', 'XL_克隆转矩阵', 'XL_分裂实例', 'XL_运动挤压') else
                   str(NODE_LIBRARIES_DIR / 'sweep_v1376.blend') if group_name=='XL_扫描' else
                   str(NODE_LIBRARIES_DIR / 'rail_v953.blend') if group_name=='XL_样条约束' else
                   str(NODE_LIBRARIES_DIR / 'scatter_volume_v1197.blend') if group_name=='XL_散布_体积分布' else
                   str(NODE_LIBRARIES_DIR / 'scatter_random_v1109.blend') if group_name=='XL_散布_随机分布' else
                   str(NODE_LIBRARIES_DIR / 'scatter_ratio_v1003.blend') if group_name=='XL_散布_完整系统' else
                   str(NODE_LIBRARIES_DIR / 'scatter_viewport.blend')
                   if group_name in ('XL_散布_边分布', 'XL_散布_面分布', 'XL_散布_顶点分布') else _resolve_asset_blend())
    if not _asset_contains_group(asset_blend, group_name):
        raise RuntimeError(
            f"节点资产库不完整：{asset_blend} 中没有 {group_name}。"
            "请重新安装完整 ZIP，不要只复制 Python 文件。"
        )

    stale_group = group
    renamed_stale_group = False
    if stale_group is not None:
        try:
            stale_group.name = _unique_backup_name(group_name)
            renamed_stale_group = True
        except (AttributeError, RuntimeError):
            # Linked data cannot always be renamed.  Keep it intact and find
            # the freshly appended group by its revision marker below.
            pass

    cone_existing_ptrs = {obj.as_pointer() for obj in bpy.data.objects} if group_name == "C4D_\u5706\u9525" and expected_revision == "20261214-source60-content-compat-cone-v15-v1396" and stale_group is None else None
    figure_before = _figure_snapshot_before() if group_name == "C4D_人形素体" and expected_revision == _FIGURE_REVISION and stale_group is None else None
    directory = os.path.join(asset_blend, "NodeTree") + os.sep
    try:
        # A project with an older Figure or Cone already owns its supporting objects.
        # Load the new hierarchy unlinked so it cannot appear in the user's scene.
        if stale_group is not None and ((group_name == "C4D_人形素体" and expected_revision == _FIGURE_REVISION)
                or (group_name == "C4D_圆锥" and expected_revision == '20261214-source60-content-compat-cone-v15-v1396')):
            with bpy.data.libraries.load(asset_blend, link=False) as (source, target):
                target.node_groups = [group_name]
            replacement = target.node_groups[0]
            if not replacement or replacement.get(GROUP_REVISION_KEY) != expected_revision:
                raise RuntimeError("节点组资产版本不匹配")
            _normalize_private_dependencies(replacement)
            return replacement
        bpy.ops.wm.append(
            filepath=os.path.join(directory, group_name),
            directory=directory,
            filename=group_name,
            # A stale root can retain a library weak reference even after it
            # is renamed. Blender 5.2 may then reuse that stale datablock and
            # silently ignore the new asset revision. Force a fresh append
            # whenever a stale root exists; unchanged dependencies remain
            # harmless because public modifier groups are self-contained or
            # revisioned separately.
            do_reuse_local_id=stale_group is None,
        )
        group = bpy.data.node_groups.get(group_name)
        if group is None or (
            expected_revision
            and group.get(GROUP_REVISION_KEY) != expected_revision
        ):
            group = next(
                (
                    candidate
                    for candidate in bpy.data.node_groups
                    if candidate.name.startswith(group_name)
                    and not candidate.get('xl_basic_layer_contour_local', False)
                    and candidate.get(GROUP_REVISION_KEY) == expected_revision
                ),
                None,
            )
        if group is None:
            raise RuntimeError(f"资产库中找不到节点组：{group_name}")
        _normalize_private_dependencies(group)
        if cone_existing_ptrs is not None:
            _normalize_new_cone_supports(group, cone_existing_ptrs)
        if figure_before is not None:
            _normalize_new_figure_supports(group, figure_before)
        return group
    except Exception:
        if renamed_stale_group and stale_group is not None:
            stale_group.name = group_name
        raise


def modifier_categories():
    names = {item.get("category", "其他") for item in load_modifier_manifest()}
    preferred = ["生成器", "建模工具", "克隆器", "效果器", "域", "散布", "变形器", "动画", "其他"]
    return [name for name in preferred if name in names]


def grouped_modifier_manifest():
    return grouped_items(load_modifier_manifest())


# Actual ports missing from the catalog. Only valid for these specific assets.
_EXTRA_SEARCH_INPUTS = {'XL_基础域': ('20261219-basic-linear-sanitize-v5527', ('C4D径向扇区兼容（实验）', 'C4D径向轴', '径向迭代次数（浮点）', '球域使用 C4D 默认轮廓曲线', '球域使用 C4D 范围和钳制')), 'XL_挤压': ('20261215-extrude-concave-winding-v2834', ('保持输入轮廓坐标', '保留分离实例', '轮廓 UV 参考', '轴向分段', 'C4D封盖圆角兼容（实验）', '起始封盖圆角尺寸', '结束封盖圆角尺寸', '封盖圆角分段', '使用 C4D 原生圆角轴距与 UV', 'C4D孔洞封盖倒角兼容（实验）', '使用 C4D 等比封盖 UV', '双环非三角封盖 UV', '双环负向三角面 UV')), 'XL_放样': ('20261220-loft-rect-atlas-v6360', ('实验放样 反转全部面', '反转侧面法线', '启用显式Profile索引排序', '启用Profile字段缩放', '逐截面适配 UV', '沿用旧版完整 UV', '折返时采用 C4D 末盖面序'))}


def matches_asset_query(item, query, extra_inputs):
    if not isinstance(query, str):
        return False
    needle = query.strip().casefold()
    if not needle:
        return False
    if not isinstance(item, dict):
        return False

    text_parts = []
    for key in ("name", "label", "description"):
        value = item.get(key)
        text_parts.append(value if isinstance(value, str) else "")
    if needle in " ".join(text_parts).casefold():
        return True

    for names in (item.get("inputs"), extra_inputs):
        if isinstance(names, (list, tuple)):
            for value in names:
                if isinstance(value, str) and value.strip().casefold() == needle:
                    return True
    return False


def matching_assets(query):
    """Return search rows without loading node groups or modifying the manifest."""
    for item in load_modifier_manifest():
        revision, ports = _EXTRA_SEARCH_INPUTS.get(item.get("name"), (None, ()))
        if matches_asset_query(item, query, ports if revision == item.get("revision") else ()):
            yield dict(item, _separate_live=True) if item['name']=='XL_破碎2.001（勉强算完成版）' else item
    live = dict(name='XL_破碎 2.0', label='破碎 2.0', description='破碎2.0 实时破碎 非破坏性破碎')
    if matches_asset_query(live, query, ('碎块数量','断面材质','断缝宽度','碎块缩放','外部点源','图片驱动','推开','灰度偏移一格')):
        yield live

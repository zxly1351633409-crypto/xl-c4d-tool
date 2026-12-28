"""Non-destructive XL bevel controls for the modeling shelf."""
import bpy
import math


def editable(context):
    obj = context.active_object
    return bool(context.mode == 'OBJECT' and obj and obj.type == 'MESH'
                and obj.is_editable and obj.select_get())


class XL_OT_add_bevel(bpy.types.Operator):
    bl_idname = 'object.xl_add_bevel_deformer'
    bl_label = 'XL 倒角'
    bl_description = '给活动网格添加可编辑的边或顶点倒角。宽度使用物体局部单位，非均匀缩放会影响实际宽度'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return editable(context)

    def execute(self, context):
        obj = context.active_object
        # Start small enough to leave the original faces on a default cube.
        bounds = obj.bound_box
        spans = [max(v[i] for v in bounds) - min(v[i] for v in bounds) for i in range(3)]
        initial_width = min(1.0, 0.05 * min((v for v in spans if v > 0.0), default=2.0))
        mod = obj.modifiers.new(name='XL_倒角', type='BEVEL')
        try:
            mod.affect = 'EDGES'
            mod.width = initial_width
            mod.segments = 1
            mod.limit_method = 'ANGLE'
            mod.angle_limit = math.radians(40)
            mod.use_clamp_overlap = True
            obj.modifiers.active = mod
        except Exception:
            obj.modifiers.remove(mod)
            raise
        return {'FINISHED'}


def button(layout):
    layout.operator('object.xl_add_bevel_deformer', text='倒角', icon='MOD_BEVEL')
    from . import xl_face_bevel
    xl_face_bevel.button(layout)


def quick(layout, mod):
    box = layout.box()
    box.label(text=mod.name, icon='MOD_BEVEL')
    box.prop(mod, 'affect', expand=True)
    if mod.offset_type == 'PERCENT':
        box.prop(mod, 'width_pct', text='百分比')
    else:
        box.prop(mod, 'width', text='宽度')
    box.prop(mod, 'segments', text='段数')
    box.prop(mod, 'limit_method', text='限制')
    if mod.limit_method == 'ANGLE':
        box.prop(mod, 'angle_limit', text='角度')
    box.prop(mod, 'use_clamp_overlap', text='限制重叠')


def register():
    try:
        bpy.ops.object.xl_add_bevel_deformer.get_rna_type()
    except (AttributeError, KeyError):
        bpy.utils.register_class(XL_OT_add_bevel)
    else:
        raise RuntimeError('倒角入口已存在，未覆盖')


def unregister():
    if XL_OT_add_bevel.is_registered:
        bpy.utils.unregister_class(XL_OT_add_bevel)

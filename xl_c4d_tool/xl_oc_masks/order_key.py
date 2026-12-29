import bpy

ORDERS=('XYZ','XZY','YXZ','YZX','ZXY','ZYX')

def curves(tree,pin):
    ad=tree.animation_data
    if not ad or not ad.action:return []
    path=pin.path_from_id('default_value')
    return [f for layer in ad.action.layers for strip in layer.strips for bag in strip.channelbags if bag.slot==ad.action_slot for f in bag.fcurves if f.data_path==path]

def target(ctx):
    from . import tree
    t=tree(ctx)
    if not t or not t.is_editable:return
    n=t.nodes.active
    if not n or n.type!='GROUP' or not n.node_tree or n.node_tree.get('xl_oc_revision') not in ('xl-box-edge-time-5','xl-box-edge-time-6','xl-box-edge-time-7','xl-box-edge-time-9','xl-box-edge-time-11','xl-box-edge-time-12','xl-box-edge-time-13','xl-box-edge-time-14','xl-box-edge-time-16','xl-box-depth-edge-5'):return
    a=n.inputs.get('OC旋转顺序');p=n.inputs.get('顺序动画')
    if not a or not p or p.type!='INT' or a.type!='MENU' or a.is_linked or p.is_linked or a.default_value not in ORDERS:return
    ad=t.animation_data
    if ad:
        if ad.nla_tracks or any(f.data_path==p.path_from_id('default_value') for f in ad.drivers):return
        if ad.action and (ad.action.users>1 or not ad.action.is_editable or len(ad.action.layers)>1 or len(ad.action.slots)!=1 or not ad.action_slot or any(len(layer.strips)>1 for layer in ad.action.layers)):return
    tracks=curves(t,p)
    if len(tracks)>1 or any(f.lock or f.mute or f.modifiers or any(k.interpolation!='CONSTANT' for k in f.keyframe_points) for f in tracks):return
    if tracks:
        f=tracks[0]
        if f.sampled_points or f.extrapolation!='CONSTANT' or (f.group and (f.group.lock or f.group.mute)):return
        frame=ctx.scene.frame_current+ctx.scene.frame_subframe
        # Prevent Blender insertion from treating a nearby subframe as an update.
        from struct import pack,unpack
        exact=unpack('f',pack('f',frame))[0]
        if any(abs(k.co.x-exact)<=.001 for k in f.keyframe_points):return
    return t,p,ORDERS.index(a.default_value)

class XL_OT_order_key(bpy.types.Operator):
    bl_idname='node.xl_noise_order_key'
    bl_label='记录当前噪波旋转顺序'
    bl_description='将菜单顺序记录为空白帧的常量关键帧，不覆盖已有键。第一帧之前沿用首个值。清除顺序动画后设为 −1 恢复菜单'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return target(context) is not None
    def execute(self,context):
        entry=target(context)
        if not entry:return {'CANCELLED'}
        t,p,index=entry
        frame=context.scene.frame_current+context.scene.frame_subframe
        old=p.default_value;p.default_value=index
        try:
            if not p.keyframe_insert('default_value',frame=frame):
                p.default_value=old
                return {'CANCELLED'}
        except (TypeError,RuntimeError):
            p.default_value=old
            return {'CANCELLED'}
        f,=curves(t,p)
        point=min(f.keyframe_points,key=lambda k:abs(k.co.x-frame))
        point.interpolation='CONSTANT';f.update()
        return {'FINISHED'}

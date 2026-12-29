"""XL 145 extension. Import TILE_CLASSES and draw_tile_extras in quick_tools."""
from .anchor_validated import XL_OT_brick_anchor,draw_row
from .brick_relative import XL_OT_relative_bump
from .cycle_gradient import CYCLE,STAMP, XL_OT_grout_gradient,OUTPUT,HEIGHT
from .cycle_grout import XL_OT_repeat_grout,uv_hint,has_motion
TILE_CLASSES=(XL_OT_repeat_grout,XL_OT_grout_gradient,XL_OT_brick_anchor,XL_OT_relative_bump)

def draw_tile_extras(box,node,ctx=None):
    mode=node.inputs.get('模式')
    if mode and (mode.is_linked or mode.default_value==0):
        from .row_edge import draw_row as legacy,REV as legacy_rev
        rev=node.node_tree.get('xl_row_revision')
        if not rev or rev==legacy_rev:legacy(box,node)
        if rev==legacy_rev:box.operator('node.xl_oc_brick_anchor',text='保留横缝，添加纵缝与配色选项')
        elif not rev or rev=='xl-tiles-row-edge-5':draw_row(box,node)
    box.operator('node.xl_oc_relative_bump')


    if not mode or (not mode.is_linked and mode.default_value!=0):return
    color=node.inputs.get('缝隙色')
    if color and color.enabled and color.type=='RGBA' and not color.is_linked:
        if has_motion(node.id_data,color):
            box.label(text='缝隙色已有关键帧或驱动',icon='INFO')
        else:
            hint=uv_hint(ctx,node.id_data)
            if hint:box.label(text=hint,icon='INFO')
            box.operator('node.xl_oc_repeat_grout')
    group=node.node_tree
    h=node.inputs.get(HEIGHT)
    p=node.outputs.get(OUTPUT)
    if group.get('xl_gradient_revision')in (STAMP,'xl-brick-gradient-signed-v1') and h and h.type=='VALUE' and p and p.type=='VECTOR':
        flag=node.inputs.get(CYCLE)
        if group.get('xl_gradient_revision')==STAMP and flag and flag.type=='BOOLEAN' and not flag.is_linked:box.prop(flag,'default_value',text=CYCLE)
        if h.is_linked:box.label(text=HEIGHT+'由连线控制',icon='LINKED')
        else:box.prop(h,'default_value',text=HEIGHT)
        if not p.is_linked:box.label(text='将渐变缝色法线接到材质法线输入',icon='INFO')
    elif group.get('xl_gradient_revision') or any(i.name in (OUTPUT,HEIGHT,CYCLE) for i in group.interface.items_tree):
        box.label(text='已有渐变法线或同名接口，保留原节点',icon='INFO')
    elif group.get('xl_oc_revision') in ('xl-tiles-2','xl-tiles-sync-2'):
        box.operator('node.xl_oc_grout_gradient')

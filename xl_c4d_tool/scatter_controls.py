"""Shared quick controls for XL modifier shelf and geometry node panel."""
import bpy
from .utils.modifier_inputs import modifier_input_entry,field_driven

def read(slot,group,key):
    if not isinstance(slot,bpy.types.NodesModifier):
        port=slot.inputs.get(key)
        return (port,'default_value') if port and not port.is_linked and port.enabled else (None,None)
    item=group.interface.items_tree.get(key)
    if not item or field_driven(slot,item.identifier):return None,None
    return modifier_input_entry(slot,item.identifier),'value'

def value(slot,group,key):
    target,prop=read(slot,group,key)
    return getattr(target,prop,None) if target else None

def inactive(slot,group,key):
    if not group.get('xl_scatter_extension'):return False
    if key in ('密度','数量','启用数量上限') and value(slot,group,'按数量') is True:return True
    if key in ('密度','种子','最小距离','数量','启用数量上限') and value(slot,group,'使用外部点位') is True:return True
    return key=='对齐法线' and value(slot,group,'朝向基准') not in (None,'沿用原设置')

def effective_count(slot):
    # Only the final direct modifier can be identified unambiguously.
    if not isinstance(slot,bpy.types.NodesModifier) or not slot.show_viewport:return None
    obj=slot.id_data
    if obj.modifiers[-1]!=slot or obj.type!='MESH':return None
    try:
        host=obj.evaluated_get(bpy.context.view_layer.depsgraph)
        a=host.data.attributes.get('xl_scatter_count')
        if a and a.data_type=='INT' and len(a.data):return a.data[0].value
        if not len(host.data.vertices):return 0
    except (ReferenceError,RuntimeError,AttributeError):pass
    return None

def draw(layout,slot,group,*,compact=False):
    def val(key):return value(slot,group,key)
    def control(box,key,label=None):
        obj,prop=read(slot,group,key)
        if obj:box.prop(obj,prop,text=label or key)
        else:box.label(text=key+' · 外部控制',icon='LINKED')
    def section(key,title):
        if getattr(bpy.context.region,'type',None)=='UI' and hasattr(layout,'panel'):
            try:
                head,body=layout.panel('xl_scatter_'+key+'_'+str(slot.as_pointer()),default_closed=True)
                head.label(text=title)
                return body
            except (RuntimeError,TypeError):pass
        box=layout.box();box.label(text=title)
        return box
    def button(row,action,title):
        op=row.operator('object.xl_scatter_points',text=title,icon='IMPORT' if action=='CSV' else 'PINNED')
        op.action=action
        if isinstance(slot,bpy.types.NodesModifier):
            op.modifier_name=slot.name;op.owner_name=slot.id_data.name
        else:
            op.tree_name=slot.id_data.name;op.node_name=slot.name
            if bpy.context.active_object:op.owner_name=bpy.context.active_object.name
    full=group.get('xl_scatter_base')=='XL_散布_完整系统'
    ext=full and val('使用外部点位')
    if compact:
        if ext:layout.label(text='外部点位已启用',icon='INFO')
        elif group.interface.items_tree.get('按数量'):
            row=layout.row(align=True)
            control(row,'按数量')
            if val('按数量'):control(row,'目标数量','数量')
        return
    if full:
        box=section('points','外部与冻结点位')
        if box is not None:
            control(box,'使用外部点位')
            if ext:
                control(box,'点位物体');control(box,'使用点位变换')
                if not val('点位物体'):box.label(text='请指定点网格',icon='INFO')
            row=box.row(align=True)
            button(row,'CSV','矩阵 CSV')
            if not ext or group.get('xl_scatter_extension')=='scatter-xl19-id353':button(row,'FREEZE','冻结分布')
    if ext and val('使用点位变换'):return
    if not ext and group.interface.items_tree.get('按数量'):
        box=layout.box()
        control(box,'按数量','按目标数量散布')
        if val('按数量'):
            control(box,'目标数量')
            actual=effective_count(slot)
            limit=val('目标数量')
            if actual is not None and limit is not None:
                box.label(text=f'有效点数  {actual} / {limit}',icon='INFO' if actual<limit else 'CHECKMARK')
                if actual<limit:
                    if val('启用法线阈值') and not val('阈值后补足'):box.label(text='角度筛选后保留原点位')
                    else:box.label(text='检查间距、遮罩或采样倍率')
            control(box,'采样倍率')
        if group.get('xl_normal_angle_v1'):
            control(box,'启用法线阈值','法线阈值 · 本地 +Z')
            if val('启用法线阈值'):
                control(box,'法线最小角')
                control(box,'法线最大角')
                if val('按数量'):control(box,'阈值后补足')
                lo,hi=val('法线最小角'),val('法线最大角')
                if lo is not None and hi is not None and lo>hi:box.label(text='最小角大于最大角，无有效点',icon='INFO')
        if full:
            control(box,'最小距离')
            control(box,'启用碰撞保护')
            if val('启用碰撞保护'):control(box,'实例安全半径')
    if group.interface.items_tree.get('朝向基准'):
        box=section('orient','朝向与模型轴')
        if box is not None:
            control(box,'朝向基准')
            if val('朝向基准')=='自定义向量':control(box,'自定义向上')
            if val('朝向基准')!='沿用原设置':control(box,'法线强度')
            elif full or group.get('xl_scatter_base')=='XL_散布_随机分布':control(box,'对齐法线')
            if group.interface.items_tree.get('按相邻面法线') and val('朝向基准')!='沿用原设置' and val('对齐法线') is False:
                control(box,'按相邻面法线')
            control(box,'模型朝上轴')
    box=section('random','随机变换')
    if box is not None:
        control(box,'独立种子')
        control(box,'随机缩放')
        if val('随机缩放'):
            control(box,'最小缩放');control(box,'最大缩放')
            if val('独立种子'):control(box,'缩放种子')
        control(box,'随机旋转');control(box,'随机倾斜')
        if val('独立种子') or val('随机倾斜'):control(box,'旋转种子')
    if full:
        box=section('field','遮罩与域影响')
        if box is None:return
        if not ext:
            control(box,'权重来源')
            mode=val('权重来源')
            if mode=='无':return
            if mode=='XL 域或属性':control(box,'域属性名')
            if mode=='顶点组':
                control(box,'顶点组名称');control(box,'反转顶点组')
            if mode=='纹理':
                for k in ['纹理图像','UV名称','纹理通道','反转纹理']:control(box,k)
            control(box,'权重影响密度')
        else:box.label(text='使用冻结时记录的权重')
        for k in ['缩放','高度','转角','法线']:
            if k=='法线' and val('朝向基准')=='沿用原设置':continue
            row=box.row(align=True)
            for side in ('黑端','白端'):control(row,side+k)

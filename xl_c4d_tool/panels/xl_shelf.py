"""Shared XL task shelf. UI only. Use the library's original operators and sockets."""
import bpy
from ..utils.primitives import MESH, SPLINE, CONTROLS, CIRCLE, known_circle, VIEW_ICONS
from ..utils.modifier_library import load_modifier_manifest, expected_group_revision, GROUP_REVISION_KEY
from ..utils.modifier_inputs import modifier_input_entry, get_modifier_input, field_driven
from ..utils.icon_manager import icon_value

FAMILIES = (
    ('HOME', '常用', '常用生成器和变形器', 'SOLO_ON', 0),
    ('GENERATE', '生成', '样条生成器、参数体与样条', 'MESH_CUBE', 1),
    ('BEND', '变形', '变形器和运动挤压', 'MOD_SIMPLEDEFORM', 2),
    ('MODEL', '建模', '建模和体积工具', 'MODIFIER', 3),
    ('CLONE', '克隆', '克隆和实例', 'MOD_ARRAY', 4),
    ('FX', '效果', '效果器', 'FORCE_TURBULENCE', 5),
    ('FIELD', '域', '域与域修改', 'SHADERFX', 6),
    ('SCATTER', '散布', '六种散布方式', 'OUTLINER_OB_POINTCLOUD', 7),
    ('ALL', '全部', '按原始分类访问完整工具库', 'LINENUMBERS_ON', 8),
)
KEYS = {
    'GENERATE':('generator.spline','generator.mesh','generator.spline_primitive'),
    'BEND':('deformer','mograph.deformer'),
    'MODEL':('generator.modeling','volume'),
    'CLONE':('mograph.generator',), 'FX':('effector',), 'FIELD':('field',), 'SCATTER':('scatter',),
}
PRIORITY = {
    'HOME':'挤压 扫描 旋转 放样 弯曲 扭曲 锥化 膨胀',
    'GENERATE':'挤压 扫描 旋转 放样 样条蒙版',
    'BEND':'弯曲 扭曲 锥化 膨胀 斜切 球化 置换 融化 样条约束',
    'MODEL':'对称 布尔 细分曲面 加厚 连接 内插面',
    'CLONE':'克隆_线性 克隆_网格 克隆_放射 克隆_蜂窝 克隆_对象 克隆_沿样条',
    'SCATTER':'散布_顶点分布 散布_边分布 散布_面分布 散布_随机分布 散布_体积分布 散布_完整系统',
}
PRIORITY = {k:tuple('XL_'+s for s in v.split()) for k,v in PRIORITY.items()}
GLYPHS = frozenset(PRIORITY['HOME']+PRIORITY['SCATTER']+PRIORITY['BEND'][4:6]+PRIORITY['CLONE']+tuple(CONTROLS)+('XL_样条蒙版',))
NATIVE = {
    'C4D_圆柱':'MESH_CYLINDER','C4D_圆锥':'MESH_CONE','C4D_圆环':'MESH_TORUS','C4D_圆盘':'MESH_CIRCLE',
    'C4D_平面':'MESH_PLANE','球体':'MESH_UVSPHERE','C4D_立方体':'MESH_CUBE','C4D_样条_圆形':'CURVE_BEZCIRCLE',
    'XL_对称':'MOD_MIRROR','XL_加厚':'MOD_SOLIDIFY','XL_置换':'MOD_DISPLACE','XL_布尔':'MOD_BOOLEAN',
    'XL_细分曲面':'MOD_SUBSURF','XL_样条约束':'MOD_CURVE','XL_连接':'AUTOMERGE_ON','XL_融化':'MOD_FLUIDSIM',
    'XL_爆炸':'MOD_EXPLODE','XL_减面':'MOD_DECIM','收缩包裹':'MOD_SHRINKWRAP',
}
FOCUS = {
    'XL_破碎 2.0':('碎块数量','随机种子','断缝宽度','碎块缩放','推开','断面材质','外部点源','点源对象','图片驱动','图片','采样精度','翻转','灰度对比度','减少薄板叠层'),
    'XL_弯曲':('强度','方向','保持长度'), 'XL_扭曲':('角度','尺寸'),
    'XL_锥化':('强度','曲率','圆角'), 'XL_膨胀':('上限因数','下限因数','轴向'),
    'XL_球化':('强度','半径'), 'XL_斜切':('强度','角度','曲率'), 'XL_融化':('强度',),
    'XL_挤压':('挤出距离','挤出方向','起点封盖','终点封盖'),
    'XL_扫描':('截面物体','起始宽度','终点宽度'), 'XL_旋转':('角度','分辨率','末端缩放'),
    'XL_放样':('U向分辨率','V向分辨率','封顶'), 'XL_细分曲面':('细分级别','渲染细分级别'),
    'XL_对称':('X轴','Y轴','Z轴'), 'XL_布尔':('布尔对象B','操作模式'),
}
def choose(family, items):
    lookup={i['name']:i for i in items}
    order=PRIORITY.get(family,())
    if family=='GENERATE':order=(*MESH,*SPLINE,*order)
    first=[lookup[n] for n in order if n in lookup]
    tail=[i for key in KEYS.get(family,()) for i in items if i['category_key']==key and i['name'] not in order]
    return first+tail

def button(layout,item,node=False,short=False):
    name=item['name']
    if name == 'XL_破碎 2.0':
        if node:layout.operator_context='INVOKE_DEFAULT'
        route='node.xl_place_asset_group' if node else 'object.xl_apply_c4d_node_group'
        live=layout.operator(route, text='破碎 2.0', icon='MOD_EXPLODE')
        live.group_name=name
        live.tooltip='实时破碎 · 几何节点。封闭网格支持图片、点源对象、断缝和推开。' + ('单击放置，Esc 取消' if node else '直接添加到选中网格，保留源对象与上游修改器')
        return
    full=item.get('label') or name
    label=full
    if short:
        for start in ('散布_', '克隆_', '样条_', '域修改_'):
            if label.startswith(start):
                label=label[len(start):]
                break
        if label.endswith('效果器') and len(label)>3:
            label=label[:-3]
        if name=='XL_贝塞尔曲面':label='贝塞尔曲面'
    glyph=0
    if name in GLYPHS:
        # Blender recolors native icons only. Pick a contrasting raster for the current button.
        bg=bpy.context.preferences.themes[0].user_interface.wcol_regular.inner
        if .2126*bg[0]+.7152*bg[1]+.0722*bg[2]>.62:
            glyph=icon_value('light::'+name)
        glyph=glyph or icon_value(name)
    args={'icon_value':glyph} if glyph else {'icon':NATIVE.get(name,item.get('fallback_icon','GEOMETRY_NODES'))}
    if node:layout.operator_context='INVOKE_DEFAULT'
    create = not node and name in CONTROLS
    route = ('node.xl_place_asset_group' if node else
             'object.xl_create_primitive' if create else 'object.xl_apply_c4d_node_group')
    if create and name in VIEW_ICONS and not glyph:
        args={'icon':VIEW_ICONS[name]}
    if create and short and name=="XL_贝塞尔曲面":
        label="贝塞尔面"
    op=layout.operator(route, text=label,**args)
    op.group_name=name
    action='移动到画布，单击放置，Esc 取消' if node else ('按所选网格和导轨添加或重绑' if name=='XL_样条约束' else '添加到所选的兼容对象')
    if create:
        action='在 3D 游标处新建独立对象，保留当前对象'
    op.tooltip=full+' · '+action+'\n'+(item.get('description') or name)


    if not node and name == 'XL_四边重网格':
        sub = layout.row(align=True)
        sub.operator_context = 'INVOKE_DEFAULT'
        extra = sub.operator(route, text='保形网格重构', icon='MESH_TORUS')
        extra.group_name = name
        extra.remesh_candidate = True
        extra.tooltip = '选择规则环带、双壁弯管、保形接头、配对曲面或开放平面，生成独立对象并保留源网格'

    if name == 'XL_破碎2.001（勉强算完成版）':
        if not item.get('_separate_live'):
            button(layout,{'name':'XL_破碎 2.0'},node=node)
        if node:
            return
        # Each action needs its own grid cell, including in search and three-column layouts.
        previous = layout.operator_context
        layout.operator_context = 'INVOKE_DEFAULT'
        try:
            active = bpy.context.active_object
            if active and active.get('_xl_fracture_source'):
                if active.get('_xl_voronoi_batch'):
                    redo = layout.operator('object.xl_fracture_v2', text='重建', icon='FILE_REFRESH')
                    redo.voronoi_rebuild = True
                layout.operator('object.xl_restore_fracture_source', text='恢复源', icon='HIDE_OFF').isolate_batch = bool(active.get('_xl_voronoi_batch') and '_xl_voronoi_slot' in active)
        finally:
            layout.operator_context = previous

def status(layout,context,node):
    if node:
        t=getattr(context.space_data,'edit_tree',None)
        valid=bool(t and t.is_editable)
        text=('单击放置 · Esc 取消' if valid else '先打开可编辑的节点树')
    else:
        from ..operators.modifier_library import supports_geometry_nodes_modifier
        sel=[o for o in context.selected_objects if supports_geometry_nodes_modifier(o)]
        valid=bool(sel and context.mode=='OBJECT')
        if context.mode!='OBJECT':text='切回物体模式添加'
        elif not sel:text='先选对象' if context.scene.xl_c4d_tool_props.xl_shelf!='HOME' else '生成可直接新建'
        elif len(sel)==1:text=sel[0].name
        else:text='已选 %d 个可用对象'%len(sel)
    layout.label(text=text,icon=('MOUSE_LMB' if node else 'OBJECT_DATA') if valid else 'INFO')
    return valid

def shelf(layout,context,props,node=False,columns=2):
    family=props.xl_shelf
    narrow=getattr(context.region,"width",350)/max(1,context.preferences.system.ui_scale)<228
    width=getattr(context.region,"width",350)/max(1,context.preferences.system.ui_scale)
    title=next((label for key,label,*_ in FAMILIES if key==family),"")
    line=layout.row(align=True)
    if width<266:
        # Keep all nine categories reachable when nine icon targets cannot fit.
        line.prop(props,"xl_shelf",text="")
        for key,label,desc,icon,num in FAMILIES[:2]:
            line.prop_enum(props,"xl_shelf",key,text="",icon=icon)
    else:
        line.scale_y=1.24
        for key,label,desc,icon,num in FAMILIES:
            line.prop_enum(props,"xl_shelf",key,text="",icon=icon)
        line.label(text=title)
    if family=='GENERATE':
        cols=1 if width<178 or columns==1 else (3 if width>=268 else 2)
        if node:
            available=status(layout,context,True)
        else:
            from ..operators.modifier_library import supports_geometry_nodes_modifier
            available=context.mode=='OBJECT' and any(supports_geometry_nodes_modifier(o) for o in context.selected_objects)
            if context.mode!='OBJECT':
                layout.label(text="切回物体模式新建",icon='INFO')
        items=load_modifier_manifest()
        lookup={i['name']:i for i in items}
        for caption,icon,keys in (
                ('网格参数体','MESH_CUBE',MESH),
                ('样条参数体','CURVE_BEZCIRCLE',SPLINE),
                ('样条生成器','MODIFIER',PRIORITY['GENERATE'])):
            if icon=='MODIFIER':
                layout.separator(factor=.4)
                title='样条生成器' if node else ('作用于所选' if available else '生成器 · 先选可用对象')
                layout.label(text=title,icon='MODIFIER')
            else:
                layout.label(text='网格' if icon=='MESH_CUBE' else '样条',icon=icon)
            grid=layout.grid_flow(row_major=True,columns=cols,
                                  even_columns=True,even_rows=True,align=True)
            grid.enabled=available if node or icon=='MODIFIER' else context.mode=='OBJECT'
            grid.scale_y=1.1
            for name in keys:
                if name in lookup:
                    button(grid,lookup[name],node=node,short=True)
        return True
    if not node and family=='ALL':
        layout.label(text='全部工具' if context.mode=='OBJECT' else '请切回物体模式',icon='LINENUMBERS_ON')
        return False
    heading=layout.row(align=True)
    heading.alignment='LEFT'
    ok=status(heading,context,node)
    if family=='ALL':return False
    items=choose(family,load_modifier_manifest())
    grid=layout.grid_flow(row_major=True,columns=1 if narrow else min(3,max(1,columns)),even_columns=True,even_rows=True,align=True)
    grid.enabled=ok
    grid.scale_y=1.36
    for item in items:button(grid,item,node,True)
    if family=='MODEL' and not node:
        from .. import xl_bevel
        xl_bevel.button(grid)
    return True

def identity(group):
    if not group:return ''
    if group.name=='XL_破碎 2.0' and group.get('xl_live_fracture_revision') in {'GN101','GN103','GN104'}:return group.name
    root,sep,tail=group.name.rpartition('.')
    name=root if sep and tail.isdigit() else group.name
    if name == CIRCLE and not expected_group_revision(name):
        return name if known_circle(group) else ''
    rev=group.get(GROUP_REVISION_KEY)
    return name if rev and rev==expected_group_revision(name) else ''

def quick(layout,context,node=False):
    if node:
        tree=getattr(context.space_data,'edit_tree',None)
        m=tree.nodes.active if tree and tree.is_editable else None
        if not m or m.type!='GROUP' or not m.select or m.mute:return None
        group=m.node_tree
    else:
        obj=context.active_object
        if not obj or not obj.select_get() or not getattr(obj,'modifiers',None):return None
        m=obj.modifiers.active
        if m and m.type=='BEVEL' and m.name.split('.')[0]=='XL_倒角':
            from .. import xl_bevel
            xl_bevel.quick(layout,m)
            return m
        if not m or m.type!='NODES':return None
        group=m.node_group
    name=identity(group)
    if name.startswith('XL_散布_') and not node:
        from .main_panel import _scatter_preview_controls
        layout.label(text=m.name.replace('散布_', '散布 · '),icon='OUTLINER_OB_POINTCLOUD')
        _scatter_preview_controls(layout,m)
        return m
    if not node:
        from ..operators.spline_cloner_presets import CLONER_CONTROLS, cloner_handles
        if name in CLONER_CONTROLS and group.name == name:
            layout.label(text=m.name,icon='MOD_ARRAY')
            cloner_handles(layout,m)
            return m
    controls=CONTROLS.get(name) or FOCUS.get(name)
    if not controls:return None
    ports={s.name:s for s in group.interface.items_tree if s.item_type=='SOCKET' and s.in_out=='INPUT' and not getattr(s,'hide_in_modifier' if not node else 'hide_in_node',False)}
    box=layout.box()
    box.label(text=(m.label or name.removeprefix("XL_").removeprefix("C4D_")) if node else m.name,icon='NODETREE' if node else 'MODIFIER')
    col=box.column(align=True)
    if not node and not m.show_viewport:col.label(text='此修改器已在视口隐藏',icon='HIDE_ON')
    profile_link=False
    if name=='XL_扫描':
        if node:
            profile=m.inputs.get("截面几何")
            path=m.inputs.get("几何数据")
            if path and not any(l.is_valid and not l.is_muted for l in path.links):col.label(text="连接路径到几何数据",icon='INFO')
            profile_link=bool(profile and any(l.is_valid and not l.is_muted for l in profile.links))
            source=m.inputs.get("截面物体")
            has_object=source and (source.is_linked or source.default_value)
            if profile_link:col.label(text="优先使用已接的截面曲线",icon='LINKED')
        else:
            port=ports.get("截面物体")
            has_object=port and get_modifier_input(m,port.identifier)
        if not profile_link and not has_object:
            col.label(text="接入截面曲线或选截面物体" if node else "可选择曲线作为截面",icon='INFO')
    small=getattr(context.region,"width",350)/max(1,context.preferences.system.ui_scale)<228
    captions={'挤出方向':'方向','起点封盖':'首盖','终点封盖':'尾盖',
              '上限因数':'上限','下限因数':'下限','操作模式':'操作','布尔对象B':'对象 B',
              '截面物体':'截面','U向分辨率':'U 段数','V向分辨率':'V 段数'} if small else {}
    if name=='XL_破碎 2.0':
        def live_on(k):
            port=ports.get(k)
            if not port:return False
            if node:
                value=m.inputs.get(k)
                return bool(value and (value.is_linked or value.default_value))
            return bool(get_modifier_input(m,port.identifier))
        if not live_on('图片驱动'):
            controls=tuple(k for k in controls if k not in ('图片','采样精度','翻转','灰度对比度','减少薄板叠层'))
        elif '图片表面采样' in ports:
            if live_on('外部点源'):
                col.label(text='当前优先使用外部点源', icon='INFO')
            else:
                controls=(*controls, '图片表面采样')
                if live_on('图片表面采样'):
                    controls=tuple(k for k in controls if k!='减少薄板叠层')+('外表面 UV','表面深度','稳定重叠深度','表面 sRGB 灰度')
                    if '表面候选基数' in ports:
                        controls=(*controls,'表面候选基数')
                        captions['表面候选基数']='固定采样基数（0 跟随）'
                    if '表面累计抽样' in ports:
                        controls=(*controls,'表面累计抽样')
                        captions['表面累计抽样']='稀疏亮区补采'
                    if '表面序列抽样' in ports:
                        controls=(*controls,'表面序列抽样')
                        linked=(node and m.inputs.get('表面序列抽样') and m.inputs['表面序列抽样'].is_linked)
                        driven=not node and field_driven(m,ports['表面序列抽样'].identifier)
                        if not linked and not driven and live_on('表面序列抽样'):
                            controls=tuple(k for k in controls if k not in ('表面 sRGB 灰度','表面候选基数','表面累计抽样'))
                            if live_on('稳定重叠深度') or live_on('独立深度种子'):
                                col.label(text='深度沿用自选设置',icon='INFO')
                            else:
                                col.label(text='原像素 sRGB · 按面序分配深度',icon='INFO')
                    if '修复重叠交点' in ports:
                        controls=(*controls,'修复重叠交点')
                    if '独立深度种子' in ports:
                        controls=(*controls,'独立深度种子')
                        if live_on('独立深度种子'):
                            controls=(*controls,'深度随机种子')
                    captions['外表面 UV']='UV 名'
                    col.label(text='表面按 UV 覆盖取样，片数可变', icon='INFO')
                elif '修复体积交点' in ports:
                    controls=(*controls,'修复体积交点')
                    if '体积稀疏补采' in ports:
                        controls=(*controls,'体积稀疏补采')
        if not live_on('外部点源'):
            controls=tuple(k for k in controls if k!='点源对象')
    for key in controls:
        caption="身高" if key=="身高（默认姿态候选）" else captions.get(key,key)
        if profile_link and key=='截面物体':caption='备用'
        port=ports.get(key)
        if port is None:continue
        if node:
            value=m.inputs.get(key)
            if value is None or not value.enabled or value.is_unavailable:continue
            if value.is_linked:col.label(text=key+' · 由连线控制',icon='LINKED')
            elif hasattr(value,'default_value'):col.prop(value,'default_value',text=caption)
        else:
            s=modifier_input_entry(m,port.identifier)
            if field_driven(m,port.identifier):col.label(text=key+' · 由属性控制',icon='LINKED')
            elif s:col.prop(s,'value',text=caption)
            elif port.identifier in m:col.prop(m,'["%s"]'%bpy.utils.escape_identifier(port.identifier),text=caption)
    if name=='XL_破碎 2.0' and '体积稀疏补采' in controls and live_on('体积稀疏补采'):
        col.label(text='零缝凸薄板 · 亮列太少会分层', icon='INFO')
    if not node and name in ('XL_弯曲','XL_扭曲','XL_锥化'):
        key='角度' if name=='XL_扭曲' else '强度'
        if key in ports:
            p=ports[key].identifier
            if not field_driven(m,p) and get_modifier_input(m,p)==0.0:
                col.label(text='拖动'+key+'查看变形',icon='MOUSE_LMB')
    return m

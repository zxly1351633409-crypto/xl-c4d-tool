from .animation_copy import isolate_actions,discard_unused
"""Optional row-edge alignment for 145. No registration or writes on import."""
KEY='错缝砖横缝锚定'
VERT='纵缝按奇偶行锚定'
TONE='砖色等权随机'
REV='xl-tiles-row-edge-5'

def check_motion(tree):
    ad=tree.animation_data
    if not ad:return
    paths={tree.nodes[key].inputs[ix].path_from_id('default_value')
           for key,ix in [('Math.006',1),('Math.020',0),('Math.015',0),('Math.024',1)]}
    paths.update(tree.nodes[key].inputs[1].path_from_id('default_value') for key in ('Math.005','Math.008','Math.175'))
    if tree.get('xl_row_revision')==LEGACY:
        a=tree.nodes['Math.006'].inputs[1].links[0].from_node
        b=tree.nodes['Math.020'].inputs[0].links[0].from_node
        _,gate=legacy_nodes(tree.nodes)
        mul=a.inputs[3].links[0].from_node
        paths.update(p.path_from_id('default_value') for p in [a.inputs[2],b.inputs[2],b.inputs[3],mul.inputs[1],gate.inputs[1]])
    def check(curves):
        if any(c.data_path in paths for c in curves):
            raise ValueError('行相位、缝宽或色偏带有动画或驱动，保留原有节点')
    def action(owner):
        a=owner.action
        if not a:return
        slot=owner.action_slot
        for layer in a.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if not slot or bag.slot_handle==slot.handle:check(bag.fcurves)
    def walk(strips):
        for strip in strips:
            if strip.type=='CLIP':action(strip)
            elif strip.type=='META':walk(strip.strips)
    check(ad.drivers)
    action(ad)
    for track in ad.nla_tracks:walk(track.strips)

LEGACY='xl-tiles-row-edge-1'
def legacy_nodes(n):
    def linked(sock):
        if not sock.is_linked or sock.links[0].is_muted:raise ValueError('原有横缝接线已改动')
        return sock.links[0].from_node
    a,b=linked(n['Math.006'].inputs[1]),linked(n['Math.020'].inputs[0])
    use=linked(a.inputs[0])
    gate=linked(use.inputs[0])
    if not (a.type==b.type=='MIX' and linked(b.inputs[0])==use
            and use.operation=='MULTIPLY' and gate.operation=='GREATER_THAN'
            and use.inputs[1].links[0].from_socket.name==KEY
            and gate.inputs[0].links[0].from_socket.name=='缝隙宽度'
            and not gate.inputs[1].is_linked and gate.inputs[1].default_value==0
            and len(gate.outputs[0].links)==1 and not any(q.mute for q in [a,b,use,gate])):
        raise ValueError('原有横缝锚定已改动')
    mul=linked(a.inputs[3])
    def fixed(pin,value):return not pin.is_linked and abs(pin.default_value-value)<1e-6
    if not (a.data_type==b.data_type=='FLOAT' and fixed(a.inputs[2],-.05) and fixed(b.inputs[2],.205)
            and fixed(b.inputs[3],.2) and mul.type=='MATH' and not mul.mute and mul.operation=='MULTIPLY'
            and fixed(mul.inputs[1],-2.5) and linked(mul.inputs[0]).type=='GROUP_INPUT'
            and linked(gate.inputs[0])==linked(mul.inputs[0]) and linked(use.inputs[1])==linked(mul.inputs[0])
            and mul.inputs[0].links[0].from_socket.name=='缝隙宽度'
            and not any(q.use_clamp for q in (mul,use,gate)) and not a.clamp_result and not b.clamp_result):
        raise ValueError('旧横缝内的行相位、倍率或缝宽已自定义，未升级')
    return use,gate

def build_row_group(source):
    legacy=source.get('xl_row_revision')==LEGACY
    if (source.get('xl_row_revision') and not legacy) or source.library or source.get('xl_oc_revision') not in ('xl-tiles-2','xl-tiles-sync-2'):
        raise ValueError('仅支持本地 145 砖瓦或三角同步组')
    if any(p.name in ((VERT,TONE) if legacy else (KEY,VERT,TONE)) for p in source.interface.items_tree):
        raise ValueError('已有同名砖瓦控件，保留原有接线')
    n=source.nodes
    scale=n.get('Math.015')
    if (not scale or scale.operation!='MULTIPLY' or scale.inputs[0].is_linked
        or abs(scale.inputs[0].default_value-.92)>1e-6
        or not scale.inputs[1].is_linked or scale.inputs[1].links[0].from_node!=n.get('Math.014')):
        raise ValueError('纵缝宽度已自定义，保留原有接线')
    for name in ('Math.005','Math.008'):
        if n[name].inputs[1].is_linked:
            raise ValueError('行列倍率已有接线，保留原有接线')
    row=n['Math.006'];dist=n['Math.020'];half=n['Math.175']
    if not (row.operation=='ADD' and dist.operation=='MULTIPLY' and n['Math.005'].inputs[1].default_value==7.5
            and half.operation=='MULTIPLY' and not half.inputs[1].is_linked and half.inputs[1].default_value==.5
            and half.inputs[0].is_linked and half.inputs[0].links[0].from_socket.name=='缝隙宽度'):
        raise ValueError('行高或缝宽换算已改动')
    if legacy:
        legacy_nodes(n)
    elif not (row.operation=='ADD' and not row.inputs[1].is_linked and abs(row.inputs[1].default_value+.05)<1e-6
        and dist.operation=='MULTIPLY' and not dist.inputs[0].is_linked and abs(dist.inputs[0].default_value-.205)<1e-6
        and half.inputs[0].links[0].from_socket.name=='缝隙宽度' and n['Math.005'].inputs[1].default_value==7.5):
        raise ValueError('行相位或宽度接线与原组不同')
    g=source.copy()
    try:
        g.name='XL_OC_砖瓦图案.砖缝锚定'
        g['xl_oc_revision']='xl-tiles-sync-2' if '三角缝宽同步' in source.interface.items_tree else REV;g['xl_row_revision']=REV;g.use_fake_user=False
        if g.asset_data:g.asset_clear()
        if not legacy:
            socket=g.interface.new_socket(name=KEY,in_out='INPUT',socket_type='NodeSocketBool')
            socket.default_value=False;socket.description='错缝砖横缝从整行起点向上展开，纵缝向左展开，奇偶行交替偏移'
        opt=g.interface.new_socket(name=VERT,in_out='INPUT',socket_type='NodeSocketBool')
        opt.default_value=False
        opt.description='需先开启横缝锚定。调整纵缝和砖色分区，零缝时保持格号，仍保留 XL 的固定行周期'
        tone=g.interface.new_socket(name=TONE,in_out='INPUT',socket_type='NodeSocketBool')
        tone.default_value=False
        tone.description='移除错缝砖的固定色偏，保留每格原随机值和随机性控制。不会匹配 OC 的逐格编号'
        n=g.nodes;L=g.links
        x,y=n['Math.006'].location
        inp=n.new('NodeGroupInput');inp.location=(x-930,y-820)
        for o in inp.outputs:
            if o.name not in (KEY,VERT,'缝隙宽度'):o.hide=True
        if legacy:
            use,gate=legacy_nodes(n)
            inp.location=(x-1150,y-1470)
        else:
            mul=n.new('ShaderNodeMath');mul.operation='MULTIPLY';mul.label='横缝中心 · 半宽换算行高';mul.location=(x-680,y-820)
            L.new(inp.outputs['缝隙宽度'],mul.inputs[0]);mul.inputs[1].default_value=-2.5
            gate=n.new('ShaderNodeMath');gate.operation='GREATER_THAN';gate.inputs[1].default_value=0
            gate.location=(x-680,y-1050);gate.label='非零缝宽'
            L.new(inp.outputs['缝隙宽度'],gate.inputs[0])
            use=n.new('ShaderNodeMath');use.operation='MULTIPLY';use.location=(x-680,y-1250);use.label='启用砖缝锚定'
        continuity=n.new('ShaderNodeMath');continuity.operation='MAXIMUM';continuity.label='纵缝锚定时零宽不换格'
        continuity.location=(x-440,y-1370)
        L.new(gate.outputs[0],continuity.inputs[0]);L.new(inp.outputs[VERT],continuity.inputs[1])
        if legacy:
            L.new(continuity.outputs[0],use.inputs[0])
        else:
            L.new(continuity.outputs[0],use.inputs[0]);L.new(inp.outputs[KEY],use.inputs[1])
            for i,(dest,k,val) in enumerate([('Math.006',1,None),('Math.020',0,.2)]):
                select=n.new('ShaderNodeMix');select.data_type='FLOAT';select.location=(x-425,y-820-i*260)
                select.label=['横缝中心','横向砖缝距离'][i]
                L.new(use.outputs[0],select.inputs[0]);select.inputs[2].default_value=n[dest].inputs[k].default_value
                if val is None:L.new(mul.outputs[0],select.inputs[3])
                else:select.inputs[3].default_value=val
                L.new(select.outputs[0],n[dest].inputs[k])
        # Only shift the factory-positioned mix nodes in this private copy.
        for index,(dest,k0) in enumerate((('Math.006',1),('Math.020',0))):
            sel=n[dest].inputs[k0].links[0].from_node
            if not sel.parent and sel.type=='MIX' and abs(sel.location.x-(x-425))<1e-4 and abs(sel.location.y-(y-820-index*260))<1e-4:
                sel.location.x=x-480
        # Below the occupied columns, leaving existing node locations intact.
        bottom=min((p.location_absolute.y-max(335,p.dimensions.y)
                    for p in n if p.location_absolute.x+p.width>=x-40 and p.location_absolute.x<x+1080),default=y-1150)
        y=min(y,bottom+1150)
        # OC right edge anchors: U=0 on odd rows, U=-1/3 on even rows.
        # Keep the XL horizontal period, do not approximate the OC row RNG.
        if not (n['Math.007'].operation=='FLOOR' and n['Math.008'].inputs[1].default_value==2.25 and n['Math.010'].inputs[1].links[0].from_node==n['Math.009'] and n['Math.015'].operation=='MULTIPLY'):
            raise ValueError('纵缝格号接线与原组不同')
        def math(op,label,a,b,dx,dy):
            z=n.new('ShaderNodeMath');z.operation=op;z.label=label;z.location=(x+dx,y+dy)
            for ix,v in enumerate([a,b]):
                if isinstance(v,(float,int)):z.inputs[ix].default_value=v
                else:L.new(v,z.inputs[ix])
            return z.outputs[0]
        enabled=math('MULTIPLY','仅显式启用纵缝',use.outputs[0],inp.outputs[VERT],420,-1490)
        def switch(label,old,new,dx,dy):
            z=n.new('ShaderNodeMix');z.data_type='FLOAT';z.label=label;z.location=(x+dx,y+dy)
            L.new(enabled,z.inputs[0])
            for ix,v in enumerate([old,new]):
                if isinstance(v,(float,int)):z.inputs[ix+2].default_value=v
                else:L.new(v,z.inputs[ix+2])
            return z.outputs[0]
        odd=math('FLOORED_MODULO','负行奇偶',n['Math.007'].outputs[0],2,0,-1150)
        shift=math('MULTIPLY','交错行偏移',odd,-.75,210,-1150)
        anchor=math('ADD','偶行三分之一 UV',shift,.75,420,-1150)
        phase=math('ADD','右边界向左展开',anchor,n['Math.175'].outputs[0],630,-1150)
        L.new(switch('纵缝相位',n['Math.009'].outputs[0],phase,855,-1150),n['Math.010'].inputs[1])
        L.new(switch('纵缝按格宽',n['Math.015'].inputs[0].default_value,1,855,-1490),n['Math.015'].inputs[0])
        offset=n['Math.024']
        if not (offset.operation=='ADD' and abs(offset.inputs[1].default_value-.043)<1e-6 and not offset.inputs[1].is_linked and n['Mix.011'].inputs[2].links[0].from_node==offset):
            raise ValueError('砖色接线与原组不同')
        ctrl=n.new('NodeGroupInput');ctrl.location=(x+320,y-1830)
        for o in ctrl.outputs:
            if o.name!=TONE:o.hide=True
        bias=n.new('ShaderNodeMix');bias.data_type='FLOAT';bias.location=(x+550,y-1830);bias.label='保留原色偏 / 无偏移'
        bias.inputs[2].default_value=offset.inputs[1].default_value;bias.inputs[3].default_value=0
        L.new(ctrl.outputs[TONE],bias.inputs[0]);L.new(bias.outputs[0],offset.inputs[1])
        if not all(l.is_valid for l in L):raise ValueError('无效接线')
        return g
    except Exception:
        import bpy
        bpy.data.node_groups.remove(g)
        raise

import bpy
class XL_OT_brick_anchor(bpy.types.Operator):
    bl_idname='node.xl_oc_brick_anchor'
    bl_label='错缝砖双向锚定与配色'
    bl_description='只修改所选节点的副本，横缝和高度随宽度从行起点展开，可另开纵缝锚定'
    bl_options={'UNDO'}
    def execute(self,context):
        from .quick_tools import active,index
        from .tile_sync import build_sync_group
        t,node=active(context)
        if index(node)!=6:return {'CANCELLED'}
        old=node.node_tree
        if old.get('xl_row_revision')==REV:
            flag=node.inputs.get(KEY)
            if not flag or flag.is_linked:return {'CANCELLED'}
            flag.default_value=True
            return {'FINISHED'}
        created=[];temp=g=None
        try:
            check_motion(old)
            if old.get('xl_oc_revision')=='xl-tiles-2':
                temp=build_sync_group(old)
            g=build_row_group(temp or old)
            isolate_actions(old,g,created)
            node.node_tree=g
            if old.get('xl_row_revision')!=LEGACY:node.inputs[KEY].default_value=True
        except Exception as exc:
            if g:
                node.node_tree=old
                if not g.users:bpy.data.node_groups.remove(g)
            discard_unused(created)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        finally:
            if temp and not temp.users:bpy.data.node_groups.remove(temp)
        return {'FINISHED'}

def draw_row(box,node):
    if node.node_tree.get('xl_row_revision')==REV:
        flag=node.inputs.get(KEY)
        if flag and not flag.is_linked:box.prop(flag,'default_value',text=KEY)
        vert=node.inputs.get(VERT)
        if flag and (flag.is_linked or flag.default_value) and vert and not vert.is_linked:
            box.prop(vert,'default_value',text=VERT)
        tone=node.inputs.get(TONE)
        if tone and not tone.is_linked:box.prop(tone,'default_value',text=TONE)
    elif node.node_tree.get('xl_oc_revision') in ('xl-tiles-2','xl-tiles-sync-2'):
        box.operator('node.xl_oc_brick_anchor')

import math,bpy
TITLE='切面预览 · 12'
# Blender translates automatically named nodes at creation time. Keep the
# strict graph check, including the names used to patch specific ray inputs.
# Stock pairs below have identical indexed graphs across tested languages.
STOCK=frozenset((
    # en_US (single distance, adaptive)
    'fd39f922ba5fa50b2ad51c84091a26cc309e235a07c400e84a7473c52352fe44',
    '0f205865720d20f7c869821907722503eee7a8c6fd46a35281aca13ecffb7928',
    # zh_HANS (single distance, adaptive)
    'fdbba41c87812938ed021b3127b5c8f3887ec511aba7ecb63165cd8ad556be9c',
    '2c700440d36e7625d20183a64bb14f049127441e1d77fd8d00ff3556ac59fca8',
    # ja_JP (single distance, adaptive)
    'c8811d9ce3b1fa27d019d0dbd7e53f1c606cd863188166403fc7e7b311c75763',
    '25b0b72ad2f930027b02cca5a733a8959ed9dcf7e9825d291fb06b33c809e678',
))

BACKUP='_xl_curvature_previous_571'
TOKEN='_xl_curvature_snapshot_571'

def extend(shell,core,src):
    core.name='曲率 · 十二射线预览'
    # Resample each pair at its equal-area midpoint. Every third ray stays tangent.
    for i in range(12):
        idx=2*i
        tangent=idx%3==1
        sector=i//3
        slot=2*sector+i%3
        rho=.5 if tangent else (slot+.5)/8
        z=math.sqrt(1-rho)
        a=sector*math.pi/2 if tangent else slot*math.pi*(3-math.sqrt(5))
        r=math.sqrt(rho)
        for j,val in enumerate((z,r*math.cos(a),r*math.sin(a))):
            pin=core.nodes['Mix.%03d'%(55+3*idx+j)].inputs[2]
            assert not pin.is_linked
            pin.default_value=val
        pair=core.nodes['Math.%03d'%(243+i)]
        assert pair.operation=='ADD'
        core.links.remove(pair.inputs[1].links[0]);pair.inputs[1].default_value=0.
    core.nodes['Math.299'].inputs[1].default_value=1/12
    keep=set()
    def visit(n):
        if n in keep:return
        keep.add(n)
        for pin in n.inputs:
            for e in pin.links:visit(e.from_node)
    visit(next(n for n in core.nodes if n.type=='GROUP_OUTPUT'))
    for n in list(core.nodes):
        if n not in keep:core.nodes.remove(n)
    assert sum(n.bl_idname=='ShaderNodeRaycast' for n in core.nodes)==12
    out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    shell.interface.new_socket(name=TITLE,in_out='OUTPUT',socket_type='NodeSocketFloat')
    q=shell.nodes.new('ShaderNodeGroup');q.node_tree=core;q.location=(src.location.x,src.location.y-550)
    for x in q.inputs:shell.links.new(src.inputs[x.name].links[0].from_socket,x)
    shell.links.new(q.outputs['切面首击'],out.inputs[TITLE])

    if any(not e.is_valid for g in (shell,core) for e in g.links):raise ValueError('预览接线无效')
    shell['xl_oc_revision']='xl-curvature-preview-569'

class XL_OT_contact_preview(bpy.types.Operator):
    bl_idname='node.xl_contact_preview'
    bl_label='添加切面预览输出'
    bl_description='复制活动切面首击组并追加12射线预览。细节有损，最终渲染请接回切面首击'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,node=active(context)
        return bool(tree and tree.is_editable and node and not node.mute and node.type=='GROUP' and node.node_tree and not node.node_tree.library and not node.node_tree.override_library and node.node_tree.get('xl_oc_revision')=='xl-curvature-contact-183' and len(node.outputs) in (6,7) and node.outputs[-1].name=='切面首击' and not node.outputs.get(TITLE))
    def execute(self,context):
        from .quick_tools import active
        from .animation_copy import isolate_actions,discard_unused
        if not self.poll(context):return {'CANCELLED'}
        tree,node=active(context);old=node.node_tree
        shell=core=None;actions=[]
        try:
            if BACKUP in node or TOKEN in node:
                raise ValueError('保留已有同名数据')
            if old.animation_data or fingerprint(old) not in STOCK:
                raise ValueError('组内接线或参数与原版不同，已保留当前节点')
            shell=old.copy();shell.use_fake_user=False
            isolate_actions(old,shell,actions)
            out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
            src=out.inputs['切面首击'].links[0].from_node
            if src.type!='GROUP' or src.mute or src.node_tree.animation_data or len(src.node_tree.nodes)!=428:raise ValueError('请使用原版切面首击内核')
            core=src.node_tree.copy();core.use_fake_user=False
            extend(shell,core,src)
            token=snapshot(shell)
            node.node_tree=shell
            node[BACKUP]=old
            node[TOKEN]=token
        except Exception as error:
            if shell and node.node_tree==shell:
                node.node_tree=old
                for k in (BACKUP,TOKEN):
                    if k in node:del node[k]
            for g in (shell,core):
                if g and not g.users:bpy.data.node_groups.remove(g)
            discard_unused(actions)
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

def fingerprint(tree):
    import hashlib
    def val(pin):
        x=getattr(pin,'default_value',None)
        return tuple(x) if hasattr(x,'__len__') and not isinstance(x,str) else x
    def pins(seq):
        return [(x.identifier,x.type,val(x)) for x in seq]
    props=('operation','data_type','blend_type','use_clamp','clamp_factor','clamp_result','inside','only_local','samples','is_active_output','mute','vector_type','convert_from','convert_to','noise_dimensions')
    rows=[]
    for n in sorted(tree.nodes,key=lambda x:x.name):
        nested=fingerprint(n.node_tree) if n.type=='GROUP' and n.node_tree else None
        rows.append((n.name,n.bl_idname,tuple(getattr(n,k,None) for k in props),pins(n.inputs),pins(n.outputs),nested))
    rows.extend(sorted((e.from_node.name,e.from_socket.identifier,e.to_node.name,e.to_socket.identifier,e.is_muted,e.is_valid) for e in tree.links))
    rows.extend((x.identifier,x.name,x.in_out,x.socket_type,val(x)) for x in tree.interface.items_tree if x.item_type=='SOCKET')
    return hashlib.sha256(repr(rows).encode()).hexdigest()


class XL_OT_restore_contact(bpy.types.Operator):
    bl_idname='node.xl_restore_contact'
    bl_label='恢复预览前的曲率组'
    bl_description='先断开预览输出。恢复保留的原组及原端口，保留节点外部连接和输入动画'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(tree and tree.is_editable and q and q.type=='GROUP' and not q.mute and q.node_tree and q.node_tree.get('xl_oc_revision')=='xl-curvature-preview-569' and BACKUP in q and TOKEN in q)

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        old=q[BACKUP];current=q.node_tree
        try:
            if not q.outputs.get(TITLE) or q.outputs[TITLE].is_linked:
                raise ValueError('请先把预览输出的所有下游连接切回定稿')
            if current.library or current.override_library or current.users!=1:
                raise ValueError('保留已共享或链接的预览图')
            if not isinstance(old,bpy.types.ShaderNodeTree) or old.library or old.override_library or old.get('xl_oc_revision')!='xl-curvature-contact-183':
                raise ValueError('原组不可用')
            if any(g.animation_data or any(x.type=='GROUP' and x.node_tree and x.node_tree.animation_data for x in g.nodes) for g in (current,old)):
                raise ValueError('保留组内动画')
            if not str(q[TOKEN]).startswith('572-'):
                raise ValueError('旧预览缺少属性记录，请保留原组并接回切面首击')
            if fingerprint(old) not in STOCK or snapshot(current)!=q[TOKEN]:
                raise ValueError('原组或预览已编辑，保留当前接线')
            def interface(g):
                return [(x.identifier,x.name,x.socket_type,x.in_out) for x in g.interface.items_tree if x.item_type=='SOCKET' and x.name!=TITLE]
            if interface(current)!=interface(old):raise ValueError('端口不匹配')
            q.node_tree=old
            del q[TOKEN];del q[BACKUP]
        except Exception as exc:
            if q.node_tree!=current:q.node_tree=current
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def snapshot(shell):
    # The shell and preview core may lose their last user on rollback.
    # Include edits that do not change the rendered graph.
    import hashlib
    def freeze(x):
        if isinstance(x,(type(None),str,int,bool,float)):return x
        if isinstance(x,bpy.types.ID):return (x.id_type,x.name_full)
        if hasattr(x,'items'):return tuple(sorted((k,freeze(v)) for k,v in x.items()))
        if hasattr(x,'__iter__') or hasattr(x,'__len__'):return tuple(freeze(y) for y in x)
        raise ValueError('保留无法核对的自定义数据')
    def metadata(x):
        try:keys=x.keys()
        except (AttributeError,TypeError):return ()
        return tuple(sorted((k,freeze(x[k])) for k in keys))
    out=next(n for n in shell.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    core=out.inputs[TITLE].links[0].from_node.node_tree
    rows=[fingerprint(shell)]
    for g in (shell,core):
        rows.append((g.name,metadata(g),getattr(g,'description','')))
        for n in sorted(g.nodes,key=lambda v:v.name):
            rows.append((n.name,n.label,tuple(n.location),n.width,n.hide,n.use_custom_color,tuple(n.color),metadata(n)))
            for pin in (*n.inputs,*n.outputs):
                rows.append((pin.identifier,pin.hide,pin.hide_value,metadata(pin)))
        for x in g.interface.items_tree:
            rows.append((x.name,x.item_type,getattr(x,'description',''),metadata(x)))
    return '572-'+hashlib.sha256(repr(rows).encode()).hexdigest()


def _redirect(tree,source,target):
    tree.links.new(source,target)
    if len(target.links)!=1 or target.links[0].from_socket!=source or not target.links[0].is_valid:
        raise ValueError('无法建立原端口接线')


class XL_OT_finalize_contact(bpy.types.Operator):
    bl_idname='node.xl_finalize_contact'
    bl_label='将预览接线全部切回切面首击'
    bl_description='仅把当前组预览输出直接连接的接收端切回定稿，保留预览口及其他接线'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        from .quick_tools import active
        tree,q=active(context)
        return bool(XL_OT_restore_contact.poll(context) and q.outputs.get(TITLE) and q.outputs[TITLE].is_linked)

    def execute(self,context):
        from .quick_tools import active
        if not self.poll(context):return {'CANCELLED'}
        tree,q=active(context)
        preview=q.outputs[TITLE];final=q.outputs.get('切面首击')
        pending=[]
        try:
            if not final or not final.enabled or final.is_unavailable or snapshot(q.node_tree)!=q[TOKEN]:
                raise ValueError('当前曲率组已改动，请逐线核对')
            for edge in list(preview.links):
                dst=edge.to_socket
                if (not edge.is_valid or edge.is_muted or edge.to_node.mute or
                    edge.to_node.type=='REROUTE' or dst.is_multi_input or not dst.enabled or
                    dst.is_unavailable or len(dst.links)!=1):
                    raise ValueError('存在静音、转接或特殊输入，已保留全部预览连接')
                pending.append(dst)
            if final.link_limit and len(final.links)+len(pending)>final.link_limit:
                raise ValueError('定稿端口连接数不足')
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        try:
            for dst in pending:_redirect(tree,final,dst)
        except Exception as exc:
            for dst in pending:
                if not dst.links or dst.links[0].from_socket!=preview:
                    tree.links.new(preview,dst)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

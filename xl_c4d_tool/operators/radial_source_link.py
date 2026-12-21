"""Optional source precision for XL radial fields. Works only with a matching import.
Only the source adapter sees the double-precision data. Reopened fields evaluate
in geometry nodes without importing Python. No angle, field value or scene path
is part of the payload. An ordinary untagged object always follows stock XL.
"""
from __future__ import annotations
import hashlib,json,math
from . import radial_source_math as coordinates

DATA='_xl_radial_import_v1'
INTEGRITY='_xl_radial_import_sha256'
CONTROLLER='_xl_radial_import_controller'
KEYS=('positions_cm','relative_cm','owner_cm','controller_cm','revision')

def encode(*,positions_cm,relative_cm,owner_cm,controller_cm,revision):
    if type(revision) is not str or not revision.strip():raise ValueError('source revision')
    pts=tuple(coordinates.vec(p) for p in positions_cm)
    if not pts:raise ValueError('empty input')
    packet=dict(positions_cm=pts,relative_cm=coordinates.matrix(relative_cm),
                owner_cm=coordinates.matrix(owner_cm),
                controller_cm=coordinates.matrix(controller_cm) if controller_cm is not None else None,
                revision=revision)
    raw=json.dumps(packet,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))
    return raw,hashlib.sha256(raw.encode()).hexdigest()

def decode(raw,stamp):
    if not isinstance(raw,str) or not isinstance(stamp,str) or hashlib.sha256(raw.encode()).hexdigest()!=stamp:
        raise ValueError('source signature changed')
    data=json.loads(raw)
    if type(data) is not dict or set(data)!=set(KEYS):raise ValueError('source fields changed')
    if encode(**data)!=(raw,stamp):raise ValueError('noncanonical input')
    return data

def inspect_owner(obj,controller):
    if obj.type=='MESH':
        current=[tuple(p.co) for p in obj.data.vertices]
    elif obj.type=='CURVE' and all(s.type=='POLY' for s in obj.data.splines):
        current=[tuple(p.co[:3]) for s in obj.data.splines for p in s.points]
    else:raise ValueError('unsupported source carrier')
    return dict(positions=current,owner=[list(v) for v in obj.matrix_world],
                controller=[list(v) for v in controller.matrix_world] if controller is not None else None)

def validate(payload,owner,controller):
    state=inspect_owner(owner,controller)
    state['revision']=payload['revision']
    pack=coordinates.bind_source(payload['positions_cm'],payload['relative_cm'],payload['owner_cm'],payload['controller_cm'],**state)
    return pack,state

ORDER='_xl_radial_vertex_id_v1'

def _ordinal(owner,stamp):
    key=owner.get(ORDER,'xl_radial_vertex_'+stamp[:24])
    prefix='xl_radial_vertex_'
    if (not isinstance(key,str) or not key.startswith(prefix) or len(key)!=len(prefix)+24
        or not all(ch in '0123456789abcdef' for ch in key[len(prefix):])):
        raise ValueError('invalid source vertex key')
    return key

def _owned_layers(owner,previous):
    """Read existing bindings only. Reject a detached or manually replaced source."""
    from . import radial_source_graph as graph
    from ..utils.modifier_inputs import get_modifier_input
    groups={}
    for mod in owner.modifiers:
        root=getattr(mod,'node_group',None)
        if root is None:continue
        if not root.get('xl342_installed'):
            for node in root.nodes:
                child=getattr(node,'node_tree',None)
                if not child or not child.get('xl_radial_placed_v1'):continue
                socket=node.inputs.get(graph.TABLE)
                if (root.library or root.users!=1 or not socket or socket.is_linked
                    or not previous or not socket.default_value):
                    raise ValueError('请在独立节点树中保留原有的径向坐标来源')
                table=socket.default_value
                if (table.type!='MESH' or table.library or table.data.library or
                    table.get(INTEGRITY)!=previous):
                    raise ValueError('径向坐标来源已变更')
                groups.setdefault(table,[]).append((node,None))
            continue
        keys=[x.identifier for x in root.interface.items_tree if x.item_type=='SOCKET'
              and x.in_out=='INPUT' and x.name==graph.TABLE]
        if len(keys)!=1:raise ValueError('missing source input')
        table=get_modifier_input(mod,keys[0])
        if (not previous or table is None or table.type!='MESH'
            or table.get(INTEGRITY)!=previous or table.library or table.data.library):
            raise ValueError('detached source table')
        groups.setdefault(table,[]).append((mod,keys[0]))
    return groups

def retain_import(owner,controller,**fields):
    """Validate a new import before changing the mesh or any existing XL layers."""
    raw,stamp=encode(**fields)
    pack,state=validate(decode(raw,stamp),owner,controller)
    previous=owner.get(INTEGRITY)
    if previous is not None:decode(owner.get(DATA),previous)
    bindings=_owned_layers(owner,previous)
    name=None
    create=False
    if owner.type=='MESH':
        if owner.data.users!=1 or owner.data.library:raise ValueError('import needs a private source mesh')
        name=_ordinal(owner,previous or stamp)
        attr=owner.data.attributes.get(name)
        if attr is None:
            if previous:raise ValueError('source vertex order missing')
            create=True
        elif (not previous or attr.domain!='POINT' or attr.data_type!='INT' or
              any(v.value!=i for i,v in enumerate(attr.data,1))):
            raise ValueError('source vertex order unavailable')
    if previous==stamp and owner.get(CONTROLLER)==controller:return stamp
    import bpy
    from . import radial_source_graph as graph
    from ..utils.modifier_inputs import get_modifier_input,set_modifier_input
    def write_slot(layer,key,value):
        if key is None:
            layer.inputs[graph.TABLE].default_value=value
            layer.id_data.update_tag()
            if layer.inputs[graph.TABLE].default_value!=value:raise RuntimeError('source rebind failed')
        else:
            set_modifier_input(layer,key,value)
            if get_modifier_input(layer,key)!=value:raise RuntimeError('source rebind failed')
    keys=(CONTROLLER,DATA,INTEGRITY,ORDER)
    saved={k:owner[k] for k in keys if k in owner}
    swaps=[];redirects=[];fresh=[];allocated=None;retained=set()
    try:
        if create:
            allocated=owner.data.attributes.new(name,'INT','POINT')
            if allocated.name!=name:raise ValueError('source vertex name unavailable')
            for i,value in enumerate(allocated.data,1):value.value=i
            owner.data.update()
        for old,slots in bindings.items():
            temp=graph.add_table(bpy,'XL 径向域 · 导入坐标',pack,state)
            fresh.append(temp)
            temp.hide_set(True);temp.hide_select=True
            temp[INTEGRITY]=stamp
            # Keep an exclusive table's object identity. Other owners must keep
            # their own data when a duplicate has inherited a shared table.
            if old.users==1+len(slots) and len(old.users_collection)==1 and not old.use_fake_user:
                props=(INTEGRITY,'xl_source_sha','xl_import_revision')
                prior={k:old[k] for k in props}
                swaps.append((old,old.data,prior))
                old.data=temp.data
                for k in props:old[k]=temp[k]
                old.update_tag()
            else:
                for mod,key in slots:
                    redirects.append((mod,key,old))
                    write_slot(mod,key,temp)
                retained.add(temp)
        if controller is None:
            if CONTROLLER in owner:del owner[CONTROLLER]
        else:owner[CONTROLLER]=controller
        if name:owner[ORDER]=name
        owner[DATA]=raw;owner[INTEGRITY]=stamp
        owner.update_tag()
    except Exception:
        for mod,key,old in reversed(redirects):write_slot(mod,key,old)
        for old,mesh,props in reversed(swaps):
            old.data=mesh
            for k,v in props.items():old[k]=v
            old.update_tag()
        for k in keys:
            if k in saved:owner[k]=saved[k]
            elif k in owner:del owner[k]
        if allocated is not None:owner.data.attributes.remove(allocated)
        retained.clear()
        owner.update_tag()
        raise
    finally:
        for temp in fresh:
            if temp in retained:continue
            mesh=temp.data
            bpy.data.objects.remove(temp,do_unlink=True)
            if not mesh.users:bpy.data.meshes.remove(mesh)
    return stamp

def attach_to_modifier(owner,modifier,created):
    if DATA not in owner:return 'stock'
    try:
        payload=decode(owner.get(DATA),owner.get(INTEGRITY))
        controller=owner.get(CONTROLLER)
        pack,state=validate(payload,owner,controller)
    except (TypeError,ValueError,OverflowError,KeyError,IndexError,AttributeError,ReferenceError,RecursionError):
        return 'stale'
    import bpy
    from . import radial_source_graph as graph
    from ..utils.modifier_inputs import set_modifier_input,get_modifier_input
    original=modifier.node_group
    if not original or not original.name.startswith('XL_基础域'):return 'stock'
    private=None
    table=None
    try:
        # The ordinary Basic Field operator already made a private root, core and editor.
        # Extend only those newly allocated groups. The caller owns rollback on failure.
        if len(created)<3 or created[0]!=original or created[1]!=original.nodes['群组'].node_tree:
            return 'stock'
        private=original
        name=None
        if owner.type=='MESH':
            name=_ordinal(owner,owner[INTEGRITY])
            attr=owner.data.attributes.get(name)
            if attr is None or attr.domain!='POINT' or attr.data_type!='INT':return 'stale'
        config=graph.install(private,created[1],name)
        table=graph.add_table(bpy,'XL 径向域 · 导入坐标',pack,state)
        table.hide_set(True)
        table.hide_select=True
        table[INTEGRITY]=owner[INTEGRITY]
        enabled,pointer=config['controls']
        ctrl,=[x.identifier for x in original.interface.items_tree if x.item_type=='SOCKET'
               and x.in_out=='INPUT' and x.name=='域控制器']
        set_modifier_input(modifier,ctrl,controller)
        if get_modifier_input(modifier,ctrl)!=controller:raise RuntimeError('controller unavailable')
        set_modifier_input(modifier,pointer,table)
        set_modifier_input(modifier,enabled,True)
        if get_modifier_input(modifier,pointer)!=table or not get_modifier_input(modifier,enabled):
            raise RuntimeError('source link unavailable')
        owner.update_tag()
        return 'linked'
    except Exception as exc:
        if table is not None:
            mesh=table.data
            bpy.data.objects.remove(table,do_unlink=True)
            if not mesh.users:bpy.data.meshes.remove(mesh)
        raise RuntimeError(f'径向导入坐标未能绑定 ({type(exc).__name__} {exc})') from exc

def attach_to_placed_node(owner,tree,node):
    """Only an unshared top-level modifier tree can represent this imported owner."""
    if not owner or DATA not in owner or not tree or tree.library or tree.users!=1:
        return 'stock'
    if not any(getattr(m,'node_group',None)==tree for m in owner.modifiers):
        return 'stock'
    if node.id_data!=tree or node.node_tree is None:return 'stock'
    from .basic_field_migration import isolate_new_basic_field_layer,release_unused_basic_layers
    from . import radial_source_graph as graph
    import bpy
    original=node.node_tree
    try:
        controller=owner.get(CONTROLLER)
        payload=decode(owner.get(DATA),owner.get(INTEGRITY))
        pack,state=validate(payload,owner,controller)
        name=None
        if owner.type=='MESH':
            name=_ordinal(owner,owner[INTEGRITY])
            attr=owner.data.attributes.get(name)
            if (not attr or attr.domain!='POINT' or attr.data_type!='INT' or
                    any(v.value!=i for i,v in enumerate(attr.data,1))):return 'stale'
    except (TypeError,ValueError,OverflowError,KeyError,IndexError,AttributeError,ReferenceError,RecursionError):
        return 'stale'
    created=[];table=None
    try:
        private=isolate_new_basic_field_layer(original,created)
        if private==original or len(created)!=3:raise RuntimeError('基础域版本不支持导入坐标')
        graph.install(private,created[1],name)
        private['xl_radial_placed_v1']=True
        table=graph.add_table(bpy,'XL 径向域 · 导入坐标',pack,state)
        table.hide_set(True);table.hide_select=True;table[INTEGRITY]=owner[INTEGRITY]
        node.node_tree=private
        for key,value in [('域控制器',controller),(graph.TABLE,table),(graph.SWITCH,True)]:
            port=node.inputs[key]
            if port.is_linked:raise RuntimeError('已连接的输入不能被覆盖')
            port.default_value=value
            if port.default_value!=value:raise RuntimeError('导入坐标未写入')
        tree.update_tag();owner.update_tag()
        return 'linked'
    except Exception as exc:
        node.node_tree=original
        if table is not None:
            mesh=table.data
            bpy.data.objects.remove(table,do_unlink=True)
            if not mesh.users:bpy.data.meshes.remove(mesh)
        release_unused_basic_layers(created)
        raise RuntimeError(f'径向坐标绑定失败 ({type(exc).__name__} {exc})') from exc

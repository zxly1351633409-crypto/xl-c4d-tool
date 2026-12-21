"""Derived precision routes for local modifier-owned wrappers containing XL Spline Field."""
import bpy
import logging
from bpy.app.handlers import persistent
from . import spline_edge_precision as precision
from ..utils.modifier_inputs import get_modifier_input,set_modifier_input
from ..utils.modifier_library import expected_group_revision

ROUTES="xl_c4d_tool.spline_edge_routes.v2"
LOG=logging.getLogger(__name__)
WATCH={}
BUSY=False

def members(tree):
    rev=expected_group_revision(precision.ROOT)
    return (n for n in tree.nodes if n.type=="GROUP" and n.node_tree and not n.node_tree.library
            and n.node_tree.name==precision.ROOT and n.node_tree.get(precision.KEY)==rev
            and all(k in n.inputs for k in (precision.SOURCE,precision.CACHE,"沿程方向使用 C4D 分量")))

def wrappers(tree):
    return isinstance(tree,bpy.types.GeometryNodeTree) and not tree.library and not tree.is_embedded_data and tree.name!=precision.ROOT

def mods_for(tree):
    users=bpy.data.user_map(subset={tree}).get(tree,set())
    if any(isinstance(u,bpy.types.NodeTree) for u in users):return ()
    return tuple((owner,m) for owner in users if isinstance(owner,bpy.types.Object)
                 for m in owner.modifiers if getattr(m,"node_group",None)==tree)

def incoming(socket):
    visited=set()
    if not socket.is_linked:return None
    hop=socket
    while hop.is_linked:
        src=hop.links[0].from_socket
        if src.node.type=="GROUP_INPUT":return src
        if src.node.type!="REROUTE" or src.node in visited:break
        visited.add(src.node);hop=src.node.inputs[0]
    return None

def stock(node):
    flags=("启用样条半径兼容","输出沿程颜色和方向","样条距离模式")
    return (all(n in node.inputs and not node.inputs[n].is_linked for n in flags)
        and node.inputs[flags[0]].default_value and node.inputs[flags[1]].default_value
        and node.inputs[flags[2]].default_value in ("沿程","沿程和半径"))

def saved_routes(tree):
    return dict(tree.get(ROUTES,{}))

def gather(tree):
    mods=mods_for(tree)
    yieldable=list(members(tree))
    prefixes=saved_routes(tree)
    return mods,yieldable,prefixes

def refresh_tree(tree):
    if not wrappers(tree):return
    mods,nodes,ports=gather(tree)
    if not (nodes or ports):
        WATCH.pop(tree.session_uid,None); return
    original=ports.copy()
    deps={o.session_uid for o,_ in mods}
    node_map={x.identifier:x for x in tree.interface.items_tree if x.item_type=="SOCKET" and x.in_out=="INPUT"}
    live=set()
    for n in nodes:
        cache=n.inputs[precision.CACHE];guide=n.inputs[precision.SOURCE]
        oldsrc=cache.links[0].from_socket if cache.is_linked else None
        managed=oldsrc is not None and oldsrc.node.type=="GROUP_INPUT" and oldsrc.identifier in ports.values()
        if oldsrc is not None and not managed:continue
        if cache.default_value and not cache.default_value.get(precision.TAG):continue
        src=incoming(guide)
        key=("source:"+src.identifier if src is not None else "literal:"+n.name)
        if not mods or not stock(n) or guide.is_linked and src is None:
            if managed:tree.links.remove(cache.links[0])
            if cache.default_value and cache.default_value.get(precision.TAG):cache.default_value=None
            continue
        group_in=src.node if src else next((io for io in tree.nodes if io.type=="GROUP_INPUT"),None)
        if group_in is None:continue
        port=node_map.get(ports.get(key))
        goals=[]
        for owner,mod in mods:
            obj=get_modifier_input(mod,src.identifier) if src else guide.default_value
            if obj:
                deps.add(obj.session_uid)
                if obj.data:deps.add(obj.data.session_uid)
            data=precision.guide_data(obj,owner)
            goals.append((mod,obj,data))
        if not any(data is not None for _,_,data in goals):
            if managed:tree.links.remove(cache.links[0])
            if cache.default_value and cache.default_value.get(precision.TAG):cache.default_value=None
            continue
        if port is None:
            port=tree.interface.new_socket(name="XL 方向精度 · "+n.name,in_out="INPUT",socket_type="NodeSocketObject")
            port.hide_in_modifier=True
            ports[key]=port.identifier
            tree[ROUTES]=ports;node_map[port.identifier]=port
        live.add(port.identifier)
        if cache.default_value and cache.default_value.get(precision.TAG):cache.default_value=None
        desired=group_in.outputs[port.identifier]
        if oldsrc!=desired:
            tree.links.new(desired,cache)
        for mod,obj,data in goals:
            old=get_modifier_input(mod,port.identifier)
            helper=precision.cache_for(obj,old,data) if data is not None else None
            if old!=helper:set_modifier_input(mod,port.identifier,helper)

    # Never touch authored sockets, links, or user-defined proxy inputs. A port
    # that an author has reused remains intact even if its initial route is gone.
    if not tree.animation_data and not any(o.animation_data for o,_ in mods):
        for k,id_ in tuple(ports.items()):
            if id_ in live:continue
            users=any(io.type=="GROUP_INPUT" and (sock:=io.outputs.get(id_)) and sock.is_linked for io in tree.nodes)
            if users:continue
            port=next((s for s in tree.interface.items_tree if s.item_type=="SOCKET" and s.identifier==id_),None)
            if port:tree.interface.remove(port)
            del ports[k]
        if ports and ports!=original:tree[ROUTES]=ports
        elif not ports and ROUTES in tree:del tree[ROUTES]
    if nodes or ports:WATCH[tree.session_uid]=(tree.name,deps)
    else:WATCH.pop(tree.session_uid,None)

def seen_tree(trees,tree):
    if wrappers(tree) and (tree.session_uid in WATCH or any(members(tree)) or saved_routes(tree)):
        trees[tree.session_uid]=tree

def run(items):
    for t in items:
        try:refresh_tree(t)
        except (ValueError,RuntimeError,ReferenceError,KeyError,IndexError) as exc:
            LOG.warning("XL spline wrapper precision skipped for %s: %s",t.name,exc)

@persistent
def xl_spline_editor_refresh(scene,graph):
    global BUSY
    if BUSY:return
    BUSY=True
    try:
        changed=set();trees={}
        for u in graph.updates:
            o=u.id.original
            if isinstance(o,(bpy.types.Object,bpy.types.Curve)):changed.add(o.session_uid)
            if isinstance(o,bpy.types.Object) and not o.get(precision.TAG):
                for m in o.modifiers:seen_tree(trees,getattr(m,"node_group",None))
            elif isinstance(o,bpy.types.GeometryNodeTree):seen_tree(trees,o)
        for uid,(name,deps) in tuple(WATCH.items()):
            if deps.isdisjoint(changed):continue
            tree=bpy.data.node_groups.get(name)
            if tree and tree.session_uid==uid:trees[uid]=tree
            else:WATCH.pop(uid,None)
        run(trees.values())
    finally:BUSY=False

@persistent
def xl_spline_editor_loaded(_):
    global BUSY
    WATCH.clear();trees={}
    for tree in bpy.data.node_groups:seen_tree(trees,tree)
    if not trees or bpy.context.view_layer is None:return
    BUSY=True
    try:
        bpy.context.view_layer.update()
        run(trees.values())
    finally:BUSY=False

def register():
    for hooks,f in ((bpy.app.handlers.depsgraph_update_post,xl_spline_editor_refresh),(bpy.app.handlers.load_post,xl_spline_editor_loaded)):
        if f not in hooks:hooks.append(f)

def unregister():
    for hooks,f in ((bpy.app.handlers.depsgraph_update_post,xl_spline_editor_refresh),(bpy.app.handlers.load_post,xl_spline_editor_loaded)):
        if f in hooks:hooks.remove(f)
    WATCH.clear()

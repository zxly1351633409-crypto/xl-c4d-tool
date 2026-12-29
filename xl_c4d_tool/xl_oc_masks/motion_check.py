"""Only reuse unmodified motion groups. Leave user copies and pre-stamp scenes alone."""
from hashlib import sha256

def default(s):
    v=getattr(s,'default_value',None)
    return tuple(v) if hasattr(v,'__iter__') and not isinstance(v,str) else v

def signature(g):
    ports=[(s.name,s.in_out,s.socket_type,default(s)) for s in g.interface.items_tree if s.item_type=='SOCKET']
    edges=sorted((e.from_node.name,e.from_socket.identifier,e.to_node.name,e.to_socket.identifier,e.is_muted) for e in g.links)
    attrs=('operation','data_type','noise_dimensions','noise_type','feature','distance','normalize','use_clamp','clamp_factor','clamp_result','is_active_output','mute')
    if any(n.type=="VECTOR_ROTATE" for n in g.nodes):attrs+=("rotation_type","invert")
    nodes=sorted((n.name,n.bl_idname,tuple(getattr(n,k,None) for k in attrs),tuple(default(s) for s in n.inputs if not s.is_linked)) for n in g.nodes)
    return sha256(repr((ports,edges,nodes)).encode()).hexdigest()

def stamp(g):
    g['xl_motion_signature']=signature(g)

def intact(g):
    if g.bl_idname!='ShaderNodeTree' or g.animation_data or not g.get('xl_motion_signature'):
        return False
    # Renaming a Menu Switch item changes the exposed enum, even with identical links.
    if g.get('xl_oc_revision') in ('xl-motion-space-3','xl-motion-space-5'):
        menus=[n for n in g.nodes if n.bl_idname=='GeometryNodeMenuSwitch']
        if len(menus)!=1 or tuple(v.name for v in menus[0].enum_items)!=('YXZ','XYZ','XZY','YZX','ZXY','ZYX'):
            return False
    return g['xl_motion_signature']==signature(g)


def find_complete(groups, depth):
    # A material append can bring a second intact copy of the same core.
    # Prefer its entire graph over assembling a third mix of existing parts.
    wrapper='xl-box-depth-edge-5' if depth else 'xl-box-edge-time-16'
    core='xl-box-space-9' if depth else 'xl-box-time-14'
    for g in groups:
        if g.library or g.get('xl_oc_revision')!=wrapper or not intact(g):
            continue
        children=[n.node_tree for n in g.nodes if n.type=='GROUP']
        if len(children)!=2 or any(c is None or c.library for c in children):
            continue
        if {c.get('xl_oc_revision') for c in children}=={core,'xl-motion-space-5'} and all(intact(c) for c in children):
            return g
    return None

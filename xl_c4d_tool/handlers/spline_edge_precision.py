"""Restore the precision edge path for eligible double-closed Bezier field modifiers."""
import hashlib
import logging
import bpy
import numpy as np
from bpy.app.handlers import persistent
from .edge_coordinates import edges_from_controls, edges_from_short_open_controls, split
from ..utils.modifier_inputs import get_modifier_input, set_modifier_input
from ..utils.modifier_library import expected_group_revision

ROOT="XL_样条域"
OPEN_STAMP=":straight-short-open-v3"
OPEN_MARK="xl_spline_two_straight_open_edges_v3"

def open_short_guide(guide):
    if not guide or guide.type!="CURVE" or guide.modifiers or len(guide.data.splines)!=2:return False
    sp=list(guide.data.splines)
    if not any(not v.use_cyclic_u for v in sp):return False
    # Narrow branch: actual reproduced pair consists of two straight 2-knot
    # Beziers; mixed open/closed can use the same segment topology.
    for v in sp:
        if v.type!="BEZIER" or len(v.bezier_points)!=2 or v.resolution_u!=1:return False
        for p in v.bezier_points:
            if p.handle_left_type!="FREE" or p.handle_right_type!="FREE":return False
            if p.co!=p.handle_left or p.co!=p.handle_right:return False
    return True
SOURCE="样条/曲线"
CACHE="导引边精度缓存"
KEY="xl_c4d_tool_asset_revision"
TAG="xl_closed_bezier_cache_v1"
WATCH={}
CACHES={}
BUSY=False
PENDING=set()
LOG=logging.getLogger(__name__)

def bindings(owner):
    for mod in owner.modifiers:
        tree=getattr(mod,"node_group",None)
        if not tree or tree.library or tree.name!=ROOT or tree.get(KEY)!=expected_group_revision(ROOT):
            continue
        inputs={s.name:s.identifier for s in tree.interface.items_tree if s.item_type=="SOCKET" and s.in_out=="INPUT"}
        if all(k in inputs for k in (SOURCE,CACHE,"启用样条半径兼容","样条距离模式","输出沿程颜色和方向")):
            yield mod,inputs

def guide_data(guide,owner):
    if not guide or guide.type!="CURVE" or guide.modifiers or len(guide.data.splines)!=2:return
    if not np.array_equal(np.asarray(owner.matrix_world),np.eye(4)):return
    matrix=np.asarray(guide.matrix_world)
    basis=matrix[:3,:3]; lengths=np.linalg.norm(basis,axis=0)
    if not np.all(np.isfinite(matrix)) or min(lengths)<=0 or np.linalg.det(basis)<=0:return
    ortho=basis/lengths
    if np.max(abs(ortho.T@ortho-np.eye(3)))>1e-6:return
    splines=[]
    allow_open=open_short_guide(guide)
    for s in guide.data.splines:
        if s.type!="BEZIER" or (not s.use_cyclic_u and not allow_open) or len(s.bezier_points)<2:return
        if any(p.handle_left_type!="FREE" or p.handle_right_type!="FREE" for p in s.bezier_points):return
        anchors=[dict(co=tuple(p.co),left=tuple(p.handle_left),right=tuple(p.handle_right)) for p in s.bezier_points]
        if not np.all(np.isfinite([tuple(p.values()) for p in anchors])):return
        splines.append(dict(type="BEZIER",closed=bool(s.use_cyclic_u),resolution=s.resolution_u,anchors=anchors))
    return splines,matrix

def valid(cache,guide):
    return bool(cache and cache.type=="MESH" and not cache.library and not cache.users_collection
                and cache.get(TAG) and cache.get("source")==guide)

SHORT_STAMP=":directed-short-cycle-v1"

def short_cycle(guide):
    return any(0<len(s.bezier_points)*s.resolution_u<=2 for s in guide.data.splines if s.type=="BEZIER" and s.use_cyclic_u)

def cache_for(guide,before,inputs):
    splines,matrix=inputs
    short=any(0<len(s["anchors"])*s["resolution"]<=2 for s in splines)
    key=hashlib.sha256(repr((splines,matrix.tolist())).encode()).hexdigest()
    open_shape=any(not s["closed"] for s in splines)
    if open_shape:key+=OPEN_STAMP
    elif short:key+=SHORT_STAMP
    cache=before if valid(before,guide) else bpy.data.objects.get(CACHES.get(guide.session_uid,""))
    if not valid(cache,guide):
        mesh=bpy.data.meshes.new("XL 贝塞尔边缓存");cache=bpy.data.objects.new("XL 贝塞尔边缓存",mesh)
        cache[TAG]=True;cache["source"]=guide
    CACHES[guide.session_uid]=cache.name
    if cache.get("coordinates")!=key:
        if open_shape:
            a,e,edges,positions=edges_from_short_open_controls(splines,matrix)
            verts=positions.tolist()
        else:
            a,e,edges=edges_from_controls(splines,matrix)
            verts=a.tolist()
        if short:
            # Blender mesh edges are unordered. A 2-sample cyclic spline
            # needs two distinct physical edge keys for the directed sides.
            seen=set()
            for i,(start,end) in enumerate(edges):
                pair=tuple(sorted((start,end)))
                if start==end or pair in seen:
                    edges[i]=(start,len(verts))
                    verts.append(verts[end].copy())
                seen.add(pair)
        mesh=cache.data
        mesh.clear_geometry();mesh.from_pydata(verts,edges,[]);mesh.update()
        index={tuple(sorted(pair)):i for i,pair in enumerate(edges)}
        assert len(index)==len(edges)==len(mesh.edges)
        order=[index[tuple(sorted(v.vertices))] for v in mesh.edges]
        for kind,arr in (("anchor",a),("edge",e)):
            for segment,value in zip(("hi","lo"),split(arr),strict=True):
                n=f"r460_{kind}_{segment}"
                attr=mesh.attributes.get(n) or mesh.attributes.new(n,"FLOAT_VECTOR","EDGE")
                attr.data.foreach_set("vector",value[order].ravel())
        marker=mesh.attributes.get(OPEN_MARK)
        if open_shape and not any(s["closed"] for s in splines):
            assert len(edges)==2
            marker=marker or mesh.attributes.new(OPEN_MARK,"BOOLEAN","EDGE")
            marker.data.foreach_set("value",[True,True])
        elif marker is not None:
            mesh.attributes.remove(marker)
        mesh.update();cache["coordinates"]=key;cache.update_tag()
    return cache

def refresh_owner(owner,load_only=False):
    parents=set();found=False
    for m,ids in bindings(owner):
        found=True
        guide=get_modifier_input(m,ids[SOURCE]);old=get_modifier_input(m,ids[CACHE])
        if guide:
            parents.add(guide.session_uid)
            if guide.data:parents.add(guide.data.session_uid)
        enabled=(get_modifier_input(m,ids["启用样条半径兼容"])
                 and get_modifier_input(m,ids["输出沿程颜色和方向"])
                 and get_modifier_input(m,ids["样条距离模式"]) in ("沿程","沿程和半径"))
        if load_only:
            known=valid(old,guide)
            if known:CACHES[guide.session_uid]=old.name
            if enabled and guide and guide.type=="CURVE" and not guide.modifiers and len(guide.data.splines)==2:
                needs_rebuild=not old or (known and short_cycle(guide) and not str(old.get("coordinates","")).endswith(SHORT_STAMP))
                needs_rebuild=needs_rebuild or (known and open_short_guide(guide) and
                    not str(old.get("coordinates","")).endswith(OPEN_STAMP))
                if needs_rebuild and (open_short_guide(guide) or
                        all(s.type=="BEZIER" and s.use_cyclic_u for s in guide.data.splines)):
                    # Older saved files had no derived object. Schedule only these
                    # candidate owners after the first complete dependency graph.
                    PENDING.add(owner.session_uid)
                    owner.update_tag(refresh={"DATA"})
            continue
        # Preserve any author-owned object binding. Only clear a helper we own.
        if old and (not old.get(TAG) or old.users_collection or old.library):continue
        data=guide_data(guide,owner) if enabled else None
        helper=cache_for(guide,old,data) if data is not None else None
        if old!=helper:set_modifier_input(m,ids[CACHE],helper)
    if found:WATCH[owner.session_uid]=(owner.name,parents)
    else:WATCH.pop(owner.session_uid,None)

@persistent
def xl_spline_edge_cache_refresh(scene,graph):
    global BUSY
    if BUSY:return
    BUSY=True
    try:
        changed=set();owners={}
        for update in graph.updates:
            item=update.id.original
            if isinstance(item,(bpy.types.Object,bpy.types.Curve)):changed.add(item.session_uid)
            if isinstance(item,bpy.types.Object) and not item.get(TAG) and item.modifiers:
                owners[item.session_uid]=item
        for uid,(name,deps) in tuple(WATCH.items()):
            if uid not in PENDING and uid not in changed and deps.isdisjoint(changed):continue
            ob=bpy.data.objects.get(name)
            if ob and ob.session_uid==uid:owners[uid]=ob
            else:WATCH.pop(uid,None)
        for owner in owners.values():
            PENDING.discard(owner.session_uid)
            try:refresh_owner(owner)
            except (ValueError,RuntimeError,ReferenceError,KeyError,IndexError) as exc:
                LOG.warning("XL spline precision edge cache skipped for %s: %s",owner.name,exc)
    finally:BUSY=False

@persistent
def xl_spline_edge_cache_loaded(_):
    WATCH.clear();CACHES.clear();PENDING.clear()
    # Do not compute using incomplete posed matrices during load_post.
    # Read the saved derived data and let ordinary depsgraph updates handle edits.
    for o in bpy.data.objects:
        if o.modifiers and not o.get(TAG):refresh_owner(o,load_only=True)
    # Some fresh sessions publish no further depsgraph notification after load.
    # Force a current view-layer evaluation before rebuilding absent helpers.
    # A complete saved helper is kept untouched on the usual reopen path.
    if PENDING and bpy.context.view_layer is not None:
        bpy.context.view_layer.update()
        pending=dict((uid,WATCH[uid][0]) for uid in tuple(PENDING) if uid in WATCH)
        for uid,name in pending.items():
            owner=bpy.data.objects.get(name)
            if owner and owner.session_uid==uid and owner.name in bpy.context.view_layer.objects:
                PENDING.discard(uid)
                refresh_owner(owner)

def register():
    for hooks,f in ((bpy.app.handlers.depsgraph_update_post,xl_spline_edge_cache_refresh),(bpy.app.handlers.load_post,xl_spline_edge_cache_loaded)):
        if f not in hooks:hooks.append(f)

def unregister():
    for hooks,f in ((bpy.app.handlers.depsgraph_update_post,xl_spline_edge_cache_refresh),(bpy.app.handlers.load_post,xl_spline_edge_cache_loaded)):
        if f in hooks:hooks.remove(f)
    WATCH.clear();CACHES.clear();PENDING.clear()

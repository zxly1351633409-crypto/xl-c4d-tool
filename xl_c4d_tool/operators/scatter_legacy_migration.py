"""Migrate the verified 58-input XL scatter graph; preserve its authored modifier."""
from .extrude_v6_migration import _inputs, _stored, _comparable, _write

def signature(g):
 import hashlib,json
 def atom(v):
  if isinstance(v,(float,int,str,bool))or v is None:return v
  if hasattr(v,'name'):return [v.bl_rna.identifier,v.name]
  try:return [atom(t)for t in v]
  except TypeError:return type(v).__name__
 def prop(n):
  return [(k,atom(getattr(n,k)))for k in ('operation','mode','data_type','domain','input_type','transform_space','rotation_type','mute','use_clamp') if hasattr(n,k)]
 def port(s):
  return [s.identifier,s.name,s.type,atom(getattr(s,'default_value',None))if not s.is_linked else None]
 nodes=sorted([n.name,n.bl_idname,prop(n),[port(q)for q in n.inputs],[port(q)for q in n.outputs if n.type in ('VALUE','RGB','INT')],getattr(getattr(n,'node_tree',None),'name',None)]for n in g.nodes)
 links=sorted([l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier]for l in g.links)
 return hashlib.sha256(json.dumps([nodes,links],ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def interface_fingerprint(group):
    import hashlib
    import json
    def value(v):
        if isinstance(v, (str, bool, int, float)) or v is None:
            return v
        if hasattr(v, "name"):
            return [v.bl_rna.identifier, v.name]
        try:
            return list(v)
        except TypeError:
            return type(v).__name__
    attrs = ("identifier", "name", "in_out", "socket_type", "default_value",
             "min_value", "max_value", "hide_in_modifier", "force_non_field",
             "default_attribute_name", "attribute_domain")
    table = [[value(getattr(s, key, None)) for key in attrs]
             for s in group.interface.items_tree if s.item_type == "SOCKET"]
    return hashlib.sha256(json.dumps(table, ensure_ascii=False).encode()).hexdigest()

def _legacy_graph_state(root):
    """Collect the original graph and referenced groups without touching any data."""
    seen = set()
    result = []
    todo = [root]
    while todo:
        group = todo.pop()
        if group.as_pointer() in seen:
            continue
        seen.add(group.as_pointer())
        ad = group.animation_data
        animated = bool(ad and (ad.action or ad.drivers or ad.nla_tracks))
        flags = sorted((l.from_node.name, l.from_socket.identifier,
                        l.to_node.name, l.to_socket.identifier, l.is_muted, l.is_valid)
                       for l in group.links if l.is_muted or not l.is_valid)
        result.append((group.name if group != root else "", signature(group),
                       interface_fingerprint(group), animated, flags, bool(group.library)))
        todo.extend(n.node_tree for n in group.nodes if n.type == "GROUP" and n.node_tree)
    return sorted(result)


def known_legacy(group):
    # Only the original, unedited graph may be replaced. Modifier-level
    # animation remains on the authored modifier during migration.
    import hashlib
    import json
    if group.library or group.get("xl_c4d_tool_asset_revision") is not None:
        return False
    try:
        state = _legacy_graph_state(group)
        raw = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False
    return hashlib.sha256(raw).hexdigest() == "5a501765c0e00c6e32dcb09c76869805d7a19046f7e41eb60962ee97498a494b"


def upgrade_stack(obj, group):
    if group.get('xl_c4d_tool_asset_revision') != '20261214-scatter-ratio-v1003':
        return False
    tasks = []
    iface = _inputs(group)
    if iface.get('Socket_77') != ('仅视口减量', 'NodeSocketBool'):
        raise RuntimeError('请核对完整散布的视口减量接口')
    for active in obj.modifiers:
        if active.type != 'NODES' or not (active.show_viewport or active.show_render):
            continue
        prior = active.node_group
        if not prior or prior == group or prior.name.split(' [')[0] != 'XL_散布_完整系统':
            continue
        previous = _inputs(prior)
        if (not known_legacy(prior)
                or previous != {k:v for k,v in iface.items() if k != 'Socket_77'}):
            raise RuntimeError('旧散布节点与已验证版本不同，保留原修改器')
        values = {}
        for k in _inputs(prior):
            value, use, name = _stored(active, k)
            values[k] = (_comparable(value), use, name)
        tasks.append((active, prior, values))

    if not tasks:
        return False
    backups, applied = [], []
    try:
        for active, prior, values in tasks:
            b = obj.modifiers.new(name=active.name + " · 旧版备份", type="NODES")
            backups.append(b)
            b.show_viewport = b.show_render = False
            b.show_in_editmode = active.show_in_editmode
            b.show_expanded = active.show_expanded
            b.node_group = prior
            for k, state in values.items():
                _write(b, k, state)
            order = list(obj.modifiers)
            obj.modifiers.move(order.index(b), order.index(active))
        # Keep the authored modifier, name and input identifiers. Blender Action,
        # NLA and driver channels bind through those paths, not just input values.
        for active, prior, values in tasks:
            applied.append((active, prior, values))
            active.node_group = group
            _write(active, 'Socket_77', (False, False, ''))
            for k, state in values.items():
                _write(active, k, state)
        obj.update_tag()
    except (AttributeError, RuntimeError, ValueError, TypeError, KeyError):
        for active, prior, values in reversed(applied):
            active.node_group = prior
            for k, state in values.items():
                _write(active, k, state)
        for b in reversed(backups):
            obj.modifiers.remove(b)
        obj.update_tag()
        raise
    return True

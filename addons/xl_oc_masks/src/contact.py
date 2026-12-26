"""Upgrade the editable I tree to the tested W contact response.
Only changed nodes, socket defaults and connections are stored in contact.json.
Socket identifiers and node names are stable within the reference factory build.
"""
def adjust(tree, changes):
    nodes = tree.nodes
    for key in changes['remove']:
        nodes.remove(nodes[key])
    for key, kind in changes['create'].items():
        node = nodes.new(kind)
        node.name = key
        assert node.name == key
    for key, attrs in changes['properties'].items():
        for prop, value in attrs.items():
            setattr(nodes[key], prop, value)
    # A change of operation can change its arity. Inactive inputs may
    # retain a link even when Blender no longer evaluates that input.
    for edge in list(tree.links):
        if not edge.from_socket.enabled or not edge.to_socket.enabled:
            tree.links.remove(edge)
    def lookup(sockets, name):
        return next(port for port in sockets if port.identifier == name)
    for key, ports in changes['inputs'].items():
        for ident, arg in ports.items():
            dest = lookup(nodes[key].inputs, ident)
            if isinstance(arg, list) and isinstance(arg[0], str):
                src = lookup(nodes[arg[0]].outputs, arg[1])
                tree.links.new(src, dest)
            else:
                for edge in list(dest.links):
                    tree.links.remove(edge)
                dest.default_value = arg
    tree['xl_oc_variant'] = 'W'

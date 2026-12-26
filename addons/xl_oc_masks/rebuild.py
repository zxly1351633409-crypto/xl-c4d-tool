"""Rebuild an isolated dirt group with Blender 5.3.1, without installing any add-on.
Usage: blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python rebuild.py -- OUTPUT.blend
"""
from pathlib import Path
import sys, hashlib, json
import bpy
HERE=Path(__file__).resolve().parent
def graph_id(group):
    """Hash linked socket expressions, independent of Blender's node ordering."""
    cache={}
    edges={}
    traits=('operation','data_type','use_clamp','clamp_factor','clamp_result','inside','only_local',
            'samples','clamp','interpolation_type','noise_dimensions','mute','blend_type','input_type','is_active_output')
    def val(v):
        return v if isinstance(v,(int,str,float,bool)) else list(v)
    def digest(x):
        return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=True,allow_nan=False).encode()).hexdigest()
    def visit(node):
        if node in cache:
            return cache[node]
        fields={k:getattr(node,k) for k in traits if hasattr(node,k)}
        row=[]
        for sock in node.inputs:
            if not sock.enabled:continue
            if sock.is_linked:
                edge=edges[sock]
                source=(edge.from_socket.identifier,visit(edge.from_node))
            else:
                source=val(sock.default_value) if hasattr(sock,'default_value') else None
            row.append((sock.identifier,source))
        extra=tree_id(node.node_tree) if node.type=='GROUP' else None
        cache[node]=digest((node.bl_idname,fields,row,extra))
        return cache[node]
    def tree_id(t):
        edges.update({edge.to_socket:edge for edge in t.links})
        ports=[(p.name,p.in_out,p.socket_type,val(p.default_value) if hasattr(p,'default_value') else None)
               for p in t.interface.items_tree if p.item_type=='SOCKET']
        return digest((ports,visit(next(n for n in t.nodes if n.type=='GROUP_OUTPUT'))))
    return tree_id(group)
def rebuild(folder,output):
    if output.exists():raise FileExistsError(output)
    sys.path.insert(0,str(folder))
    import masks,polish
    group=masks.dirt()
    report=polish.layout(group)
    assert group.get('xl_oc_revision')=='oc2027.1-r15'
    from contact import adjust
    import material
    changes = json.loads((folder / 'contact.json').read_bytes())
    assert graph_id(group) == changes['start']
    adjust(group, changes)
    assert graph_id(group) == changes['finish']
    material.apply(group)
    report = polish.layout(group)
    group['xl_oc_revision'] = 'oc2027.1-r17'
    expected = json.loads((folder.parent / 'results.json').read_bytes())
    assert graph_id(group) == expected['structure']
    group.asset_mark()
    group.asset_data.description=group.description
    report['structure']=graph_id(group)
    print('BUILT',report,flush=True)
    bpy.data.libraries.write(str(output),{group},fake_user=True,compress=True)
    return group,report
if __name__=='__main__':
    dest=Path(sys.argv[sys.argv.index('--')+1]).resolve()
    if dest.suffix.lower()!='.blend':raise ValueError('Expected a new .blend file')
    rebuild(HERE/'src',dest)

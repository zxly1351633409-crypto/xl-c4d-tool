import bpy as b

def _populate(g):
    g.interface.new_socket(name='切线法线颜色', in_out='INPUT', socket_type='NodeSocketColor')
    g.interface.new_socket(name='法线', in_out='OUTPUT', socket_type='NodeSocketVector')
    g['xl_oc_revision'] = 'xl-normal-uvless-surface-1'
    n = g.nodes.new
    l = g.links.new
    gi = n('NodeGroupInput')
    go = n('NodeGroupOutput')
    geo = n('ShaderNodeNewGeometry')
    N = geo.outputs['Normal']

    def vm(op, a=None, c=None):
        q = n('ShaderNodeVectorMath')
        q.operation = op
        for i, v in enumerate((a, c)):
            if v is not None:
                if hasattr(v, 'node'):
                    l(v, q.inputs[i])
                else:
                    q.inputs[i].default_value = v
        return q

    def math(op, a=None, c=None):
        q = n('ShaderNodeMath')
        q.operation = op
        for i, v in enumerate((a, c)):
            if v is not None:
                if hasattr(v, 'node'):
                    l(v, q.inputs[i])
                else:
                    q.inputs[i].default_value = v
        return q.outputs[0]

    def scale(v, s):
        q = vm('SCALE', v)
        l(s, q.inputs[3]) if hasattr(s, 'node') else setattr(q.inputs[3], 'default_value', s)
        return q.outputs[0]
    # Undo Cycles face orientation for the reference basis, restore it on material output.
    back = math('SUBTRACT', 1.0, math('MULTIPLY', geo.outputs['Backfacing'], 2.0))
    N = scale(N, back)
    trueN = scale(geo.outputs['True Normal'], back)
    eye = scale(geo.outputs['Incoming'], back)

    # Preserve the incident-plane direction while bounding reflection below the surface.
    def limit(v, surface):
        vi = vm('DOT_PRODUCT', v, eye).outputs['Value']
        vg = vm('DOT_PRODUCT', v, surface).outputs['Value']
        ig = vm('DOT_PRODUCT', eye, surface).outputs['Value']
        reflect = math('SUBTRACT', math('MULTIPLY', 2.0, math('MULTIPLY', vi, vg)), ig)
        threshold = math('MINIMUM', 0.001, math('MULTIPLY', 0.9, math('MAXIMUM', ig, 0.0)))
        flag = math('LESS_THAN', reflect, threshold)
        tang = vm('NORMALIZE', vm('SUBTRACT', v, scale(eye, vi)).outputs[0]).outputs[0]
        tg = vm('DOT_PRODUCT', tang, surface).outputs['Value']
        radius = math('SQRT', math('ADD', math('MULTIPLY', ig, ig), math('MULTIPLY', tg, tg)))
        ratio = math('MINIMUM', 1.0, math('DIVIDE', threshold, math('MAXIMUM', radius, 1e-08)))
        theta = math('MULTIPLY', 0.5, math('ADD', math('ARCTAN2', tg, ig), math('ARCCOSINE', ratio)))
        clamped = vm('ADD', scale(eye, math('COSINE', theta)), scale(tang, math('SINE', theta))).outputs[0]
        return vm('ADD', scale(clamped, flag), scale(v, math('SUBTRACT', 1.0, flag))).outputs[0]
    N = limit(N, trueN)
    # Local geometric normal fixes the tangent frame independently of projection weights.
    local = n('ShaderNodeVectorTransform')
    local.vector_type = 'NORMAL'
    local.convert_from = 'WORLD'
    local.convert_to = 'OBJECT'
    l(trueN, local.inputs[0])
    ln = local.outputs[0]
    raw = vm('CROSS_PRODUCT', (0, 1, 0), ln).outputs[0]
    alt = vm('CROSS_PRODUCT', ln, (0, 0, 1)).outputs[0]
    length = vm('LENGTH', raw).outputs['Value']
    pole = math('LESS_THAN', length, 0.001)
    op = math('SUBTRACT', 1.0, pole)
    lv = vm('ADD', scale(raw, op), scale(alt, pole)).outputs[0]
    to_world = n('ShaderNodeVectorTransform')
    to_world.vector_type = 'VECTOR'
    to_world.convert_from = 'OBJECT'
    to_world.convert_to = 'WORLD'
    l(lv, to_world.inputs[0])
    rawT = to_world.outputs[0]
    dotT = vm('DOT_PRODUCT', rawT, N).outputs['Value']
    T = vm('NORMALIZE', vm('SUBTRACT', rawT, scale(N, dotT)).outputs[0]).outputs[0]
    B = vm('CROSS_PRODUCT', N, T).outputs[0]
    sep = n('ShaderNodeSeparateColor')
    l(gi.outputs[0], sep.inputs[0])
    xyz = [math('MULTIPLY', math('SUBTRACT', sep.outputs[k], 0.5), 2.0) for k in ('Red', 'Green', 'Blue')]
    v = vm('ADD', scale(T, xyz[0]), scale(B, xyz[1])).outputs[0]
    v = vm('ADD', v, scale(N, xyz[2])).outputs[0]
    ref = limit(limit(vm('NORMALIZE', v).outputs[0], N), trueN)
    l(scale(ref, back), go.inputs[0])
    return g


def _layout(group):
    # Assign the longest distance from each node to the material output.
    columns = {}
    def visit(node, depth):
        if columns.get(node, -1) >= depth:
            return
        columns[node] = depth
        for socket in node.inputs:
            for link in socket.links:
                visit(link.from_node, depth + 1)
    visit(next(n for n in group.nodes if n.type == 'GROUP_OUTPUT'), 0)
    rows = {}
    for node in list(group.nodes):
        if node not in columns:
            group.nodes.remove(node)
            continue
        col = columns[node]
        row = rows.get(col, 0)
        node.location = (-240 * col, -365 * row)
        rows[col] = row + 1


def add_surface(tree, source, *, black_border=False):
    """Append a native material normal output to a recognized CLIP or triplanar source."""
    from .quick_tools import index
    if not tree or not tree.is_editable or not source or source.id_data != tree or source.type != 'GROUP':
        raise ValueError('请选择 XL 三平面节点')
    if source.outputs.get('法线颜色') and source.node_tree.get('xl_clip_normal') == 1:
        color = source.outputs['法线颜色']
        if black_border:
            color = source.outputs['黑边法线颜色' if source.node_tree.get('xl_hard_border') else '颜色']
    elif black_border:
        raise ValueError('黑边模式需要裁剪法线颜色组')
    elif index(source) == 3:
        color = source.outputs['颜色']
    else:
        raise ValueError('请选择 XL 三平面映射或裁剪法线颜色组')
    group = b.data.node_groups.new('XL_无UV法线适配','ShaderNodeTree')
    node = None
    try:
        _populate(group)
        _layout(group)
        group.interface.items_tree['切线法线颜色'].default_value = (.5,.5,1,1)
        node = tree.nodes.new('ShaderNodeGroup')
        node.node_tree = group
        node.width = 215
        node.label = '无 UV 法线 · 黑边' if black_border else '无 UV 法线 · 接材质'
        x,y = source.location_absolute
        x += source.width + 95
        for other in tree.nodes:
            if other == node:
                continue
            ox, oy = other.location_absolute
            if ox < x + 245 and ox + other.width + 30 > x:
                y = min(y, oy - max(other.dimensions.y, 320) - 80)
        node.location = (x, y)
        tree.links.new(color,node.inputs['切线法线颜色'])
        return node
    except Exception:
        if node is not None:
            tree.nodes.remove(node)
        if not group.users:
            b.data.node_groups.remove(group)
        raise


class XL_OT_triplanar_surface(b.types.Operator):
    bl_idname = 'node.xl_triplanar_surface'
    bl_label = '三平面 · 无 UV 法线'
    bl_description = '将切线法线颜色转为材质法线，保留原连线。仅用于非彩色法线贴图'
    bl_options = {'REGISTER','UNDO'}

    black_border: b.props.BoolProperty(name='保留黑边法线', description='仅裁剪法线组。将图外黑色解码为倾斜法线，匹配 OC Black color 的边界行为。关闭时图外保持平坦', default=False, options={'SKIP_SAVE'})

    def execute(self,context):
        from .quick_tools import active,choose
        tree,src = active(context)
        if not tree or not src:
            return {'CANCELLED'}
        selection = [n for n in tree.nodes if n.select]
        node = None
        try:
            node = add_surface(tree,src,black_border=self.black_border)
            choose(tree,node)
        except Exception as exc:
            if node is not None:
                group = node.node_tree
                tree.nodes.remove(node)
                if not group.users:
                    b.data.node_groups.remove(group)
            for n in tree.nodes:
                n.select = n in selection
            tree.nodes.active = src
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

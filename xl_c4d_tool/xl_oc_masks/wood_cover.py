"""Optional control for the selected upgraded wood group."""
import bpy
from .animation_copy import isolate_actions, discard_unused
from .quick_tools import active, index

CONTROL = "木丝覆盖年轮"
REV = "xl-wood-cover-v1"


def eligible(node):
    return (index(node) == 5 and not node.node_tree.library
            and node.node_tree.get("xl_oc_revision") == "xl-wood-opt-145-v1"
            and CONTROL not in node.inputs)


def build(old):
    if sum(n.label=='高度与密度' for n in old.nodes)!=1:
        raise ValueError('木纹组内部结构已修改，保留原组')
    g=old.copy()
    g.use_fake_user=False
    try:
        return _extend(g)
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

def _extend(g):
    g.name='XL_OC_木纹'
    g['xl_oc_revision']='xl-wood-cover-v1'
    q=g.interface.new_socket(name='木丝覆盖年轮',in_out='INPUT',socket_type='NodeSocketFloat')
    q.min_value=0.;q.max_value=1.;q.default_value=0.
    inp=next(n for n in g.nodes if n.type=='GROUP_INPUT')
    acc=next(n for n in g.nodes if n.label=='高度与密度')
    if not all(i.is_linked for i in acc.inputs[:2]):
        raise ValueError('木纹组内部接线缺失，保留原组')
    ring,grain=[i.links[0].from_socket for i in acc.inputs[:2]]
    if ring.node.label!='年轮明暗' or grain.node.label!='木丝权重':
        raise ValueError('年轮和木丝接线已调整，保留原组')
    x=min(n.location_absolute.x for n in g.nodes)
    y=min(n.location_absolute.y-n.height for n in g.nodes)-260
    nodes=[]
    def op(kind,a,b,clamp=False):
        n=g.nodes.new('ShaderNodeMath');n.operation=kind;n.use_clamp=clamp
        n.location=(x+220*len(nodes),y);nodes.append(n)
        for i,item in enumerate((a,b)):
            if isinstance(item,float):n.inputs[i].default_value=item
            else:g.links.new(item,n.inputs[i])
        return n.outputs[0]
    strength=op('MULTIPLY',inp.outputs['木丝覆盖年轮'],1.,True)
    covered=op('MULTIPLY',strength,op('MULTIPLY',ring,1.,True))
    g.links.new(op('MULTIPLY',grain,op('SUBTRACT',1.,covered)),acc.inputs[1])
    return g

class XL_OT_wood_cover(bpy.types.Operator):
    bl_idname = 'node.xl_wood_cover'
    bl_label = '木纹：为选中节点添加木丝覆盖年轮'
    bl_description = '复制活动木纹组并添加可选控制，默认关闭，保留其他实例'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return eligible(active(context)[1])

    def execute(self, context):
        tree, node = active(context)
        if not eligible(node):
            return {'CANCELLED'}
        old = node.node_tree
        group = None
        created_actions = []
        try:
            group = build(old)
            isolate_actions(old, group, created_actions)
            node.node_tree = group
        except Exception as exc:
            if group:
                node.node_tree = old
                bpy.data.node_groups.remove(group)
            discard_unused(created_actions)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


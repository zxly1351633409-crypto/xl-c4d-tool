"""Opt-in secondary RGB output for a linear XL instance lookup. No handlers."""
import bpy


def _build(g):
    g.interface.new_socket(name='坐标',in_out='INPUT',socket_type='NodeSocketVector')
    g.interface.new_socket(name='颜色',in_out='OUTPUT',socket_type='NodeSocketColor')
    def node(kind,x,y):
        n=g.nodes.new(kind)
        n.location=(x,y)
        return n
    link=g.links.new
    src=node('NodeGroupInput',-2050,0)
    sample=node('ShaderNodeTexImage',-1510,0)
    sample.name='lookup'
    sample.interpolation='Closest'
    sample.extension='EXTEND'
    positive=node('ShaderNodeVectorMath',-1790,0)
    positive.operation='MAXIMUM'
    positive.inputs[1].default_value=(0,0,0)
    link(src.outputs[0],positive.inputs[0])
    link(positive.outputs[0],sample.inputs[0])
    split=node('ShaderNodeSeparateColor',-770,0)
    merge=node('ShaderNodeCombineColor',630,0)
    end=node('NodeGroupOutput',870,0)
    # Dedicated RGB-only sample preserves hidden RGB when alpha is zero.
    link(sample.outputs[0],split.inputs[0])
    link(merge.outputs[0],end.inputs[0])
    for i in range(3):
        y=700-700*i
        value=split.outputs[i]
        def math(op,x,dy,a,b):
            n=node('ShaderNodeMath',x,y+dy)
            n.operation=op
            link(a,n.inputs[0])
            n.inputs[1].default_value=b
            return n.outputs[0]
        low=math('DIVIDE',-100,0,value,12.92)
        high=math('ADD',-540,-220,value,.055)
        high=math('DIVIDE',-320,-220,high,1.055)
        high=math('POWER',-100,-220,high,2.4)
        above=math('GREATER_THAN',-100,220,value,.04045)
        mix=node('ShaderNodeMix',260,y)
        mix.data_type='FLOAT'
        for j,sock in zip((0,2,3),(above,low,high)):
            link(sock,mix.inputs[j])
        link(mix.outputs[0],merge.inputs[i])


def _signature(group):
    # Ignore layout and labels. Only compare evaluation-relevant settings.
    from hashlib import sha256
    import json
    attrs=('operation','data_type','mode','blend_type','use_clamp','clamp_factor',
           'clamp_result','interpolation','extension','projection','mute')
    records=[]
    for node in group.nodes:
        inputs=[]
        for socket in node.inputs:
            if not socket.enabled or socket.is_linked:
                continue
            value=getattr(socket,'default_value',None)
            if not isinstance(value,(float,str,int,bool,type(None))):
                try:
                    value=list(value)
                except TypeError:
                    value=None
            inputs.append((socket.identifier,value))
        records.append((node.name,node.bl_idname,[getattr(node,k,None) for k in attrs],inputs))
    edges=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,
                  l.to_socket.identifier,l.is_muted) for l in group.links)
    return sha256(json.dumps([sorted(records),edges],ensure_ascii=False).encode()).hexdigest()


def _unchanged(node):
    g=node.node_tree
    return (not node.mute and not g.animation_data and
            g.get('xl_decode_signature')==_signature(g))


def lookup_nodes(tex):
    if not tex or tex.type!='TEX_IMAGE' or not tex.inputs['Vector'].links:
        return []
    pairs=[]
    for edge in tex.inputs['Vector'].links[0].from_socket.links:
        n=edge.to_node
        if n.type=='GROUP' and n.node_tree and n.node_tree.get('xl_instance_decode')==4:
            sample=n.node_tree.nodes.get('lookup')
            if sample and sample.type=='TEX_IMAGE' and not edge.is_muted and edge.to_socket==n.inputs[0]:
                pairs.append((n,sample.image))
    return pairs


def other_images(tex):
    return [im.name if im else '未绑定' for _,im in lookup_nodes(tex) if im!=tex.image]


def _coordinates(tex,im):
    upstream=tex.inputs['Vector'].links
    coord=upstream[0].from_node if upstream and not upstream[0].is_muted else None
    if not coord or coord.mute or coord.type!='GROUP' or not coord.node_tree or coord.node_tree.get('xl_oc_revision')!='xl-instance-1' or upstream[0].from_socket.name!='坐标':
        raise ValueError('请先使用 XL 实例图像坐标')
    if tex.interpolation!='Closest' or tex.extension!='EXTEND' or tex.projection!='FLAT':
        raise ValueError('需要最近邻、扩展、平面投影的静态实例纹理')
    socket=upstream[0].from_socket
    for key,dim in zip(('图像宽度','图像高度'),im.size):
        inp=coord.inputs.get(key)
        if not inp or inp.is_linked or inp.default_value!=dim:
            raise ValueError('图片尺寸与固定坐标不一致，请先另建对应的实例图像坐标')
    return socket


def add_decode(tree, tex):
    if not tree or not tree.is_editable or not tex or tex.id_data!=tree or tex.type!='TEX_IMAGE':
        raise ValueError('请选择当前可编辑材质的实例图像纹理')
    im=tex.image
    if not im or im.colorspace_settings.name!='Linear Rec.709' or not im.is_float or min(im.size)<=0:
        raise ValueError('仅用于线性 Rec.709 浮点图，普通 sRGB 图片保持直读')
    if im.alpha_mode!='PREMUL' or im.source!='FILE':
        raise ValueError('仅支持预乘浮点文件图')
    from .instance_reference_ui import source_warning
    warning=source_warning(im)
    if warning:
        raise ValueError(warning)
    socket=_coordinates(tex,im)
    existing=lookup_nodes(tex)
    for other,bound in existing:
        if bound==im and _unchanged(other):
            return other
    group=bpy.data.node_groups.new('XL_OC_实例图线性输入解码','ShaderNodeTree')
    n=None
    try:
        _build(group)
        sample=group.nodes['lookup']
        sample.image=im
        group['xl_instance_decode']=4
        group['xl_decode_signature']=_signature(group)
        n=tree.nodes.new('ShaderNodeGroup')
        n.node_tree=group
        n.label='OC 解码 · '+im.name
        n.width=230
        n.parent=tex.parent
        x,y=tex.location.x+tex.width+60,tex.location.y-200
        nearby=[node for node in tree.nodes if node!=n and node.parent==tex.parent and node.location.x-node.width-40<x<node.location.x+node.width+40]
        while any(y-180<node.location.y<y+390 for node in nearby):
            y-=210
        n.location=(x,y)
        tree.links.new(socket,n.inputs[0])
        return n
    except Exception:
        if n is not None:
            tree.nodes.remove(n)
        if not group.users:
            bpy.data.node_groups.remove(group)
        raise


class XL_OT_instance_decode(bpy.types.Operator):
    bl_idname='node.xl_instance_decode'
    bl_label='追加 OC 实例图解码'
    bl_description='共用当前线性浮点图独立采样，适用 0–1。透明度仍取原纹理，换图后需重新追加'
    bl_options={'UNDO'}

    @classmethod
    def poll(cls,ctx):
        from . import tree
        t=tree(ctx)
        n=t.nodes.active if t else None
        return bool(n and n.select and n.type=='TEX_IMAGE')

    def execute(self,ctx):
        from . import tree
        t=tree(ctx)
        try:
            tex=t.nodes.active
            others=other_images(tex)
            result=add_decode(t,tex)
            if others:
                self.report({'INFO'},'已保留其他图片的解码分支，请使用 '+result.label)
        except Exception as error:
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}



def draw_decode(layout,ctx):
    if XL_OT_instance_decode.poll(ctx):
        from . import tree
        tex=tree(ctx).nodes.active
        if not tex.inputs['Vector'].links:
            return
        node=tex.inputs['Vector'].links[0].from_node
        if node.type!='GROUP' or not node.node_tree or node.node_tree.get('xl_oc_revision')!='xl-instance-1':
            return
        names=other_images(tex)
        if names:
            layout.label(text='同坐标另有解码图 · '+names[0],icon='INFO')
        im=tex.image
        if not im or not im.is_float or im.colorspace_settings.name!='Linear Rec.709':
            return
        if im.alpha_mode=='STRAIGHT' and (im.source=='GENERATED' or (im.source=='FILE' and im.packed_file)):
            layout.operator('node.xl_instance_snapshot',icon='DUPLICATE')
        elif im.alpha_mode=='PREMUL' and im.source=='FILE':
            layout.operator('node.xl_instance_decode',icon='NODETREE')




def add_snapshot(tree, tex):
    from array import array
    if not tree or not tree.is_editable or not tex or tex.id_data!=tree or tex.type!='TEX_IMAGE':
        raise ValueError('请选择可编辑实例图像纹理')
    src=tex.image
    if not src or not src.is_float or src.colorspace_settings.name!='Linear Rec.709' or src.alpha_mode!='STRAIGHT':
        raise ValueError('仅适用直通透明度的线性浮点图')
    if src.source!='GENERATED' and not (src.source=='FILE' and src.packed_file):
        raise ValueError('仅支持生成图或已打包单图')
    if min(src.size)<=0 or src.channels!=4 or not tex.inputs[0].links:
        raise ValueError('需要完整 RGBA 图与 XL 实例坐标')
    if tex.interpolation!='Closest' or tex.extension!='EXTEND' or tex.projection!='FLAT':
        raise ValueError('需要最近邻、扩展、平面投影的静态实例纹理')
    _coordinates(tex,src)
    values=array('f',[0])*len(src.pixels)
    src.pixels.foreach_get(values)
    for group,old in lookup_nodes(tex):
        if not _unchanged(group) or not old or not old.get('xl_frozen_lookup') or old.size[:]!=src.size[:] or old.alpha_mode!='PREMUL' or not old.packed_file or old.colorspace_settings.name!='Linear Rec.709':
            continue
        if not any(not link.is_muted and link.to_node.type=='TEX_IMAGE' and not link.to_node.mute
                   and link.to_node.image==old and link.to_node.interpolation=='Closest'
                   and link.to_node.extension=='EXTEND' and link.to_node.projection=='FLAT'
                   for link in tex.inputs[0].links[0].from_socket.links):
            continue
        compare=array('f',[0])*len(old.pixels)
        old.pixels.foreach_get(compare)
        if compare==values:
            return group
    im=bpy.data.images.new('XL 实例快照 · '+src.name,width=src.size[0],height=src.size[1],alpha=True,float_buffer=True)
    new=None
    try:
        im['xl_frozen_lookup']=True
        im.alpha_mode='PREMUL'
        im.colorspace_settings.name='Linear Rec.709'
        im.pixels.foreach_set(values)
        im.update()
        im.pack()
        if not im.packed_file or im.alpha_mode!='PREMUL':
            raise ValueError('浮点快照打包失败')
        new=tree.nodes.new('ShaderNodeTexImage')
        new.image=im
        new.label='冻结副本 · 不随原图更新'
        new.parent=tex.parent
        x,y=tex.location
        y-=480
        nearby=[node for node in tree.nodes if node!=new and node.parent==tex.parent and x-300<node.location.x<x+640]
        while any(y-550<node.location.y<y+420 for node in nearby):
            y-=550
        new.location=(x,y)
        new.interpolation='Closest'
        new.extension='EXTEND'
        tree.links.new(tex.inputs[0].links[0].from_socket,new.inputs[0])
        return add_decode(tree,new)
    except Exception:
        if new is not None:
            tree.nodes.remove(new)
        if not im.users:
            bpy.data.images.remove(im)
        raise


class XL_OT_instance_snapshot(bpy.types.Operator):
    bl_idname='node.xl_instance_snapshot'
    bl_label='冻结当前实例图并解码'
    bl_description='复制当前线性 RGBA 像素并打包，保留原图。副本占用额外内存且不跟随原图变化'
    bl_options={'UNDO'}

    @classmethod
    def poll(cls,ctx):
        return XL_OT_instance_decode.poll(ctx)

    def execute(self,ctx):
        from . import tree
        t=tree(ctx)
        try:
            add_snapshot(t,t.nodes.active)
        except Exception as error:
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

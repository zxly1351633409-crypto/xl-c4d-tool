"""Insert a user-configurable instance attribute into the active editable shader tree."""
import bpy
from .custom_reader import add_reader

class XL_OT_instance_attribute(bpy.types.Operator):
    bl_idname = "node.xl_instance_attribute"
    bl_label = "自定义实例属性"
    bl_description = "读取散布实例的颜色或数值，使用有效标记区分零值和缺失属性"
    bl_options = {'REGISTER', 'UNDO'}
    attribute: bpy.props.StringProperty(name="属性名", default="xl_instance_color")
    kind: bpy.props.EnumProperty(name="用途",items=[('COLOR',"颜色与透明度",""),('FLOAT',"数值","")])
    automatic: bpy.props.BoolProperty(name="用有效标记检测缺失", default=True)
    flag: bpy.props.StringProperty(name="有效标记",description="留空时使用属性名加 _valid",default="")

    @classmethod
    def poll(cls,context):
        from . import tree
        return tree(context) is not None

    def invoke(self,context,event):
        return context.window_manager.invoke_props_dialog(self,width=350)

    def draw(self,context):
        ui=self.layout
        ui.prop(self,"kind",expand=True)
        ui.prop(self,"attribute")
        ui.prop(self,"automatic")
        if self.automatic:
            ui.prop(self,"flag")
            if not self.flag:
                ui.label(text="默认标记  "+self.attribute+"_valid")
        else:
            ui.label(text="直接读取属性，缺失时无法区分有效零值",icon='INFO')

    def execute(self,context):
        from . import tree
        t=tree(context)
        name=self.attribute
        flag=(self.flag or name+"_valid") if self.automatic else None
        if not t or not name.strip() or (flag is not None and (not flag.strip() or name==flag)):
            self.report({'WARNING'},"属性名和有效标记不能相同或仅含空白")
            return {'CANCELLED'}
        selected=list(x for x in t.nodes if x.select)
        before=set(t.nodes)
        groups=set(bpy.data.node_groups)
        active=t.nodes.active
        try:
            node=add_reader(t,name,flag,self.kind)
            stored={n.attribute_name for n in node.node_tree.nodes if n.bl_idname=='ShaderNodeAttribute'}
            if name not in stored or (self.automatic and flag not in stored):
                raise ValueError("属性名或有效标记未能完整保存，请改用较短名称")
            node.width=265
            node.label="实例属性 · "+name
            if self.automatic:
                node.inputs['自动检测'].default_value=1.
            node.inputs['手动使用属性'].default_value=1.
            for s in node.outputs:
                s.hide=(s.name=='数值')!=(self.kind=='FLOAT')
            for s in node.inputs:
                if s.name.startswith('回退'):
                    s.hide=(s.name=='回退数值')!=(self.kind=='FLOAT')
            space=context.space_data
            node.location=space.cursor_location if space and space.type=='NODE_EDITOR' else (-500,200)
            for x in selected:x.select=False
            node.select=True
            t.nodes.active=node
        except Exception as error:
            for x in set(t.nodes)-before:t.nodes.remove(x)
            for g in set(bpy.data.node_groups)-groups:
                if not g.users:bpy.data.node_groups.remove(g)
            for x in selected:x.select=True
            t.nodes.active=active
            self.report({'WARNING'},str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

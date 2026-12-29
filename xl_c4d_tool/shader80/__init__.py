bl_info = {'name':'XL 图像破碎点源（隔离候选）','author':'XL','version':(0,1,0),'blender':(5,3,0),'category':'Object'}
from . import shader79_ui
def register():
    shader79_ui.register()
def unregister():
    shader79_ui.unregister()

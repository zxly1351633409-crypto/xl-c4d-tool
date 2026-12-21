"""插件持久化处理器。"""

from . import boolean_display
from . import displace_image_refresh
from . import asset_metadata_refresh
from . import spline_edge_precision
from . import spline_editor_precision
from . import spline_binding_reorder


def register():
    boolean_display.register()
    displace_image_refresh.register()
    spline_edge_precision.register()
    spline_editor_precision.register()
    spline_binding_reorder.register()
    return asset_metadata_refresh.register()


def unregister():
    spline_binding_reorder.unregister()
    spline_editor_precision.unregister()
    spline_edge_precision.unregister()
    asset_metadata_refresh.unregister()
    displace_image_refresh.unregister()
    boolean_display.unregister()

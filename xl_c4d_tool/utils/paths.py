"""插件路径的单一事实来源。

代码、只读资源和用户可写数据分开管理，避免在插件安装目录写入日志或缓存。
"""

from __future__ import annotations

from pathlib import Path

import bpy


ADDON_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ADDON_ROOT / "assets"
CATALOGS_DIR = ASSETS_DIR / "catalogs"
NODE_LIBRARIES_DIR = ASSETS_DIR / "node_libraries"
MATERIAL_ASSETS_DIR = ASSETS_DIR / "materials"
ICONS_DIR = ADDON_ROOT / "icons"


def user_data_dir(*parts: str) -> Path:
    """返回 Blender 用户配置区内的可写插件目录。"""
    relative = str(Path("xl_c4d_tool").joinpath(*parts))
    path = bpy.utils.user_resource("CONFIG", path=relative, create=True)
    return Path(path)


def log_dir() -> Path:
    return user_data_dir("logs")

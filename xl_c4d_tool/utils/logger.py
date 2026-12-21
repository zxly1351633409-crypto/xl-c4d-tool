"""【工具模块：日志系统】统一日志记录，输出到文件和控制台"""
import logging
from datetime import datetime
from pathlib import Path

from .paths import log_dir


def _is_legacy_addon_log_handler(handler):
    """Match only the former ``addons/xl_c4d_tool/logs`` file location."""
    if not isinstance(handler, logging.FileHandler):
        return False
    try:
        file_path = Path(handler.baseFilename)
        return (
            file_path.parent.name.casefold() == "logs"
            and file_path.parent.parent.name.casefold() == "xl_c4d_tool"
            and file_path.parent.parent.parent.name.casefold() == "addons"
        )
    except (AttributeError, OSError):
        return False


def _close_handler(logger, handler):
    logger.removeHandler(handler)
    try:
        handler.close()
    except OSError:
        pass


def setup_logger(addon_name="xl_c4d_tool"):
    """配置日志器；日志写入 Blender 用户目录，不污染插件源码。"""
    directory = log_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        directory = None

    logger = logging.getLogger(addon_name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    formatter = logging.Formatter('[%(asctime)s] %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    has_console = any(
        isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler)
        for handler in logger.handlers
    )
    if not has_console:
        ch = logging.StreamHandler()
        ch.setLevel(logging.INFO)
        ch.setFormatter(formatter)
        logger.addHandler(ch)

    # Hot reloading can leave a FileHandler from an earlier installation path.
    # Remove only the old bundled ``addons/xl_c4d_tool/logs`` handler; external
    # handlers and the console remain untouched.
    for handler in tuple(logger.handlers):
        if _is_legacy_addon_log_handler(handler):
            _close_handler(logger, handler)

    if directory is not None:
        try:
            log_file = (directory / f"{addon_name}_{datetime.now().strftime('%Y%m%d')}.log").resolve()
            target_handlers = [
                handler for handler in logger.handlers
                if isinstance(handler, logging.FileHandler)
                and Path(handler.baseFilename).resolve() == log_file
            ]
            # One target handler is enough; close duplicate target handlers
            # left by interrupted reloads without touching other destinations.
            for handler in target_handlers[1:]:
                _close_handler(logger, handler)
            if not target_handlers:
                fh = logging.FileHandler(log_file, encoding="utf-8")
                fh.setLevel(logging.DEBUG)
                fh.setFormatter(formatter)
                logger.addHandler(fh)
        except OSError:
            logger.warning("日志目录不可写，已降级为仅控制台输出")

    return logger


logger = setup_logger()

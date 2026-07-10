"""EnvPilot 应用入口。"""

from __future__ import annotations

import ctypes
import logging
from logging.handlers import RotatingFileHandler
import sys
import traceback

from PySide6.QtCore import QLibraryInfo, Qt, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme

from ui.main_window import MainWindow
from ui.message_box import AppMessageBox
from utils.app_paths import AppPaths


def handle_unhandled_exception(
    exception_type: type[BaseException],
    exception: BaseException,
    exception_traceback,
) -> None:
    """记录未捕获异常，并向用户显示可操作的中文提示。"""
    if issubclass(exception_type, KeyboardInterrupt):
        sys.__excepthook__(exception_type, exception, exception_traceback)
        return

    logging.critical(
        "应用发生未处理异常：%s",
        "".join(traceback.format_exception(exception_type, exception, exception_traceback)),
    )
    AppMessageBox.critical(
        None,
        "EnvPilot 运行异常",
        "应用遇到未处理的错误，请重新打开应用；如问题持续，请查看日志文件。",
    )


def configure_logging(paths: AppPaths) -> None:
    """初始化滚动日志，限制长期运行产生的磁盘占用。"""
    file_handler = RotatingFileHandler(
        paths.log_dir / "envpilot.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            file_handler,
            logging.StreamHandler(),
        ],
        force=True,
    )


def configure_windows_app_id() -> None:
    """设置独立应用标识，保证 Windows 任务栏正确显示应用图标。"""
    if sys.platform != "win32":
        return

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "EnvPilot.Desktop.1"
        )
    except (AttributeError, OSError):
        logging.warning("设置 Windows 应用标识失败，将使用系统默认标识")


def install_qt_translations(app: QApplication) -> None:
    """加载 Qt 基础中文翻译，覆盖系统对话框的内置按钮文案。"""
    translator = QTranslator(app)
    translations_dir = QLibraryInfo.path(
        QLibraryInfo.LibraryPath.TranslationsPath
    )
    if translator.load("qtbase_zh_CN", translations_dir):
        app.installTranslator(translator)
        app._qtbase_translator = translator


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    install_qt_translations(app)
    try:
        paths = AppPaths.create()
    except OSError as error:
        AppMessageBox.critical(
            None,
            "EnvPilot 启动失败",
            f"无法创建用户数据目录，请检查目录权限或磁盘状态。\n原因：{error}",
        )
        return 1

    configure_logging(paths)
    sys.excepthook = handle_unhandled_exception
    configure_windows_app_id()
    app.setApplicationName("EnvPilot")
    app.setApplicationDisplayName("EnvPilot")
    app.setOrganizationName("EnvPilot")
    app.setWindowIcon(QIcon(str(paths.resource("envpilot.ico"))))
    setTheme(Theme.LIGHT)

    window = MainWindow(paths)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

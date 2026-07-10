"""不阻塞界面的后台任务执行器。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot


class BackgroundTask(QObject):
    """在线程中执行同步服务调用，并将结果安全回传到界面线程。"""

    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, action: Callable[[], Any]) -> None:
        super().__init__()
        self._action = action

    @Slot()
    def run(self) -> None:
        try:
            self.succeeded.emit(self._action())
        except Exception as error:
            self.failed.emit(str(error))
        finally:
            self.finished.emit()

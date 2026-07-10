"""非阻塞 Toast 文本提示。"""

from __future__ import annotations

from enum import Enum
from time import monotonic

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QTimer,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class ToastLevel(str, Enum):
    """Toast 展示等级。"""

    SUCCESS = "success"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


_TOAST_STYLES = {
    ToastLevel.SUCCESS: {
        "background": "#ecfdf3",
        "border": "#17b26a",
        "color": "#067647",
    },
    ToastLevel.ERROR: {
        "background": "#fef3f2",
        "border": "#f04438",
        "color": "#b42318",
    },
    ToastLevel.WARNING: {
        "background": "#fff7ed",
        "border": "#f97316",
        "color": "#c2410c",
    },
    ToastLevel.INFO: {
        "background": "#f1f5f9",
        "border": "#64748b",
        "color": "#334155",
    },
}


class ToastWidget(QFrame):
    """单条 Toast，负责自身动画和悬停暂停。"""

    def __init__(
        self,
        message: str,
        level: ToastLevel,
        duration_ms: int,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self._duration_ms = duration_ms
        self._remaining_ms = duration_ms
        self._timer_started_at = 0.0
        self._dismissed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0)
        self.setGraphicsEffect(self._opacity_effect)
        self.setObjectName("toast")
        self.setMaximumWidth(420)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)

        style = _TOAST_STYLES[level]
        self.setStyleSheet(
            f"""
            QFrame#toast {{
                background: {style["background"]};
                border: 1px solid {style["background"]};
                border-left: 4px solid {style["border"]};
                border-radius: 7px;
            }}
            QLabel#toastText {{
                color: {style["color"]};
                background: transparent;
                font-size: 13px;
                line-height: 18px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        label = QLabel(message, self)
        label.setObjectName("toastText")
        label.setWordWrap(True)
        label.setMaximumWidth(380)
        layout.addWidget(label)
        self.adjustSize()

    @property
    def dismissed(self) -> bool:
        return self._dismissed

    def start_auto_close(self) -> None:
        self._timer_started_at = monotonic()
        self._timer.start(self._remaining_ms)

    def enterEvent(self, event) -> None:
        if self._timer.isActive():
            elapsed_ms = int((monotonic() - self._timer_started_at) * 1000)
            self._remaining_ms = max(300, self._remaining_ms - elapsed_ms)
            self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._dismissed:
            self.start_auto_close()
        super().leaveEvent(event)

    def animate_in(self, target_pos: QPoint) -> None:
        self.move(target_pos + QPoint(0, -12))
        self.show()
        group = QParallelAnimationGroup(self)
        group.addAnimation(self._position_animation(self.pos(), target_pos, 180))
        group.addAnimation(self._opacity_animation(0, 1, 180))
        group.finished.connect(self.start_auto_close)
        group.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def animate_to(self, target_pos: QPoint) -> None:
        if self._dismissed:
            return
        animation = self._position_animation(self.pos(), target_pos, 160)
        animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def dismiss(self) -> None:
        if self._dismissed:
            return
        self._dismissed = True
        self._timer.stop()
        group = QParallelAnimationGroup(self)
        group.addAnimation(
            self._position_animation(self.pos(), self.pos() + QPoint(0, -12), 160)
        )
        group.addAnimation(self._opacity_animation(1, 0, 160))
        group.finished.connect(self._finish_dismiss)
        group.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def _finish_dismiss(self) -> None:
        parent = self.parent()
        if isinstance(parent, QWidget):
            manager = parent.property("toastManager")
            if isinstance(manager, ToastManager):
                manager.remove(self)
                return
        self.deleteLater()

    def _position_animation(
        self,
        start: QPoint,
        end: QPoint,
        duration_ms: int,
    ) -> QPropertyAnimation:
        animation = QPropertyAnimation(self, b"pos", self)
        animation.setDuration(duration_ms)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        return animation

    def _opacity_animation(
        self,
        start: float,
        end: float,
        duration_ms: int,
    ) -> QPropertyAnimation:
        animation = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        animation.setDuration(duration_ms)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        return animation


class ToastManager:
    """管理主窗口右上角的 Toast 队列。"""

    _instances: list["ToastManager"] = []

    def __init__(self, host: QWidget) -> None:
        self._host = host
        self._toasts: list[ToastWidget] = []
        host.setProperty("toastManager", self)
        ToastManager._instances.append(self)

    @classmethod
    def show_for(
        cls,
        parent: QWidget | None,
        level: ToastLevel,
        message: str,
    ) -> bool:
        manager = cls._find_manager(parent)
        if not manager:
            return False
        manager.show(level, message)
        return True

    @classmethod
    def success(cls, parent: QWidget | None, message: str) -> bool:
        return cls.show_for(parent, ToastLevel.SUCCESS, message)

    @classmethod
    def error(cls, parent: QWidget | None, message: str) -> bool:
        return cls.show_for(parent, ToastLevel.ERROR, message)

    @classmethod
    def warning(cls, parent: QWidget | None, message: str) -> bool:
        return cls.show_for(parent, ToastLevel.WARNING, message)

    @classmethod
    def info(cls, parent: QWidget | None, message: str) -> bool:
        return cls.show_for(parent, ToastLevel.INFO, message)

    @classmethod
    def _find_manager(cls, parent: QWidget | None) -> "ToastManager | None":
        widget = parent
        while widget:
            manager = widget.property("toastManager")
            if isinstance(manager, ToastManager):
                return manager
            widget = widget.parentWidget()
        return cls._instances[-1] if cls._instances else None

    def show(self, level: ToastLevel, message: str) -> None:
        duration_ms = 6000 if level is ToastLevel.ERROR else 3000
        toast = ToastWidget(message, level, duration_ms, self._host)
        target_pos = self._target_pos(toast, len(self._toasts))
        self._layout_toasts(animate_existing=True)
        self._toasts.append(toast)
        toast.animate_in(target_pos)

    def remove(self, toast: ToastWidget) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
        toast.deleteLater()
        self._layout_toasts(animate_existing=True)

    def relayout(self) -> None:
        self._layout_toasts(animate_existing=False)

    def _layout_toasts(self, animate_existing: bool) -> None:
        visible_index = 0
        for toast in self._toasts:
            if toast.dismissed:
                continue
            target_pos = self._target_pos(toast, visible_index)
            if animate_existing:
                toast.animate_to(target_pos)
            else:
                toast.move(target_pos)
            visible_index += 1

    def _target_pos(self, toast: ToastWidget, index: int) -> QPoint:
        right_margin = 24
        top_margin = 24
        gap = 9
        content_right = self._host.width() - right_margin
        x = max(right_margin, content_right - toast.width())
        y = top_margin
        for previous in self._toasts[:index]:
            if not previous.dismissed:
                y += previous.height() + gap
        return QPoint(x, y)

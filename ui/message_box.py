"""统一的提示框样式和中文按钮文案。"""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from ui.toast import ToastManager


MESSAGE_BOX_STYLE = """
QMessageBox {
    background: #ffffff;
    color: #1f2328;
    font-family: "Microsoft YaHei UI";
    font-size: 14px;
}
QMessageBox QLabel {
    color: #1f2328;
    background: transparent;
}
QMessageBox QPushButton {
    min-width: 88px;
    min-height: 34px;
    padding: 0 16px;
    border: 1px solid #d0d5dd;
    border-radius: 6px;
    background: #ffffff;
    color: #1f2328;
}
QMessageBox QPushButton:hover {
    background: #f9fafb;
    border-color: #98a2b3;
}
QMessageBox QPushButton:pressed {
    background: #eef2f6;
    border-color: #8291a5;
}
"""


_BUTTON_TEXTS = {
    QMessageBox.StandardButton.Ok: "确认",
    QMessageBox.StandardButton.Yes: "确认",
    QMessageBox.StandardButton.Save: "保存",
    QMessageBox.StandardButton.No: "取消",
    QMessageBox.StandardButton.Cancel: "取消",
}


def apply_message_box_style(message_box: QMessageBox) -> None:
    """为自定义提示框补齐统一样式。"""
    message_box.setStyleSheet(MESSAGE_BOX_STYLE)


class AppMessageBox:
    """替代 QMessageBox 静态方法，统一按钮文案和视觉样式。"""

    @staticmethod
    def information(
        parent: QWidget | None,
        title: str,
        text: str,
    ) -> QMessageBox.StandardButton:
        if ToastManager.info(parent, text):
            return QMessageBox.StandardButton.Ok
        return AppMessageBox._show(
            parent,
            QMessageBox.Icon.Information,
            title,
            text,
            QMessageBox.StandardButton.Ok,
            QMessageBox.StandardButton.Ok,
        )

    @staticmethod
    def warning(
        parent: QWidget | None,
        title: str,
        text: str,
        buttons: QMessageBox.StandardButton = QMessageBox.StandardButton.Ok,
        default_button: QMessageBox.StandardButton = QMessageBox.StandardButton.Ok,
    ) -> QMessageBox.StandardButton:
        if buttons == QMessageBox.StandardButton.Ok and ToastManager.warning(parent, text):
            return QMessageBox.StandardButton.Ok
        return AppMessageBox._show(
            parent,
            QMessageBox.Icon.Warning,
            title,
            text,
            buttons,
            default_button,
        )

    @staticmethod
    def critical(
        parent: QWidget | None,
        title: str,
        text: str,
    ) -> QMessageBox.StandardButton:
        if ToastManager.error(parent, text):
            return QMessageBox.StandardButton.Ok
        return AppMessageBox._show(
            parent,
            QMessageBox.Icon.Critical,
            title,
            text,
            QMessageBox.StandardButton.Ok,
            QMessageBox.StandardButton.Ok,
        )

    @staticmethod
    def _show(
        parent: QWidget | None,
        icon: QMessageBox.Icon,
        title: str,
        text: str,
        buttons: QMessageBox.StandardButton,
        default_button: QMessageBox.StandardButton,
    ) -> QMessageBox.StandardButton:
        message_box = QMessageBox(parent)
        apply_message_box_style(message_box)
        message_box.setIcon(icon)
        message_box.setWindowTitle(title)
        message_box.setText(text)

        for standard_button in (
            QMessageBox.StandardButton.Save,
            QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Ok,
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Cancel,
        ):
            if buttons & standard_button:
                button = message_box.addButton(standard_button)
                button.setText(_BUTTON_TEXTS.get(standard_button, button.text()))

        default_widget = message_box.button(default_button)
        if default_widget:
            message_box.setDefaultButton(default_widget)

        message_box.exec()
        return message_box.standardButton(message_box.clickedButton())

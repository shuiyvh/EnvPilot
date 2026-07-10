"""EnvPilot 设置页面。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from model.settings import AppSettings
from service.errors import EnvironmentServiceError
from service.settings_service import SettingsService
from ui.toast import ToastManager


class SettingsPage(QWidget):
    """编辑首版可用设置，并明确展示主题扩展边界。"""

    settings_changed = Signal(object)

    def __init__(self, service: SettingsService) -> None:
        super().__init__()
        self._service = service
        self._build_ui()
        self.load()

    def load(self) -> None:
        settings = self._service.settings
        self._allow_sensitive_copy.setChecked(settings.allow_sensitive_copy)
        self._export_directory.setText(settings.default_export_directory)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(20)
        title = QLabel("设置", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("配置 EnvPilot 的安全策略和默认文件目录", self)
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setSpacing(18)
        theme = QLabel("浅色（深色与跟随系统将在后续版本提供）", self)
        self._allow_sensitive_copy = QCheckBox(
            "允许直接复制敏感变量，不再每次确认",
            self,
        )
        directory_widget = QWidget(self)
        directory_layout = QHBoxLayout(directory_widget)
        directory_layout.setContentsMargins(0, 0, 0, 0)
        self._export_directory = QLineEdit(directory_widget)
        self._export_directory.setPlaceholderText("留空时使用 EnvPilot 用户数据目录")
        browse_button = QPushButton("选择…", directory_widget)
        browse_button.clicked.connect(self._browse_directory)
        directory_layout.addWidget(self._export_directory, 1)
        directory_layout.addWidget(browse_button)
        form.addRow("主题", theme)
        form.addRow("敏感变量", self._allow_sensitive_copy)
        form.addRow("默认导出目录", directory_widget)
        root.addLayout(form)

        save_button = QPushButton("保存设置", self)
        save_button.setObjectName("primaryButton")
        save_button.setFixedWidth(120)
        save_button.clicked.connect(self._save)
        root.addWidget(save_button)
        root.addStretch()

    def _browse_directory(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self,
            "选择默认导出目录",
            self._export_directory.text(),
        )
        if directory:
            self._export_directory.setText(directory)

    def _save(self) -> None:
        settings = AppSettings(
            theme="light",
            allow_sensitive_copy=self._allow_sensitive_copy.isChecked(),
            default_export_directory=self._export_directory.text().strip(),
        )
        try:
            self._service.save(settings)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"保存设置失败：{error}")
            return
        self.settings_changed.emit(settings)
        ToastManager.success(self, "设置保存成功")

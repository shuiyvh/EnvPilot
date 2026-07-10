"""EnvPilot 设置页面。"""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from service.project_config_service import AiConnectionService
from ui.toast import ToastManager
from ui.background_task import BackgroundTask


class SettingsPage(QWidget):
    """编辑首版可用设置，并明确展示主题扩展边界。"""

    settings_changed = Signal(object)

    def __init__(self, service: SettingsService) -> None:
        super().__init__()
        self._service = service
        self._ai_connection_service = AiConnectionService()
        self._task_thread: QThread | None = None
        self._task_worker: BackgroundTask | None = None
        self._build_ui()
        self.load()

    def load(self) -> None:
        settings = self._service.settings
        self._allow_sensitive_copy.setChecked(settings.allow_sensitive_copy)
        self._export_directory.setText(settings.default_export_directory)
        self._provider.setCurrentIndex(max(0, self._provider.findData(settings.ai_provider)))
        self._base_url.setText(settings.ai_base_url)
        self._api_key.setText(settings.ai_api_key)
        self._model.setEditText(settings.ai_model)
        self._connection_status.setText("● 已保存，尚未测试")

    def has_active_task(self) -> bool:
        """用于关闭窗口前判断是否仍有模型连接请求。"""
        return self._task_thread is not None

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(16)
        title = QLabel("设置", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("配置 EnvPilot 的安全策略和默认文件目录", self)
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setSpacing(14)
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

        ai_title = QLabel("AI 设置", self)
        ai_title.setObjectName("sectionTitle")
        ai_hint = QLabel("配置项目配置分析使用的模型服务。密钥仅显示为掩码。", self)
        ai_hint.setObjectName("subtitle")
        root.addWidget(ai_title)
        root.addWidget(ai_hint)
        ai_form = QFormLayout()
        ai_form.setSpacing(12)
        self._provider = QComboBox(self)
        self._provider.addItem("OpenAI", "openai")
        self._provider.addItem("OpenAI 兼容服务", "openai-compatible")
        self._provider.addItem("DeepSeek", "deepseek")
        self._provider.currentIndexChanged.connect(self._apply_provider_defaults)
        self._base_url = QLineEdit(self)
        self._base_url.setPlaceholderText("例如：https://api.openai.com/v1")
        self._api_key = QLineEdit(self)
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key.setPlaceholderText("API Key")
        self._model = QComboBox(self)
        self._model.setEditable(True)
        self._model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._connection_status = QLabel("● 未配置", self)
        self._connection_status.setObjectName("connectionStatus")
        ai_form.addRow("服务类型", self._provider)
        ai_form.addRow("模型地址", self._base_url)
        ai_form.addRow("API Key", self._api_key)
        ai_form.addRow("模型", self._model)
        ai_form.addRow("连接状态", self._connection_status)
        root.addLayout(ai_form)

        action_row = QHBoxLayout()
        self._test_button = QPushButton("测试", self)
        self._test_button.setObjectName("secondaryButton")
        self._test_button.setFixedWidth(100)
        self._test_button.clicked.connect(self._test_connection)
        self._save_button = QPushButton("保存", self)
        self._save_button.setObjectName("primaryButton")
        self._save_button.setFixedWidth(100)
        self._save_button.clicked.connect(self._save)
        self._refresh_button = QPushButton("刷新模型", self)
        self._refresh_button.setObjectName("secondaryButton")
        self._refresh_button.setFixedWidth(100)
        self._refresh_button.clicked.connect(self._refresh_models)
        action_row.addWidget(self._test_button)
        action_row.addWidget(self._save_button)
        action_row.addWidget(self._refresh_button)
        action_row.addStretch()
        root.addLayout(action_row)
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
            ai_provider=str(self._provider.currentData()),
            ai_base_url=self._base_url.text().strip().rstrip("/"),
            ai_api_key=self._api_key.text().strip(),
            ai_model=self._model.currentText().strip(),
        )
        try:
            self._service.save(settings)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"保存设置失败：{error}")
            return
        self.settings_changed.emit(settings)
        ToastManager.success(self, "设置保存成功")

    def _apply_provider_defaults(self) -> None:
        """切换内置服务时填入官方地址和推荐模型，自定义服务保留可编辑入口。"""
        provider = self._provider.currentData()
        defaults = {
            "openai": ("https://api.openai.com/v1", "gpt-4.1-mini"),
            "openai-compatible": ("", ""),
            "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat"),
        }
        base_url, model = defaults[provider]
        self._base_url.setText(base_url)
        self._model.setEditText(model)
        self._connection_status.setText("● 地址已切换，尚未测试")

    def _test_connection(self) -> None:
        if self._task_thread:
            ToastManager.info(self, "模型连接任务正在执行，请稍候")
            return
        base_url = self._base_url.text()
        api_key = self._api_key.text()
        self._set_connection_busy("● 正在请求模型服务 /models…")
        self._start_background_task(
            lambda: self._ai_connection_service.test(base_url, api_key),
            self._on_connection_test_succeeded,
            self._on_connection_failed,
        )

    def _refresh_models(self) -> None:
        if self._task_thread:
            ToastManager.info(self, "模型连接任务正在执行，请稍候")
            return
        base_url = self._base_url.text()
        api_key = self._api_key.text()
        self._set_connection_busy("● 正在读取模型列表…")
        self._start_background_task(
            lambda: self._ai_connection_service.models(base_url, api_key),
            self._on_models_refreshed,
            self._on_connection_failed,
        )

    def _on_connection_test_succeeded(self, result: object) -> None:
        message = str(result)
        self._service.set_ai_connection_state(True)
        self.settings_changed.emit(self._service.settings)
        self._connection_status.setText(f"● 已连接：{message}")
        logging.info("AI 连接测试成功：%s", message)
        ToastManager.success(self, "AI 服务连接正常")

    def _on_models_refreshed(self, result: object) -> None:
        if not isinstance(result, list):
            self._on_connection_failed("模型列表返回格式无效")
            return
        models = [str(model) for model in result]
        current = self._model.currentText()
        self._model.clear()
        self._model.addItems(models)
        self._model.setEditText(current if current else (models[0] if models else ""))
        self._service.set_ai_connection_state(True)
        self.settings_changed.emit(self._service.settings)
        self._connection_status.setText(f"● 已连接：已加载 {len(models)} 个模型")
        logging.info("AI 模型列表刷新成功：数量=%s", len(models))
        ToastManager.success(self, f"已刷新 {len(models)} 个模型")

    def _on_connection_failed(self, reason: str) -> None:
        self._service.set_ai_connection_state(False)
        self.settings_changed.emit(self._service.settings)
        message = f"● 连接失败：{reason or '未知错误'}"
        self._connection_status.setText(message)
        logging.warning("AI 连接任务失败：%s", reason or "未知错误")
        ToastManager.error(self, f"AI 连接失败：{reason or '未知错误'}")

    def _set_connection_busy(self, message: str) -> None:
        self._connection_status.setText(message)
        self._test_button.setEnabled(False)
        self._refresh_button.setEnabled(False)
        self._save_button.setEnabled(False)
        logging.info("AI 连接任务：%s", message)

    def _start_background_task(self, action, on_success, on_failed) -> None:
        thread = QThread(self)
        worker = BackgroundTask(action)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_connection_task_finished)
        self._task_thread = thread
        self._task_worker = worker
        thread.start()

    def _on_connection_task_finished(self) -> None:
        self._task_thread = None
        self._task_worker = None
        self._test_button.setEnabled(True)
        self._refresh_button.setEnabled(True)
        self._save_button.setEnabled(True)

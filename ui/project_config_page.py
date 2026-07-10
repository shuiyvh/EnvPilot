"""项目配置环境变量化页面。"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from model.environment_variable import VariableScope
from model.project_config import (
    ConfigAnalysisResult,
    EnvVariableSuggestion,
    MaskedConfigBundle,
    ProjectConfigFile,
)
from service.environment_service import EnvironmentService
from service.errors import EnvironmentServiceError
from service.group_service import GroupService
from service.settings_service import SettingsService
from service.project_config_service import (
    OpenAIConfigAnalysisService,
    ConfigArtifactService,
    ProjectConfigScanService,
    SensitiveMaskService,
    default_project_prefix,
)
from ui.toast import ToastManager
from ui.background_task import BackgroundTask


class ProjectConfigPage(QWidget):
    """项目配置导入、脱敏、AI 分析和环境变量导入页面。"""

    variables_changed = Signal()

    AUTO_GROUP = "按 AI 建议分组"
    NEW_GROUP = "新建分组"

    def __init__(
        self,
        environment_service: EnvironmentService,
        group_service: GroupService,
        settings_service: SettingsService,
    ) -> None:
        super().__init__()
        self._environment_service = environment_service
        self._group_service = group_service
        self._settings_service = settings_service
        self._scan_service = ProjectConfigScanService()
        self._mask_service = SensitiveMaskService()
        self._analysis_service = OpenAIConfigAnalysisService()
        self._artifact_service = ConfigArtifactService()
        self._files: list[ProjectConfigFile] = []
        self._bundle: MaskedConfigBundle | None = None
        self._analysis: ConfigAnalysisResult | None = None
        self._suggestions: list[EnvVariableSuggestion] = []
        self._task_thread: QThread | None = None
        self._task_worker: BackgroundTask | None = None
        self._operation_logs: list[str] = []
        self._build_ui()
        self.refresh_groups()
        self.refresh_ai_status()

    def refresh_groups(self) -> None:
        current = self._group_combo.currentText() if hasattr(self, "_group_combo") else ""
        self._group_combo.clear()
        self._group_combo.addItem(self.AUTO_GROUP)
        for group in self._group_service.list_groups():
            self._group_combo.addItem(group.name)
        self._group_combo.addItem(self.NEW_GROUP)
        index = self._group_combo.findText(current)
        if index >= 0:
            self._group_combo.setCurrentIndex(index)

    def has_active_task(self) -> bool:
        """用于关闭窗口前判断是否仍有 AI 分析请求。"""
        return self._task_thread is not None

    def refresh_ai_status(self) -> None:
        """根据已保存配置刷新项目页右上角状态，不在此页暴露密钥和地址。"""
        settings = self._settings_service.settings
        provider_names = {
            "openai": "OpenAI",
            "openai-compatible": "OpenAI 自定义",
            "deepseek": "DeepSeek",
        }
        provider = provider_names.get(settings.ai_provider, "AI")
        if settings.ai_api_key and settings.ai_base_url and settings.ai_model:
            connection_state = self._settings_service.ai_connection_state
            if connection_state is True:
                self._ai_status.setText(f"● AI 配置：{provider} 已连接")
                self._ai_status.setProperty("connected", True)
            elif connection_state is False:
                self._ai_status.setText(f"● AI 配置：{provider} 连接失败")
                self._ai_status.setProperty("connected", False)
            else:
                self._ai_status.setText(f"● AI 配置：{provider} 待测试")
                self._ai_status.setProperty("connected", False)
            self._analysis_button.setEnabled(True)
        else:
            self._ai_status.setText("● AI 配置：未完成")
            self._ai_status.setProperty("connected", False)
            self._analysis_button.setEnabled(False)
        self._ai_status.style().unpolish(self._ai_status)
        self._ai_status.style().polish(self._ai_status)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 30, 40, 28)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(4)
        title = QLabel("项目配置", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("扫描项目配置，本地脱敏后生成可确认的环境变量建议", self)
        subtitle.setObjectName("subtitle")
        title_column.addWidget(title)
        title_column.addWidget(subtitle)
        self._ai_status = QLabel(self)
        self._ai_status.setObjectName("aiStatusBadge")
        header.addLayout(title_column)
        header.addStretch()
        header.addWidget(self._ai_status, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        project_card = QFrame(self)
        project_card.setObjectName("projectConfigCard")
        project_layout = QVBoxLayout(project_card)
        project_layout.setContentsMargins(18, 16, 18, 16)
        project_layout.setSpacing(12)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self._path_edit = QLineEdit(self)
        self._path_edit.setPlaceholderText("选择项目目录或单个配置文件")
        choose_button = QPushButton("选择…", self)
        choose_button.setObjectName("secondaryButton")
        choose_button.clicked.connect(self._choose_target)
        scan_button = QPushButton("扫描配置", self)
        scan_button.setObjectName("secondaryButton")
        scan_button.clicked.connect(self._scan)
        path_row.addWidget(self._path_edit, 1)
        path_row.addWidget(choose_button)
        path_row.addWidget(scan_button)
        project_row = QHBoxLayout()
        project_row.setSpacing(8)
        self._project_name_edit = QLineEdit(self)
        self._project_name_edit.setPlaceholderText("例如：Road Map")
        self._prefix_edit = QLineEdit(self)
        self._prefix_edit.setPlaceholderText("例如：ROAD_MAP")
        self._project_name_edit.textChanged.connect(self._sync_prefix)
        project_row.addWidget(QLabel("项目名称", self))
        project_row.addWidget(self._project_name_edit, 1)
        project_row.addWidget(QLabel("变量前缀", self))
        project_row.addWidget(self._prefix_edit, 1)
        project_layout.addLayout(path_row)
        project_layout.addLayout(project_row)
        root.addWidget(project_card)

        self._status = QLabel("选择项目目录并扫描配置文件后，即可开始分析", self)
        self._status.setObjectName("workspaceHint")
        log_button = QPushButton("查看运行日志", self)
        log_button.setObjectName("linkButton")
        log_button.clicked.connect(self._show_operation_logs)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.addWidget(self._status)
        status_row.addStretch()
        status_row.addWidget(log_button)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(16)

        source_panel = QFrame(splitter)
        source_panel.setObjectName("workspacePanel")
        source_panel.setMinimumWidth(360)
        source_layout = QVBoxLayout(source_panel)
        source_layout.setContentsMargins(16, 16, 16, 16)
        source_layout.setSpacing(12)
        source_layout.addLayout(self._panel_header("配置文件", "默认全选；悬停文件名可查看完整路径"))
        self._file_table = QTableWidget(0, 4, source_panel)
        self._file_table.setObjectName("configTable")
        self._file_table.setHorizontalHeaderLabels(["选择", "文件名", "敏感", "操作"])
        self._file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._file_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._file_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._file_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._file_table.verticalHeader().setVisible(False)
        self._file_table.verticalHeader().setDefaultSectionSize(38)
        self._file_table.setColumnWidth(0, 44)
        self._file_table.setColumnWidth(2, 44)
        self._file_table.setColumnWidth(3, 46)
        self._file_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._file_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        source_layout.addWidget(self._file_table, 1)

        source_actions = QHBoxLayout()
        source_actions.setSpacing(8)
        add_missing_button = QPushButton("标记遗漏敏感行", self)
        add_missing_button.setObjectName("secondaryButton")
        add_missing_button.clicked.connect(self._add_manual_finding)
        source_actions.addWidget(add_missing_button)
        source_actions.addStretch()
        source_layout.addLayout(source_actions)

        result_panel = QFrame(splitter)
        result_panel.setObjectName("workspacePanel")
        result_layout = QVBoxLayout(result_panel)
        result_layout.setContentsMargins(16, 16, 16, 16)
        result_layout.setSpacing(12)
        result_header = self._panel_header("解析建议", "扫描完成后默认展示全部建议")
        self._analysis_button = QPushButton("开始 AI 分析", result_panel)
        self._analysis_button.setObjectName("primaryButton")
        self._analysis_button.clicked.connect(self._analyze)
        result_header.addStretch()
        result_header.addWidget(self._analysis_button)
        result_layout.addLayout(result_header)

        self._result_table = QTableWidget(0, 7, result_panel)
        self._result_table.setObjectName("configTable")
        self._result_table.setHorizontalHeaderLabels(
            ["选择", "环境变量", "分组", "来源", "默认值", "敏感", "说明"]
        )
        result_header = self._result_table.horizontalHeader()
        result_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        result_header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self._result_table.verticalHeader().setVisible(False)
        self._result_table.verticalHeader().setDefaultSectionSize(38)
        self._result_table.setColumnWidth(0, 44)
        self._result_table.setColumnWidth(1, 185)
        self._result_table.setColumnWidth(2, 75)
        self._result_table.setColumnWidth(3, 100)
        self._result_table.setColumnWidth(4, 75)
        self._result_table.setColumnWidth(5, 48)
        self._result_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._result_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        result_layout.addWidget(self._result_table, 1)

        group_row = QHBoxLayout()
        group_row.setSpacing(8)
        self._group_combo = QComboBox(self)
        self._new_group_edit = QLineEdit(self)
        self._new_group_edit.setPlaceholderText("选择“新建分组”时填写")
        import_button = QPushButton("导入选中变量", self)
        import_button.setObjectName("secondaryButton")
        import_button.clicked.connect(self._import_selected)
        group_row.addWidget(QLabel("导入分组", self))
        group_row.addWidget(self._group_combo)
        group_row.addWidget(self._new_group_edit)
        group_row.addStretch()
        group_row.addWidget(import_button)
        artifact_row = QHBoxLayout()
        artifact_row.setSpacing(8)
        env_example_button = QPushButton("导出 .env.example", self)
        env_example_button.setObjectName("secondaryButton")
        env_example_button.clicked.connect(self._export_env_example)
        document_button = QPushButton("生成配置说明", self)
        document_button.setObjectName("secondaryButton")
        document_button.clicked.connect(self._export_document)
        rewrite_button = QPushButton("预览并改写配置", self)
        rewrite_button.setObjectName("secondaryButton")
        rewrite_button.clicked.connect(self._preview_and_rewrite)
        artifact_row.addWidget(env_example_button)
        artifact_row.addWidget(document_button)
        artifact_row.addStretch()
        artifact_row.addWidget(rewrite_button)
        result_layout.addLayout(group_row)
        result_layout.addLayout(artifact_row)

        splitter.addWidget(source_panel)
        splitter.addWidget(result_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 7)
        splitter.setSizes([330, 770])
        root.addLayout(status_row)
        root.addWidget(splitter, 1)

    @staticmethod
    def _panel_header(title: str, description: str) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(4)
        text = QVBoxLayout()
        text.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("panelTitle")
        description_label = QLabel(description)
        description_label.setObjectName("panelDescription")
        text.addWidget(title_label)
        text.addWidget(description_label)
        layout.addLayout(text)
        return layout

    def _choose_target(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "选择项目目录")
        if directory:
            self._path_edit.setText(directory)
            if not self._project_name_edit.text().strip():
                self._project_name_edit.setText(Path(directory).name)

    def _sync_prefix(self, text: str) -> None:
        if not self._prefix_edit.text().strip():
            self._prefix_edit.setText(default_project_prefix(text))

    def _scan(self) -> None:
        target_text = self._path_edit.text().strip()
        if not target_text:
            ToastManager.info(self, "扫描配置：请先选择项目目录或配置文件")
            return
        try:
            self._files = self._scan_service.scan(Path(target_text))
            self._bundle = self._mask_service.mask(self._files)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"扫描配置失败：{error}")
            return
        self._analysis = None
        self._suggestions = []
        self._render_files()
        self._render_results()
        self._status.setText(
            f"检测到 {len(self._files)} 个配置文件，已脱敏 {len(self._bundle.findings)} 项"
        )
        self._append_log(
            f"配置扫描完成：{len(self._files)} 个文件，脱敏 {len(self._bundle.findings)} 项"
        )
        ToastManager.success(
            self,
            f"配置扫描完成：检测到 {len(self._files)} 个文件，已脱敏 {len(self._bundle.findings)} 项",
        )

    def _render_files(self) -> None:
        self._file_table.setRowCount(0)
        for file in self._files:
            row = self._file_table.rowCount()
            self._file_table.insertRow(row)
            checked = QTableWidgetItem("")
            checked.setCheckState(Qt.CheckState.Checked)
            self._file_table.setItem(row, 0, checked)
            name_item = QTableWidgetItem(file.path.name)
            name_item.setData(Qt.ItemDataRole.UserRole, file.relative_path)
            name_item.setToolTip(str(file.path))
            self._file_table.setItem(row, 1, name_item)
            finding_count = sum(
                1 for finding in (self._bundle.findings if self._bundle else [])
                if finding.file == file.relative_path
            )
            risk_item = QTableWidgetItem(str(finding_count))
            risk_item.setToolTip("已在本机脱敏的敏感或风险项数量")
            self._file_table.setItem(row, 2, risk_item)
            preview_button = QPushButton("查看", self._file_table)
            preview_button.setObjectName("linkButton")
            preview_button.clicked.connect(
                lambda checked=False, path=file.relative_path: (
                    self._show_masked_preview(path)
                )
            )
            self._file_table.setCellWidget(row, 3, preview_button)

    def _render_results(self) -> None:
        self._result_table.setRowCount(0)
        for suggestion in self._suggestions:
            row = self._result_table.rowCount()
            self._result_table.insertRow(row)
            checked = QTableWidgetItem("")
            checked.setCheckState(Qt.CheckState.Checked)
            self._result_table.setItem(row, 0, checked)
            values = (
                suggestion.name,
                suggestion.group,
                f"{suggestion.source_file}:{suggestion.source_path}",
                suggestion.default_value or "无",
                "是" if suggestion.sensitive else "否",
                suggestion.description,
            )
            for column, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setToolTip(f"{suggestion.source_file}:{suggestion.source_path}")
                self._result_table.setItem(row, column, item)

    def _add_manual_finding(self) -> None:
        if not self._bundle or not self._files:
            ToastManager.info(self, "标记遗漏敏感行：请先扫描配置文件")
            return
        selected_files = [file.relative_path for file in self._files]
        current_file = selected_files[0]
        row = self._file_table.currentRow()
        if row >= 0 and self._file_table.item(row, 1):
            current_file = str(
                self._file_table.item(row, 1).data(Qt.ItemDataRole.UserRole)
            )
        relative_path, accepted = QInputDialog.getItem(
            self,
            "标记遗漏敏感行",
            "选择配置文件",
            selected_files,
            selected_files.index(current_file),
            False,
        )
        if not accepted:
            return
        line_number, accepted = QInputDialog.getInt(
            self,
            "标记遗漏敏感行",
            "行号",
            1,
            1,
            100000,
        )
        if not accepted:
            return
        try:
            self._mask_service.add_manual_line(self._bundle, relative_path, line_number)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"标记遗漏敏感行失败：{error}")
            return
        self._render_files()
        ToastManager.success(self, f"已标记遗漏敏感行：{relative_path}:{line_number}")

    def _show_masked_preview(self, relative_path: str) -> None:
        if not self._bundle:
            ToastManager.info(self, "脱敏预览：请先扫描配置文件")
            return
        content = self._bundle.masked_contents.get(relative_path)
        if content is None:
            ToastManager.error(self, f"脱敏预览失败：未找到配置文件 {relative_path}")
            return
        finding_count = sum(
            1
            for finding in self._bundle.findings
            if finding.file == relative_path
        )
        dialog = QDialog(self)
        dialog.setWindowTitle(f"脱敏预览 - {Path(relative_path).name}")
        dialog.resize(900, 640)
        layout = QVBoxLayout(dialog)
        summary = QLabel(
            f"{relative_path}：已脱敏 {finding_count} 项。"
            "勾选该文件进行分析时，仅以下内容会发送给 AI。",
            dialog,
        )
        preview = QTextEdit(dialog)
        preview.setReadOnly(True)
        preview.setPlainText(content)
        close_button = QPushButton("确认关闭", dialog)
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(summary)
        layout.addWidget(preview, 1)
        layout.addWidget(close_button)
        dialog.exec()

    def _analyze(self) -> None:
        if not self._bundle:
            ToastManager.info(self, "AI 生成：请先扫描并确认脱敏预览")
            return
        selected_files = self._selected_files()
        if not selected_files:
            ToastManager.info(self, "AI 生成：请至少勾选一个配置文件")
            return
        project_name = self._project_name_edit.text().strip()
        project_prefix = self._prefix_edit.text().strip()
        if not project_name or not project_prefix:
            ToastManager.info(self, "AI 生成：请填写项目名称和变量前缀")
            return
        if self._task_thread:
            ToastManager.info(self, "AI 分析正在进行，请等待当前任务完成")
            return
        settings = self._settings_service.settings
        self._analysis = None
        self._suggestions = []
        self._render_results()
        self._analysis_button.setEnabled(False)
        self._analysis_button.setText("分析中…")
        self._append_log(
            f"开始 AI 分析：{settings.ai_provider} / {settings.ai_model}，"
            f"已选 {len(selected_files)} 个文件"
        )
        self._append_log("脱敏内容已准备完成，正在请求模型服务…")
        bundle = self._bundle
        self._start_background_task(
            lambda: self._analysis_service.analyze(
                settings.ai_api_key,
                settings.ai_model,
                project_name,
                project_prefix,
                bundle,
                selected_files,
                settings.ai_base_url,
                settings.ai_provider,
            ),
            self._on_analysis_succeeded,
            self._on_analysis_failed,
        )

    def _on_analysis_succeeded(self, result: object) -> None:
        if not isinstance(result, ConfigAnalysisResult):
            self._on_analysis_failed("模型分析返回了无效结果")
            return
        self._analysis = result
        self._suggestions = result.variables
        self._render_results()
        if not self._suggestions:
            message = "AI 分析完成，但未发现适合环境变量化的配置项"
            self._append_log(message)
            ToastManager.info(self, message)
            return
        message = (
            f"AI 分析完成：生成 {len(self._suggestions)} 个建议，"
            f"发现 {len(result.risk_items)} 个风险项"
        )
        self._append_log(message)
        ToastManager.success(self, message)

    def _on_analysis_failed(self, reason: str) -> None:
        message = f"AI 分析失败：{reason or '未知错误'}"
        self._append_log(message)
        ToastManager.error(self, message)

    def _start_background_task(self, action, on_success, on_failed) -> None:
        """在线程中执行网络调用，保证界面可继续响应并保留生命周期引用。"""
        thread = QThread(self)
        worker = BackgroundTask(action)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_background_task_finished)
        self._task_thread = thread
        self._task_worker = worker
        thread.start()

    def _on_background_task_finished(self) -> None:
        self._task_thread = None
        self._task_worker = None
        self._analysis_button.setText("开始 AI 分析")
        self.refresh_ai_status()

    def _append_log(self, message: str) -> None:
        entry = f"{datetime.now():%H:%M:%S}  {message}"
        self._operation_logs.append(entry)
        self._status.setText(message)
        logging.info("项目配置：%s", message)

    def _show_operation_logs(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("项目配置运行日志")
        dialog.resize(760, 420)
        layout = QVBoxLayout(dialog)
        content = QPlainTextEdit(dialog)
        content.setReadOnly(True)
        content.setPlainText("\n".join(self._operation_logs) or "暂无运行日志")
        close_button = QPushButton("关闭", dialog)
        close_button.setObjectName("secondaryButton")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(content, 1)
        layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def _selected_files(self) -> list[str]:
        selected: list[str] = []
        for row in range(self._file_table.rowCount()):
            item = self._file_table.item(row, 0)
            path_item = self._file_table.item(row, 1)
            if item and path_item and item.checkState() == Qt.CheckState.Checked:
                selected.append(str(path_item.data(Qt.ItemDataRole.UserRole)))
        return selected

    def _selected_suggestions(self) -> list[EnvVariableSuggestion]:
        selected: list[EnvVariableSuggestion] = []
        for row, suggestion in enumerate(self._suggestions):
            item = self._result_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                selected.append(suggestion)
        return selected

    def _import_selected(self) -> None:
        selected = self._selected_suggestions()
        if not selected:
            ToastManager.info(self, "导入环境变量：请先勾选需要导入的变量")
            return
        try:
            created, reused = self._create_or_assign_variables(selected)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"导入环境变量失败：{error}")
            return
        self.variables_changed.emit()
        ToastManager.success(
            self,
            f"导入环境变量完成：新建 {created} 个，复用 {reused} 个",
        )

    def _export_env_example(self) -> None:
        selected = self._selected_suggestions()
        if not selected:
            ToastManager.info(self, "导出 .env.example：请先生成并勾选环境变量")
            return
        target, _ = QFileDialog.getSaveFileName(
            self, "保存 .env.example", ".env.example", "环境变量示例 (*.example);;所有文件 (*)"
        )
        if not target:
            return
        try:
            self._artifact_service.export_env_example(Path(target), selected)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"导出 .env.example 失败：{error}")
            return
        ToastManager.success(self, "已导出 .env.example，敏感值未写入文件")

    def _export_document(self) -> None:
        selected = self._selected_suggestions()
        if not selected:
            ToastManager.info(self, "生成配置说明：请先生成并勾选环境变量")
            return
        target, _ = QFileDialog.getSaveFileName(
            self, "保存配置说明", "环境变量配置说明.md", "Markdown 文件 (*.md)"
        )
        if not target:
            return
        try:
            self._artifact_service.export_markdown(
                Path(target), self._project_name_edit.text().strip(), selected
            )
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"生成配置说明失败：{error}")
            return
        ToastManager.success(self, "已生成环境变量配置说明")

    def _preview_and_rewrite(self) -> None:
        selected = self._selected_suggestions()
        if not selected:
            ToastManager.info(self, "改写配置：请先生成并勾选环境变量")
            return
        changes, diff = self._artifact_service.build_rewrite_preview(selected, self._files)
        if not changes:
            ToastManager.warning(self, "未生成可安全改写的内容：请检查 AI 返回的来源文件和配置路径")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("配置改写预览")
        dialog.resize(900, 640)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("确认后将先备份原文件，再写入以下改动。无法唯一定位的配置不会改写。", dialog))
        preview = QTextEdit(dialog)
        preview.setReadOnly(True)
        preview.setPlainText(diff)
        apply_button = QPushButton("确认备份并改写", dialog)
        apply_button.setObjectName("primaryButton")
        apply_button.clicked.connect(dialog.accept)
        layout.addWidget(preview, 1)
        layout.addWidget(apply_button)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            backups = self._artifact_service.apply_rewrite(changes)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"改写配置失败：{error}")
            return
        ToastManager.success(self, f"已改写 {len(changes)} 个配置文件，并创建 {len(backups)} 个备份")

    def _create_or_assign_variables(
        self,
        selected: list[EnvVariableSuggestion],
    ) -> tuple[int, int]:
        created = 0
        reused = 0
        existing = {
            variable.name.casefold(): variable
            for variable in self._environment_service.list_variables()
        }
        for suggestion in selected:
            group_name = self._resolve_group_name(suggestion)
            if suggestion.name.casefold() in existing:
                reused += 1
            else:
                self._environment_service.create_variable(
                    suggestion.name,
                    suggestion.value,
                    VariableScope.USER,
                )
                created += 1
            self._ensure_group(group_name)
            self._group_service.assign(group_name, suggestion.name)
        return created, reused

    def _resolve_group_name(self, suggestion: EnvVariableSuggestion) -> str:
        selected = self._group_combo.currentText()
        if selected == self.AUTO_GROUP:
            return suggestion.group
        if selected == self.NEW_GROUP:
            group_name = self._new_group_edit.text().strip()
            if not group_name:
                raise EnvironmentServiceError("请选择旧分组或填写新分组名称")
            return group_name
        return selected

    def _ensure_group(self, group_name: str) -> None:
        if any(
            group.name.casefold() == group_name.casefold()
            for group in self._group_service.list_groups()
        ):
            return
        self._group_service.create_group(group_name)
        self.refresh_groups()

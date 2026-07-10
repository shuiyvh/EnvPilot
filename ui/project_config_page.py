"""项目配置环境变量化页面。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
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
from service.project_config_service import (
    OpenAIConfigAnalysisService,
    ProjectConfigScanService,
    SensitiveMaskService,
    default_openai_api_key,
    default_project_prefix,
)
from ui.toast import ToastManager


class ProjectConfigPage(QWidget):
    """项目配置导入、脱敏、AI 分析和环境变量导入页面。"""

    variables_changed = Signal()

    AUTO_GROUP = "按 AI 建议分组"
    NEW_GROUP = "新建分组"

    def __init__(
        self,
        environment_service: EnvironmentService,
        group_service: GroupService,
    ) -> None:
        super().__init__()
        self._environment_service = environment_service
        self._group_service = group_service
        self._scan_service = ProjectConfigScanService()
        self._mask_service = SensitiveMaskService()
        self._analysis_service = OpenAIConfigAnalysisService()
        self._files: list[ProjectConfigFile] = []
        self._bundle: MaskedConfigBundle | None = None
        self._analysis: ConfigAnalysisResult | None = None
        self._suggestions: list[EnvVariableSuggestion] = []
        self._build_ui()
        self.refresh_groups()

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

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(14)

        title = QLabel("项目配置", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("本地脱敏后调用 AI 生成环境变量建议", self)
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        path_row = QHBoxLayout()
        self._path_edit = QLineEdit(self)
        self._path_edit.setPlaceholderText("选择项目目录或单个配置文件")
        choose_button = QPushButton("选择…", self)
        choose_button.clicked.connect(self._choose_target)
        scan_button = QPushButton("扫描配置", self)
        scan_button.setObjectName("secondaryButton")
        scan_button.clicked.connect(self._scan)
        path_row.addWidget(self._path_edit, 1)
        path_row.addWidget(choose_button)
        path_row.addWidget(scan_button)
        form.addRow("项目路径", path_row)

        project_row = QHBoxLayout()
        self._project_name_edit = QLineEdit(self)
        self._project_name_edit.setPlaceholderText("例如：Road Map")
        self._prefix_edit = QLineEdit(self)
        self._prefix_edit.setPlaceholderText("例如：ROAD_MAP")
        self._project_name_edit.textChanged.connect(self._sync_prefix)
        project_row.addWidget(self._project_name_edit)
        project_row.addWidget(self._prefix_edit)
        form.addRow("项目名称 / 前缀", project_row)

        api_row = QHBoxLayout()
        self._api_key_edit = QLineEdit(self)
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setText(default_openai_api_key())
        self._api_key_edit.setPlaceholderText("OPENAI_API_KEY 或临时输入 API Key")
        self._model_edit = QLineEdit("gpt-4.1-mini", self)
        api_row.addWidget(self._api_key_edit, 1)
        api_row.addWidget(self._model_edit)
        form.addRow("OpenAI / 模型", api_row)
        root.addLayout(form)

        self._status = QLabel("请选择项目目录后扫描配置文件", self)
        self._status.setObjectName("subtitle")
        root.addWidget(self._status)

        self._file_table = QTableWidget(0, 3, self)
        self._file_table.setHorizontalHeaderLabels(["选择", "配置文件", "大小"])
        self._file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._file_table.setColumnWidth(0, 64)
        self._file_table.setColumnWidth(2, 90)
        root.addWidget(self._file_table, 1)

        action_row = QHBoxLayout()
        add_missing_button = QPushButton("标记遗漏敏感行", self)
        add_missing_button.clicked.connect(self._add_manual_finding)
        analyze_button = QPushButton("AI 生成", self)
        analyze_button.setObjectName("primaryButton")
        analyze_button.clicked.connect(self._analyze)
        action_row.addWidget(add_missing_button)
        action_row.addStretch()
        action_row.addWidget(analyze_button)
        root.addLayout(action_row)

        self._finding_table = QTableWidget(0, 4, self)
        self._finding_table.setHorizontalHeaderLabels(["文件", "行号", "原因", "占位符"])
        self._finding_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._finding_table.setColumnWidth(1, 64)
        self._finding_table.setColumnWidth(2, 170)
        self._finding_table.setColumnWidth(3, 190)
        root.addWidget(self._finding_table, 1)

        group_row = QHBoxLayout()
        self._group_combo = QComboBox(self)
        self._new_group_edit = QLineEdit(self)
        self._new_group_edit.setPlaceholderText("选择“新建分组”时填写")
        import_button = QPushButton("导入选中环境变量", self)
        import_button.setObjectName("secondaryButton")
        import_button.clicked.connect(self._import_selected)
        group_row.addWidget(QLabel("导入分组", self))
        group_row.addWidget(self._group_combo)
        group_row.addWidget(self._new_group_edit)
        group_row.addStretch()
        group_row.addWidget(import_button)
        root.addLayout(group_row)

        self._result_table = QTableWidget(0, 7, self)
        self._result_table.setHorizontalHeaderLabels(
            ["选择", "环境变量", "分组", "来源", "默认值", "敏感", "说明"]
        )
        self._result_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._result_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self._result_table.setColumnWidth(0, 64)
        self._result_table.setColumnWidth(2, 130)
        self._result_table.setColumnWidth(3, 160)
        self._result_table.setColumnWidth(4, 120)
        self._result_table.setColumnWidth(5, 64)
        root.addWidget(self._result_table, 2)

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
        self._render_findings()
        self._render_results()
        self._status.setText(
            f"检测到 {len(self._files)} 个配置文件，已脱敏 {len(self._bundle.findings)} 项"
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
            self._file_table.setItem(row, 1, QTableWidgetItem(file.relative_path))
            self._file_table.setItem(row, 2, QTableWidgetItem(str(len(file.content))))

    def _render_findings(self) -> None:
        self._finding_table.setRowCount(0)
        if not self._bundle:
            return
        for finding in self._bundle.findings:
            row = self._finding_table.rowCount()
            self._finding_table.insertRow(row)
            for column, value in enumerate(
                (finding.file, str(finding.line), finding.reason, finding.placeholder)
            ):
                self._finding_table.setItem(row, column, QTableWidgetItem(value))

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
                self._result_table.setItem(row, column, QTableWidgetItem(value))

    def _add_manual_finding(self) -> None:
        if not self._bundle or not self._files:
            ToastManager.info(self, "标记遗漏敏感行：请先扫描配置文件")
            return
        selected_files = [file.relative_path for file in self._files]
        current_file = selected_files[0]
        row = self._file_table.currentRow()
        if row >= 0 and self._file_table.item(row, 1):
            current_file = self._file_table.item(row, 1).text()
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
        self._render_findings()
        ToastManager.success(self, f"已标记遗漏敏感行：{relative_path}:{line_number}")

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
        self._status.setText("正在调用 AI 生成环境变量建议…")
        QApplication.processEvents()
        try:
            self._analysis = self._analysis_service.analyze(
                self._api_key_edit.text(),
                self._model_edit.text(),
                project_name,
                project_prefix,
                self._bundle,
                selected_files,
            )
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"AI 生成失败：{error}")
            self._status.setText("AI 生成失败，请检查 API Key、模型和网络状态")
            return
        self._suggestions = self._analysis.variables
        self._render_results()
        self._status.setText(
            f"AI 生成完成：{len(self._suggestions)} 个环境变量建议，"
            f"{len(self._analysis.risk_items)} 个风险项"
        )
        ToastManager.success(self, f"AI 生成完成：{len(self._suggestions)} 个环境变量建议")

    def _selected_files(self) -> list[str]:
        selected: list[str] = []
        for row in range(self._file_table.rowCount()):
            item = self._file_table.item(row, 0)
            path_item = self._file_table.item(row, 1)
            if item and path_item and item.checkState() == Qt.CheckState.Checked:
                selected.append(path_item.text())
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

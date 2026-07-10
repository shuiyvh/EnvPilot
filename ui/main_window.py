"""EnvPilot 主窗口。"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from model.environment_variable import EnvironmentVariable
from service.errors import EnvironmentServiceError
from service.environment_service import EnvironmentService
from service.group_service import GroupService
from service.registry_service import RegistryService
from service.settings_service import SettingsService
from service.transfer_service import TransferService
from ui.group_page import GroupPage
from ui.message_box import AppMessageBox, apply_message_box_style
from ui.overview_page import OverviewPage
from ui.project_config_page import ProjectConfigPage
from ui.settings_page import SettingsPage
from ui.test_page import TestPage
from ui.toast import ToastManager
from ui.variable_dialog import VariableDialog
from ui.variable_page import VariablePage
from utils.app_paths import AppPaths


class MainWindow(QMainWindow):
    """承载全局导航和各功能页面。"""

    def __init__(self, paths: AppPaths) -> None:
        super().__init__()
        self._paths = paths
        self._environment_service = EnvironmentService()
        self._group_service = GroupService(paths.config_dir)
        self._settings_service = SettingsService(paths.config_dir)
        self._transfer_service = TransferService(self._environment_service)
        self._recent_actions: list[str] = []
        self._toast_manager: ToastManager | None = None
        self.setWindowTitle("EnvPilot")
        self.setWindowIcon(QIcon(str(paths.resource("envpilot.ico"))))
        self.resize(1200, 800)
        self.setMinimumSize(960, 640)
        self._build_ui()
        QTimer.singleShot(0, self._variable_page_refresh)
        startup_warnings = [
            warning
            for warning in (
                self._group_service.last_warning,
                self._settings_service.last_warning,
            )
            if warning
        ]
        if startup_warnings:
            QTimer.singleShot(
                0,
                lambda: AppMessageBox.warning(
                    self,
                    "配置已恢复",
                    "\n".join(startup_warnings),
                ),
            )

    def _build_ui(self) -> None:
        container = QWidget(self)
        root = QHBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._variable_page = VariablePage(self._environment_service)
        self._variable_page.create_requested.connect(self._create_variable)
        self._variable_page.create_group_requested.connect(self._create_group)
        self._variable_page.import_requested.connect(self._import_variables)
        self._variable_page.export_requested.connect(self._export_variables)
        self._variable_page.edit_requested.connect(self._edit_variable)
        self._variable_page.copy_requested.connect(self._copy_variable)
        self._variable_page.copy_yaml_requested.connect(self._copy_yaml_reference)
        self._variable_page.delete_requested.connect(self._delete_variable)
        self._group_page = GroupPage(self._group_service)
        self._group_page.groups_changed.connect(self._reload_groups)
        self._project_config_page = ProjectConfigPage(
            self._environment_service,
            self._group_service,
            self._settings_service,
        )
        self._project_config_page.variables_changed.connect(self._variable_page_refresh)
        self._overview_page = OverviewPage()
        self._settings_page = SettingsPage(self._settings_service)
        self._settings_page.settings_changed.connect(
            lambda settings: self._project_config_page.refresh_ai_status()
        )
        self._test_page = TestPage()

        sidebar = QFrame(container)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(240)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 24, 12, 18)
        sidebar_layout.setSpacing(4)

        brand = QLabel("  EnvPilot", sidebar)
        brand.setObjectName("brand")
        sidebar_layout.addWidget(brand)
        sidebar_layout.addSpacing(20)

        self._navigation_group = QButtonGroup(self)
        self._navigation_group.setExclusive(True)
        for name in ("概览", "变量管理", "项目配置", "分组管理", "设置", "测试"):
            button = self._navigation_button(name, sidebar)
            sidebar_layout.addWidget(button)
            self._navigation_group.addButton(button)
            if name == "变量管理":
                button.setChecked(True)
            button.clicked.connect(
                lambda checked=False, page=name: self._show_navigation_page(page)
            )

        divider = QFrame(sidebar)
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setObjectName("divider")
        sidebar_layout.addSpacing(12)
        sidebar_layout.addWidget(divider)
        sidebar_layout.addSpacing(8)
        group_label = QLabel("分组", sidebar)
        group_label.setObjectName("sectionLabel")
        sidebar_layout.addWidget(group_label)

        self._group_button_group = QButtonGroup(self)
        self._group_button_group.setExclusive(True)
        self._group_container = QWidget(sidebar)
        self._group_layout = QVBoxLayout(self._group_container)
        self._group_layout.setContentsMargins(0, 0, 0, 0)
        self._group_layout.setSpacing(4)
        sidebar_layout.addWidget(self._group_container)
        self._reload_group_buttons()
        sidebar_layout.addStretch()

        refresh_button = QPushButton("↻  刷新环境变量", sidebar)
        refresh_button.setObjectName("refreshButton")
        refresh_button.clicked.connect(
            lambda: self._variable_page_refresh(show_toast=True)
        )
        sidebar_layout.addWidget(refresh_button)
        version = QLabel("  v0.1.0", sidebar)
        version.setObjectName("versionLabel")
        sidebar_layout.addWidget(version)

        self._stack = QStackedWidget(container)
        self._placeholder_page = self._create_placeholder_page(
            "功能建设中",
            "当前页面将在后续清单阶段实现。",
        )
        self._stack.addWidget(self._overview_page)
        self._stack.addWidget(self._variable_page)
        self._stack.addWidget(self._project_config_page)
        self._stack.addWidget(self._group_page)
        self._stack.addWidget(self._settings_page)
        self._stack.addWidget(self._test_page)
        self._stack.addWidget(self._placeholder_page)
        root.addWidget(sidebar)
        root.addWidget(self._stack, 1)

        self.setCentralWidget(container)
        self._toast_manager = ToastManager(container)
        self._apply_style()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._toast_manager:
            self._toast_manager.relayout()

    def closeEvent(self, event) -> None:
        """网络任务执行期间阻止直接销毁线程，避免退出时崩溃。"""
        if (
            self._project_config_page.has_active_task()
            or self._settings_page.has_active_task()
        ):
            AppMessageBox.warning(
                self,
                "任务仍在执行",
                "AI 请求尚未结束，请等待当前任务完成后再关闭 EnvPilot。",
            )
            event.ignore()
            return
        super().closeEvent(event)

    def _navigation_button(
        self,
        text: str,
        parent: QWidget,
        group: bool = False,
    ) -> QPushButton:
        button = QPushButton(text, parent)
        button.setCheckable(True)
        button.setObjectName("groupButton" if group else "navigationButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _show_navigation_page(self, page_name: str) -> None:
        if page_name == "概览":
            self._overview_page.update_summary(
                len(self._variable_page.variables),
                len(self._group_service.list_groups()),
                self._recent_actions,
            )
            self._stack.setCurrentWidget(self._overview_page)
            return
        if page_name == "变量管理":
            self._stack.setCurrentWidget(self._variable_page)
            self._variable_page.select_group("")
            self._group_button_group.setExclusive(False)
            for button in self._group_button_group.buttons():
                button.setChecked(False)
            self._group_button_group.setExclusive(True)
            return
        if page_name == "项目配置":
            self._project_config_page.refresh_groups()
            self._project_config_page.refresh_ai_status()
            self._stack.setCurrentWidget(self._project_config_page)
            return
        if page_name == "分组管理":
            self._group_page.set_available_variables(
                self._variable_page.variable_names
            )
            self._group_page.refresh()
            self._stack.setCurrentWidget(self._group_page)
            return
        if page_name == "设置":
            self._settings_page.load()
            self._stack.setCurrentWidget(self._settings_page)
            return
        if page_name == "测试":
            self._test_page.set_environment_result(
                len(self._variable_page.variables)
            )
            self._test_page.refresh()
            self._stack.setCurrentWidget(self._test_page)
            return

        self._placeholder_page.findChild(QLabel, "placeholderTitle").setText(
            page_name
        )
        self._placeholder_page.findChild(QLabel, "placeholderText").setText(
            "该页面将在对应任务阶段实现，当前不提供无效操作。"
        )
        self._stack.setCurrentWidget(self._placeholder_page)

    def _select_group(self, group_name: str) -> None:
        for button in self._navigation_group.buttons():
            if button.text() == "变量管理":
                button.setChecked(True)
                break
        self._stack.setCurrentWidget(self._variable_page)
        self._variable_page.select_group(group_name)

    def _variable_page_refresh(self, show_toast: bool = False) -> None:
        self._stack.setCurrentWidget(self._variable_page)
        refreshed = self._variable_page.refresh()
        self._group_service.prune_missing(
            set(self._variable_page.variable_names)
        )
        self._reload_groups()
        if show_toast and refreshed:
            ToastManager.success(
                self,
                f"系统环境变量刷新完成，共读取 {len(self._variable_page.variables)} 项",
            )

    def _reload_groups(self) -> None:
        groups = self._group_service.list_groups()
        self._variable_page.set_group_members(
            {group.name: group.variable_names for group in groups}
        )
        self._group_page.set_available_variables(
            self._variable_page.variable_names
        )
        self._project_config_page.refresh_groups()
        self._reload_group_buttons()

    def _reload_group_buttons(self) -> None:
        while self._group_layout.count():
            item = self._group_layout.takeAt(0)
            widget = item.widget()
            if widget:
                self._group_button_group.removeButton(widget)
                widget.deleteLater()
        for group in self._group_service.list_groups():
            button = self._navigation_button(
                group.name,
                self._group_container,
                group=True,
            )
            self._group_layout.addWidget(button)
            self._group_button_group.addButton(button)
            button.clicked.connect(
                lambda checked=False, name=group.name: self._select_group(name)
            )

    def _create_group(self) -> None:
        name, accepted = QInputDialog.getText(self, "新建分组", "分组名称")
        if not accepted:
            return
        try:
            self._group_service.create_group(name)
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"新建分组失败：{error}")
            return
        self._reload_groups()
        self._select_group(name.strip())
        ToastManager.success(self, f"已新建分组：{name.strip()}")

    def _export_variables(self) -> None:
        variables = self._variable_page.variables
        if not variables:
            ToastManager.info(self, "导出环境变量：当前没有可导出的变量")
            return
        sensitive_count = sum(variable.sensitive for variable in variables)
        if sensitive_count:
            answer = AppMessageBox.warning(
                self,
                "导出包含敏感变量",
                f"导出内容包含 {sensitive_count} 个可能的密钥、令牌或密码，"
                "文件会保存原始值。请妥善保管，是否继续？",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        configured_directory = (
            self._settings_service.settings.default_export_directory
        )
        export_directory = (
            Path(configured_directory)
            if configured_directory
            else self._paths.export_dir
        )
        default_path = str(export_directory / "envpilot-variables.json")
        selected_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出环境变量",
            default_path,
            "JSON 文件 (*.json)",
        )
        if not selected_path:
            return
        try:
            target_path = Path(selected_path)
            if target_path.suffix.casefold() != ".json":
                target_path = target_path.with_suffix(".json")
            self._transfer_service.export_variables(
                target_path,
                variables,
            )
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"导出失败：{error}")
            return
        logging.info("导出环境变量成功：数量=%s", len(variables))
        self._recent_actions.append(f"导出 {len(variables)} 个环境变量")
        ToastManager.success(self, f"已导出环境变量：{len(variables)} 项")

    def _import_variables(self) -> None:
        selected_path, _ = QFileDialog.getOpenFileName(
            self,
            "导入环境变量",
            str(self._paths.export_dir),
            "JSON 文件 (*.json)",
        )
        if not selected_path:
            return
        try:
            imported = self._transfer_service.parse_import(
                Path(selected_path)
            )
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"导入文件无效：{error}")
            return
        if not imported:
            ToastManager.info(self, "导入环境变量：文件中没有变量")
            return
        if any(
            variable.scope.value == "SYSTEM" for variable in imported
        ) and not RegistryService.is_administrator():
            ToastManager.error(
                self,
                "导入失败：导入文件包含系统变量，请以管理员身份重新运行 EnvPilot",
            )
            return

        conflicts = self._transfer_service.find_conflicts(
            imported,
            self._variable_page.variables,
        )
        overwrite = False
        if conflicts:
            conflict_names = "、".join(
                variable.name for variable in conflicts[:8]
            )
            if len(conflicts) > 8:
                conflict_names += f" 等 {len(conflicts)} 项"
            message_box = QMessageBox(self)
            apply_message_box_style(message_box)
            message_box.setWindowTitle("发现同名变量")
            message_box.setIcon(QMessageBox.Icon.Warning)
            message_box.setText(
                f"发现 {len(conflicts)} 个同作用域同名变量：{conflict_names}"
            )
            message_box.setInformativeText("请选择覆盖现有变量、跳过冲突项或取消。")
            overwrite_button = message_box.addButton(
                "覆盖",
                QMessageBox.ButtonRole.AcceptRole,
            )
            skip_button = message_box.addButton(
                "跳过",
                QMessageBox.ButtonRole.DestructiveRole,
            )
            message_box.addButton(
                "取消",
                QMessageBox.ButtonRole.RejectRole,
            )
            message_box.exec()
            clicked = message_box.clickedButton()
            if clicked is overwrite_button:
                overwrite = True
            elif clicked is skip_button:
                overwrite = False
            else:
                return

        result = self._transfer_service.import_variables(
            imported,
            self._variable_page.variables,
            overwrite,
        )
        self._variable_page_refresh()
        failure_text = ""
        if result.failures:
            failure_text = "\n\n失败项：\n" + "\n".join(result.failures[:10])
        import_message = (
            f"导入环境变量完成：成功 {result.succeeded} 项，"
            f"跳过 {result.skipped} 项，失败 {len(result.failures)} 项"
        )
        if result.failures:
            ToastManager.warning(self, f"{import_message}{failure_text}")
        else:
            ToastManager.success(self, import_message)
        logging.info(
            "导入环境变量完成：成功=%s，跳过=%s，失败=%s",
            result.succeeded,
            result.skipped,
            len(result.failures),
        )
        self._recent_actions.append(
            f"导入完成：成功 {result.succeeded}，跳过 {result.skipped}，"
            f"失败 {len(result.failures)}"
        )

    def _create_variable(self) -> None:
        dialog = VariableDialog(self)
        dialog.save_requested.connect(lambda: self._save_variable(dialog))
        dialog.exec()

    def _edit_variable(self, variable: EnvironmentVariable) -> None:
        dialog = VariableDialog(self, variable)
        dialog.save_requested.connect(
            lambda: self._save_variable(dialog, variable)
        )
        dialog.exec()

    def _save_variable(
        self,
        dialog: VariableDialog,
        original: EnvironmentVariable | None = None,
    ) -> None:
        """执行保存编排，关键变量修改前额外确认。"""
        name = dialog.variable_name.strip()
        if name.casefold() == "path":
            answer = AppMessageBox.warning(
                self,
                "确认修改 PATH",
                "PATH 是关键系统变量，错误修改可能导致程序无法启动。"
                "请确认已核对完整变量值。",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Save:
                return

        dialog.set_saving(True)
        QApplication.processEvents()
        try:
            if original:
                saved = self._environment_service.update_variable(
                    original,
                    dialog.variable_name,
                    dialog.variable_value,
                    dialog.variable_scope,
                )
                action = "修改"
            else:
                saved = self._environment_service.create_variable(
                    dialog.variable_name,
                    dialog.variable_value,
                    dialog.variable_scope,
                )
                action = "新增"
        except EnvironmentServiceError as error:
            logging.warning(
                "保存环境变量失败：动作=%s，变量=%s，原因=%s",
                "修改" if original else "新增",
                name or "<空名称>",
                error,
            )
            ToastManager.error(self, f"保存失败：{name or '未命名变量'}，{error}")
            dialog.show_error(str(error))
            return

        dialog.accept()
        logging.info(
            "%s环境变量成功：变量=%s，作用域=%s",
            action,
            saved.name,
            saved.scope.display_name,
        )
        self._recent_actions.append(
            f"{action} {saved.scope.display_name}：{saved.name}"
        )
        if original and original.name.casefold() != saved.name.casefold():
            original_group = self._group_service.group_for(original.name)
            if original_group:
                self._group_service.assign(original_group, saved.name)
        self._variable_page_refresh()
        ToastManager.success(self, f"环境变量保存成功：{saved.name}")

    def _copy_variable(self, variable: EnvironmentVariable) -> None:
        if (
            variable.sensitive
            and not self._settings_service.settings.allow_sensitive_copy
        ):
            answer = AppMessageBox.warning(
                self,
                "复制敏感变量",
                "该变量可能包含密钥、令牌或密码。复制后内容会进入系统剪贴板，"
                "其他应用可能读取。是否继续？",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        QApplication.clipboard().setText(variable.value)
        logging.info(
            "复制环境变量成功：变量=%s，作用域=%s",
            variable.name,
            variable.scope.display_name,
        )
        self._recent_actions.append(f"复制变量：{variable.name}")
        ToastManager.success(self, f"已复制环境变量值：{variable.name}")

    def _copy_yaml_reference(self, variable: EnvironmentVariable) -> None:
        QApplication.clipboard().setText(f"${{{variable.name}}}")
        logging.info(
            "复制 YML 环境变量引用成功：变量=%s，作用域=%s",
            variable.name,
            variable.scope.display_name,
        )
        self._recent_actions.append(f"复制 YML 引用：{variable.name}")
        ToastManager.success(self, f"已复制 YML 环境变量引用：{variable.name}")

    def _delete_variable(self, variable: EnvironmentVariable) -> None:
        answer = AppMessageBox.warning(
            self,
            "确认删除环境变量",
            f"确定删除“{variable.name}”吗？此操作会立即修改 Windows 注册表。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._environment_service.delete_variable(variable)
        except EnvironmentServiceError as error:
            logging.warning(
                "删除环境变量失败：变量=%s，作用域=%s，原因=%s",
                variable.name,
                variable.scope.display_name,
                error,
            )
            ToastManager.error(self, f"删除失败：{variable.name}，{error}")
            return
        logging.info(
            "删除环境变量成功：变量=%s，作用域=%s",
            variable.name,
            variable.scope.display_name,
        )
        self._recent_actions.append(
            f"删除 {variable.scope.display_name}：{variable.name}"
        )
        self._variable_page_refresh()
        ToastManager.success(self, f"已删除环境变量：{variable.name}")

    @staticmethod
    def _create_placeholder_page(title: str, description: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 48, 48, 48)
        title_label = QLabel(title, page)
        title_label.setObjectName("placeholderTitle")
        text_label = QLabel(description, page)
        text_label.setObjectName("placeholderText")
        layout.addWidget(title_label)
        layout.addWidget(text_label)
        layout.addStretch()
        return page

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background: #f8f9fb;
                color: #1f2328;
                font-family: "Microsoft YaHei UI";
                font-size: 14px;
            }
            QFrame#sidebar {
                background: #ffffff;
                border-right: 1px solid #e4e7ec;
            }
            QLabel#brand {
                font-size: 19px;
                font-weight: 600;
            }
            QPushButton#navigationButton, QPushButton#groupButton {
                min-height: 42px;
                padding: 0 14px;
                border: none;
                border-radius: 8px;
                background: transparent;
                text-align: left;
            }
            QPushButton#groupButton {
                min-height: 38px;
            }
            QPushButton#navigationButton:hover, QPushButton#groupButton:hover {
                background: #f2f4f7;
            }
            QPushButton#navigationButton:checked, QPushButton#groupButton:checked {
                color: #0067c0;
                background: #e8f1ff;
                font-weight: 600;
                border-left: 4px solid #0067c0;
            }
            QFrame#divider {
                color: #e4e7ec;
            }
            QLabel#sectionLabel, QLabel#versionLabel {
                color: #667085;
                padding: 4px 8px;
            }
            QPushButton#refreshButton {
                min-height: 42px;
                border: 1px solid #d0d5dd;
                border-radius: 7px;
                background: #ffffff;
            }
            QPushButton#refreshButton:hover, QPushButton#secondaryButton:hover {
                background: #f9fafb;
                border-color: #98a2b3;
            }
            QLabel#pageTitle, QLabel#placeholderTitle {
                font-size: 27px;
                font-weight: 600;
            }
            QLabel#subtitle, QLabel#placeholderText {
                color: #667085;
            }
            QFrame#statCard {
                min-height: 82px;
                background: #ffffff;
                border: 1px solid #e4e7ec;
                border-radius: 12px;
            }
            QLabel#statTitle {
                color: #667085;
            }
            QLabel#statValue {
                font-size: 28px;
                font-weight: 600;
            }
            QPushButton#secondaryButton {
                min-height: 36px;
                padding: 0 14px;
                border: 1px solid #d0d5dd;
                border-radius: 6px;
                background: #ffffff;
            }
            QPushButton#primaryButton {
                min-height: 36px;
                padding: 0 16px;
                border: 1px solid #0067c0;
                border-radius: 6px;
                background: #0067c0;
                color: #ffffff;
                font-weight: 600;
            }
            QPushButton#primaryButton:hover {
                background: #005ba9;
                border-color: #005ba9;
            }
            QPushButton#primaryButton:disabled {
                background: #a8c9e8;
                border-color: #a8c9e8;
                color: #f7fbff;
            }
            QFrame#projectConfigCard, QFrame#workspacePanel {
                background: #ffffff;
                border: 1px solid #e4e7ec;
                border-radius: 10px;
            }
            QLabel#panelTitle, QLabel#sectionTitle {
                font-size: 16px;
                font-weight: 600;
                color: #1f2937;
            }
            QLabel#panelDescription, QLabel#workspaceHint {
                color: #667085;
                font-size: 12px;
            }
            QLabel#workspaceHint {
                padding-left: 2px;
            }
            QLabel#aiStatusBadge {
                min-height: 26px;
                padding: 0 10px;
                border-radius: 13px;
                color: #a15c00;
                background: #fff7e8;
                font-size: 12px;
                font-weight: 600;
            }
            QLabel#aiStatusBadge[connected="true"] {
                color: #067647;
                background: #ecfdf3;
            }
            QLabel#connectionStatus {
                color: #667085;
                font-size: 12px;
            }
            QTableWidget#configTable {
                background: #ffffff;
                border: 1px solid #eaecf0;
                border-radius: 8px;
                gridline-color: #eaecf0;
                outline: none;
            }
            QTableWidget#configTable::item {
                min-height: 32px;
                padding: 6px 8px;
                border-bottom: 1px solid #f2f4f7;
            }
            QTableWidget#variableTable {
                background: #ffffff;
                border: 1px solid #e4e7ec;
                border-radius: 10px;
                gridline-color: #eaecf0;
                outline: none;
            }
            QTableWidget#variableTable::item {
                padding: 8px;
                border-bottom: 1px solid #eaecf0;
            }
            QHeaderView::section {
                height: 48px;
                padding: 0 8px;
                color: #667085;
                background: #ffffff;
                border: none;
                border-bottom: 1px solid #e4e7ec;
                font-weight: 500;
            }
            QPushButton#linkButton, QPushButton#dangerLinkButton {
                min-height: 30px;
                padding: 0 6px;
                border: none;
                background: transparent;
                color: #0067c0;
            }
            QPushButton#dangerLinkButton {
                color: #d92d20;
            }
            QPushButton#linkButton:hover, QPushButton#dangerLinkButton:hover {
                text-decoration: underline;
            }
            QLabel#stateLabel {
                min-height: 180px;
                color: #667085;
                background: #ffffff;
                border: 1px solid #e4e7ec;
                border-radius: 10px;
            }
            QPushButton#pageButton {
                min-width: 34px;
                min-height: 32px;
                border: 1px solid #d0d5dd;
                border-radius: 6px;
                background: #ffffff;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0;
            }
            QScrollBar::handle:vertical {
                background: #d4dce7;
                min-height: 40px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #aebaca;
            }
            QScrollBar::handle:vertical:pressed {
                background: #8291a5;
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0;
                background: transparent;
                border: none;
            }
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {
                background: transparent;
            }
            QScrollBar:horizontal {
                background: transparent;
                height: 8px;
                margin: 0 4px 2px 4px;
            }
            QScrollBar::handle:horizontal {
                background: #d4dce7;
                min-width: 40px;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #aebaca;
            }
            QScrollBar::handle:horizontal:pressed {
                background: #8291a5;
            }
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {
                width: 0;
                background: transparent;
                border: none;
            }
            QScrollBar::add-page:horizontal,
            QScrollBar::sub-page:horizontal {
                background: transparent;
            }
            """
        )

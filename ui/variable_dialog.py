"""环境变量新增与编辑对话框。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from model.environment_variable import EnvironmentVariable, VariableScope


class VariableDialog(QDialog):
    """收集变量名称、值和作用域，不在视图层直接访问注册表。"""

    save_requested = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        variable: EnvironmentVariable | None = None,
    ) -> None:
        super().__init__(parent)
        self._variable = variable
        self.setWindowTitle("编辑环境变量" if variable else "新建环境变量")
        self.setModal(True)
        self.setMinimumWidth(520)
        self._build_ui()
        if variable:
            self._fill(variable)

    @property
    def variable_name(self) -> str:
        return self._name_edit.text()

    @property
    def variable_value(self) -> str:
        return self._value_edit.toPlainText()

    @property
    def variable_scope(self) -> VariableScope:
        # Qt 会将 str 枚举作为字符串保存到 QVariant，读取时恢复为领域枚举。
        return VariableScope(self._scope_combo.currentData())

    def set_saving(self, saving: bool) -> None:
        """保存期间禁用输入和按钮，防止用户重复提交。"""
        self._name_edit.setEnabled(not saving)
        self._value_edit.setEnabled(not saving)
        self._scope_combo.setEnabled(not saving)
        self._buttons.setEnabled(not saving)
        self._state_label.setText("正在保存环境变量…" if saving else "")

    def show_error(self, message: str) -> None:
        self._state_label.setText(message)
        self._state_label.setStyleSheet("color: #d92d20;")
        self.set_saving(False)
        self._state_label.setText(message)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(18)

        title = QLabel(self.windowTitle(), self)
        title.setObjectName("dialogTitle")
        description = QLabel(
            "系统变量需要管理员权限；保存成功后会通知 Windows 环境已更新。",
            self,
        )
        description.setWordWrap(True)
        description.setObjectName("dialogDescription")
        layout.addWidget(title)
        layout.addWidget(description)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(16)
        self._name_edit = QLineEdit(self)
        self._name_edit.setPlaceholderText("例如：JAVA_HOME")
        self._name_edit.setMaxLength(255)
        self._value_edit = QPlainTextEdit(self)
        self._value_edit.setPlaceholderText(r"例如：C:\Program Files\Java\jdk-17")
        self._value_edit.setMinimumHeight(120)
        self._scope_combo = QComboBox(self)
        self._scope_combo.addItem("用户变量", VariableScope.USER)
        self._scope_combo.addItem("系统变量", VariableScope.SYSTEM)
        form.addRow("变量名称", self._name_edit)
        form.addRow("变量值", self._value_edit)
        form.addRow("作用域", self._scope_combo)
        layout.addLayout(form)

        self._state_label = QLabel("", self)
        self._state_label.setWordWrap(True)
        layout.addWidget(self._state_label)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        self._buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        self._buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self._buttons.accepted.connect(self.save_requested)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        self.setStyleSheet(
            """
            QDialog {
                background: #ffffff;
                color: #1f2328;
                font-family: "Microsoft YaHei UI";
                font-size: 14px;
            }
            QLabel#dialogTitle {
                font-size: 20px;
                font-weight: 600;
            }
            QLabel#dialogDescription {
                color: #667085;
            }
            QLineEdit, QPlainTextEdit, QComboBox {
                padding: 8px;
                border: 1px solid #d0d5dd;
                border-radius: 6px;
                background: #ffffff;
            }
            """
        )

    def _fill(self, variable: EnvironmentVariable) -> None:
        self._name_edit.setText(variable.name)
        self._value_edit.setPlainText(variable.value)
        index = self._scope_combo.findData(variable.scope.value)
        self._scope_combo.setCurrentIndex(max(0, index))

"""环境变量管理页面。"""

from __future__ import annotations

from math import ceil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import PrimaryPushButton, SearchLineEdit

from model.environment_variable import EnvironmentVariable, VariableScope
from service.environment_service import EnvironmentService
from service.errors import EnvironmentServiceError
from ui.message_box import AppMessageBox
from ui.stat_card import StatCard


class VariablePage(QWidget):
    """变量查看、搜索、分组筛选和分页页面。"""

    group_changed = Signal(str)
    create_requested = Signal()
    create_group_requested = Signal()
    import_requested = Signal()
    export_requested = Signal()
    edit_requested = Signal(object)
    copy_requested = Signal(object)
    copy_yaml_requested = Signal(object)
    delete_requested = Signal(object)

    PAGE_SIZE = 10
    def __init__(self, environment_service: EnvironmentService) -> None:
        super().__init__()
        self._service = environment_service
        self._variables: list[EnvironmentVariable] = []
        self._filtered: list[EnvironmentVariable] = []
        self._selected_group = ""
        self._group_members: dict[str, set[str]] = {}
        self._page = 1
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(22)

        title_row = QHBoxLayout()
        title_layout = QVBoxLayout()
        title_layout.setSpacing(4)
        self._title = QLabel("变量管理", self)
        self._title.setObjectName("pageTitle")
        self._subtitle = QLabel("集中查看和管理 Windows 环境变量", self)
        self._subtitle.setObjectName("subtitle")
        title_layout.addWidget(self._title)
        title_layout.addWidget(self._subtitle)
        title_row.addLayout(title_layout)
        title_row.addStretch()
        root.addLayout(title_row)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)
        self._search = SearchLineEdit(self)
        self._search.setPlaceholderText("搜索变量（支持名称和值）")
        self._search.setMinimumWidth(180)
        self._search.setMaximumWidth(320)
        self._search.textChanged.connect(self._apply_filters)
        toolbar.addWidget(self._search, 1)
        toolbar.addStretch()

        create_button = PrimaryPushButton("+  新建变量", self)
        create_button.clicked.connect(self.create_requested)
        toolbar.addWidget(create_button)
        for text, signal in (
            ("+  新建分组", self.create_group_requested),
            ("↓  导入", self.import_requested),
            ("↑  导出", self.export_requested),
        ):
            button = QPushButton(text, self)
            button.setObjectName("secondaryButton")
            button.clicked.connect(signal)
            toolbar.addWidget(button)
        root.addLayout(toolbar)

        cards = QGridLayout()
        cards.setHorizontalSpacing(16)
        self._all_card = StatCard("全部变量")
        self._enabled_card = StatCard("已启用", "#00a86b")
        self._user_card = StatCard("用户变量", "#0067c0")
        self._system_card = StatCard("系统变量", "#6941c6")
        for column, card in enumerate(
            (
                self._all_card,
                self._enabled_card,
                self._user_card,
                self._system_card,
            )
        ):
            cards.addWidget(card, 0, column)
        root.addLayout(cards)

        self._status = QLabel("正在读取环境变量…", self)
        self._status.setObjectName("stateLabel")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 空列表和读取状态需要承接主内容区剩余高度，避免上方工具区被重新分配到页面中部。
        self._status.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Expanding,
        )
        root.addWidget(self._status, 1)

        self._table = QTableWidget(0, 5, self)
        self._table.setObjectName("variableTable")
        self._table.setMinimumWidth(0)
        self._table.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Expanding,
        )
        self._table.setHorizontalHeaderLabels(
            ["变量名", "值", "作用域", "状态", "操作"]
        )
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setAlternatingRowColors(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(58)
        header_view = self._table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 180)
        self._table.setColumnWidth(2, 86)
        self._table.setColumnWidth(3, 92)
        self._table.setColumnWidth(4, 250)
        root.addWidget(self._table, 1)

        footer = QHBoxLayout()
        self._total_label = QLabel("共 0 项", self)
        footer.addWidget(self._total_label)
        footer.addStretch()
        self._previous_button = QPushButton("‹", self)
        self._next_button = QPushButton("›", self)
        self._previous_button.setObjectName("pageButton")
        self._next_button.setObjectName("pageButton")
        self._previous_button.clicked.connect(self._previous_page)
        self._next_button.clicked.connect(self._next_page)
        self._page_label = QLabel("1 / 1", self)
        footer.addWidget(self._previous_button)
        footer.addWidget(self._page_label)
        footer.addWidget(self._next_button)
        root.addLayout(footer)

    def refresh(self) -> bool:
        """从 Windows 注册表重新读取数据并刷新全部联动区域。"""
        self._status.setText("正在读取环境变量…")
        self._status.show()
        self._table.hide()
        try:
            self._variables = self._service.list_variables()
        except EnvironmentServiceError as error:
            self._variables = []
            self._filtered = []
            self._status.setText(f"读取失败：{error}\n请检查注册表访问权限后重试")
            AppMessageBox.critical(self, "读取环境变量失败", f"读取环境变量失败：{error}")
            self._update_stats()
            self._render_table()
            return False
        self._page = 1
        self._apply_filters()
        return True

    @property
    def variable_names(self) -> list[str]:
        return [variable.name for variable in self._variables]

    @property
    def variables(self) -> list[EnvironmentVariable]:
        return list(self._variables)

    def set_group_members(self, groups: dict[str, list[str]]) -> None:
        self._group_members = {
            name: {member.casefold() for member in members}
            for name, members in groups.items()
        }
        self._apply_filters()

    def select_group(self, group_name: str) -> None:
        self._selected_group = group_name
        self._page = 1
        self._title.setText(
            f"变量管理 · {group_name}" if group_name else "变量管理"
        )
        self._subtitle.setText(
            f"管理 {group_name} 相关的环境变量配置"
            if group_name
            else "集中查看和管理 Windows 环境变量"
        )
        self._apply_filters()

    def _apply_filters(self) -> None:
        keyword = self._search.text().strip().casefold()
        self._filtered = [
            variable
            for variable in self._variables
            if self._matches_group(variable)
            and (
                not keyword
                or keyword in variable.name.casefold()
                or keyword in variable.value.casefold()
            )
        ]
        page_count = max(1, ceil(len(self._filtered) / self.PAGE_SIZE))
        self._page = min(self._page, page_count)
        self._update_stats()
        self._render_table()

    def _matches_group(self, variable: EnvironmentVariable) -> bool:
        if not self._selected_group:
            return True
        return variable.name.casefold() in self._group_members.get(
            self._selected_group,
            set(),
        )

    def _update_stats(self) -> None:
        self._all_card.set_value(len(self._filtered))
        self._enabled_card.set_value(
            sum(variable.enabled for variable in self._filtered)
        )
        self._user_card.set_value(
            sum(
                variable.scope is VariableScope.USER
                for variable in self._filtered
            )
        )
        self._system_card.set_value(
            sum(
                variable.scope is VariableScope.SYSTEM
                for variable in self._filtered
            )
        )

    def _render_table(self) -> None:
        self._table.setRowCount(0)
        page_count = max(1, ceil(len(self._filtered) / self.PAGE_SIZE))
        start = (self._page - 1) * self.PAGE_SIZE
        page_variables = self._filtered[start : start + self.PAGE_SIZE]
        for variable in page_variables:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(variable.name))
            value_item = QTableWidgetItem(variable.display_value)
            value_item.setToolTip(
                "敏感变量已脱敏" if variable.sensitive else variable.value
            )
            self._table.setItem(row, 1, value_item)

            scope_item = QTableWidgetItem(variable.scope.display_name)
            scope_item.setForeground(
                QColor(
                    "#0067c0"
                    if variable.scope is VariableScope.USER
                    else "#6941c6"
                )
            )
            self._table.setItem(row, 2, scope_item)
            status_item = QTableWidgetItem("●  已启用")
            status_item.setForeground(QColor("#00a86b"))
            self._table.setItem(row, 3, status_item)
            self._table.setCellWidget(row, 4, self._create_actions(variable))

        self._total_label.setText(f"共 {len(self._filtered)} 项")
        self._page_label.setText(f"{self._page} / {page_count}")
        self._previous_button.setEnabled(self._page > 1)
        self._next_button.setEnabled(self._page < page_count)
        if page_variables:
            self._status.hide()
            self._table.show()
        else:
            self._table.hide()
            if not self._status.text().startswith("读取失败"):
                self._status.setText(
                    "暂无匹配的环境变量\n请调整搜索条件或选择其他分组"
                )
            self._status.show()

    def _create_actions(self, variable: EnvironmentVariable) -> QWidget:
        widget = QWidget(self._table)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(4)
        for text, object_name, signal in (
            ("编辑", "linkButton", self.edit_requested),
            ("复制", "linkButton", self.copy_requested),
            ("复制YML引用", "linkButton", self.copy_yaml_requested),
            ("删除", "dangerLinkButton", self.delete_requested),
        ):
            button = QPushButton(text, widget)
            button.setObjectName(object_name)
            button.setSizePolicy(
                QSizePolicy.Policy.Minimum,
                QSizePolicy.Policy.Fixed,
            )
            button.clicked.connect(
                lambda checked=False, item=variable, target=signal: target.emit(item)
            )
            layout.addWidget(button)
        return widget

    def _previous_page(self) -> None:
        if self._page > 1:
            self._page -= 1
            self._render_table()

    def _next_page(self) -> None:
        page_count = max(1, ceil(len(self._filtered) / self.PAGE_SIZE))
        if self._page < page_count:
            self._page += 1
            self._render_table()

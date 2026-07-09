"""开发环境检测页面。"""

from __future__ import annotations

import shutil

from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class TestPage(QWidget):
    """只读检测常用开发工具是否可从当前 PATH 找到。"""

    TOOLS = (
        ("Java", "java"),
        ("Python", "python"),
        ("Node.js", "node"),
        ("npm", "npm"),
        ("Docker", "docker"),
        ("Git", "git"),
    )

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(18)
        title = QLabel("测试", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("检测当前进程 PATH 中常用开发工具的可用路径", self)
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)
        self._environment_status = QLabel("环境变量读取状态：等待检测", self)
        root.addWidget(self._environment_status)
        refresh_button = QPushButton("重新检测", self)
        refresh_button.clicked.connect(self.refresh)
        root.addWidget(refresh_button)
        self._table = QTableWidget(0, 3, self)
        self._table.setHorizontalHeaderLabels(["工具", "状态", "检测路径"])
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        root.addWidget(self._table, 1)
        self.refresh()

    def set_environment_result(self, variable_count: int) -> None:
        self._environment_status.setText(
            f"环境变量读取状态：正常，共读取 {variable_count} 项"
        )

    def refresh(self) -> None:
        self._table.setRowCount(0)
        for display_name, command in self.TOOLS:
            path = shutil.which(command)
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(display_name))
            self._table.setItem(
                row,
                1,
                QTableWidgetItem("已找到" if path else "未找到"),
            )
            self._table.setItem(
                row,
                2,
                QTableWidgetItem(path or "请检查 PATH 配置"),
            )

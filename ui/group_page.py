"""环境变量分组管理页面。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from service.errors import EnvironmentServiceError
from service.group_service import GroupService
from ui.message_box import AppMessageBox
from ui.toast import ToastManager


class GroupPage(QWidget):
    """管理分组名称及其变量成员。"""

    groups_changed = Signal()

    def __init__(self, group_service: GroupService) -> None:
        super().__init__()
        self._service = group_service
        self._available_variables: list[str] = []
        self._build_ui()
        self.refresh()

    def set_available_variables(self, names: list[str]) -> None:
        self._available_variables = sorted(set(names), key=str.casefold)

    def refresh(self) -> None:
        selected = self._group_list.currentItem()
        selected_name = selected.text() if selected else ""
        self._group_list.clear()
        for group in self._service.list_groups():
            self._group_list.addItem(group.name)
        matches = self._group_list.findItems(selected_name, self._exact_match())
        if matches:
            self._group_list.setCurrentItem(matches[0])
        elif self._group_list.count():
            self._group_list.setCurrentRow(0)
        else:
            self._member_list.clear()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(18)
        title = QLabel("分组管理", self)
        title.setObjectName("pageTitle")
        description = QLabel(
            "分组仅用于 EnvPilot 内分类，不会删除或修改 Windows 环境变量。",
            self,
        )
        description.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(description)

        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("分组", self))
        self._group_list = QListWidget(self)
        self._group_list.currentTextChanged.connect(self._load_members)
        left.addWidget(self._group_list)
        group_actions = QHBoxLayout()
        for text, callback in (
            ("新建", self._create_group),
            ("重命名", self._rename_group),
            ("删除", self._delete_group),
        ):
            button = QPushButton(text, self)
            button.clicked.connect(callback)
            group_actions.addWidget(button)
        left.addLayout(group_actions)

        right = QVBoxLayout()
        right.addWidget(QLabel("分组内变量", self))
        self._member_list = QListWidget(self)
        right.addWidget(self._member_list)
        member_actions = QHBoxLayout()
        add_button = QPushButton("添加已有变量", self)
        remove_button = QPushButton("移出分组", self)
        add_button.clicked.connect(self._add_member)
        remove_button.clicked.connect(self._remove_member)
        member_actions.addWidget(add_button)
        member_actions.addWidget(remove_button)
        member_actions.addStretch()
        right.addLayout(member_actions)
        body.addLayout(left, 1)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

    def _create_group(self) -> None:
        name, accepted = QInputDialog.getText(self, "新建分组", "分组名称")
        if not accepted:
            return
        self._run_change(
            lambda: self._service.create_group(name),
            f"已新建分组：{name.strip()}",
        )

    def _rename_group(self) -> None:
        current = self._group_list.currentItem()
        if not current:
            return
        name, accepted = QInputDialog.getText(
            self,
            "重命名分组",
            "新的分组名称",
            text=current.text(),
        )
        if not accepted:
            return
        self._run_change(
            lambda: self._service.rename_group(current.text(), name),
            f"已重命名分组：{current.text()} -> {name.strip()}",
        )

    def _delete_group(self) -> None:
        current = self._group_list.currentItem()
        if not current:
            return
        answer = AppMessageBox.warning(
            self,
            "删除分组",
            f"确定删除分组“{current.text()}”吗？分组内的环境变量不会被删除。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._run_change(
                lambda: self._service.delete_group(current.text()),
                f"已删除分组：{current.text()}",
            )

    def _add_member(self) -> None:
        current = self._group_list.currentItem()
        if not current:
            ToastManager.info(self, "添加变量：请先选择一个分组")
            return
        candidates = [
            name
            for name in self._available_variables
            if name not in self._service.members(current.text())
        ]
        if not candidates:
            ToastManager.info(self, f"添加变量：分组“{current.text()}”没有可添加的环境变量")
            return
        name, accepted = QInputDialog.getItem(
            self,
            "添加已有变量",
            "选择环境变量",
            candidates,
            0,
            False,
        )
        if accepted:
            self._run_change(
                lambda: self._service.assign(current.text(), name),
                f"已添加环境变量到分组：{name}",
            )

    def _remove_member(self) -> None:
        group = self._group_list.currentItem()
        member = self._member_list.currentItem()
        if not group or not member:
            return
        self._run_change(
            lambda: self._service.remove(group.text(), member.text()),
            f"已从分组移出环境变量：{member.text()}",
        )

    def _load_members(self, group_name: str) -> None:
        self._member_list.clear()
        self._member_list.addItems(self._service.members(group_name))

    def _run_change(self, operation, success_message: str) -> None:
        try:
            operation()
        except EnvironmentServiceError as error:
            ToastManager.error(self, f"分组操作失败：{error}")
            return
        self.refresh()
        self.groups_changed.emit()
        ToastManager.success(self, success_message)

    @staticmethod
    def _exact_match():
        from PySide6.QtCore import Qt

        return Qt.MatchFlag.MatchExactly

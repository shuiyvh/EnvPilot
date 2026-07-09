"""EnvPilot 概览页面。"""

from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from ui.stat_card import StatCard


class OverviewPage(QWidget):
    """展示当前环境变量与分组摘要。"""

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(20)
        title = QLabel("概览", self)
        title.setObjectName("pageTitle")
        subtitle = QLabel("Windows 环境变量与 EnvPilot 配置摘要", self)
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        cards = QGridLayout()
        cards.setSpacing(16)
        self._variable_card = StatCard("环境变量", "#0067c0")
        self._group_card = StatCard("变量分组", "#6941c6")
        cards.addWidget(self._variable_card, 0, 0)
        cards.addWidget(self._group_card, 0, 1)
        root.addLayout(cards)

        recent_title = QLabel("最近操作", self)
        recent_title.setObjectName("sectionTitle")
        self._recent_label = QLabel("本次启动暂无写入操作", self)
        self._recent_label.setObjectName("summaryPanel")
        self._recent_label.setWordWrap(True)
        root.addWidget(recent_title)
        root.addWidget(self._recent_label)
        root.addStretch()

    def update_summary(
        self,
        variable_count: int,
        group_count: int,
        recent_actions: list[str],
    ) -> None:
        self._variable_card.set_value(variable_count)
        self._group_card.set_value(group_count)
        self._recent_label.setText(
            "\n".join(recent_actions[-5:])
            if recent_actions
            else "本次启动暂无写入操作"
        )

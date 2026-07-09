"""变量统计卡片。"""

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class StatCard(QFrame):
    """展示单项变量统计数据。"""

    def __init__(self, title: str, color: str = "#1f2328") -> None:
        super().__init__()
        self.setObjectName("statCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)

        title_label = QLabel(title, self)
        title_label.setObjectName("statTitle")
        self._value_label = QLabel("0", self)
        self._value_label.setObjectName("statValue")
        self._value_label.setStyleSheet(f"color: {color};")
        layout.addWidget(title_label)
        layout.addWidget(self._value_label)

    def set_value(self, value: int) -> None:
        self._value_label.setText(str(value))

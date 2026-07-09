"""环境变量领域模型。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class VariableScope(str, Enum):
    """Windows 环境变量作用域。"""

    USER = "USER"
    SYSTEM = "SYSTEM"

    @property
    def display_name(self) -> str:
        return "用户变量" if self is VariableScope.USER else "系统变量"


@dataclass(frozen=True, slots=True)
class EnvironmentVariable:
    """注册表中的单个环境变量。"""

    name: str
    value: str
    scope: VariableScope
    registry_type: int
    enabled: bool = True
    sensitive: bool = False

    @property
    def display_value(self) -> str:
        """敏感值仅展示首尾少量字符，避免界面直接泄露密钥。"""
        if not self.sensitive:
            return self.value
        if not self.value:
            return ""
        if len(self.value) <= 6:
            return "•" * len(self.value)
        return f"{self.value[:3]}{'•' * min(len(self.value) - 5, 24)}{self.value[-2:]}"

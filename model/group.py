"""环境变量分组模型。"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class VariableGroup:
    """本地分组仅保存变量名，不改变 Windows 注册表结构。"""

    name: str
    variable_names: list[str] = field(default_factory=list)

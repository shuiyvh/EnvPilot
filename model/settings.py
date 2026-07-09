"""应用设置模型。"""

from dataclasses import dataclass


@dataclass(slots=True)
class AppSettings:
    """EnvPilot 可持久化设置。"""

    theme: str = "light"
    allow_sensitive_copy: bool = False
    default_export_directory: str = ""

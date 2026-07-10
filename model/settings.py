"""应用设置模型。"""

from dataclasses import dataclass


@dataclass(slots=True)
class AppSettings:
    """EnvPilot 可持久化设置。"""

    theme: str = "light"
    allow_sensitive_copy: bool = False
    default_export_directory: str = ""
    ai_provider: str = "openai"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model: str = "gpt-4.1-mini"

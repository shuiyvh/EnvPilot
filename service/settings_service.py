"""应用设置持久化服务。"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path

from model.settings import AppSettings
from service.errors import EnvironmentServiceError
from service.secret_service import SecretService


class SettingsService:
    """读取和原子保存用户设置。"""

    def __init__(self, config_dir: Path) -> None:
        self._path = config_dir / "settings.json"
        self.last_warning = ""
        self._ai_connection_state: bool | None = None
        self._secret_service = SecretService()
        self._settings = self._load()

    @property
    def settings(self) -> AppSettings:
        return AppSettings(**asdict(self._settings))

    @property
    def ai_connection_state(self) -> bool | None:
        """连接结果仅保留在当前进程，避免把瞬时网络状态写入配置文件。"""
        return self._ai_connection_state

    def set_ai_connection_state(self, connected: bool | None) -> None:
        self._ai_connection_state = connected

    def save(self, settings: AppSettings) -> None:
        if settings.theme not in {"light"}:
            raise EnvironmentServiceError("当前版本仅支持浅色主题")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._path.with_suffix(".json.tmp")
        payload = asdict(settings)
        # API Key 不能以明文写入 settings.json；文件仅保存当前 Windows 用户可解密的密文。
        payload.pop("ai_api_key", None)
        payload["ai_api_key_encrypted"] = self._secret_service.encrypt(
            settings.ai_api_key
        )
        try:
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp_path.replace(self._path)
        except OSError as error:
            raise EnvironmentServiceError(f"保存应用设置失败：{error}") from error
        self._settings = settings

    def _load(self) -> AppSettings:
        if not self._path.exists():
            settings = AppSettings()
            self._settings = settings
            self.save(settings)
            return settings
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            encrypted_key = str(payload.get("ai_api_key_encrypted", ""))
            # 兼容此前尚未启用 DPAPI 的本地设置，并自动迁移为密文。
            legacy_api_key = str(payload.get("ai_api_key", ""))
            api_key = (
                self._secret_service.decrypt(encrypted_key)
                if encrypted_key
                else legacy_api_key
            )
            settings = AppSettings(
                theme=str(payload.get("theme", "light")),
                allow_sensitive_copy=bool(
                    payload.get("allow_sensitive_copy", False)
                ),
                default_export_directory=str(
                    payload.get("default_export_directory", "")
                ),
                ai_provider=str(payload.get("ai_provider", "openai")),
                ai_base_url=str(payload.get("ai_base_url", "https://api.openai.com/v1")),
                ai_api_key=api_key,
                ai_model=str(payload.get("ai_model", "gpt-4.1-mini")),
            )
            if settings.theme != "light":
                settings.theme = "light"
                self.last_warning = "当前版本仅支持浅色主题，已恢复为浅色。"
            if legacy_api_key and not encrypted_key:
                # 发现旧版明文密钥后立即迁移，避免它继续留在本地 JSON 中。
                self._settings = settings
                self.save(settings)
            return settings
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            EnvironmentServiceError,
        ) as error:
            logging.warning("应用设置读取失败并已恢复默认值：%s", error)
            self.last_warning = "应用设置损坏，已恢复默认设置。"
            settings = AppSettings()
            self._settings = settings
            self.save(settings)
            return settings

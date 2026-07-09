"""应用设置持久化服务。"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path

from model.settings import AppSettings
from service.errors import EnvironmentServiceError


class SettingsService:
    """读取和原子保存用户设置。"""

    def __init__(self, config_dir: Path) -> None:
        self._path = config_dir / "settings.json"
        self.last_warning = ""
        self._settings = self._load()

    @property
    def settings(self) -> AppSettings:
        return AppSettings(**asdict(self._settings))

    def save(self, settings: AppSettings) -> None:
        if settings.theme not in {"light"}:
            raise EnvironmentServiceError("当前版本仅支持浅色主题")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._path.with_suffix(".json.tmp")
        try:
            temp_path.write_text(
                json.dumps(asdict(settings), ensure_ascii=False, indent=2),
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
            settings = AppSettings(
                theme=str(payload.get("theme", "light")),
                allow_sensitive_copy=bool(
                    payload.get("allow_sensitive_copy", False)
                ),
                default_export_directory=str(
                    payload.get("default_export_directory", "")
                ),
            )
            if settings.theme != "light":
                settings.theme = "light"
                self.last_warning = "当前版本仅支持浅色主题，已恢复为浅色。"
            return settings
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError) as error:
            logging.warning("应用设置读取失败并已恢复默认值：%s", error)
            self.last_warning = "应用设置损坏，已恢复默认设置。"
            settings = AppSettings()
            self._settings = settings
            self.save(settings)
            return settings

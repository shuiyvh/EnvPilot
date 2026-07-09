"""应用目录与资源路径管理。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    """集中管理资源路径和可写用户数据目录。"""

    data_dir: Path
    config_dir: Path
    log_dir: Path
    export_dir: Path
    resource_dir: Path

    @classmethod
    def create(cls) -> "AppPaths":
        """创建稳定目录，兼容源码运行和 PyInstaller 打包环境。"""
        local_app_data = os.environ.get("LOCALAPPDATA")
        data_dir = (
            Path(local_app_data) / "EnvPilot"
            if local_app_data
            else Path.home() / ".envpilot"
        )
        config_dir = data_dir / "config"
        log_dir = data_dir / "logs"
        export_dir = data_dir / "exports"
        for directory in (data_dir, config_dir, log_dir, export_dir):
            directory.mkdir(parents=True, exist_ok=True)

        # PyInstaller 单文件模式会将只读资源解包到 _MEIPASS。
        bundle_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        return cls(
            data_dir=data_dir,
            config_dir=config_dir,
            log_dir=log_dir,
            export_dir=export_dir,
            resource_dir=bundle_dir / "resources",
        )

    def resource(self, name: str) -> Path:
        """返回打包资源的绝对路径。"""
        return self.resource_dir / name

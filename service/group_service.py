"""环境变量分组持久化服务。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from model.group import VariableGroup
from service.errors import EnvironmentServiceError, ValidationError


class GroupService:
    """管理本地分组；任何操作均不修改真实环境变量。"""

    DEFAULT_NAMES = ("Java", "Python", "Node.js", "Docker", "AI Tools", "Custom")

    def __init__(self, config_dir: Path) -> None:
        self._path = config_dir / "groups.json"
        self.last_warning = ""
        self._groups = self._load()

    def list_groups(self) -> list[VariableGroup]:
        return [
            VariableGroup(name, list(variable_names))
            for name, variable_names in self._groups.items()
        ]

    def members(self, group_name: str) -> list[str]:
        return list(self._groups.get(group_name, []))

    def create_group(self, name: str) -> None:
        normalized = self._validate_name(name)
        if self._find_name(normalized):
            raise ValidationError(f"分组“{normalized}”已存在")
        self._groups[normalized] = []
        self._save()

    def rename_group(self, old_name: str, new_name: str) -> None:
        normalized = self._validate_name(new_name)
        existing = self._find_name(normalized)
        if existing and existing != old_name:
            raise ValidationError(f"分组“{normalized}”已存在")
        if old_name not in self._groups:
            raise ValidationError(f"分组“{old_name}”不存在")
        self._groups = {
            (normalized if name == old_name else name): members
            for name, members in self._groups.items()
        }
        self._save()

    def delete_group(self, name: str) -> None:
        if name not in self._groups:
            raise ValidationError(f"分组“{name}”不存在")
        del self._groups[name]
        self._save()

    def assign(self, group_name: str, variable_name: str) -> None:
        if group_name not in self._groups:
            raise ValidationError(f"分组“{group_name}”不存在")
        self.remove_from_all(variable_name, save=False)
        self._groups[group_name].append(variable_name)
        self._save()

    def remove(self, group_name: str, variable_name: str) -> None:
        members = self._groups.get(group_name)
        if members is None:
            raise ValidationError(f"分组“{group_name}”不存在")
        self._groups[group_name] = [
            name for name in members if name.casefold() != variable_name.casefold()
        ]
        self._save()

    def remove_from_all(self, variable_name: str, save: bool = True) -> None:
        changed = False
        for group_name, members in self._groups.items():
            filtered = [
                name
                for name in members
                if name.casefold() != variable_name.casefold()
            ]
            if len(filtered) != len(members):
                self._groups[group_name] = filtered
                changed = True
        if changed and save:
            self._save()

    def group_for(self, variable_name: str) -> str:
        for group_name, members in self._groups.items():
            if any(name.casefold() == variable_name.casefold() for name in members):
                return group_name
        return ""

    def prune_missing(self, existing_names: set[str]) -> None:
        """清理已经从 Windows 删除的变量名，避免配置长期积累失效引用。"""
        normalized = {name.casefold() for name in existing_names}
        changed = False
        for group_name, members in self._groups.items():
            filtered = [name for name in members if name.casefold() in normalized]
            if filtered != members:
                self._groups[group_name] = filtered
                changed = True
        if changed:
            self._save()

    def _load(self) -> dict[str, list[str]]:
        if not self._path.exists():
            groups = {name: [] for name in self.DEFAULT_NAMES}
            self._groups = groups
            self._save()
            return groups
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            raw_groups = payload["groups"]
            if not isinstance(raw_groups, dict):
                raise ValueError("groups 必须是对象")
            groups: dict[str, list[str]] = {}
            for name, members in raw_groups.items():
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("分组名称无效")
                if not isinstance(members, list) or not all(
                    isinstance(member, str) for member in members
                ):
                    raise ValueError(f"分组“{name}”的变量列表无效")
                groups[name] = list(dict.fromkeys(members))
            return groups
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, ValueError) as error:
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            backup = self._path.with_name(f"groups.corrupt.{timestamp}.json")
            try:
                self._path.replace(backup)
            except OSError:
                logging.warning("备份损坏的分组配置失败：%s", error)
            self.last_warning = (
                "分组配置损坏，已恢复默认分组。"
                f"原配置备份为：{backup.name}"
            )
            logging.warning("分组配置损坏并已恢复默认值：%s", error)
            groups = {name: [] for name in self.DEFAULT_NAMES}
            self._groups = groups
            self._save()
            return groups

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self._path.with_suffix(".json.tmp")
            payload = {"groups": self._groups}
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp_path.replace(self._path)
        except OSError as error:
            raise EnvironmentServiceError(
                f"保存分组配置失败，请检查目录权限和磁盘状态：{error}"
            ) from error

    @staticmethod
    def _validate_name(name: str) -> str:
        normalized = name.strip()
        if not normalized:
            raise ValidationError("分组名称不能为空")
        if len(normalized) > 40:
            raise ValidationError("分组名称不能超过 40 个字符")
        return normalized

    def _find_name(self, name: str) -> str:
        return next(
            (
                existing
                for existing in self._groups
                if existing.casefold() == name.casefold()
            ),
            "",
        )

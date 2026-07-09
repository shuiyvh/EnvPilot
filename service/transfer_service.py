"""环境变量 JSON 导入导出服务。"""

from __future__ import annotations

import json
import winreg
from datetime import datetime, timezone
from pathlib import Path

from model.environment_variable import EnvironmentVariable, VariableScope
from model.import_result import ImportResult
from service.environment_service import EnvironmentService
from service.errors import EnvironmentServiceError, ValidationError


class TransferService:
    """负责文件格式校验和批量业务编排。"""

    FORMAT_VERSION = 1

    def __init__(self, environment_service: EnvironmentService) -> None:
        self._environment_service = environment_service

    def export_variables(
        self,
        path: Path,
        variables: list[EnvironmentVariable],
    ) -> None:
        """原子写入导出文件，避免中断时留下半个 JSON。"""
        payload = {
            "format_version": self.FORMAT_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "variables": [
                {
                    "name": variable.name,
                    "value": variable.value,
                    "scope": variable.scope.value,
                    "registry_type": variable.registry_type,
                }
                for variable in variables
            ],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(f"{path.suffix}.tmp")
        try:
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp_path.replace(path)
        except OSError as error:
            raise EnvironmentServiceError(f"导出文件写入失败：{error}") from error

    def parse_import(self, path: Path) -> list[EnvironmentVariable]:
        """完整解析并校验文件；任意条目非法时不返回可写数据。"""
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise ValidationError("导入文件不存在") from error
        except UnicodeError as error:
            raise ValidationError("导入文件不是有效的 UTF-8 文本") from error
        except json.JSONDecodeError as error:
            raise ValidationError(
                f"导入文件不是有效 JSON：第 {error.lineno} 行"
            ) from error
        except OSError as error:
            raise ValidationError(f"读取导入文件失败：{error}") from error

        if self._is_legacy_mapping(payload):
            raw_variables = [
                {
                    "name": name,
                    "value": value,
                    "scope": VariableScope.USER.value,
                    "registry_type": winreg.REG_EXPAND_SZ if "%" in value else winreg.REG_SZ,
                }
                for name, value in payload.items()
            ]
        else:
            if not isinstance(payload, dict):
                raise ValidationError("导入文件根节点必须是 JSON 对象")
            if payload.get("format_version") != self.FORMAT_VERSION:
                raise ValidationError("导入文件版本不受支持")
            raw_variables = payload.get("variables")
            if not isinstance(raw_variables, list):
                raise ValidationError("导入文件缺少 variables 数组")

        variables: list[EnvironmentVariable] = []
        seen: set[tuple[str, VariableScope]] = set()
        for index, item in enumerate(raw_variables, start=1):
            if not isinstance(item, dict):
                raise ValidationError(f"第 {index} 个变量必须是 JSON 对象")
            try:
                name = item["name"]
                value = item["value"]
                scope = VariableScope(item["scope"])
            except (KeyError, ValueError) as error:
                raise ValidationError(
                    f"第 {index} 个变量的名称、值或作用域无效"
                ) from error
            if not isinstance(name, str) or not isinstance(value, str):
                raise ValidationError(f"第 {index} 个变量的名称和值必须是字符串")
            normalized_name = self._environment_service.validate_candidate(
                name,
                value,
            )
            key = (normalized_name.casefold(), scope)
            if key in seen:
                raise ValidationError(
                    f"导入文件中存在重复变量“{normalized_name}”"
                )
            seen.add(key)
            registry_type = item.get("registry_type", winreg.REG_SZ)
            if registry_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                raise ValidationError(
                    f"变量“{normalized_name}”的注册表类型不受支持"
                )
            variables.append(
                EnvironmentVariable(
                    name=normalized_name,
                    value=value,
                    scope=scope,
                    registry_type=registry_type,
                    sensitive=self._environment_service.is_sensitive_name(
                        normalized_name
                    ),
                )
            )
        return variables

    @staticmethod
    def find_conflicts(
        imported: list[EnvironmentVariable],
        existing: list[EnvironmentVariable],
    ) -> list[EnvironmentVariable]:
        existing_keys = {
            (variable.name.casefold(), variable.scope) for variable in existing
        }
        return [
            variable
            for variable in imported
            if (variable.name.casefold(), variable.scope) in existing_keys
        ]

    def import_variables(
        self,
        imported: list[EnvironmentVariable],
        existing: list[EnvironmentVariable],
        overwrite: bool,
    ) -> ImportResult:
        """执行已校验的数据；单项失败会被汇总并继续处理其他条目。"""
        existing_by_key = {
            (variable.name.casefold(), variable.scope): variable
            for variable in existing
        }
        result = ImportResult()
        for variable in imported:
            key = (variable.name.casefold(), variable.scope)
            current = existing_by_key.get(key)
            if current and not overwrite:
                result.skipped += 1
                continue
            try:
                if current:
                    self._environment_service.update_variable(
                        current,
                        variable.name,
                        variable.value,
                        variable.scope,
                    )
                else:
                    self._environment_service.create_variable(
                        variable.name,
                        variable.value,
                        variable.scope,
                    )
            except EnvironmentServiceError as error:
                result.failures.append(f"{variable.name}：{error}")
            else:
                result.succeeded += 1
        return result

    @staticmethod
    def _is_legacy_mapping(payload: object) -> bool:
        return (
            isinstance(payload, dict)
            and "format_version" not in payload
            and all(
                isinstance(name, str) and isinstance(value, str)
                for name, value in payload.items()
            )
        )

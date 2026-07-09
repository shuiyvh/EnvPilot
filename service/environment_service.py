"""环境变量业务服务。"""

from __future__ import annotations

import re
import winreg

from model.environment_variable import EnvironmentVariable, VariableScope
from service.errors import ValidationError, VariableConflictError
from service.registry_service import RegistryService


class EnvironmentService:
    """负责变量校验、敏感识别和注册表操作编排。"""

    SENSITIVE_NAME_PATTERN = re.compile(
        r"(?:^|_)(?:API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_?KEY)(?:$|_)",
        re.IGNORECASE,
    )

    def __init__(self, registry_service: RegistryService | None = None) -> None:
        self._registry = registry_service or RegistryService()

    def list_variables(self) -> list[EnvironmentVariable]:
        """读取两个作用域并按变量名、作用域稳定排序。"""
        variables = [
            *self._registry.read_variables(VariableScope.USER),
            *self._registry.read_variables(VariableScope.SYSTEM),
        ]
        protected = [
            EnvironmentVariable(
                name=item.name,
                value=item.value,
                scope=item.scope,
                registry_type=item.registry_type,
                enabled=item.enabled,
                sensitive=self.is_sensitive_name(item.name),
            )
            for item in variables
        ]
        return sorted(protected, key=lambda item: (item.name.casefold(), item.scope.value))

    def create_variable(
        self,
        name: str,
        value: str,
        scope: VariableScope,
    ) -> EnvironmentVariable:
        """校验并创建新变量，成功后广播环境变更。"""
        normalized_name = self._validate(name, value)
        self._ensure_name_available(normalized_name, scope)
        variable = self._new_variable(normalized_name, value, scope)
        self._registry.write_variable(variable)
        self._registry.broadcast_environment_change()
        return variable

    def update_variable(
        self,
        original: EnvironmentVariable,
        name: str,
        value: str,
        scope: VariableScope,
    ) -> EnvironmentVariable:
        """更新变量，支持同一作用域内重命名和跨作用域移动。"""
        normalized_name = self._validate(name, value)
        scope_changed = original.scope is not scope
        name_changed = original.name.casefold() != normalized_name.casefold()
        if scope_changed or name_changed:
            self._ensure_name_available(normalized_name, scope)

        variable = self._new_variable(
            normalized_name,
            value,
            scope,
            original.registry_type,
        )
        if scope_changed:
            # 先写目标作用域，确认成功后再删除源变量，避免写入失败导致数据丢失。
            self._registry.write_variable(variable)
            try:
                self._registry.delete_variable(original.name, original.scope)
            except Exception:
                try:
                    self._registry.delete_variable(variable.name, variable.scope)
                finally:
                    raise
        else:
            self._registry.write_variable(variable, original.name)
        self._registry.broadcast_environment_change()
        return variable

    def delete_variable(self, variable: EnvironmentVariable) -> None:
        """删除变量并广播环境变更。"""
        self._registry.delete_variable(variable.name, variable.scope)
        self._registry.broadcast_environment_change()

    @classmethod
    def validate_candidate(cls, name: str, value: str) -> str:
        """向导入等业务公开统一校验规则，避免各入口产生不同约束。"""
        return cls._validate(name, value)

    @classmethod
    def is_sensitive_name(cls, name: str) -> bool:
        return bool(cls.SENSITIVE_NAME_PATTERN.search(name))

    @staticmethod
    def _validate(name: str, value: str) -> str:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValidationError("变量名称不能为空")
        if "\0" in normalized_name or "=" in normalized_name:
            raise ValidationError("变量名称不能包含等号或空字符")
        if len(normalized_name) > 255:
            raise ValidationError("变量名称不能超过 255 个字符")
        if "\0" in value:
            raise ValidationError("变量值不能包含空字符")
        return normalized_name

    def _ensure_name_available(
        self,
        name: str,
        scope: VariableScope,
    ) -> None:
        existing = self._registry.read_variables(scope)
        if any(item.name.casefold() == name.casefold() for item in existing):
            raise VariableConflictError(
                f"{scope.display_name}中已存在环境变量“{name}”"
            )

    @classmethod
    def _new_variable(
        cls,
        name: str,
        value: str,
        scope: VariableScope,
        original_type: int | None = None,
    ) -> EnvironmentVariable:
        registry_type = original_type
        if registry_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            registry_type = winreg.REG_EXPAND_SZ if "%" in value else winreg.REG_SZ
        return EnvironmentVariable(
            name=name,
            value=value,
            scope=scope,
            registry_type=registry_type,
            sensitive=cls.is_sensitive_name(name),
        )

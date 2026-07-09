"""Windows 环境变量注册表访问服务。"""

from __future__ import annotations

import ctypes
import logging
import sys
import winreg

from model.environment_variable import EnvironmentVariable, VariableScope
from service.errors import AdministratorRequiredError, RegistryAccessError


class RegistryService:
    """封装 Windows 注册表读写与环境变更广播。"""

    USER_PATH = r"Environment"
    SYSTEM_PATH = (
        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
    )

    def read_variables(self, scope: VariableScope) -> list[EnvironmentVariable]:
        """读取指定作用域的全部环境变量，并保留原注册表值类型。"""
        root, path = self._registry_location(scope)
        variables: list[EnvironmentVariable] = []
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as key:
                index = 0
                while True:
                    try:
                        name, value, registry_type = winreg.EnumValue(key, index)
                    except OSError as error:
                        if error.winerror == 259:
                            break
                        raise
                    index += 1
                    if registry_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                        logging.warning(
                            "跳过不支持的注册表环境变量类型：变量=%s，类型=%s",
                            name,
                            registry_type,
                        )
                        continue
                    variables.append(
                        EnvironmentVariable(
                            name=name,
                            value=str(value),
                            scope=scope,
                            registry_type=registry_type,
                        )
                    )
        except PermissionError as error:
            raise RegistryAccessError(
                f"读取{scope.display_name}失败：没有注册表访问权限"
            ) from error
        except OSError as error:
            raise RegistryAccessError(
                f"读取{scope.display_name}失败：{error}"
            ) from error
        return variables

    def write_variable(
        self,
        variable: EnvironmentVariable,
        original_name: str | None = None,
    ) -> None:
        """写入变量；重命名失败时尽量回滚新名称，避免留下重复变量。"""
        self._ensure_write_permission(variable.scope)
        root, path = self._registry_location(variable.scope)
        access = winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE
        try:
            with winreg.OpenKey(root, path, 0, access) as key:
                winreg.SetValueEx(
                    key,
                    variable.name,
                    0,
                    variable.registry_type,
                    variable.value,
                )
                if original_name and original_name.casefold() != variable.name.casefold():
                    try:
                        winreg.DeleteValue(key, original_name)
                    except OSError as error:
                        # 新值已写入但旧值删除失败时撤销新值，保持原配置可用。
                        try:
                            winreg.DeleteValue(key, variable.name)
                        except OSError:
                            logging.error(
                                "环境变量重命名回滚失败：变量=%s，作用域=%s",
                                variable.name,
                                variable.scope.display_name,
                            )
                        raise error
        except PermissionError as error:
            raise self._permission_error(variable.scope, "写入") from error
        except OSError as error:
            raise RegistryAccessError(
                f"写入环境变量“{variable.name}”失败：{error}"
            ) from error

    def delete_variable(self, name: str, scope: VariableScope) -> None:
        """删除指定作用域中的环境变量。"""
        self._ensure_write_permission(scope)
        root, path = self._registry_location(scope)
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError as error:
            raise RegistryAccessError(f"环境变量“{name}”不存在，可能已被删除") from error
        except PermissionError as error:
            raise self._permission_error(scope, "删除") from error
        except OSError as error:
            raise RegistryAccessError(f"删除环境变量“{name}”失败：{error}") from error

    @staticmethod
    def is_administrator() -> bool:
        """检测当前 Windows 进程是否具有管理员权限。"""
        if sys.platform != "win32":
            return False
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False

    @staticmethod
    def broadcast_environment_change() -> None:
        """广播环境变更，通知支持 WM_SETTINGCHANGE 的 Windows 应用。"""
        if sys.platform != "win32":
            return

        hwnd_broadcast = 0xFFFF
        wm_setting_change = 0x001A
        smto_abort_if_hung = 0x0002
        result = ctypes.c_size_t()
        success = ctypes.windll.user32.SendMessageTimeoutW(
            hwnd_broadcast,
            wm_setting_change,
            0,
            ctypes.c_wchar_p("Environment"),
            smto_abort_if_hung,
            5000,
            ctypes.byref(result),
        )
        if not success:
            logging.warning("广播 Windows 环境变量变更失败，部分程序可能需要重启")

    def _ensure_write_permission(self, scope: VariableScope) -> None:
        if scope is VariableScope.SYSTEM and not self.is_administrator():
            raise AdministratorRequiredError(
                "修改系统变量需要管理员权限，请以管理员身份重新运行 EnvPilot"
            )

    @staticmethod
    def _permission_error(
        scope: VariableScope,
        action: str,
    ) -> RegistryAccessError:
        if scope is VariableScope.SYSTEM:
            return AdministratorRequiredError(
                f"{action}系统变量失败：需要管理员权限"
            )
        return RegistryAccessError(f"{action}用户变量失败：注册表访问被拒绝")

    @classmethod
    def _registry_location(
        cls,
        scope: VariableScope,
    ) -> tuple[int, str]:
        if scope is VariableScope.USER:
            return winreg.HKEY_CURRENT_USER, cls.USER_PATH
        return winreg.HKEY_LOCAL_MACHINE, cls.SYSTEM_PATH

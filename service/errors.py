"""EnvPilot 业务异常。"""


class EnvironmentServiceError(Exception):
    """可安全展示给用户的环境变量操作异常。"""


class ValidationError(EnvironmentServiceError):
    """环境变量输入不符合 Windows 约束。"""


class VariableConflictError(EnvironmentServiceError):
    """目标作用域中已经存在同名变量。"""


class RegistryAccessError(EnvironmentServiceError):
    """Windows 注册表访问失败。"""


class AdministratorRequiredError(RegistryAccessError):
    """操作系统变量需要管理员权限。"""

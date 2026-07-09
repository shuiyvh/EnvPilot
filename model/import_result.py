"""环境变量导入结果模型。"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class ImportResult:
    """汇总批量导入结果，失败项不包含变量值。"""

    succeeded: int = 0
    skipped: int = 0
    failures: list[str] = field(default_factory=list)

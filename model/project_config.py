"""项目配置分析领域模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ProjectConfigFile:
    """被扫描到的单个项目配置文件。"""

    path: Path
    relative_path: str
    content: str


@dataclass(frozen=True, slots=True)
class SensitiveFinding:
    """本地脱敏阶段识别出的敏感或风险配置项。"""

    placeholder: str
    file: str
    line: int
    reason: str
    original_value: str
    masked_line: str


@dataclass(slots=True)
class MaskedConfigBundle:
    """发送给模型前的脱敏配置包，真实值只保存在本机内存。"""

    files: list[ProjectConfigFile]
    masked_contents: dict[str, str]
    findings: list[SensitiveFinding] = field(default_factory=list)
    mapping: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EnvVariableSuggestion:
    """模型返回并经本地校验后的环境变量建议。"""

    name: str
    group: str
    source_file: str
    source_path: str
    description: str
    sensitive: bool
    required: bool
    default_value: str
    replacement: str
    value: str = ""


@dataclass(frozen=True, slots=True)
class ConfigRiskItem:
    """配置分析发现的风险项。"""

    level: str
    file: str
    path: str
    message: str


@dataclass(frozen=True, slots=True)
class ConfigAnalysisResult:
    """AI 配置分析结果。"""

    project_name: str
    project_prefix: str
    variables: list[EnvVariableSuggestion]
    risk_items: list[ConfigRiskItem]
    ignored_items: list[str]

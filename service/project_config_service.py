"""项目配置扫描、本地脱敏和 AI 分析服务。"""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime
from difflib import unified_diff
from pathlib import Path
from typing import Any

from model.project_config import (
    ConfigAnalysisResult,
    ConfigRiskItem,
    EnvVariableSuggestion,
    MaskedConfigBundle,
    ProjectConfigFile,
    SensitiveFinding,
)
from service.errors import EnvironmentServiceError


class ProjectConfigScanService:
    """扫描项目目录中适合分析的配置文件。"""

    SUPPORTED_NAMES = {
        ".env",
        ".env.development",
        ".env.production",
        ".env.local",
        "application.yml",
        "application.yaml",
        "application.properties",
        "bootstrap.yml",
        "bootstrap.yaml",
        "docker-compose.yml",
        "docker-compose.yaml",
        "nginx.conf",
        "settings.xml",
    }
    SUPPORTED_PATTERNS = (
        re.compile(r"application-[\w.-]+\.(?:yml|yaml|properties)$", re.IGNORECASE),
        re.compile(r"vite\.config\.[\w.]+$", re.IGNORECASE),
        re.compile(r"\.env\.[\w.-]+$", re.IGNORECASE),
    )
    IGNORED_DIRECTORIES = {
        ".git",
        ".idea",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "target",
    }

    def scan(self, target: Path) -> list[ProjectConfigFile]:
        if not target.exists():
            raise EnvironmentServiceError(f"项目路径不存在：{target}")
        paths = self._candidate_paths(target)
        files: list[ProjectConfigFile] = []
        root = target if target.is_dir() else target.parent
        for path in paths:
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                try:
                    content = path.read_text(encoding="utf-8-sig")
                except UnicodeError as error:
                    raise EnvironmentServiceError(
                        f"配置文件编码不是 UTF-8，无法分析：{path.name}"
                    ) from error
            except OSError as error:
                raise EnvironmentServiceError(f"读取配置文件失败：{error}") from error
            files.append(
                ProjectConfigFile(
                    path=path,
                    relative_path=str(path.relative_to(root)).replace("\\", "/"),
                    content=content,
                )
            )
        return files

    def _candidate_paths(self, target: Path) -> list[Path]:
        if target.is_file():
            if not self._is_supported(target):
                raise EnvironmentServiceError(f"暂不支持该配置文件：{target.name}")
            return [target]

        candidates: list[Path] = []
        for path in target.rglob("*"):
            if any(part in self.IGNORED_DIRECTORIES for part in path.parts):
                continue
            if path.is_file() and self._is_supported(path):
                candidates.append(path)
        return sorted(candidates, key=lambda item: str(item).casefold())

    def _is_supported(self, path: Path) -> bool:
        name = path.name
        if name in self.SUPPORTED_NAMES:
            return True
        return any(pattern.match(name) for pattern in self.SUPPORTED_PATTERNS)


class SensitiveMaskService:
    """在本机完成脱敏，模型只能看到占位符。"""

    SENSITIVE_KEYWORDS = {
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "access-key",
        "accesskey",
        "secret-key",
        "secretkey",
        "api-key",
        "apikey",
        "private-key",
        "client-secret",
        "authorization",
        "cookie",
        "session",
        "jdbc-url",
        "username",
    }
    CONTENT_PATTERNS = (
        ("Bearer Token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")),
        ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")),
        ("数据库连接串", re.compile(r"\b(?:jdbc:)?(?:mysql|postgresql|redis|mongodb)://[^\s\"']+")),
        ("URL 账号密码", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^@\s/]+@[^\s\"']+")),
        ("IP 和端口", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d{2,5}\b")),
        ("长随机字符串", re.compile(r"\b[A-Za-z0-9_/-]{32,}\b")),
    )

    def mask(self, files: list[ProjectConfigFile]) -> MaskedConfigBundle:
        bundle = MaskedConfigBundle(files=files, masked_contents={})
        for file in files:
            bundle.masked_contents[file.relative_path] = self._mask_content(
                file,
                bundle,
            )
        return bundle

    def add_manual_line(
        self,
        bundle: MaskedConfigBundle,
        relative_path: str,
        line_number: int,
    ) -> None:
        content = bundle.masked_contents.get(relative_path)
        if not content:
            raise EnvironmentServiceError(f"未找到配置文件：{relative_path}")
        lines = content.splitlines()
        if line_number < 1 or line_number > len(lines):
            raise EnvironmentServiceError("手动标记的行号超出文件范围")
        lines[line_number - 1] = self._mask_line_value(
            bundle,
            relative_path,
            line_number,
            lines[line_number - 1],
            "用户手动标记的遗漏敏感项",
        )
        bundle.masked_contents[relative_path] = "\n".join(lines)

    def _mask_content(
        self,
        file: ProjectConfigFile,
        bundle: MaskedConfigBundle,
    ) -> str:
        masked_lines: list[str] = []
        for line_number, line in enumerate(file.content.splitlines(), start=1):
            key = self._extract_key(line)
            if key and self._is_sensitive_key(key):
                masked_lines.append(
                    self._mask_line_value(
                        bundle,
                        file.relative_path,
                        line_number,
                        line,
                        f"敏感字段名：{key}",
                    )
                )
                continue
            masked_lines.append(
                self._mask_content_patterns(
                    bundle,
                    file.relative_path,
                    line_number,
                    line,
                )
            )
        return "\n".join(masked_lines)

    def _mask_line_value(
        self,
        bundle: MaskedConfigBundle,
        relative_path: str,
        line_number: int,
        line: str,
        reason: str,
    ) -> str:
        separator = ":" if ":" in line else "=" if "=" in line else ""
        if not separator:
            return self._replace_whole_line(bundle, relative_path, line_number, line, reason)
        prefix, value = line.split(separator, 1)
        original = value.strip().strip("\"'")
        if not original or original.startswith("__SENSITIVE_"):
            return line
        placeholder = self._next_placeholder(bundle, self._placeholder_kind(prefix))
        bundle.mapping[placeholder] = original
        masked_line = f"{prefix}{separator} {placeholder}" if separator == ":" else f"{prefix}={placeholder}"
        bundle.findings.append(
            SensitiveFinding(
                placeholder=placeholder,
                file=relative_path,
                line=line_number,
                reason=reason,
                original_value=original,
                masked_line=masked_line,
            )
        )
        return masked_line

    def _replace_whole_line(
        self,
        bundle: MaskedConfigBundle,
        relative_path: str,
        line_number: int,
        line: str,
        reason: str,
    ) -> str:
        placeholder = self._next_placeholder(bundle, "VALUE")
        bundle.mapping[placeholder] = line.strip()
        bundle.findings.append(
            SensitiveFinding(
                placeholder=placeholder,
                file=relative_path,
                line=line_number,
                reason=reason,
                original_value=line.strip(),
                masked_line=placeholder,
            )
        )
        return placeholder

    def _mask_content_patterns(
        self,
        bundle: MaskedConfigBundle,
        relative_path: str,
        line_number: int,
        line: str,
    ) -> str:
        masked = line
        for reason, pattern in self.CONTENT_PATTERNS:
            for match in list(pattern.finditer(masked)):
                value = match.group(0)
                if "__SENSITIVE_" in value:
                    continue
                placeholder = self._next_placeholder(bundle, "VALUE")
                bundle.mapping[placeholder] = value
                masked = masked.replace(value, placeholder, 1)
                bundle.findings.append(
                    SensitiveFinding(
                        placeholder=placeholder,
                        file=relative_path,
                        line=line_number,
                        reason=reason,
                        original_value=value,
                        masked_line=masked,
                    )
                )
        return masked

    def _next_placeholder(self, bundle: MaskedConfigBundle, kind: str) -> str:
        index = len(bundle.mapping) + 1
        return f"__SENSITIVE_{kind}_{index:03d}__"

    def _extract_key(self, line: str) -> str:
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//")):
            return ""
        match = re.match(r"([\w.-]+)\s*[:=]", stripped)
        return match.group(1) if match else ""

    def _is_sensitive_key(self, key: str) -> bool:
        normalized = key.replace("_", "-").casefold()
        compact = normalized.replace("-", "")
        tokens = {
            token
            for token in re.split(r"[.\-_\s]+", normalized)
            if token
        }
        return (
            normalized in self.SENSITIVE_KEYWORDS
            or compact in self.SENSITIVE_KEYWORDS
            or bool(tokens & self.SENSITIVE_KEYWORDS)
            or any(keyword in normalized for keyword in self.SENSITIVE_KEYWORDS)
        )

    def _placeholder_kind(self, key: str) -> str:
        normalized = re.sub(r"[^A-Za-z0-9]+", "_", key).strip("_").upper()
        if "PASS" in normalized or "PWD" in normalized:
            return "PASSWORD"
        if "USER" in normalized:
            return "USERNAME"
        if "TOKEN" in normalized:
            return "TOKEN"
        if "KEY" in normalized:
            return "KEY"
        return "VALUE"


class OpenAIConfigAnalysisService:
    """调用 OpenAI Responses API 生成环境变量建议。"""

    ENDPOINT = "https://api.openai.com/v1/responses"
    REQUEST_TIMEOUT_SECONDS = 60
    MAX_CONFIG_CHARACTERS = 500_000

    def analyze(
        self,
        api_key: str,
        model: str,
        project_name: str,
        project_prefix: str,
        bundle: MaskedConfigBundle,
        selected_files: list[str],
        base_url: str = "https://api.openai.com/v1",
        provider: str = "openai",
    ) -> ConfigAnalysisResult:
        if not api_key.strip():
            raise EnvironmentServiceError("请先在“设置 → AI 设置”中填写 API Key")
        if not base_url.strip():
            raise EnvironmentServiceError("请先在“设置 → AI 设置”中填写模型地址")
        config_characters = sum(
            len(bundle.masked_contents.get(relative_path, ""))
            for relative_path in selected_files
        )
        if config_characters > self.MAX_CONFIG_CHARACTERS:
            raise EnvironmentServiceError(
                "所选配置内容过大，请减少文件数量后重试"
            )
        payload = self._build_payload(model, project_name, project_prefix, bundle, selected_files)
        endpoint = base_url.rstrip("/")
        if provider in {"deepseek", "openai-compatible"}:
            return self._analyze_chat_completions(
                endpoint,
                api_key,
                model,
                project_name,
                project_prefix,
                bundle,
                selected_files,
                "deepseek-chat" if provider == "deepseek" else "gpt-4.1-mini",
            )
        request = urllib.request.Request(
            endpoint + "/responses",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.REQUEST_TIMEOUT_SECONDS,
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="ignore")
            raise EnvironmentServiceError(f"AI 分析请求失败：HTTP {error.code}，{detail}") from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise EnvironmentServiceError(f"AI 分析请求失败：{error}") from error
        return self._parse_result(
            data,
            project_name,
            project_prefix,
            bundle,
            selected_files,
        )

    def _analyze_chat_completions(
        self,
        endpoint: str,
        api_key: str,
        model: str,
        project_name: str,
        project_prefix: str,
        bundle: MaskedConfigBundle,
        selected_files: list[str],
        default_model: str,
    ) -> ConfigAnalysisResult:
        """兼容 DeepSeek 与 OpenAI 兼容服务的 Chat Completions 协议。"""
        response_payload = self._build_payload(
            model, project_name, project_prefix, bundle, selected_files
        )
        messages = [dict(message) for message in response_payload["input"]]
        schema = response_payload["text"]["format"]["schema"]
        messages[-1]["content"] += (
            "\n\n返回内容必须是单个 JSON 对象，并严格满足以下 Schema：\n"
            + json.dumps(schema, ensure_ascii=False)
        )
        request_payload = {
            "model": model.strip() or default_model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        request = urllib.request.Request(
            endpoint + "/chat/completions",
            data=json.dumps(request_payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.REQUEST_TIMEOUT_SECONDS,
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            return self._parse_result(
                {"output_text": content},
                project_name,
                project_prefix,
                bundle,
                selected_files,
            )
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise EnvironmentServiceError("模型返回内容不符合预期") from error
        except urllib.error.HTTPError as error:
            raise EnvironmentServiceError(f"AI 分析请求失败：HTTP {error.code}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise EnvironmentServiceError(f"AI 分析请求失败：{error}") from error

    def _build_payload(
        self,
        model: str,
        project_name: str,
        project_prefix: str,
        bundle: MaskedConfigBundle,
        selected_files: list[str],
    ) -> dict[str, Any]:
        file_text = "\n\n".join(
            f"### FILE: {relative_path}\n{bundle.masked_contents[relative_path]}"
            for relative_path in selected_files
            if relative_path in bundle.masked_contents
        )
        return {
            "model": model.strip() or "gpt-4.1-mini",
            "input": [
                {
                    "role": "system",
                    "content": (
                        "你是项目配置环境变量化助手。只能基于已脱敏配置结构生成建议，"
                        "不得要求或还原真实敏感值。返回必须符合 JSON Schema。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"项目名称：{project_name}\n变量前缀：{project_prefix}\n"
                        "请识别适合环境变量化的配置项，生成规范变量名、分组、说明、"
                        "默认值和 Spring/YAML 风格 replacement。变量名必须全大写并使用下划线。"
                        "如果配置值是 __SENSITIVE_*__ 占位符，defaultValue 必须返回该占位符，"
                        "replacement 不要包含真实值。\n\n"
                        f"{file_text}"
                    ),
                },
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "project_config_analysis",
                    "strict": True,
                    "schema": self._schema(),
                }
            },
        }

    def _schema(self) -> dict[str, Any]:
        variable_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "name": {"type": "string"},
                "group": {"type": "string"},
                "sourceFile": {"type": "string"},
                "sourcePath": {"type": "string"},
                "description": {"type": "string"},
                "sensitive": {"type": "boolean"},
                "required": {"type": "boolean"},
                "defaultValue": {"type": "string"},
                "replacement": {"type": "string"},
            },
            "required": [
                "name",
                "group",
                "sourceFile",
                "sourcePath",
                "description",
                "sensitive",
                "required",
                "defaultValue",
                "replacement",
            ],
        }
        risk_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "level": {"type": "string"},
                "file": {"type": "string"},
                "path": {"type": "string"},
                "message": {"type": "string"},
            },
            "required": ["level", "file", "path", "message"],
        }
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "projectName": {"type": "string"},
                "projectPrefix": {"type": "string"},
                "variables": {"type": "array", "items": variable_schema},
                "riskItems": {"type": "array", "items": risk_schema},
                "ignoredItems": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "projectName",
                "projectPrefix",
                "variables",
                "riskItems",
                "ignoredItems",
            ],
        }

    def _parse_result(
        self,
        data: dict[str, Any],
        project_name: str,
        project_prefix: str,
        bundle: MaskedConfigBundle,
        selected_files: list[str],
    ) -> ConfigAnalysisResult:
        text = data.get("output_text", "")
        if not text:
            text = self._extract_output_text(data)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            raise EnvironmentServiceError("AI 返回内容不是有效 JSON") from error
        variables = [
            self._parse_variable(item, project_prefix, bundle, selected_files)
            for item in payload.get("variables", [])
            if isinstance(item, dict)
        ]
        self._validate_suggestions(variables, bundle, selected_files)
        risks = [
            ConfigRiskItem(
                level=str(item.get("level", "")),
                file=str(item.get("file", "")),
                path=str(item.get("path", "")),
                message=str(item.get("message", "")),
            )
            for item in payload.get("riskItems", [])
            if isinstance(item, dict)
        ]
        return ConfigAnalysisResult(
            project_name=str(payload.get("projectName") or project_name),
            project_prefix=str(payload.get("projectPrefix") or project_prefix),
            variables=variables,
            risk_items=risks,
            ignored_items=[
                str(item) for item in payload.get("ignoredItems", []) if item
            ],
        )

    @staticmethod
    def _validate_suggestions(
        variables: list[EnvVariableSuggestion],
        bundle: MaskedConfigBundle,
        selected_files: list[str],
    ) -> None:
        """拒绝模型产生的冲突或越界来源，避免进入后续写入链路。"""
        names: set[str] = set()
        available_files = set(selected_files)
        for item in variables:
            key = item.name.casefold()
            if key in names:
                raise EnvironmentServiceError(f"AI 返回了重复环境变量：{item.name}")
            names.add(key)
            if item.source_file not in available_files:
                raise EnvironmentServiceError(
                    f"AI 返回了未选择的来源文件：{item.source_file}"
                )
            if not item.source_path:
                raise EnvironmentServiceError(f"AI 返回的变量缺少来源路径：{item.name}")
            if any(value in item.replacement for value in bundle.mapping.values()):
                raise EnvironmentServiceError("AI 返回内容疑似包含本地敏感值，已拒绝处理")

    def _parse_variable(
        self,
        item: dict[str, Any],
        project_prefix: str,
        bundle: MaskedConfigBundle,
        selected_files: list[str],
    ) -> EnvVariableSuggestion:
        name = self._normalize_variable_name(str(item.get("name", "")), project_prefix)
        if not name or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            raise EnvironmentServiceError("AI 返回了不合法的环境变量名称")
        replacement = str(item.get("replacement", "")).strip()
        default_value = str(item.get("defaultValue", "")).strip()
        source_file = self._resolve_source_file(
            str(item.get("sourceFile", "")).strip(),
            selected_files,
        )
        value = self._value_from_replacement(replacement, default_value, bundle)
        return EnvVariableSuggestion(
            name=name,
            group=str(item.get("group", "")).strip() or "项目配置",
            source_file=source_file,
            source_path=str(item.get("sourcePath", "")).strip(),
            description=str(item.get("description", "")).strip(),
            sensitive=bool(item.get("sensitive", False)),
            required=bool(item.get("required", False)),
            default_value=default_value,
            replacement=replacement,
            value=value,
        )

    @staticmethod
    def _resolve_source_file(source_file: str, selected_files: list[str]) -> str:
        """将模型返回的文件名安全映射回本次勾选文件的真实相对路径。"""
        normalized_source = source_file.replace("\\", "/").lstrip("./")
        normalized_selected = {
            item.replace("\\", "/").lstrip("./"): item
            for item in selected_files
        }
        for normalized, original in normalized_selected.items():
            if normalized.casefold() == normalized_source.casefold():
                return original

        source_name = Path(normalized_source).name.casefold()
        matches = [
            original
            for normalized, original in normalized_selected.items()
            if Path(normalized).name.casefold() == source_name
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise EnvironmentServiceError(
                f"AI 返回的来源文件存在同名冲突：{source_file}"
            )
        return source_file

    def _normalize_variable_name(self, name: str, project_prefix: str) -> str:
        normalized = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip()).upper().strip("_")
        prefix = re.sub(r"[^A-Za-z0-9_]+", "_", project_prefix.strip()).upper().strip("_")
        if prefix and normalized and not normalized.startswith(prefix + "_"):
            normalized = f"{prefix}_{normalized}"
        return normalized

    def _value_from_replacement(
        self,
        replacement: str,
        default_value: str,
        bundle: MaskedConfigBundle,
    ) -> str:
        for placeholder, original in bundle.mapping.items():
            if placeholder in replacement or placeholder == default_value:
                return original
        return default_value

    def _extract_output_text(self, data: dict[str, Any]) -> str:
        parts: list[str] = []
        for output in data.get("output", []):
            for content in output.get("content", []):
                if content.get("type") in {"output_text", "text"}:
                    parts.append(str(content.get("text", "")))
        return "".join(parts)


def default_project_prefix(project_name: str) -> str:
    """根据项目名生成默认环境变量前缀。"""
    prefix = re.sub(r"[^A-Za-z0-9]+", "_", project_name).upper().strip("_")
    return prefix or "PROJECT"


class ConfigArtifactService:
    """生成配置交付物，并以可预览、可备份的方式改写简单键值配置。"""

    def export_env_example(
        self,
        target: Path,
        suggestions: list[EnvVariableSuggestion],
    ) -> None:
        """导出不含真实敏感值的 .env.example 文件。"""
        lines = [
            f"{item.name}=" if item.sensitive else f"{item.name}={item.default_value}"
            for item in suggestions
        ]
        self._write_utf8(target, "\n".join(lines) + "\n")

    def export_markdown(
        self,
        target: Path,
        project_name: str,
        suggestions: list[EnvVariableSuggestion],
    ) -> None:
        """导出便于项目交接的环境变量说明。"""
        grouped: dict[str, list[EnvVariableSuggestion]] = {}
        for item in suggestions:
            grouped.setdefault(item.group or "项目配置", []).append(item)
        lines = [f"# {project_name} 环境变量配置", ""]
        for group, items in grouped.items():
            lines.extend([f"## {group}", "", "| 变量名 | 必填 | 默认值 | 说明 |", "|---|---:|---|---|"])
            for item in items:
                default = "无" if item.sensitive or not item.default_value else item.default_value
                required = "是" if item.required else "否"
                lines.append(f"| {item.name} | {required} | {default} | {item.description} |")
            lines.append("")
        self._write_utf8(target, "\n".join(lines))

    def build_rewrite_preview(
        self,
        suggestions: list[EnvVariableSuggestion],
        files: list[ProjectConfigFile],
    ) -> tuple[dict[Path, str], str]:
        """仅替换来源文件中唯一匹配的键值行，避免不确定的批量修改。"""
        by_path = {item.relative_path: item for item in files}
        changed: dict[Path, str] = {}
        diff_parts: list[str] = []
        for relative_path, source in by_path.items():
            related = [item for item in suggestions if item.source_file == relative_path]
            if not related:
                continue
            before = source.content
            after = before
            for item in related:
                key = item.source_path.rsplit(".", 1)[-1]
                # 限定行首键名；同一键出现多次时不改写，交由用户手动处理。
                pattern = re.compile(rf"^(?P<indent>\s*){re.escape(key)}(?P<sep>\s*[:=]).*$", re.MULTILINE)
                matches = list(pattern.finditer(after))
                if len(matches) != 1:
                    continue
                match = matches[0]
                replacement = f"{match.group('indent')}{key}{match.group('sep')} {item.replacement}"
                after = after[:match.start()] + replacement + after[match.end():]
            if after != before:
                changed[source.path] = after
                diff_parts.extend(unified_diff(before.splitlines(), after.splitlines(), fromfile=relative_path, tofile=relative_path, lineterm=""))
        return changed, "\n".join(diff_parts)

    def apply_rewrite(self, changes: dict[Path, str]) -> list[Path]:
        """先创建同目录时间戳备份，再写入已确认的改动。"""
        backups: list[Path] = []
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        for path, content in changes.items():
            backup = path.with_name(f"{path.name}.{stamp}.envpilot.bak")
            shutil.copy2(path, backup)
            backups.append(backup)
            self._write_utf8(path, content)
        return backups

    @staticmethod
    def _write_utf8(path: Path, content: str) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="")
        except OSError as error:
            raise EnvironmentServiceError(f"写入文件失败：{path.name}，{error}") from error


class AiConnectionService:
    """负责 AI 服务连通性检测与模型列表读取，不记录密钥。"""

    def test(self, base_url: str, api_key: str) -> str:
        models = self.models(base_url, api_key)
        return f"连接成功，可用模型 {len(models)} 个"

    def models(self, base_url: str, api_key: str) -> list[str]:
        if not base_url.strip() or not api_key.strip():
            raise EnvironmentServiceError("请填写模型地址和 API Key")
        endpoint = base_url.rstrip("/") + "/models"
        request = urllib.request.Request(
            endpoint,
            headers={"Authorization": f"Bearer {api_key.strip()}"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise EnvironmentServiceError(f"连接测试失败：HTTP {error.code}") from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise EnvironmentServiceError(f"连接测试失败：{error}") from error
        models = payload.get("data", [])
        return sorted(
            [str(item.get("id", "")) for item in models if isinstance(item, dict) and item.get("id")],
            key=str.casefold,
        )

# EnvPilot

面向开发者的 Windows 环境变量管理工具，使用 PySide6 和 Fluent Design 构建。

## 当前功能

- 读取、搜索、新增、编辑、复制和删除用户变量与系统变量
- 环境变量本地分组管理
- JSON 导入、导出及同名变量冲突处理
- 敏感变量脱敏和复制确认
- 常用开发工具 PATH 检测
- PyInstaller 单文件 Windows 可执行程序

## 运行

```powershell
.\.venv\Scripts\python.exe main.py
```

## 打包

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean EnvPilot.spec
```

构建结果位于 `dist\EnvPilot.exe`。详细说明见 [构建与发布](docs/构建与发布.md)，实施进度见 [开发任务清单](docs/开发任务清单.md)。

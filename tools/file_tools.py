"""
tools/file_tools.py — 文件读取工具

提供一个工具:
- read_file: 读取本地文本文件

限制操作范围为项目 data/ 目录，避免越权访问。
"""
from __future__ import annotations

from pathlib import Path
from langchain_core.tools import Tool


def build_file_tools() -> list[Tool]:
    return [_read_tool()]


def _safe_path(filename: str) -> Path:
    """将文件名限制在 data/ 目录内。"""
    from config import settings

    base = settings.ROOT_DIR / "data"
    base.mkdir(parents=True, exist_ok=True)
    # 阻止路径穿越攻击
    target = (base / filename).resolve()
    if not str(target).startswith(str(base.resolve())):
        raise ValueError(f"不允许访问 data/ 目录以外的路径: {filename}")
    return target


def _read_tool() -> Tool:
    def _read(filename: str) -> str:
        try:
            path = _safe_path(filename)
            if not path.exists():
                return f"文件不存在: {filename}"
            content = path.read_text(encoding="utf-8")
            if len(content) > 8000:
                content = content[:8000] + "\n...[内容过长，已截断]"
            return content
        except Exception as e:
            return f"读取失败: {e}"

    return Tool(
        name="read_file",
        func=_read,
        description=(
            "读取 data/ 目录下的文本文件内容。"
            "输入: 文件名（相对于 data/ 目录），例如 'notes.txt' 或 'docs/report.md'。"
        ),
    )

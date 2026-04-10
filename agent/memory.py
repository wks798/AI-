"""
agent/memory.py — 对话记忆管理
使用 LangGraph checkpointer 实现持久化多轮记忆。
支持 SQLite（持久）和 InMemory（临时）两种后端。
"""
from __future__ import annotations

from typing import Any
from langgraph.checkpoint.base import BaseCheckpointSaver


def get_checkpointer() -> BaseCheckpointSaver:
    """
    根据配置返回 checkpointer。
    - sqlite: 持久化到本地数据库文件
    - memory: 内存（重启后丢失）
    """
    from config import settings

    if settings.MEMORY_TYPE == "sqlite":
        return _sqlite_checkpointer(settings.MEMORY_DB_PATH)
    return _memory_checkpointer()


def _sqlite_checkpointer(db_path: Any) -> BaseCheckpointSaver:
    import sqlite3
    from pathlib import Path
    from langgraph.checkpoint.sqlite import SqliteSaver

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    # 直接传入 connection 对象，避免上下文管理器问题
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    return SqliteSaver(conn)


def _memory_checkpointer() -> BaseCheckpointSaver:
    from langgraph.checkpoint.memory import MemorySaver

    return MemorySaver()


def make_thread_config(thread_id: str) -> dict:
    """构造 LangGraph 运行时的 thread 配置（用于多用户/多会话隔离）。"""
    return {"configurable": {"thread_id": thread_id}}

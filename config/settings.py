"""
config/settings.py — 统一配置加载，从 .env 读取所有参数
"""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# 项目根目录
ROOT_DIR = Path(__file__).resolve().parent.parent

# 加载 .env
load_dotenv(ROOT_DIR / ".env")


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default)


# ── 模型选择 ───────────────────────────────────────────
ACTIVE_MODEL: str = _get("ACTIVE_MODEL", "deepseek")

# ── DeepSeek ───────────────────────────────────────────
DEEPSEEK_API_KEY: str = _get("DEEPSEEK_API_KEY")
DEEPSEEK_BASE_URL: str = _get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
DEEPSEEK_MODEL: str = _get("DEEPSEEK_MODEL", "deepseek-chat")

# ── Kimi ───────────────────────────────────────────────
KIMI_API_KEY: str = _get("KIMI_API_KEY")
KIMI_BASE_URL: str = _get("KIMI_BASE_URL", "https://api.moonshot.cn/v1")
KIMI_MODEL: str = _get("KIMI_MODEL", "moonshot-v1-8k")

# ── MiniMax ���───────────────────────────────────────────
MINIMAX_API_KEY: str = _get("MINIMAX_API_KEY")
MINIMAX_GROUP_ID: str = _get("MINIMAX_GROUP_ID")
MINIMAX_BASE_URL: str = _get("MINIMAX_BASE_URL", "https://api.minimax.chat/v1")
MINIMAX_MODEL: str = _get("MINIMAX_MODEL", "abab6.5s-chat")

# ── OpenAI ─────────────────────────────────────────────
OPENAI_API_KEY: str = _get("OPENAI_API_KEY")
OPENAI_BASE_URL: str = _get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL: str = _get("OPENAI_MODEL", "gpt-4o-mini")

# ── Claude ─────────────────��───────────────────────────
ANTHROPIC_API_KEY: str = _get("ANTHROPIC_API_KEY")
CLAUDE_MODEL: str = _get("CLAUDE_MODEL", "claude-sonnet-4-6")

# ── Embedding ──────────────────────────────────────────
EMBEDDING_PROVIDER: str = _get("EMBEDDING_PROVIDER", "local")
EMBEDDING_MODEL: str = _get("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")

# ── RAG ────────────────────────────────────────────────
VECTORSTORE_PATH: Path = ROOT_DIR / _get("VECTORSTORE_PATH", "data/vectorstore")
DOCS_PATH: Path = ROOT_DIR / _get("DOCS_PATH", "data/docs")
CHUNK_SIZE: int = int(_get("CHUNK_SIZE", "500"))
CHUNK_OVERLAP: int = int(_get("CHUNK_OVERLAP", "50"))
RETRIEVER_K: int = int(_get("RETRIEVER_K", "4"))

# ── 工具 ───────────────────────────────────────────────
TAVILY_API_KEY: str = _get("TAVILY_API_KEY")
SERPAPI_API_KEY: str = _get("SERPAPI_API_KEY")
QWEATHER_API_KEY: str = _get("QWEATHER_API_KEY")
AMAP_API_KEY: str = _get("AMAP_API_KEY")
FEISHU_APP_ID: str = _get("FEISHU_APP_ID")
FEISHU_APP_SECRET: str = _get("FEISHU_APP_SECRET")
FEISHU_WEBHOOK_URL: str = _get("FEISHU_WEBHOOK_URL")

# ── 记忆 ───────────────────────────────────────────────
MEMORY_TYPE: str = _get("MEMORY_TYPE", "sqlite")
MEMORY_DB_PATH: Path = ROOT_DIR / _get("MEMORY_DB_PATH", "data/memory.db")

# ── 应用 ───────────────────────────────────────────────
LOG_LEVEL: str = _get("LOG_LEVEL", "INFO")
MAX_ITERATIONS: int = int(_get("MAX_ITERATIONS", "10"))
TEMPERATURE: float = float(_get("TEMPERATURE", "0.7"))

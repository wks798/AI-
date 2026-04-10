"""
agent/models.py — 多模型工厂
支持: DeepSeek | Kimi | MiniMax | OpenAI | Claude
"""
from __future__ import annotations

from typing import Literal
from langchain_core.language_models import BaseChatModel

ModelName = Literal["deepseek", "kimi", "minimax", "openai", "claude"]


def get_llm(model: ModelName | None = None, **kwargs) -> BaseChatModel:
    """
    根据名称返回对应的 LangChain ChatModel 实例。
    model 为 None 时使用 settings.ACTIVE_MODEL。
    """
    from config import settings

    name = (model or settings.ACTIVE_MODEL).lower()
    temperature = kwargs.pop("temperature", settings.TEMPERATURE)

    if name == "deepseek":
        return _deepseek(temperature, **kwargs)
    elif name == "kimi":
        return _kimi(temperature, **kwargs)
    elif name == "minimax":
        return _minimax(temperature, **kwargs)
    elif name == "openai":
        return _openai(temperature, **kwargs)
    # elif name == "claude":
    #     return _claude(temperature, **kwargs)
    else:
        raise ValueError(
            f"未知模型: {name!r}，可选: deepseek | kimi | minimax | openai | claude"
        )


# ── 各模型实现 ─────────────────────────────────────────

def _deepseek(temperature: float, **kwargs) -> BaseChatModel:
    from config import settings
    from langchain_openai import ChatOpenAI

    if not settings.DEEPSEEK_API_KEY:
        raise ValueError("DEEPSEEK_API_KEY 未配置，请在 .env 中填写")

    return ChatOpenAI(
        model=settings.DEEPSEEK_MODEL,
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
        temperature=temperature,
        **kwargs,
    )


def _kimi(temperature: float, **kwargs) -> BaseChatModel:
    from config import settings
    from langchain_openai import ChatOpenAI

    if not settings.KIMI_API_KEY:
        raise ValueError("KIMI_API_KEY 未配置，请在 .env 中填写")

    return ChatOpenAI(
        model=settings.KIMI_MODEL,
        api_key=settings.KIMI_API_KEY,
        base_url=settings.KIMI_BASE_URL,
        temperature=temperature,
        **kwargs,
    )


def _minimax(temperature: float, **kwargs) -> BaseChatModel:
    """
    MiniMax 兼容 OpenAI 协议，通过 group_id 鉴权。
    """
    from config import settings
    from langchain_openai import ChatOpenAI

    if not settings.MINIMAX_API_KEY:
        raise ValueError("MINIMAX_API_KEY 未配置，请在 .env 中填写")

    # MiniMax 需要在 URL 中携带 GroupId
    base_url = (
        f"{settings.MINIMAX_BASE_URL}/text/chatcompletion_v2"
        if "chatcompletion_v2" not in settings.MINIMAX_BASE_URL
        else settings.MINIMAX_BASE_URL
    )

    return ChatOpenAI(
        model=settings.MINIMAX_MODEL,
        api_key=settings.MINIMAX_API_KEY,
        base_url=base_url,
        temperature=temperature,
        default_headers={"GroupId": settings.MINIMAX_GROUP_ID},
        **kwargs,
    )


def _openai(temperature: float, **kwargs) -> BaseChatModel:
    from config import settings
    from langchain_openai import ChatOpenAI

    if not settings.OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY 未配置，请在 .env 中填写")

    return ChatOpenAI(
        model=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
        temperature=temperature,
        **kwargs,
    )



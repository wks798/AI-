"""
tools/search.py — 网络搜索工具

优先使用 Tavily（免费额度充足）；
若未配置则降级到 Wikipedia 搜索。
"""
from __future__ import annotations

from langchain_core.tools import Tool


def build_search_tool() -> Tool:
    """返回可用的搜索工具（Tavily → Wikipedia 降级）。"""
    from config import settings

    if settings.TAVILY_API_KEY:
        return _tavily_tool(settings.TAVILY_API_KEY)

    print("[Tools] Tavily 未配置，使用 Wikipedia 搜索")
    return _wikipedia_tool()


def _tavily_tool(api_key: str) -> Tool:
    from tavily import TavilyClient

    client = TavilyClient(api_key=api_key)

    def _search(query: str) -> str:
        result = client.search(query=query, max_results=5)
        if not result.get("results"):
            return "未找到相关搜索结果。"
        lines = []
        for r in result["results"]:
            lines.append(f"标题: {r.get('title', '')}\n摘要: {r.get('content', '')}\n链接: {r.get('url', '')}")
        return "\n\n---\n\n".join(lines)

    return Tool(
        name="web_search",
        func=_search,
        description=(
            "使用 Tavily 搜索引擎查询互联网上的最新信息。"
            "适合查询新闻、实时数据、未知事件等。"
            "输入: 搜索查询字符串（支持中英文）"
        ),
    )


def _wikipedia_tool() -> Tool:
    import wikipedia

    wikipedia.set_lang("zh")

    def _search(query: str) -> str:
        try:
            results = wikipedia.search(query, results=3)
            if not results:
                return "Wikipedia 未找到相关内容。"
            summary = wikipedia.summary(results[0], sentences=5)
            return f"Wikipedia: {results[0]}\n\n{summary}"
        except Exception as e:
            return f"Wikipedia 搜索失败: {e}"

    return Tool(
        name="wikipedia_search",
        func=_search,
        description=(
            "在 Wikipedia 中搜索百科知识。"
            "适合查询历史、科学、人物、地理等知识性问题。"
            "输入: 搜索关键词"
        ),
    )

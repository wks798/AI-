"""
tools/__init__.py — 工具注册入口

所有工具在这里统一收集，供 agent/core.py 使用。
"""
from __future__ import annotations

from langchain_core.tools import BaseTool

from tools.amap import build_amap_tools
from tools.feishu import build_feishu_tools
from tools.file_tools import build_file_tools
from tools.hotel import build_hotel_tools
from tools.scenic import build_scenic_tool
from tools.search import build_search_tool
from tools.train_ticket import build_train_ticket_tool
from tools.weather import build_weather_tool


def get_all_tools(enable_rag: bool = True, enable_xhs: bool = True) -> list[BaseTool]:
    """
    收集所有可用工具。

    参数:
        enable_rag: 是否加载 RAG 知识库检索工具
        enable_xhs: 是否加载小红书爬取工具
    返回:
        工具列表（供 build_agent 使用）
    """
    tools: list[BaseTool] = []

    # 1. 搜索
    tools.append(build_search_tool())

    # 2. 文件读取
    tools.extend(build_file_tools())

    # 3. 天气查询
    tools.append(build_weather_tool())

    # 4. 高德地图（位置搜索 + 路况 + 公交换乘）
    tools.extend(build_amap_tools())

    # 5. 12306 实时余票
    tools.append(build_train_ticket_tool())

    # 6. 酒店搜索
    tools.extend(build_hotel_tools())

    # 7. 旅游景点搜索
    tools.append(build_scenic_tool())

    # 8. 飞书机器人
    tools.extend(build_feishu_tools())

    # 9. 小红书爬取（可选，需安装 playwright）
    if enable_xhs:
        try:
            from tools.xiaohongshu import build_xiaohongshu_tool
            tools.append(build_xiaohongshu_tool())
        except ImportError:
            print("[Tools] playwright 未安装，小红书工具已跳过（pip install playwright && playwright install chromium）")

    # 10. RAG 知识库（可选）
    if enable_rag:
        from rag.retriever import build_rag_tool

        rag_tool = build_rag_tool()
        if rag_tool:
            tools.append(rag_tool)

    print(f"[Tools] 已加载 {len(tools)} 个工具: {[t.name for t in tools]}")
    return tools

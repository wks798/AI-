"""
main.py — 挂壁Agent 交互式终端入口

用法:
    python main.py                      # 使用 .env 默认模型
    python main.py --model kimi         # 指定模型
    python main.py --model deepseek --no-rag  # 关闭 RAG
    python main.py --rebuild-rag        # 重建向量库后启动
"""
from __future__ import annotations

import argparse
import sys
import uuid

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt

from agent.core import build_agent
from agent.memory import make_thread_config
from tools import get_all_tools

console = Console()

BANNER = """
╔══════════════════════════════════════╗
║       挂壁 Agent  v1.0               ║
║  LangGraph + RAG + Multi-Model       ║
╚══════════════════════════════════════╝
输入 /help 查看命令，/exit 退出
"""

MULTI_BANNER = """
╔══════════════════════════════════════╗
║    挂壁 Agent  v1.0  【多头模式】    ║
║  Planner → Worker×N → Aggregator    ║
╚══════════════════════════════════════╝
输入 /help 查看命令，/exit 退出
"""


def parse_args():
    parser = argparse.ArgumentParser(description="挂壁Agent")
    parser.add_argument(
        "--model",
        default=None,
        choices=["deepseek", "kimi", "minimax", "openai", "claude"],
        help="指定使用的模型（默认读 .env ACTIVE_MODEL）",
    )
    parser.add_argument(
        "--no-rag",
        action="store_true",
        help="关闭 RAG 知识库工具",
    )
    parser.add_argument(
        "--rebuild-rag",
        action="store_true",
        help="强制重建向量库",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        help="指定会话 ID（用于继续历史对话）",
    )
    parser.add_argument(
        "--multi",
        action="store_true",
        help="启用多头 Agent 模式（Planner + 并行 Worker + Aggregator）",
    )
    parser.add_argument(
        "--executor-model",
        default=None,
        choices=["deepseek", "kimi", "minimax", "openai", "claude"],
        help="多头模式中聚合者使用的模型（默认与 --model 相同）",
    )
    return parser.parse_args()


def _print_help():
    console.print(Panel(
        "[bold]/exit[/]   退出程序\n"
        "[bold]/new[/]    开启新会话（清空历史）\n"
        "[bold]/model[/]  查看当前模型\n"
        "[bold]/rag[/]    重新加载知识库\n"
        "[bold]/help[/]   显示此帮助",
        title="命令列表",
        border_style="cyan",
    ))


def run_chat(agent, thread_config: dict, model_name: str):
    console.print(f"[dim]当前模型: {model_name} | 会话ID: {thread_config['configurable']['thread_id']}[/]")

    while True:
        try:
            user_input = Prompt.ask("\n[bold green]你[/]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]已退出[/]")
            break

        if not user_input:
            continue

        # 内置命令
        if user_input.lower() in ("/exit", "/quit", "exit", "quit"):
            console.print("[dim]再见！[/]")
            break
        if user_input == "/help":
            _print_help()
            continue
        if user_input == "/model":
            console.print(f"[cyan]当前模型: {model_name}[/]")
            continue
        if user_input == "/new":
            new_id = str(uuid.uuid4())[:8]
            thread_config = make_thread_config(new_id)
            console.print(f"[cyan]新会话已开启，ID: {new_id}[/]")
            continue

        # 调用 Agent
        try:
            console.print()
            with console.status("[bold cyan]思考中...[/]", spinner="dots"):
                result = agent.invoke(
                    {"messages": [("human", user_input)]},
                    config=thread_config,
                )

            last_msg = result["messages"][-1]
            content = last_msg.content if hasattr(last_msg, "content") else str(last_msg)

            console.print(Panel(
                Markdown(content),
                title="[bold blue]挂壁Agent[/]",
                border_style="blue",
                expand=False,
            ))

        except KeyboardInterrupt:
            console.print("\n[yellow]已中断当前请求[/]")
        except Exception as e:
            console.print(f"[red]错误: {e}[/]")


def main():
    args = parse_args()
    console.print(MULTI_BANNER if args.multi else BANNER, style="bold cyan")

    # 重建向量库
    if args.rebuild_rag:
        console.print("[yellow]正在重建向量库...[/]")
        from rag.vectorstore import get_or_build_vectorstore
        get_or_build_vectorstore(force_rebuild=True)

    # 加载工具
    with console.status("[cyan]加载工具中...[/]"):
        tools = get_all_tools(enable_rag=not args.no_rag)

    # 构建 Agent
    with console.status("[cyan]初始化 Agent...[/]"):
        if args.multi:
            from agent.multi_agent import build_multi_agent
            agent = build_multi_agent(
                tools=tools,
                planner_model=args.model,
                executor_model=args.executor_model,
            )
        else:
            agent = build_agent(tools=tools, model=args.model)

    # 会话配置
    thread_id = args.thread_id or str(uuid.uuid4())[:8]
    thread_config = make_thread_config(thread_id)

    from config import settings
    model_name = args.model or settings.ACTIVE_MODEL

    console.print(f"[green]✓ Agent 已就绪[/]")

    run_chat(agent, thread_config, model_name)


if __name__ == "__main__":
    main()

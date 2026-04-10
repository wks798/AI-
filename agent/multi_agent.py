"""
agent/multi_agent.py — 多头 Agent（规划者 + 并行执行者）

图结构:
  START → planner → worker×N (并行) → aggregator → END

- Planner : 分析用户意图，通过结构化输出分解为可并行的子任务
- Worker  : 直接调用工具，无需 LLM（省去一次推理延迟）
- Aggregator: 汇总全部子任务结果，生成最终回复

并行加速原理:
  总延迟 ≈ Planner耗时 + max(Worker1, Worker2, ..., WorkerN耗时)
  而非串行的 Planner + Worker1 + Worker2 + ... + WorkerN
"""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, Send
from pydantic import BaseModel, Field

from agent.memory import get_checkpointer
from agent.models import ModelName, get_llm


# ── Pydantic 模型（供 Planner 结构化输出）──────────────────────
class SubTask(BaseModel):
    task_id: str = Field(description="子任务唯一标识，使用 task_1, task_2, ... 格式")
    tool_name: str = Field(
        description=(
            "要调用的工具名称，必须是可用工具列表中的名字。"
            "若用户问题无需任何工具，则填 'direct_answer'。"
        )
    )
    description: str = Field(description="子任务用途的简短描述，供最终汇总时使用")
    tool_input: str = Field(
        description=(
            "传递给工具的输入字符串，格式必须符合该工具的要求。"
            "若 tool_name 为 direct_answer，则填写直接回答内容。"
        )
    )


class Plan(BaseModel):
    subtasks: list[SubTask] = Field(description="并行执行的子任务列表，至少含 1 个")
    synthesis_guide: str = Field(
        description="聚合时的输出组织要求，如格式、侧重点等"
    )


# ── State 定义 ────────────────────────────────────────────���───

class TaskResult(TypedDict):
    task_id: str
    description: str
    result: str


class MultiAgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    subtasks: list[SubTask]
    task_results: Annotated[list[TaskResult], operator.add]
    synthesis_guide: str


# Worker 节点通过 Send 接收的局部状态
class WorkerState(TypedDict):
    task: SubTask


# ── 提示词 ───────────────────────────────────────────────────

_PLANNER_SYSTEM = """\
你是任务规划助手。分析用户请求，将其分解为互相独立、可并行执行的子任务列表。

【规则】
1. 每个子任务调用一个工具，子任务之间无依赖，可同时执行。
2. tool_input 是传给工具的完整字符串，格式必须符合工具的输入规范。
3. 若用户问题无需调用工具（纯知识问答），则创建单个 tool_name="direct_answer" 的子任务，
   tool_input 填写直接回答内容。
4. task_id 使用 task_1, task_2, ... 格式；description 用中文简述用途。

【可用工具及输入格式】
{tool_descriptions}

【旅游规划示例】
用户: "帮我规划后天从上海去北京3天的行程"
子任务:
  task_1 → train_ticket_query: "上海 到 北京 后天 G"
  task_2 → train_ticket_query: "北京 到 上海 大后天 G"
  task_3 → weather_query: "北京 未来3天"
  task_4 → scenic_search: "北京 热门景点"
  task_5 → hotel_nearby: "北京 天安门 标准"
synthesis_guide: "按旅游规划格式整合，包含往返交通/天气/景点/住宿/费用预算"
"""

_AGGREGATOR_SYSTEM = """\
你是「挂壁Agent」，一个聪明、实用的 AI 助手。
根据各子任务的工具查询结果，为用户生成完整、结构化的回复。
所有价格、余票等数据来自工具查询结果，标注"参考"或"约"字样。
"""


# ── 构建多头 Agent ─────────────────────────────────────────────

def build_multi_agent(
    tools: list[BaseTool],
    planner_model: ModelName | None = None,
    executor_model: ModelName | None = None,
) -> "CompiledGraph":
    """
    构建多头 Agent 图（规划者 + 并行执行者 + 聚合者）。

    参数:
        tools         : 工具列表（来自 tools/ 模块）
        planner_model : 规划者使用的模型（None 则读 .env ACTIVE_MODEL）
        executor_model: 聚合者使用的模型（None 则与 planner_model 相同）
    返回:
        已编译的 LangGraph 图
    """
    tool_map: dict[str, BaseTool] = {t.name: t for t in tools}

    # 构建工具描述（只取每个工具 description 的第一行，避免提示词过长）
    tool_descriptions = "\n".join(
        f"- {t.name}: {t.description.splitlines()[0][:100]}"
        for t in tools
    )

    planner_llm = get_llm(planner_model).with_structured_output(Plan, method="function_calling")
    aggregator_llm = get_llm(executor_model or planner_model)

    # ── Planner 节点 ──────────────────────────────────────────
    def planner_node(state: MultiAgentState) -> Command:
        system = _PLANNER_SYSTEM.format(tool_descriptions=tool_descriptions)
        messages = [SystemMessage(content=system)] + list(state["messages"])
        plan: Plan = planner_llm.invoke(messages)

        print(f"\n[Planner] 已分解为 {len(plan.subtasks)} 个并行子任务:")
        for t in plan.subtasks:
            print(f"  {t.task_id}: [{t.tool_name}] {t.description}")

        sends = [Send("worker", {"task": task}) for task in plan.subtasks]
        return Command(
            update={
                "subtasks": plan.subtasks,
                "synthesis_guide": plan.synthesis_guide,
            },
            goto=sends,
        )

    # ── Worker 节点（直接调用工具，无 LLM）──────────────────
    def worker_node(state: WorkerState) -> dict:
        task = state["task"]
        print(f"  [Worker:{task.task_id}] 执行 {task.tool_name}({task.tool_input[:50]}...)")

        if task.tool_name == "direct_answer":
            result = task.tool_input
        else:
            tool = tool_map.get(task.tool_name)
            if tool is None:
                result = f"[错误] 工具 '{task.tool_name}' 不存在，可用: {list(tool_map.keys())}"
            else:
                try:
                    result = str(tool.invoke(task.tool_input))
                except Exception as e:
                    result = f"[工具执行错误] {e}"

        print(f"  [Worker:{task.task_id}] 完成，结果长度 {len(result)} 字")
        return {
            "task_results": [
                TaskResult(
                    task_id=task.task_id,
                    description=task.description,
                    result=result,
                )
            ]
        }

    # ── Aggregator 节点 ───────────────────────────────────────
    def aggregator_node(state: MultiAgentState) -> dict:
        # 只取本轮子任务的结果（task_results 使用 operator.add 跨轮累积，
        # 通过 subtasks 长度截取最新一批）
        n = len(state.get("subtasks", []))
        latest = state["task_results"][-n:] if n else state["task_results"]

        # 按 task_id 排序，保持输出顺序一致
        latest_sorted = sorted(latest, key=lambda r: r["task_id"])

        results_text = "\n\n".join(
            f"【{r['description']}】\n{r['result']}"
            for r in latest_sorted
        )
        guide = state.get("synthesis_guide") or "请综合以上信息为用户提供完整回复。"

        synthesis_prompt = (
            f"以下是各子任务的查询结果：\n\n{results_text}\n\n"
            f"组织要求：{guide}\n\n"
            f"请根据以上信息，生成完整的回复。"
        )

        print(f"\n[Aggregator] 汇总 {len(latest_sorted)} 个子任务结果，生成回复...")
        response = aggregator_llm.invoke([
            SystemMessage(content=_AGGREGATOR_SYSTEM),
            *list(state["messages"]),
            HumanMessage(content=synthesis_prompt),
        ])
        return {"messages": [response]}

    # ── 构图 ──────────────────────────────────────────────────
    graph = StateGraph(MultiAgentState)
    graph.add_node("planner", planner_node)
    graph.add_node("worker", worker_node)
    graph.add_node("aggregator", aggregator_node)

    graph.add_edge(START, "planner")
    # planner 通过 Command(goto=[Send(...)]) 动态扇出到 worker
    graph.add_edge("worker", "aggregator")
    graph.add_edge("aggregator", END)

    checkpointer = get_checkpointer()
    return graph.compile(checkpointer=checkpointer)

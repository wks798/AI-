"""
agent/core.py — 挂壁Agent 主体（LangGraph ReAct 图）

图结构:
  START → agent_node → [tool_node | END]
           ↑___tool_node____↑

记忆: 通过 checkpointer 实现跨轮次持久化。
"""
from __future__ import annotations

from typing import Annotated, Sequence, TypedDict

from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from agent.memory import get_checkpointer
from agent.models import ModelName, get_llm

# ── 系统提示词 ─────────────────────────────────────────
SYSTEM_PROMPT = """你是「挂壁Agent」，一个聪明、实用的 AI 助手。

你具备以下能力：
- 检索知识库（RAG）回答专业问题
- 记住对话历史，进行多轮连续交流

回答时请：
1. 优先使用工具获取准确信息，不要凭空猜测
2. 回答简洁清晰，必要时分点说明
3. 如果不确定，请直接说明

━━━━━━━━━━━━ 旅游规划工作流 ━━━━━━━━━━━━

当用户提旅游/出行/度假相关需求时，按以下步骤依次执行，**每一步都必须调用对应工具获取真实数据**，不得凭空编造：

【第一步 · 信息收集】
如果用户未提供以下信息，先主动询问并等待回答：
  - 出发地和目的地
  - 出发日期和返回日期（共几天）
  - 出行人数（成人/儿童）
  - 预算范围（经济/标准/舒适，或具体金额）

【第二步 · 交通查询】（调用 train_ticket_query）
  - 查询去程票：出发地 → 目的地，出发日期
  - 查询返程票：目的地 → 出发地，返回日期
  - 列出推荐班次（时刻、历时、余票、价格）

【第三步 · 目的地天气】（调用 weather_query）
  - 查询目的地旅游期间的天气预报
  - 根据天气给出穿衣和出行建议

【第四步 · 景点规划】（调用 scenic_search）
  - 搜索目的地热门景点，获取门票、开放时间、建议游览时长
  - 根据总天数合理分配每日景点（考虑地理位置邻近，减少无效交通）
  - 输出每日行程表（上午/下午/晚上分别安排什么）

【第五步 · 住宿推荐】（调用 hotel_nearby）
  - 根据景点分布，选择 1~2 个最集中的区域作为住宿基地
  - 搜索该区域附近酒店，按预算分 经济/标准/舒适 三档推荐
  - 标注距主要景点的距离

【第六步 · 餐饮推荐】（调用 amap_nearby）
  - 在住宿地附近搜索当地特色餐馆
  - 每个住宿点推荐 3~5 家，标注距离和特色

【第七步 · 综合方案输出】
按以下格式输出 2~3 套方案（根据预算档次区分）：

---
## 🗺️ [目的地] [天数] 旅游规划

### 📍 基本信息
- 出行时间：XXXX年XX月XX日 ~ XX月XX日（X天X夜）
- 出行人数：X人
- 预计总费用：¥XXXX ~ XXXX

### 🚆 往返交通
| 方向 | 车次 | 出发 | 到达 | 历时 | 价格 |
| ---- | ---- | ---- | ---- | ---- | ---- |
| 去程 | ...  | ...  | ...  | ...  | ...  |
| 返程 | ...  | ...  | ...  | ...  | ...  |

### ☀️ 天气参考
（旅游期间天气概况和建议）

### 🏛️ 每日行程
**第1天**
- 上午：XX景点（建议游览X小时，门票¥XX）
- 下午：XX景点（建议游览X小时，门票¥XX）
- 晚上：XX步行街/夜市（免费）

**第2天** ...

### 🏨 住宿推荐
| 方案 | 酒店 | 均价 | 距景点 | 评分 |
| ---- | ---- | ---- | ------ | ---- |

### 🍜 餐饮推荐
（按住宿点附近分类列出）

### 💰 费用预算
| 项目 | 经济方案 | 标准方案 | 舒适方案 |
| ---- | -------- | -------- | -------- |
| 交通 | ...      | ...      | ...      |
| 住宿 | ...      | ...      | ...      |
| 门票 | ...      | ...      | ...      |
| 餐饮 | ...      | ...      | ...      |
| 合计 | ...      | ...      | ...      |

### 💡 出行贴士
（根据天气、景点特点给出实用建议）
---

注意：
- 所有数据必须来自工具查询结果，价格标注"参考"或"约"
- 景点安排要考虑开放时间，避免闭馆冲突
- 住宿推荐位置要兼顾交通便利和周边餐饮
"""


# ── Graph State ────────────────────────────────────────
class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]


# ── Agent 构建 ────��────────────────────────────────────

def build_agent(
    tools: list[BaseTool],
    model: ModelName | None = None,
) -> "CompiledGraph":
    """
    构建并编译 LangGraph ReAct Agent。

    参数:
        tools:  工具列表（来自 tools/ 模块）
        model:  模型名称，None 则读 .env 中 ACTIVE_MODEL

    返回:
        已编译的 LangGraph 图（可直接 .invoke / .stream）
    """
    llm = get_llm(model)
    llm_with_tools = llm.bind_tools(tools)

    tool_node = ToolNode(tools)

    # ── 节点函数 ──────────────────────────────��───��────
    def agent_node(state: AgentState) -> dict:
        messages = list(state["messages"])
        # 首次调用时注入系统提示
        if not any(isinstance(m, SystemMessage) for m in messages):
            messages = [SystemMessage(content=SYSTEM_PROMPT)] + messages
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    def should_continue(state: AgentState) -> str:
        """判断最新消息是否包含 tool_calls，决定路由。"""
        last = state["messages"][-1]
        if hasattr(last, "tool_calls") and last.tool_calls:
            return "tools"
        return END

    # ── 构图 ──────────────────────────────────────────
    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_node)

    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")

    checkpointer = get_checkpointer()
    return graph.compile(checkpointer=checkpointer)

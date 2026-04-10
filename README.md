# 挂壁Agent 使用文档

## 项目简介

挂壁Agent 是一个基于 LangGraph + RAG + 多模型的智能体框架，支持多种大语言模型（DeepSeek、Kimi、MiniMax、OpenAI、Claude），集成了丰富的工具能力和知识库检索功能。

**核心特性：**
- 多模型支持：灵活切换 DeepSeek / Kimi / MiniMax / OpenAI / Claude
- RAG 知识库：基于 ChromaDB 的文档检索增强
- 丰富工具集：搜索、天气、地图、小红书、飞书、文件操作等
- 多头模式：Planner → Worker×N → Aggregator 并行处理
- 会话记忆：基于 SQLite 的持久化对话历史
- 灵动岛界面：PyQt5 实现的桌面悬浮交互窗口

---

## 快速开始

### 1. 环境准备

**系统要求：**
- Python 3.9+
- Windows / macOS / Linux

**安装依赖：**
```bash
pip install -r requirements.txt

# 如需使用小红书爬虫工具，还需安装浏览器驱动
playwright install chromium
```

### 2. ��置 API Key

复制 `.env` 文件并填写你的 API 密钥：

```bash
# 选择默认模型（可选：deepseek | kimi | minimax | openai | claude）
ACTIVE_MODEL=deepseek

# 填写对应模型的 API Key
DEEPSEEK_API_KEY=sk-your-key-here
KIMI_API_KEY=sk-your-key-here
MINIMAX_API_KEY=sk-your-key-here
OPENAI_API_KEY=sk-your-key-here
ANTHROPIC_API_KEY=sk-your-key-here

# 工具 API Key（可选）
TAVILY_API_KEY=tvly-your-key-here      # 搜索工具
QWEATHER_API_KEY=your-key-here         # 和风天气（不填则用 wttr.in）
AMAP_API_KEY=your-key-here             # 高德地图
FEISHU_APP_ID=cli-your-id              # 飞书机器人
FEISHU_APP_SECRET=your-secret
```

### 3. 启动 Agent

**基础用法：**
```bash
# 使用 .env 中的默认模型
python main.py

# 指定模型
python main.py --model kimi
python main.py --model deepseek

# 关闭 RAG 知识库
python main.py --no-rag

# 重建向量库
python main.py --rebuild-rag
```

**多头模式（并行处理）：**
```bash
# 启用 Planner + Worker + Aggregator 架构
python main.py --multi

# 指定不同模型
python main.py --multi --model deepseek --executor-model kimi
```

**继续历史会话：**
```bash
python main.py --thread-id abc123
```

---

## 使用指南

### 终端交互模式

启动后进入交互式终端：

```
╔══════════════════════════════════════╗
║       挂壁 Agent  v1.0               ║
║  LangGraph + RAG + Multi-Model       ║
╚══════════════════════════════════════╝
输入 /help 查看命令，/exit 退出

当前模型: deepseek | 会话ID: a1b2c3d4

你 > 
```

**内置命令：**
- `/help` - 显示帮助信息
- `/exit` 或 `/quit` - 退出程序
- `/new` - 开启新会话（清空历史）
- `/model` - 查看当前使用的模型
- `/rag` - 重新加载知识库

**示例对话：**
```
你 > 帮我搜索一下 LangGraph 的最新文档

挂壁Agent > 正在为您搜��...
[调用 tavily_search 工具]
根据搜索结果，LangGraph 是...

你 > 北京今天天气怎么样？

挂壁Agent > [调用 weather 工具]
北京今天多云，温度 15-25°C...
```

### 灵动岛界面（桌面悬浮窗）

启动图形界面：
```bash
python start_island.py
```

**功能特性：**
- 桌面悬浮窗，可拖拽移动
- 收起/展开动画效果
- 实时显示 Agent 思考状态
- 支持语音输入（需配置）
- 系统控制面板（音量、亮度等）

---

## 工具能力

Agent 集成了以下工具（可在 `tools/` 目录查看源码）：

| 工具 | 功能 | 依赖 API |
|------|------|----------|
| `tavily_search` | 网络搜索 | Tavily API |
| `weather` | 天气查询 | 和风天气 / wttr.in |
| `amap_*` | 地图搜索、路线规划 | 高德地图 API |
| `calculator` | 数学计算 | 无 |
| `file_*` | 文件读写操作 | 无 |
| `xiaohongshu_*` | 小红书内容爬取 | Playwright |
| `feishu_*` | 飞书消息推送 | 飞书 API |
| `rag_search` | 知识库检索 | 本地向量库 |
| `scenic_*` | 景点查询 | 无（示例工具） |
| `hotel_*` | 酒店查询 | 无（示例工具） |
| `train_ticket_*` | 火车票查询 | 无（示例工具） |

**禁用某个工具：**
编辑 `tools/__init__.py`，注释掉对应的导入即可。

---

## RAG 知识库

### 添加文档

将文档放入 `data/docs/` 目录：
```bash
data/docs/
├── 产品手册.pdf
├── 技术文档.docx
└── FAQ.txt
```

支持格式：PDF、DOCX、TXT、Markdown

### 重建向量库

```bash
python main.py --rebuild-rag
```

或在 Python 中手动调用：
```python
from rag.vectorstore import get_or_build_vectorstore
vectorstore = get_or_build_vectorstore(force_rebuild=True)
```

### 配置参数

在 `.env` 中调整：
```bash
VECTORSTORE_PATH=./data/vectorstore   # 向量库存储路径
DOCS_PATH=./data/docs                 # 文档目录
CHUNK_SIZE=500                        # 文本分块大小
CHUNK_OVERLAP=50                      # 分块重叠
RETRIEVER_K=4                         # 检索返回数量
```

---

## 多头模式详解

启用 `--multi` 后，Agent 采用三阶段架构：

1. **Planner（规划者）**：分析用户需求，拆解为多个子任务
2. **Worker×N（执行者）**：并行执行子任务，调用工具
3. **Aggregator（聚合者）**：汇总结果，生成最终回复

**适用场景：**
- 复杂查询（如"对比三个城市的天气和景点"）
- 需要并行调用多个工具
- 提升响应速度

**示例：**
```bash
python main.py --multi --model deepseek

你 > 帮我查一下北京、上海、深圳的天气，并推荐各自的热门景点

# Planner 拆解为 6 个子任务（3个天气 + 3个景点）
# Worker 并行执行
# Aggregator 汇总输出
```

---

## 会话记忆

Agent 使用 SQLite 持久化对话历史，支持跨会话记忆。

**存储位置：**
```bash
data/memory.db
```

**查看历史会话：**
```python
from agent.memory import get_checkpointer
checkpointer = get_checkpointer()
# 查询所有会话 ID
```

**清空记忆：**
```bash
rm data/memory.db
```

---

## 常见问题

### 1. 模型调用失败

**检查项：**
- API Key 是否正确填写
- 网络是否能访问对应的 API 地址
- 账户余额是否充足

**调试方法：**
```bash
# 设置日志级别为 DEBUG
LOG_LEVEL=DEBUG python main.py
```

### 2. RAG 检索不准确

**优化建议：**
- 调整 `CHUNK_SIZE` 和 `RETRIEVER_K`
- 使用更好的 Embedding 模型（如 OpenAI text-embedding-3）
- 重建向量库：`python main.py --rebuild-rag`

### 3. 工具调用报错

**常见原因：**
- 缺少对应的 API Key（如 Tavily、高德地图）
- 网络问题（部分工具需要访问外网）
- 依赖未安装（如 Playwright）

**解决方法：**
- 检查 `.env` 配置
- 使用 `--no-rag` 关闭不需要的工具
- 查看 `tools/__init__.py` 禁用特定工具

### 4. 灵动岛界面无法启动

**检查依赖：**
```bash
pip install PyQt5
```

**Windows 用户：**
确保安装了 Visual C++ Redistributable

---

## 项目结构

```
挂壁Agent/
├── agent/                  # Agent 核心逻辑
│   ├── core.py            # 单 Agent 构建
│   ├── multi_agent.py     # 多头 Agent 构建
│   ├── models.py          # 模型加载器
│   └── memory.py          # 会话记忆管理
├── tools/                  # 工具集
│   ├── search.py          # 搜索工具
│   ├── weather.py         # 天气工具
│   ├── amap.py            # 地图工具
│   ├── xiaohongshu.py     # 小红书爬虫
│   └── ...
├── rag/                    # RAG 知识库
│   ├── vectorstore.py     # 向量库管理
│   ├── loader.py          # 文档加载
│   └── retriever.py       # 检索器
├── config/                 # 配置管理
├── dynamic_island/         # 灵动岛界面
│   ├── window.py          # 主窗口
│   ├── agent_thread.py    # Agent 线程
│   └── widgets/           # UI 组件
├── data/                   # 数据目录
│   ├── docs/              # 知识库文档
│   ├── vectorstore/       # 向量库存储
│   └── memory.db          # 会话记忆
├── main.py                 # 终端入口
├── start_island.py         # 灵动岛入口
├── requirements.txt        # 依赖列表
└── .env                    # 配置文件
```

---

## 开发指南

### 添加新工具

1. 在 `tools/` 目录创建新文件（如 `my_tool.py`）
2. 使用 `@tool` 装饰器定义工具函数：

```python
from langchain_core.tools import tool

@tool
def my_custom_tool(query: str) -> str:
    """工具描述（Agent 会看到这个描述来决定是否调用）
    
    Args:
        query: 查询参数
    
    Returns:
        处理结果
    """
    # 你的逻辑
    return f"处理结果: {query}"
```

3. 在 `tools/__init__.py` 中注册：

```python
from .my_tool import my_custom_tool

def get_all_tools(enable_rag=True):
    tools = [
        my_custom_tool,
        # ... 其他工具
    ]
    return tools
```

### 切换 Embedding 模型

**使用 OpenAI Embedding：**
```bash
EMBEDDING_PROVIDER=openai
EMBEDDING_MODEL=text-embedding-3-small
```

**使用本地模型：**
```bash
EMBEDDING_PROVIDER=local
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
```

### 自定义 Prompt

编辑 `agent/core.py` 中的系统提示词：

```python
system_prompt = """
你是一个专业的AI助手...
（自定义你的 Prompt）
"""
```

---

## 许可证

本项目仅供学习交流使用。

---

## 联系方式

如有问题或建议，欢迎提交 Issue 或 PR。

"""
rag/retriever.py — RAG 检索工具（封装为 LangChain Tool）

将向量检索能力包装成 Agent 可直接调用的工具。
"""
from __future__ import annotations

from langchain_core.tools import Tool


def build_rag_tool() -> Tool | None:
    """
    构建 RAG 检索工具。
    若向量库不存在或文档目录为空则返回 None。
    """
    from config import settings
    from rag.vectorstore import get_or_build_vectorstore

    vectorstore = get_or_build_vectorstore()
    if vectorstore is None:
        print("[RAG] 向量库不可用，RAG 工具未启用")
        return None

    retriever = vectorstore.as_retriever(
        search_type="similarity",
        search_kwargs={"k": settings.RETRIEVER_K},
    )

    def _retrieve(query: str) -> str:
        docs = retriever.invoke(query)
        if not docs:
            return "知识库中未找到相关内容。"
        results = []
        for i, doc in enumerate(docs, 1):
            src = doc.metadata.get("source", "未知来源")
            results.append(f"[{i}] 来源: {src}\n{doc.page_content}")
        return "\n\n---\n\n".join(results)

    return Tool(
        name="knowledge_base_search",
        func=_retrieve,
        description=(
            "在本地知识库中检索相关文档内容。"
            "当需要回答关于上传文档、专业知识或私有资料的问题时使用此工具。"
            "输入: 检索查询字符串"
        ),
    )

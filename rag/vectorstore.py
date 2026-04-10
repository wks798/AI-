"""
rag/vectorstore.py — 向量数据库管理（Chroma）

功能:
- 构建/更新向量索引
- 持久化到本地磁盘
- 支持本地 Embedding（bge）或 OpenAI Embedding
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings


def get_embeddings() -> Embeddings:
    """根据配置返回 Embedding 模型实例。"""
    from config import settings

    if settings.EMBEDDING_PROVIDER == "openai":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(
            model="text-embedding-3-small",
            api_key=settings.OPENAI_API_KEY,
        )

    # 默认使用本地 sentence-transformers（无需 API Key）
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name=settings.EMBEDDING_MODEL,
        model_kwargs={"device": "cpu", "local_files_only": True},
        encode_kwargs={"normalize_embeddings": True},
    )


def build_vectorstore(docs: List[Document], persist: bool = True):
    """
    从文档列表构建 Chroma 向量库。
    persist=True 时保存到磁盘，下次可直接加载。
    """
    from config import settings
    from langchain_chroma import Chroma

    embeddings = get_embeddings()
    persist_dir = str(settings.VECTORSTORE_PATH) if persist else None

    vectorstore = Chroma.from_documents(
        documents=docs,
        embedding=embeddings,
        persist_directory=persist_dir,
        collection_name="guabi_agent",
    )
    print(f"[VectorStore] 已构建索引，共 {len(docs)} 个块，持久化: {persist_dir}")
    return vectorstore


def load_vectorstore():
    """
    从磁盘加载已有的向量库。
    若不存在则返回 None。
    """
    from config import settings
    from langchain_chroma import Chroma

    persist_dir = settings.VECTORSTORE_PATH
    if not Path(persist_dir).exists():
        print("[VectorStore] 向量库不存在，请先运行 build_vectorstore()")
        return None

    embeddings = get_embeddings()
    vectorstore = Chroma(
        persist_directory=str(persist_dir),
        embedding_function=embeddings,
        collection_name="guabi_agent",
    )
    print(f"[VectorStore] 已从磁盘加载向量库: {persist_dir}")
    return vectorstore


def get_or_build_vectorstore(force_rebuild: bool = False):
    """
    若向量库已存在则加载，否则从 docs_path 重新构建。
    force_rebuild=True 强制重建。
    """
    from config import settings

    persist_dir = settings.VECTORSTORE_PATH
    if not force_rebuild and Path(persist_dir).exists():
        return load_vectorstore()

    from rag.loader import load_and_split

    docs = load_and_split()
    if not docs:
        print("[VectorStore] 文档目录为空，跳过构建")
        return None
    return build_vectorstore(docs)

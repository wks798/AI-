"""
rag/loader.py — 文档加载与分割

支持格式: .txt | .pdf | .docx | .md
将文档目录中所有文件加载并按 chunk_size 分割。
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


def load_documents(docs_path: str | Path | None = None) -> List[Document]:
    """
    加载 docs_path 目录下所有支持格式的文档。
    返回原始 Document 列表（未分割）。
    """
    from config import settings

    path = Path(docs_path or settings.DOCS_PATH)
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        return []

    docs: List[Document] = []
    loaders = _get_loaders(path)

    for loader in loaders:
        try:
            docs.extend(loader.load())
        except Exception as e:
            print(f"[RAG Loader] 跳过文件，加载失败: {e}")

    print(f"[RAG Loader] 共加载 {len(docs)} 个文档块，来源: {path}")
    return docs


def split_documents(docs: List[Document]) -> List[Document]:
    """将文档按配置的 chunk_size 切分为小块。"""
    from config import settings

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "！", "？", ".", "!", "?", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    print(f"[RAG Loader] 分割为 {len(chunks)} 个文本块")
    return chunks


def load_and_split(docs_path: str | Path | None = None) -> List[Document]:
    """便捷函数：一步完成加载+分割。"""
    docs = load_documents(docs_path)
    if not docs:
        return []
    return split_documents(docs)


# ── 私有：根据文件类型选择加载器 ──────────────────────

def _get_loaders(path: Path):
    from langchain_community.document_loaders import (
        DirectoryLoader,
        PyPDFLoader,
        TextLoader,
        UnstructuredWordDocumentLoader,
    )

    loaders = []

    # .txt / .md
    txt_files = list(path.rglob("*.txt")) + list(path.rglob("*.md"))
    for f in txt_files:
        loaders.append(TextLoader(str(f), encoding="utf-8"))

    # .pdf
    for f in path.rglob("*.pdf"):
        loaders.append(PyPDFLoader(str(f)))

    # .docx
    for f in path.rglob("*.docx"):
        loaders.append(UnstructuredWordDocumentLoader(str(f)))

    return loaders

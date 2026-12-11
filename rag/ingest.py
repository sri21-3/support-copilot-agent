from pathlib import Path
import re
import shutil
from typing import Any
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config.settings import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBEDDING_MODEL,
    KB_DOCS_DIR,
    VECTORSTORE_DIR,
)


def load_kb_documents(kb_dir: Path = KB_DOCS_DIR) -> list[Document]:
    """Load .txt and .md runbook files from the knowledge base directory."""
    kb_path = Path(kb_dir)
    kb_path.mkdir(parents=True, exist_ok=True)

    documents: list[Document] = []
    supported_extensions = {".txt", ".md"}

    for file_path in sorted(kb_path.rglob("*")):
        if not file_path.is_file() or file_path.suffix.lower() not in supported_extensions:
            continue

        content = file_path.read_text(encoding="utf-8", errors="ignore").strip()
        if not content:
            continue

        relative_source = str(file_path.relative_to(kb_path))
        documents.append(
            Document(
                page_content=content,
                metadata={"source": relative_source},
            )
        )

    return documents


def split_documents(
    documents: list[Document],
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> list[Document]:
    """Split documents into overlapping chunks while preserving source metadata."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks = splitter.split_documents(documents)
    for idx, chunk in enumerate(chunks):
        chunk.metadata["chunk_index"] = idx
    return chunks


def get_embeddings_model(model_name: str = EMBEDDING_MODEL) -> HuggingFaceEmbeddings:
    """Create the embedding model used to vectorize runbook chunks."""
    try:
        return HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"local_files_only": True},
        )
    except Exception:
        return HuggingFaceEmbeddings(model_name=model_name)


def build_and_save_vectorstore(
    kb_dir: Path = KB_DOCS_DIR,
    output_dir: Path = VECTORSTORE_DIR,
    embedding_model: str = EMBEDDING_MODEL,
) -> FAISS | None:
    """Ingest KB docs, create a FAISS index, and persist it locally."""
    raw_docs = load_kb_documents(kb_dir)
    if not raw_docs:
        return None

    chunks = split_documents(raw_docs)
    embeddings = get_embeddings_model(embedding_model)
    vectorstore = FAISS.from_documents(chunks, embeddings)

    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    vectorstore.save_local(str(target_dir))
    return vectorstore


def rebuild_kb_index(
    kb_dir: Path = KB_DOCS_DIR,
    output_dir: Path = VECTORSTORE_DIR,
) -> dict[str, Any]:
    """Re-embed all KB markdown/text files into FAISS and clear the retriever cache."""
    from rag.retriever import clear_vectorstore_cache

    raw_docs = load_kb_documents(kb_dir)
    store = build_and_save_vectorstore(kb_dir=kb_dir, output_dir=output_dir)
    clear_vectorstore_cache()
    return {
        "doc_count": len(raw_docs),
        "vector_count": int(store.index.ntotal) if store is not None else 0,
    }


def add_markdown_files_to_kb(
    source_paths: list[str | Path],
    kb_dir: Path = KB_DOCS_DIR,
    output_dir: Path = VECTORSTORE_DIR,
) -> dict[str, Any]:
    """Copy IT-team markdown/txt files into KB_DOCS_DIR and auto-embed into FAISS."""
    target_dir = Path(kb_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    added: list[str] = []
    for raw_path in source_paths:
        src = Path(raw_path)
        if not src.exists() or not src.is_file():
            continue
        if src.suffix.lower() not in {".md", ".txt"}:
            continue
        dest = target_dir / src.name
        shutil.copy2(src, dest)
        added.append(dest.name)

    stats = rebuild_kb_index(kb_dir=target_dir, output_dir=output_dir)
    stats["added_files"] = added
    return stats


def save_markdown_runbook(
    title_or_filename: str,
    markdown_content: str,
    kb_dir: Path = KB_DOCS_DIR,
    output_dir: Path = VECTORSTORE_DIR,
) -> dict[str, Any]:
    """Save an IT-authored markdown runbook to KB_DOCS_DIR and auto-embed into FAISS."""
    target_dir = Path(kb_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(title_or_filename).stem if title_or_filename.strip() else "enterprise_runbook"
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_").lower() or "enterprise_runbook"
    dest = target_dir / f"{slug}.md"
    dest.write_text(markdown_content.strip() + "\n", encoding="utf-8")

    stats = rebuild_kb_index(kb_dir=target_dir, output_dir=output_dir)
    stats["saved_file"] = dest.name
    return stats


def list_kb_files(kb_dir: Path = KB_DOCS_DIR) -> list[dict[str, Any]]:
    """List all markdown/text runbook files currently in the knowledge base."""
    target_dir = Path(kb_dir)
    if not target_dir.exists():
        return []
    files: list[dict[str, Any]] = []
    for p in sorted(target_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".md", ".txt"}:
            files.append(
                {
                    "name": str(p.relative_to(target_dir)),
                    "size_kb": round(p.stat().st_size / 1024, 1),
                }
            )
    return files


if __name__ == "__main__":
    store = build_and_save_vectorstore()
    if store is None:
        print(f"No .txt or .md files found in {KB_DOCS_DIR}. Add runbooks and re-run.")
    else:
        print(f"Knowledge base indexed successfully into {VECTORSTORE_DIR}.")
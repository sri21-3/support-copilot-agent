from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_community.vectorstores import FAISS

if TYPE_CHECKING:
    from langchain_huggingface import HuggingFaceEmbeddings

from config.settings import EMBEDDING_MODEL, TOP_K_RESULTS, VECTORSTORE_DIR


@lru_cache(maxsize=2)
def _load_embeddings(model_name: str) -> HuggingFaceEmbeddings:
    """Cache the HuggingFace embedding model in memory (imported lazily; it is slow to load)."""
    from langchain_huggingface import HuggingFaceEmbeddings

    try:
        return HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"local_files_only": True},
        )
    except Exception:
        return HuggingFaceEmbeddings(model_name=model_name)


@lru_cache(maxsize=4)
def _cached_vectorstore(vectorstore_dir_str: str, embedding_model: str) -> FAISS:
    embeddings = _load_embeddings(embedding_model)
    return FAISS.load_local(
        vectorstore_dir_str,
        embeddings,
        allow_dangerous_deserialization=True,
    )


def clear_vectorstore_cache() -> None:
    """Clear the cached FAISS vectorstore so newly added KB docs are picked up immediately."""
    _cached_vectorstore.cache_clear()


def load_kb_vectorstore(
    vectorstore_dir: Path = VECTORSTORE_DIR,
    embedding_model: str = EMBEDDING_MODEL,
) -> FAISS:
    """Load the persisted local FAISS vector store for knowledge base queries."""
    index_path = Path(vectorstore_dir)
    index_file = index_path / "index.faiss"
    if not index_file.exists():
        raise FileNotFoundError(
            f"FAISS index not found at {index_path}. "
            "Run 'python -m rag.ingest' first after adding runbooks to data/kb_docs."
        )

    return _cached_vectorstore(str(index_path), embedding_model)


def retrieve_kb_chunks(
    query: str,
    top_k: int = TOP_K_RESULTS,
    vectorstore_dir: Path = VECTORSTORE_DIR,
    embedding_model: str = EMBEDDING_MODEL,
) -> list[dict[str, Any]]:
    """Retrieve top matching runbook chunks and their source metadata."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return []

    vectorstore = load_kb_vectorstore(
        vectorstore_dir=vectorstore_dir,
        embedding_model=embedding_model,
    )
    docs = vectorstore.similarity_search(cleaned_query, k=top_k)

    results: list[dict[str, Any]] = []
    for doc in docs:
        results.append(
            {
                "content": doc.page_content,
                "source": doc.metadata.get("source", "unknown_runbook"),
                "chunk_index": doc.metadata.get("chunk_index", -1),
            }
        )
    return results


def format_kb_context(chunks: list[dict[str, Any]]) -> str:
    """Format retrieved runbook chunks into a clean context block for LLMs."""
    if not chunks:
        return "No matching troubleshooting runbooks found in the local knowledge base."

    formatted_sections: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        source = chunk.get("source", "unknown_runbook")
        content = chunk.get("content", "").strip()
        formatted_sections.append(f"[Source {idx}: {source}]\n{content}")

    return "\n\n---\n\n".join(formatted_sections)
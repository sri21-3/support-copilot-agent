from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from config.settings import KB_DOCS_DIR, get_active_model
from rag.ingest import build_and_save_vectorstore


def search_online_snippets(query: str, max_results: int = 4) -> list[str]:
    """Fetch brief public web search snippets for a troubleshooting query."""
    cleaned = (query or "").strip()
    if not cleaned:
        return []

    url = f"https://html.duckduckgo.com/html/?q={quote_plus(cleaned)}"
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            )
        },
    )
    try:
        with urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return []

    snippets: list[str] = []
    for match in re.findall(r'class="result__snippet[^"]*"[^>]*>(.*?)</(?:a|div)>', html, re.S):
        text = re.sub(r"<[^>]+>", " ", match)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            snippets.append(text)
        if len(snippets) >= max_results:
            break
    return snippets


def update_kb_from_online_search(
    topic_query: str,
    category: str = "App",
    kb_docs_dir: Path = KB_DOCS_DIR,
) -> dict[str, Any]:
    """Search online for a topic, generate a structured KB markdown note, and re-index FAISS."""
    snippets = search_online_snippets(topic_query)
    web_context = "\n".join(f"- {s}" for s in snippets) if snippets else "No web snippets retrieved."

    llm = ChatGroq(model=get_active_model(), temperature=0.2)
    prompt = (
        "Create a concise, factual IT support runbook in Markdown based on the query and web notes.\n"
        "Include sections: Title, Category, Symptoms, Likely Causes, and Safe Resolution Steps.\n"
        "Do not invent unverified commands.\n\n"
        f"Topic: {topic_query}\n"
        f"Category: {category}\n"
        f"Web Notes:\n{web_context}"
    )
    response = llm.invoke(
        [
            SystemMessage(content="You author clean, structured technical support runbooks."),
            HumanMessage(content=prompt),
        ]
    )

    slug = re.sub(r"[^a-z0-9]+", "_", topic_query.lower()).strip("_")[:40] or "kb_note"
    doc_path = Path(kb_docs_dir) / f"online_{slug}.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)

    header = (
        f"<!-- Generated: {datetime.now(timezone.utc).isoformat()} | Query: {topic_query} -->\n\n"
    )
    doc_path.write_text(header + response.content.strip() + "\n", encoding="utf-8")

    vectorstore = build_and_save_vectorstore(kb_dir=kb_docs_dir)
    chunks_indexed = int(vectorstore.index.ntotal) if vectorstore is not None else 0
    return {
        "kb_file": str(doc_path),
        "snippets_found": len(snippets),
        "chunks_indexed": chunks_indexed,
    }
import json
import os
from pathlib import Path
import shutil
import sys
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
IS_FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR)) if IS_FROZEN else BASE_DIR
load_dotenv(BUNDLE_DIR / ".env", override=True)

# Per-user config & writable runtime directory on Windows (%APPDATA%\SupportCopilot)
APP_DATA_ROOT = Path(os.getenv("APPDATA") or Path.home()) / "SupportCopilot"
APP_DATA_ROOT.mkdir(parents=True, exist_ok=True)
USER_CONFIG_FILE = APP_DATA_ROOT / "user_config.json"

# Data & storage paths (writable in APP_DATA_ROOT when frozen, seeded from BUNDLE_DIR)
DATA_DIR = (APP_DATA_ROOT / "data") if IS_FROZEN else (BASE_DIR / "data")
KB_DOCS_DIR = DATA_DIR / "kb_docs"
VECTORSTORE_DIR = DATA_DIR / "local_vectorstore"
SQLITE_DB_PATH = DATA_DIR / "support_copilot.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
if IS_FROZEN:
    bundled_kb = BUNDLE_DIR / "data" / "kb_docs"
    bundled_vs = BUNDLE_DIR / "data" / "local_vectorstore"
    if not KB_DOCS_DIR.exists() and bundled_kb.exists():
        shutil.copytree(bundled_kb, KB_DOCS_DIR)
    if not VECTORSTORE_DIR.exists() and bundled_vs.exists():
        shutil.copytree(bundled_vs, VECTORSTORE_DIR)

KB_DOCS_DIR.mkdir(parents=True, exist_ok=True)
VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)


def load_user_config() -> dict[str, str]:
    """Load externally configured settings (Groq API key, model, tech email) if saved."""
    if not USER_CONFIG_FILE.exists():
        return {}
    try:
        return json.loads(USER_CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_user_config(groq_api_key: str, llm_model: str, tech_team_email: str) -> None:
    """Persist user-configured LLM key and email outside the application code."""
    payload = {
        "GROQ_API_KEY": groq_api_key.strip(),
        "LLM_MODEL": llm_model.strip() or "openai/gpt-oss-20b",
        "TECH_TEAM_EMAIL": tech_team_email.strip(),
    }
    USER_CONFIG_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    if payload["GROQ_API_KEY"]:
        os.environ["GROQ_API_KEY"] = payload["GROQ_API_KEY"]


def get_active_model() -> str:
    """Return the active LLM model from user_config.json or environment defaults."""
    saved = load_user_config()
    return (saved.get("LLM_MODEL") or LLM_MODEL or "openai/gpt-oss-20b").strip()


def get_active_tech_email() -> str:
    """Return the active tech team email from user_config.json or environment defaults."""
    saved = load_user_config()
    return (saved.get("TECH_TEAM_EMAIL") or TECH_TEAM_EMAIL or "tech-support@example.com").strip()


_saved = load_user_config()
if _saved.get("GROQ_API_KEY"):
    os.environ["GROQ_API_KEY"] = _saved["GROQ_API_KEY"]

LLM_MODEL = _saved.get("LLM_MODEL") or os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
TECH_TEAM_EMAIL = _saved.get("TECH_TEAM_EMAIL") or os.getenv("TECH_TEAM_EMAIL", "tech-support@example.com")

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "120"))
TOP_K_RESULTS = int(os.getenv("TOP_K_RESULTS", "4"))
MAX_LOG_LINES = int(os.getenv("MAX_LOG_LINES", "50"))
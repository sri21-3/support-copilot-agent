from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import threading
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

from agent.diagnostics import extract_text_from_screenshot_base64
from agent.gmail_service import generate_escalation_email_content, open_gmail_and_guide_user
from agent.guardrails import classify_request_scope, out_of_scope_message
from chatbot.rag_chat import (
    apply_selected_updates,
    ask_diagnostic_confirmation,
    classify_issue_from_kb,
    execute_autonomous_resolution,
    handle_software_install,
    handle_software_uninstall,
    list_pending_updates,
)
from config.settings import (
    BUNDLE_DIR,
    KB_DOCS_DIR,
    LLM_MODEL,
    TECH_TEAM_EMAIL,
    load_user_config,
    save_user_config,
)
from rag.ingest import list_kb_files, rebuild_kb_index, save_markdown_runbook
from storage.sqlite_store import (
    create_incident,
    get_issue_stats,
    init_db,
    list_recent_incidents,
    mark_incident_escalated,
    mark_incident_resolved,
    save_chat_message,
)

FRONTEND_DIR = BUNDLE_DIR / "frontend"


def _warm_up_knowledge_base() -> None:
    """Load the embedding model + FAISS index in the background so the first chat is fast."""
    try:
        from rag.retriever import load_kb_vectorstore

        load_kb_vectorstore()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    threading.Thread(target=_warm_up_knowledge_base, daemon=True).start()
    yield


app = FastAPI(title="Support Copilot — Neural IT Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------------- REQUEST SCHEMAS ----------------
class SettingsPayload(BaseModel):
    groq_api_key: str = ""
    llm_model: str = ""
    tech_team_email: str = ""


class ChatClassifyRequest(BaseModel):
    session_id: str = "WEB-DEFAULT"
    message: str = ""
    screenshot_base64: str | None = None


class ChatFixRequest(BaseModel):
    session_id: str = "WEB-DEFAULT"
    combined_input: str
    classification: dict[str, Any]


class ChatResolveRequest(BaseModel):
    session_id: str = "WEB-DEFAULT"
    incident_id: str
    resolution_notes: str = "Resolved automatically by Support Copilot."


class ChatEscalateRequest(BaseModel):
    incident_id: str
    started_at: str
    error_summary: str
    tech_report: str = ""


class SoftwareActionRequest(BaseModel):
    app_name: str


class UpdatesApplyRequest(BaseModel):
    updates: list[dict[str, str]]
    user_approved: bool = True


class CreateRunbookRequest(BaseModel):
    filename: str
    content: str


# ---------------- FRONTEND & PWA ROUTES ----------------
@app.get("/")
async def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/manifest.webmanifest")
async def serve_manifest():
    return FileResponse(
        FRONTEND_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
async def serve_sw():
    return FileResponse(
        FRONTEND_DIR / "sw.js",
        media_type="application/javascript",
    )


@app.get("/icon-192.png")
async def serve_icon_192():
    return FileResponse(FRONTEND_DIR / "icon-192.png", media_type="image/png")


@app.get("/icon-512.png")
async def serve_icon_512():
    return FileResponse(FRONTEND_DIR / "icon-512.png", media_type="image/png")


# ---------------- API ENDPOINTS ----------------
@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "support-copilot-backend"}


@app.get("/api/settings")
async def get_settings():
    saved = load_user_config()
    raw_key = saved.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")
    masked = f"{raw_key[:4]}...{raw_key[-4:]}" if len(raw_key) > 10 else ("Configured" if raw_key else "")
    return {
        "has_api_key": bool(raw_key),
        "masked_api_key": masked,
        "llm_model": saved.get("LLM_MODEL") or LLM_MODEL,
        "tech_team_email": saved.get("TECH_TEAM_EMAIL") or TECH_TEAM_EMAIL,
    }


@app.post("/api/settings")
async def update_settings(payload: SettingsPayload):
    saved = load_user_config()
    key_to_save = payload.groq_api_key.strip() or saved.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")
    if not key_to_save:
        raise HTTPException(status_code=400, detail="Groq API key is required.")
    save_user_config(
        groq_api_key=key_to_save,
        llm_model=payload.llm_model.strip() or LLM_MODEL,
        tech_team_email=payload.tech_team_email.strip() or TECH_TEAM_EMAIL,
    )
    return {"saved": True}


@app.post("/api/chat/classify")
async def chat_classify(req: ChatClassifyRequest):
    user_text = (req.message or "").strip()
    has_screenshot = bool((req.screenshot_base64 or "").strip())
    if not user_text and not has_screenshot:
        raise HTTPException(status_code=400, detail="Enter a message or attach a screenshot.")

    display_text = user_text or "Shared a screenshot"
    await run_in_threadpool(save_chat_message, req.session_id, "user", display_text)

    def _process() -> dict[str, Any]:
        scope = classify_request_scope(user_text, has_screenshot=has_screenshot)
        if scope == "OUT_OF_SCOPE":
            msg = out_of_scope_message()
            save_chat_message(req.session_id, "assistant", msg)
            return {"mode": "REPLY", "message": msg}

        if scope == "INSTALL_REQUEST":
            res = handle_software_install(user_text)
            save_chat_message(req.session_id, "assistant", res["user_message"])
            return {"mode": "REPLY", "message": res["user_message"]}

        if scope == "UNINSTALL_REQUEST":
            return {
                "mode": "CONFIRM_UNINSTALL",
                "request_text": user_text,
                "message": f"Just to confirm — should I go ahead and remove this program ({user_text}) from your computer?",
            }

        if scope == "UPDATE_REQUEST":
            info = list_pending_updates()
            return {
                "mode": "UPDATES_LIST",
                "message": info.get("user_message", ""),
                "updates": info.get("updates") or [],
            }

        screen_text = ""
        if has_screenshot:
            screen_text = extract_text_from_screenshot_base64(req.screenshot_base64)

        combined_input = display_text
        if screen_text and not screen_text.startswith("["):
            combined_input = (
                f"{user_text}\n\nText from screenshot:\n{screen_text}"
                if user_text
                else f"Screenshot text:\n{screen_text}"
            )

        classification = classify_issue_from_kb(combined_input)
        confirm_prompt = ask_diagnostic_confirmation(classification)
        save_chat_message(req.session_id, "assistant", confirm_prompt)
        if classification.get("status") == "HEALTHY":
            return {"mode": "REPLY", "message": confirm_prompt}
        return {
            "mode": "CONFIRM_FIX",
            "message": confirm_prompt,
            "combined_input": combined_input,
            "classification": classification,
        }

    try:
        return await run_in_threadpool(_process)
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"detail": f"Error processing request: {exc}"},
        )


@app.post("/api/chat/fix")
async def chat_fix(req: ChatFixRequest):
    inc_id = f"INC-{uuid4().hex[:8].upper()}"
    started_ts = datetime.now(timezone.utc).isoformat()
    issue_type = (req.classification.get("category") or "App").strip()

    await run_in_threadpool(
        create_incident,
        inc_id,
        req.combined_input[:120],
        req.classification.get("tech_note", ""),
        started_ts,
        issue_type,
    )

    try:
        result = await run_in_threadpool(
            execute_autonomous_resolution,
            req.combined_input,
            req.classification,
        )
        await run_in_threadpool(
            save_chat_message,
            req.session_id,
            "assistant",
            result.get("user_message", ""),
        )
        return {
            "incident_id": inc_id,
            "started_at": started_ts,
            "outcome": result.get("outcome", "RESOLVED_BY_AGENT"),
            "user_message": result.get("user_message", ""),
            "tech_team_report": result.get("tech_team_report", ""),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/chat/resolve")
async def chat_resolve(req: ChatResolveRequest):
    duration = await run_in_threadpool(
        mark_incident_resolved,
        req.incident_id,
        req.resolution_notes,
    )
    msg = f"Glad everything is working smoothly! I saved this record (time taken: {duration} seconds)."
    await run_in_threadpool(save_chat_message, req.session_id, "assistant", msg)
    return {"duration_seconds": duration, "message": msg}


@app.post("/api/chat/escalate")
async def chat_escalate(req: ChatEscalateRequest):
    def _escalate() -> dict[str, Any]:
        mark_incident_escalated(
            incident_id=req.incident_id,
            notes="Escalated to tech team with user confirmation.",
        )
        draft = generate_escalation_email_content(
            incident_id=req.incident_id,
            timestamp=req.started_at,
            error_summary=req.error_summary,
            logs=req.tech_report,
            guidance_tried="Automated check and safe remediation attempted by Support Copilot.",
        )
        gmail_info = open_gmail_and_guide_user(draft)
        return {"draft": draft, "gmail_info": gmail_info}

    try:
        return await run_in_threadpool(_escalate)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/apps/install")
async def api_install_app(req: SoftwareActionRequest):
    name = req.app_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Program name is required.")
    return await run_in_threadpool(handle_software_install, f"Install {name}")


@app.post("/api/apps/uninstall")
async def api_uninstall_app(req: SoftwareActionRequest):
    name = req.app_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Program name is required.")
    return await run_in_threadpool(handle_software_uninstall, f"Uninstall {name}", True)


@app.get("/api/updates")
async def api_list_updates():
    return await run_in_threadpool(list_pending_updates)


@app.post("/api/updates/apply")
async def api_apply_updates(req: UpdatesApplyRequest):
    return await run_in_threadpool(
        apply_selected_updates,
        req.updates,
        req.user_approved,
    )


@app.get("/api/kb")
async def api_list_kb():
    files = await run_in_threadpool(list_kb_files)
    return {"kb_dir": str(KB_DOCS_DIR), "files": files}


@app.post("/api/kb/upload")
async def api_upload_kb(files: list[UploadFile] = File(...)):
    KB_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    added: list[str] = []
    for f in files:
        fname = Path(f.filename or "").name
        if not fname or Path(fname).suffix.lower() not in {".md", ".txt"}:
            continue
        content = await f.read()
        (KB_DOCS_DIR / fname).write_bytes(content)
        added.append(fname)

    if not added:
        raise HTTPException(status_code=400, detail="Please upload .md or .txt files.")

    stats = await run_in_threadpool(rebuild_kb_index)
    stats["added_files"] = added
    return stats


@app.post("/api/kb/create")
async def api_create_kb(req: CreateRunbookRequest):
    if not req.filename.strip() or not req.content.strip():
        raise HTTPException(status_code=400, detail="Filename and Markdown content are required.")
    return await run_in_threadpool(save_markdown_runbook, req.filename, req.content)


@app.get("/api/records")
async def api_records():
    stats = await run_in_threadpool(get_issue_stats)
    records = await run_in_threadpool(list_recent_incidents, 10)
    return {"stats": stats, "records": records}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)

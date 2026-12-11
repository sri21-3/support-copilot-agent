from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from agent.diagnostics import (
    collect_safe_system_diagnostics,
    extract_text_from_screenshot,
    extract_text_from_screenshot_base64,
)
from agent.gmail_service import (
    generate_escalation_email_content,
    generate_resolution_email_content,
    open_gmail_and_guide_user,
)
from agent.state import IncidentState
from config.settings import get_active_model
from rag.retriever import format_kb_context, retrieve_kb_chunks
from storage.sqlite_store import (
    create_incident,
    mark_incident_escalated,
    mark_incident_resolved,
)


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def _resolve_screenshot_text(state: IncidentState) -> str:
    """Extract text from a pasted base64 image or a file path if provided."""
    existing = (state.get("extracted_screen_text") or "").strip()
    if existing:
        return existing

    b64_data = (state.get("screenshot_base64") or "").strip()
    if b64_data:
        return extract_text_from_screenshot_base64(b64_data)

    screenshot_path = state.get("screenshot_path")
    if screenshot_path:
        return extract_text_from_screenshot(screenshot_path)

    return ""


def _build_combined_issue_text(state: IncidentState, screen_text: str) -> str:
    """Combine user message, pasted screenshot OCR text, and any provided logs."""
    parts: list[str] = []
    if (state.get("error_message") or "").strip():
        parts.append(f"User Description / Error: {state['error_message'].strip()}")
    if screen_text.strip():
        parts.append(f"Text from Pasted Screenshot:\n{screen_text.strip()}")
    if (state.get("logs") or "").strip():
        parts.append(f"Provided Logs:\n{state['logs'].strip()}")
    return "\n\n".join(parts) if parts else "Unspecified desktop or application issue."


def prepare_incident_node(state: IncidentState) -> dict[str, Any]:
    """Initialize incident ID/timestamp, read pasted screenshot, fetch diagnostics if needed, and log to SQLite."""
    incident_id = state.get("incident_id") or f"INC-{uuid4().hex[:8].upper()}"
    timestamp = state.get("timestamp") or _utc_now_iso()

    screen_text = _resolve_screenshot_text(state)
    combined_issue = _build_combined_issue_text(state, screen_text)

    existing_logs = (state.get("logs") or "").strip()
    if existing_logs:
        diagnostics = existing_logs
    else:
        diagnostics = collect_safe_system_diagnostics(combined_issue)

    error_title = (state.get("error_message") or "").strip()
    if not error_title and screen_text and not screen_text.startswith("["):
        error_title = screen_text.splitlines()[0][:100]
    if not error_title:
        error_title = "User-Reported Issue"

    create_incident(
        incident_id=incident_id,
        error_title=error_title[:120],
        error_logs=diagnostics,
        started_at=timestamp,
    )

    return {
        "incident_id": incident_id,
        "timestamp": timestamp,
        "extracted_screen_text": screen_text,
        "diagnostics_collected": diagnostics,
        "outcome_status": "PENDING",
    }


def confirm_issue_node(state: IncidentState) -> dict[str, Any]:
    """Pass-through node used with a graph interrupt so the user can confirm the issue."""
    if state.get("user_confirmed") is False:
        return {"outcome_status": "DISMISSED"}
    return {}


def diagnose_and_guide_node(state: IncidentState) -> dict[str, Any]:
    """Retrieve relevant KB runbooks and generate practical troubleshooting steps for the user."""
    screen_text = state.get("extracted_screen_text") or ""
    combined_issue = _build_combined_issue_text(state, screen_text)
    diagnostics = state.get("diagnostics_collected") or ""

    search_query = f"{combined_issue}\n{diagnostics[:500]}".strip()
    chunks = retrieve_kb_chunks(search_query)
    kb_context = format_kb_context(chunks)

    llm = ChatGroq(model=get_active_model(), temperature=0.2)
    prompt = (
        "You are a practical end-user IT support copilot.\n"
        "The user may have pasted a screenshot or described a symptom (such as a frozen app or blank screen) "
        "where application logs do not exist. Do NOT ask the user for log files if logs are unavailable.\n"
        "Use the knowledge base context below when relevant, and give clear, numbered, safe steps "
        "the user can follow right now to fix or test the issue, plus a quick check to confirm if it worked.\n\n"
        f"Issue Context:\n{combined_issue}\n\n"
        f"System / Diagnostic Notes:\n{diagnostics}\n\n"
        f"Knowledge Base Runbooks:\n{kb_context}"
    )

    response = llm.invoke(
        [
            SystemMessage(
                content=(
                    "Provide concise, accurate, step-by-step troubleshooting guidance for non-expert "
                    "and technical users alike. Cite runbook filenames when used."
                )
            ),
            HumanMessage(content=prompt),
        ]
    )

    return {
        "kb_context": kb_context,
        "guidance_steps": response.content.strip(),
    }


def resolve_record_and_mail_node(state: IncidentState) -> dict[str, Any]:
    """Record resolution in SQLite, compute duration, draft resolution email, and open Gmail guidance."""
    incident_id = state.get("incident_id") or f"INC-{uuid4().hex[:8].upper()}"
    timestamp = state.get("timestamp") or _utc_now_iso()
    screen_text = state.get("extracted_screen_text") or ""
    error_summary = _build_combined_issue_text(state, screen_text)
    resolution_notes = (
        state.get("resolution_notes")
        or state.get("guidance_steps")
        or "Resolved following guided troubleshooting steps."
    )

    duration_seconds = mark_incident_resolved(
        incident_id=incident_id,
        resolution_summary=resolution_notes,
    )

    email_draft = generate_resolution_email_content(
        incident_id=incident_id,
        timestamp=timestamp,
        error_summary=error_summary,
        duration_seconds=duration_seconds,
        resolution_notes=resolution_notes,
    )
    gmail_guidance = open_gmail_and_guide_user(email_draft)

    return {
        "duration_seconds": duration_seconds,
        "resolution_notes": resolution_notes,
        "email_draft": email_draft,
        "gmail_guidance": gmail_guidance,
        "outcome_status": "RESOLVED",
    }


def draft_tech_email_node(state: IncidentState) -> dict[str, Any]:
    """Mark incident as escalated in SQLite, draft escalation email via LLM, and open Gmail guidance."""
    incident_id = state.get("incident_id") or f"INC-{uuid4().hex[:8].upper()}"
    timestamp = state.get("timestamp") or _utc_now_iso()
    screen_text = state.get("extracted_screen_text") or ""
    error_summary = _build_combined_issue_text(state, screen_text)
    logs_for_email = (
        (state.get("logs") or "").strip()
        or (state.get("diagnostics_collected") or "").strip()
        or "No logs available (issue reported via error message/screenshot/UI behavior)."
    )
    guidance_tried = state.get("guidance_steps") or "None"

    mark_incident_escalated(
        incident_id=incident_id,
        notes="Issue remained unresolved after KB guidance; escalation email drafted for tech team.",
    )

    email_draft = generate_escalation_email_content(
        incident_id=incident_id,
        timestamp=timestamp,
        error_summary=error_summary,
        logs=logs_for_email,
        guidance_tried=guidance_tried,
    )
    gmail_guidance = open_gmail_and_guide_user(email_draft)

    return {
        "email_draft": email_draft,
        "gmail_guidance": gmail_guidance,
        "outcome_status": "ESCALATED_DRAFT",
    }
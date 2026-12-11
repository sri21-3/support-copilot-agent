import json
import subprocess
import sys
from urllib.parse import quote
import webbrowser

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from config.settings import get_active_model, get_active_tech_email


def _copy_to_clipboard(text: str) -> bool:
    """Copy text to the system clipboard if a clipboard mechanism is available."""
    try:
        if sys.platform.startswith("win"):
            proc = subprocess.run(
                ["clip"],
                input=text,
                text=True,
                capture_output=True,
                timeout=5,
            )
            return proc.returncode == 0
        if sys.platform == "darwin":
            proc = subprocess.run(
                ["pbcopy"],
                input=text,
                text=True,
                capture_output=True,
                timeout=5,
            )
            return proc.returncode == 0
    except Exception:
        return False
    return False


def _parse_subject_and_body(raw_text: str, fallback_subject: str) -> tuple[str, str]:
    """Parse 'SUBJECT:' and 'BODY:' lines from LLM output with safe fallback."""
    subject = fallback_subject
    body = raw_text.strip()

    lines = raw_text.splitlines()
    for idx, line in enumerate(lines):
        if line.strip().upper().startswith("SUBJECT:"):
            parsed_subj = line.split(":", 1)[1].strip()
            if parsed_subj:
                subject = parsed_subj
            remainder = "\n".join(lines[idx + 1 :]).strip()
            if remainder.upper().startswith("BODY:"):
                body = remainder.split(":", 1)[1].strip()
            elif remainder:
                body = remainder
            break

    return subject, body


def generate_escalation_email_content(
    incident_id: str,
    timestamp: str,
    error_summary: str,
    logs: str,
    guidance_tried: str,
    recipient_email: str | None = None,
) -> dict[str, str]:
    """Generate a structured tech-team escalation email draft using Groq."""
    to_addr = (recipient_email or get_active_tech_email()).strip()
    llm = ChatGroq(model=get_active_model(), temperature=0.2)

    prompt = (
        "Draft a clear, concise IT escalation email for the technical support team.\n"
        "Include the incident ID, timestamp, user issue summary, diagnostic/log details, "
        "and troubleshooting steps already attempted.\n\n"
        "Format your response strictly as:\n"
        "SUBJECT: <concise subject line>\n"
        "BODY:\n"
        "<email body>\n\n"
        f"Incident ID: {incident_id}\n"
        f"Timestamp (UTC): {timestamp}\n"
        f"User Issue Summary: {error_summary}\n"
        f"Logs / Diagnostics: {logs}\n"
        f"Steps Already Tried: {guidance_tried}"
    )

    response = llm.invoke(
        [
            SystemMessage(
                content="You write clear, accurate technical escalation emails for IT support teams."
            ),
            HumanMessage(content=prompt),
        ]
    )

    fallback_subject = f"[Escalation] {incident_id}: {error_summary[:70]}"
    subject, body = _parse_subject_and_body(response.content.strip(), fallback_subject)

    return {
        "to": to_addr,
        "subject": subject,
        "body": body,
    }


def generate_resolution_email_content(
    incident_id: str,
    timestamp: str,
    error_summary: str,
    duration_seconds: int,
    resolution_notes: str,
    recipient_email: str | None = None,
) -> dict[str, str]:
    """Generate a concise incident resolution summary email draft using Groq."""
    to_addr = (recipient_email or get_active_tech_email()).strip()
    llm = ChatGroq(model=get_active_model(), temperature=0.2)

    prompt = (
        "Draft a brief, helpful IT incident resolution summary email.\n"
        "Include the incident ID, timestamp, issue summary, resolution duration, "
        "and what fixed the issue.\n\n"
        "Format your response strictly as:\n"
        "SUBJECT: <concise subject line>\n"
        "BODY:\n"
        "<email body>\n\n"
        f"Incident ID: {incident_id}\n"
        f"Timestamp (UTC): {timestamp}\n"
        f"Issue Summary: {error_summary}\n"
        f"Duration (seconds): {duration_seconds}\n"
        f"Resolution Notes: {resolution_notes}"
    )

    response = llm.invoke(
        [
            SystemMessage(
                content="You write clear, concise IT resolution summary emails."
            ),
            HumanMessage(content=prompt),
        ]
    )

    fallback_subject = f"[Resolved] {incident_id}: {error_summary[:70]}"
    subject, body = _parse_subject_and_body(response.content.strip(), fallback_subject)

    return {
        "to": to_addr,
        "subject": subject,
        "body": body,
    }


def open_gmail_and_guide_user(email_draft: dict[str, str]) -> dict[str, object]:
    """Copy email body to clipboard, open Gmail compose in browser, and return paste steps."""
    to_addr = email_draft.get("to", "")
    subject = email_draft.get("subject", "")
    body = email_draft.get("body", "")

    full_clipboard_text = f"To: {to_addr}\nSubject: {subject}\n\n{body}"
    copied = _copy_to_clipboard(full_clipboard_text)

    gmail_url = (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(to_addr)}&su={quote(subject)}&body={quote(body)}"
    )

    browser_opened = False
    try:
        browser_opened = bool(webbrowser.open(gmail_url))
    except Exception:
        browser_opened = False

    paste_instructions = (
        "1. Switch to the Gmail compose window that just opened in your browser.\n"
        f"2. Confirm 'To' is set to {to_addr or 'the tech team address'} and the subject is filled.\n"
        "3. Click in the message area and press Ctrl+V (Cmd+V on Mac) to paste the full draft "
        "(or copy the draft shown here if your clipboard was not updated).\n"
        "4. Review and click Send."
    )

    return {
        "copied_to_clipboard": copied,
        "browser_opened": browser_opened,
        "gmail_url": gmail_url,
        "paste_instructions": paste_instructions,
    }


if __name__ == "__main__":
    sample = generate_escalation_email_content(
        incident_id="INC-TEST01",
        timestamp="2026-12-11T10:00:00+00:00",
        error_summary="Sample connectivity issue",
        logs="Sample diagnostic output",
        guidance_tried="Checked basic connection steps",
    )
    print(json.dumps(sample, indent=2))
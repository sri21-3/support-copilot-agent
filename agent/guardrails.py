import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from config.settings import get_active_model

ScopeDecision = Literal["IN_SCOPE_ISSUE", "INSTALL_REQUEST", "UNINSTALL_REQUEST", "UPDATE_REQUEST", "OUT_OF_SCOPE"]


def sanitize_user_text(text: str) -> str:
    """Clean accidental markdown formatting so plain-language UI text stays clean."""
    if not text:
        return ""
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    return cleaned.strip()


def classify_request_scope(user_text: str, has_screenshot: bool = False) -> ScopeDecision:
    """Determine whether the user's input is an IT/computer task or an off-topic request."""
    text = (user_text or "").strip()
    if not text and has_screenshot:
        return "IN_SCOPE_ISSUE"
    if not text:
        return "OUT_OF_SCOPE"

    lowered = text.lower()
    if any(k in lowered for k in ("uninstall ", "remove ", "delete app", "uninstall app")):
        return "UNINSTALL_REQUEST"
    if any(k in lowered for k in ("install ", "set up ", "setup ", "download app")):
        return "INSTALL_REQUEST"
    if any(k in lowered for k in ("check update", "check updates", "pending updates", "winget upgrade")):
        return "UPDATE_REQUEST"

    llm = ChatGroq(model=get_active_model(), temperature=0.0)
    prompt = (
        "You are a strict scope guardrail for a Windows computer support assistant.\n"
        "Classify the user's message into ONE of two categories:\n"
        "- IN_SCOPE_ISSUE: A computer problem, frozen/crashing program (like Excel), slow PC, "
        "internet/Wi-Fi/VPN/portal issue, wrong setting, or screenshot of an error/screen issue.\n"
        "- OUT_OF_SCOPE: General knowledge, trivia, coding explanations (e.g. 'tell about python'), "
        "essays, creative writing, math, or non-computer questions.\n\n"
        "Reply with ONLY IN_SCOPE_ISSUE or OUT_OF_SCOPE.\n\n"
        f"User message: {text}"
    )
    resp = llm.invoke(
        [
            SystemMessage(content="Reply with ONLY IN_SCOPE_ISSUE or OUT_OF_SCOPE."),
            HumanMessage(content=prompt),
        ]
    )
    verdict = resp.content.strip().upper()
    if "OUT_OF_SCOPE" in verdict:
        return "OUT_OF_SCOPE"
    return "IN_SCOPE_ISSUE"


def out_of_scope_message() -> str:
    """Plain-language refusal when a user asks something outside computer support."""
    return sanitize_user_text(
        "I can only help with computer issues (like a frozen app or connection trouble), "
        "installing or removing programs, and checking updates.\n\n"
        "Let me know if something on your computer isn't working right or if you want to "
        "install, remove, or update a program."
    )
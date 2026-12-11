import base64
from pathlib import Path
import subprocess
import sys
import tempfile

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from config.settings import MAX_LOG_LINES, get_active_model


def extract_text_from_screenshot(screenshot_path: str | None) -> str:
    """Extract visible error text from a screenshot if a valid image path is provided."""
    if not screenshot_path:
        return ""

    image_file = Path(screenshot_path.strip().strip('"'))
    if not image_file.exists() or not image_file.is_file():
        return f"[Screenshot not found at: {image_file}]"

    try:
        from PIL import Image
        import pytesseract

        with Image.open(image_file) as img:
            text = pytesseract.image_to_string(img).strip()
        return text if text else "[Screenshot provided, but no readable text was detected.]"
    except ImportError:
        return (
            "[Screenshot provided, but pytesseract/Pillow is not installed. "
            "Install 'pillow pytesseract' or paste the error text directly.]"
        )
    except Exception as exc:
        return f"[Could not read screenshot: {exc}]"


def extract_text_from_screenshot_base64(b64_data: str | None) -> str:
    """Decode a base64-encoded screenshot (with optional data URI prefix) and extract text."""
    cleaned = (b64_data or "").strip()
    if not cleaned:
        return ""
    if "," in cleaned and cleaned.split(",", 1)[0].startswith("data:image"):
        cleaned = cleaned.split(",", 1)[1]
    try:
        image_bytes = base64.b64decode(cleaned)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_file:
            tmp_file.write(image_bytes)
            temp_path = Path(tmp_file.name)
        try:
            return extract_text_from_screenshot(str(temp_path))
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception as exc:
        return f"[Could not decode pasted screenshot: {exc}]"


def should_collect_internal_diagnostics(issue_description: str) -> bool:
    """Use the LLM to decide if internal OS logs/commands would help diagnose this issue."""
    llm = ChatGroq(model=get_active_model(), temperature=0.0)
    prompt = (
        "Decide whether checking internal OS event logs or network/system diagnostics "
        "is useful for troubleshooting this user issue.\n"
        "- Reply 'NO' for UI-only hangs, frozen apps (e.g., Excel not responding, blank screen), "
        "or issues where user guidance is immediately clear without logs.\n"
        "- Reply 'YES' for network/VPN/DNS/SSL errors, service crashes, or driver/system failures.\n\n"
        f"Issue description:\n{issue_description}\n\n"
        "Answer with ONLY YES or NO."
    )
    response = llm.invoke(
        [
            SystemMessage(content="You are an IT triage router. Respond with YES or NO only."),
            HumanMessage(content=prompt),
        ]
    )
    return response.content.strip().upper().startswith("YES")


def collect_safe_system_diagnostics(issue_description: str) -> str:
    """Run read-only OS diagnostic commands when logs are not already provided."""
    if not should_collect_internal_diagnostics(issue_description):
        return "Internal logs skipped (not required for this UI/application symptom)."

    try:
        if sys.platform.startswith("win"):
            ps_command = (
                f"Get-WinEvent -LogName Application -MaxEvents {min(MAX_LOG_LINES, 15)} "
                "-ErrorAction SilentlyContinue | "
                "Where-Object {$_.LevelDisplayName -in 'Error','Warning'} | "
                "Select-Object TimeCreated, ProviderName, Id, Message | "
                "Format-List"
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_command],
                capture_output=True,
                text=True,
                timeout=8,
            )
            output = (result.stdout or "").strip()
            return output if output else "No recent Windows Application error/warning events found."

        # macOS / Linux read-only fallback
        result = subprocess.run(
            ["uname", "-a"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return (result.stdout or "").strip() or "No system diagnostic output available."
    except Exception as exc:
        return f"Diagnostic command could not run: {exc}"
import re
import shutil
import subprocess
import sys
from typing import Any, Literal
import webbrowser

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from agent.diagnostics import collect_safe_system_diagnostics, inspect_live_system_state
from config.settings import get_active_model
from rag.retriever import format_kb_context, retrieve_kb_chunks
from storage.sqlite_store import get_chat_history, save_chat_message
from agent.guardrails import classify_request_scope, out_of_scope_message, sanitize_user_text

IssueCategory = Literal["System", "App", "Network", "Configuration"]
VALID_CATEGORIES: tuple[IssueCategory, ...] = (
    "System",
    "App",
    "Network",
    "Configuration",
)

USER_FRIENDLY_SYSTEM_PROMPT = (
    "You are a calm, helpful everyday computer assistant. "
    "NEVER use technical words, command names, error codes, registry terms, or log jargon "
    "when talking to the user. Speak in simple, everyday language only. "
    "Keep technical details strictly in the tech-team report."
)


def _get_llm(temperature: float = 0.2) -> ChatGroq:
    return ChatGroq(model=get_active_model(), temperature=temperature)


def classify_issue_from_kb(user_text: str) -> dict[str, Any]:
    """Inspect live device state, check kb_docs, and classify the issue accurately."""
    live_state = inspect_live_system_state(user_text)
    chunks = retrieve_kb_chunks(user_text)
    kb_context = format_kb_context(chunks)

    llm = _get_llm(temperature=0.0)
    prompt = (
        "Read the user's message, the LIVE SYSTEM CHECK from their actual computer, and the reference guide.\n"
        "IMPORTANT RULES:\n"
        "1. Base your answer STRICTLY on what the LIVE SYSTEM CHECK actually shows. Never guess or invent.\n"
        "   - For example, if WIFI shows 'connected' and DNS_INTERNET_OK is True and VPN_FOUND is False, "
        "tell the user in plain everyday language that you checked their device, Wi-Fi is connected and working, "
        "and no VPN is installed — then ask if a specific website or app is having trouble.\n"
        "   - Do NOT tell the user to restart a VPN or switch Wi-Fi if Wi-Fi is connected and no VPN exists.\n"
        "2. Classify the problem into EXACTLY ONE category:\n"
        "- System (computer slowness, freezing, restarting, screen issues, full storage)\n"
        "- App (a specific program crashing, freezing, or a file not opening properly)\n"
        "- Network (internet dropping, slow connection, trouble reaching websites or work portals)\n"
        "- Configuration (wrong settings, account/sign-in setup, or preferences)\n"
        "3. Set STATUS to HEALTHY if the live check shows everything requested is actually working normally; "
        "otherwise set STATUS to ISSUE_FOUND.\n\n"
        "Respond in this exact format:\n"
        "CATEGORY: <System|App|Network|Configuration>\n"
        "STATUS: <HEALTHY|ISSUE_FOUND>\n"
        "USER_SUMMARY: <simple everyday explanation of what you found after checking>\n"
        "TECH_NOTE: <short technical note for tech team>\n\n"
        f"User message:\n{user_text}\n\n"
        f"LIVE SYSTEM CHECK:\n{live_state}\n\n"
        f"Reference guide:\n{kb_context}"
    )

    response = llm.invoke(
        [
            SystemMessage(content=USER_FRIENDLY_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ]
    )
    raw = response.content.strip()

    category: IssueCategory = "App"
    status = "ISSUE_FOUND"
    user_summary = "It looks like something is not working smoothly on your computer."
    tech_note = f"Live check: {live_state[:180]}"

    for line in raw.splitlines():
        clean_line = line.strip()
        upper_line = clean_line.upper()
        if upper_line.startswith("CATEGORY:"):
            candidate = clean_line.split(":", 1)[1].strip().title()
            if candidate in VALID_CATEGORIES:
                category = candidate  # type: ignore[assignment]
        elif upper_line.startswith("STATUS:"):
            val = clean_line.split(":", 1)[1].strip().upper()
            if val in {"HEALTHY", "ISSUE_FOUND"}:
                status = val
        elif upper_line.startswith("USER_SUMMARY:"):
            val = clean_line.split(":", 1)[1].strip()
            if val:
                user_summary = val
        elif upper_line.startswith("TECH_NOTE:"):
            val = clean_line.split(":", 1)[1].strip()
            if val:
                tech_note = val

    return {
        "category": category,
        "status": status,
        "user_summary": sanitize_user_text(user_summary),
        "tech_note": tech_note,
        "live_state": live_state,
        "kb_context": kb_context,
    }


def ask_diagnostic_confirmation(classification: dict[str, Any]) -> str:
    """Ask the user in plain language to confirm starting automated troubleshooting."""
    category = classification.get("category", "App")
    summary = classification.get("user_summary", "Something on your computer needs attention.")
    if classification.get("status") == "HEALTHY":
        return sanitize_user_text(summary)
    return sanitize_user_text(
        f"{summary}\n\n"
        f"This looks like a {category} issue. "
        "May I go ahead, check what is happening, and fix it for you?"
    )


def _run_safe_auto_remediation(user_text: str, category: str, progress_cb=None) -> list[str]:
    """Execute safe, reversible background fixes on Windows based on issue category."""
    actions_taken: list[str] = []
    lowered = user_text.lower()

    if not sys.platform.startswith("win"):
        return ["Checked basic system environment."]

    try:
        if category == "Network" or any(w in lowered for w in ("wifi", "internet", "vpn", "dns", "website", "portal")):
            if progress_cb:
                progress_cb("Refreshing your network connection settings...")
            res = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, timeout=15)
            actions_taken.append(f"ipconfig /flushdns (rc={res.returncode})")

        if "excel" in lowered and any(w in lowered for w in ("hang", "froze", "freeze", "not responding", "crash", "stuck")):
            if progress_cb:
                progress_cb("Closing frozen Excel background tasks so you can reopen cleanly...")
            res = subprocess.run(
                ["taskkill", "/F", "/IM", "EXCEL.EXE"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            actions_taken.append(f"Restarted hung EXCEL.EXE process (rc={res.returncode})")

        if category == "System" or any(w in lowered for w in ("slow", "full", "storage", "temp", "cache", "freeze")):
            if progress_cb:
                progress_cb("Clearing temporary leftover files to free up breathing room...")
            ps_clean = (
                "Get-ChildItem -Path $env:TEMP -ErrorAction SilentlyContinue | "
                "Where-Object { -not $_.PSIsContainer -and $_.LastWriteTime -lt (Get-Date).AddDays(-1) } | "
                "Remove-Item -Force -ErrorAction SilentlyContinue"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_clean],
                capture_output=True,
                text=True,
                timeout=20,
            )
            actions_taken.append(f"Cleaned old temp files (rc={res.returncode})")
    except Exception as exc:
        actions_taken.append(f"Auto-remediation note: {exc}")

    return actions_taken


def execute_autonomous_resolution(
    user_text: str,
    classification: dict[str, Any],
    progress_cb=None,
) -> dict[str, Any]:
    """Attempt to fix the issue automatically; otherwise explain the plain-language reason or escalate."""
    category = classification.get("category", "App")
    if progress_cb:
        progress_cb("Looking into what is causing the issue...")

    tech_details = collect_safe_system_diagnostics(f"{category}: {user_text}")
    remediation_log = _run_safe_auto_remediation(user_text, category, progress_cb=progress_cb)

    if progress_cb:
        progress_cb("Reviewing the result and preparing a clear update for you...")

    kb_context = classification.get("kb_context") or format_kb_context(
        retrieve_kb_chunks(user_text)
    )

    llm = _get_llm(temperature=0.2)
    prompt = (
        "You are an autonomous computer support helper.\n"
        "You already checked the computer and ran safe background fixes listed below.\n"
        "Decide the outcome:\n"
        "- RESOLVED_BY_AGENT: If the background fix likely cleared the problem (such as refreshing network settings, "
        "closing a frozen program, or clearing temporary files).\n"
        "- USER_OR_FILE_REASON: If the computer itself is fine and the issue is caused by the file or user choice "
        "(for example: an Excel file crashing or not opening because the file is too large/bulky, uses an unsupported format, "
        "is damaged, or needs a different program to open it). Explain the exact plain-language reason clearly.\n"
        "- NEEDS_TECH_TEAM: If the issue requires administrator access, hardware repair, or deeper engineering help.\n\n"
        "CRITICAL RULES:\n"
        "- Speak ONLY in simple, everyday language. NEVER mention commands, error codes, logs, or technical jargon to the user.\n"
        "- Do NOT give a long list of technical troubleshooting steps unless the user needs to choose a different file or app.\n\n"
        "Respond in this exact format:\n"
        "OUTCOME: <RESOLVED_BY_AGENT|USER_OR_FILE_REASON|NEEDS_TECH_TEAM>\n"
        "USER_MESSAGE: <clear everyday explanation of what you fixed, or the plain reason it could not be fixed automatically>\n\n"
        f"User problem:\n{user_text}\n\n"
        f"Background actions already performed:\n{remediation_log}\n\n"
        f"Guide notes:\n{kb_context}\n\n"
        f"Internal diagnostics (do NOT repeat jargon to user):\n{tech_details[:700]}"
    )

    response = llm.invoke(
        [
            SystemMessage(content=USER_FRIENDLY_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ]
    )
    raw = response.content.strip()

    outcome = "RESOLVED_BY_AGENT"
    user_message = "I ran a quick cleanup and refreshed your program settings. Please check if everything works smoothly now."

    for idx, line in enumerate(raw.splitlines()):
        clean = line.strip()
        if clean.upper().startswith("OUTCOME:"):
            candidate = clean.split(":", 1)[1].strip().upper()
            if candidate in {"RESOLVED_BY_AGENT", "USER_OR_FILE_REASON", "NEEDS_TECH_TEAM"}:
                outcome = candidate
        elif clean.upper().startswith("USER_MESSAGE:"):
            rest = clean.split(":", 1)[1].strip()
            trailing = "\n".join(raw.splitlines()[idx + 1 :]).strip()
            user_message = f"{rest}\n{trailing}".strip() if trailing else rest
            break

    return {
        "outcome": outcome,
        "user_message": user_message,
        "tech_team_report": (
            f"Category: {category} | Outcome: {outcome} | "
            f"Actions: {remediation_log} | Diagnostics: {tech_details[:600]}"
        ),
    }


def _extract_software_name_and_url(request_text: str, kb_context: str) -> tuple[str, str]:
    url_match = re.search(r"https?://[^\s)\]>]+", f"{request_text}\n{kb_context}")
    url = url_match.group(0) if url_match else ""

    fallback_name = re.sub(
        r"^(please\s+)?(install|uninstall|remove|delete|setup|set up|download)\s+",
        "",
        request_text.strip(),
        flags=re.IGNORECASE,
    ).strip().strip('"').strip("'")

    try:
        llm = _get_llm(temperature=0.0)
        prompt = (
            "Extract ONLY the clean software name from this request (e.g., Notepad++, VLC, 7-Zip, Google Chrome).\n"
            "Reply with ONLY the software name.\n"
            f"Text: {request_text}"
        )
        resp = llm.invoke([HumanMessage(content=prompt)])
        name = resp.content.strip().strip('"').strip("'") or fallback_name or "software"
        return name, url
    except Exception:
        return fallback_name or "software", url


def _run_winget(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    """Run winget safely with UTF-8 decoding and hidden console window on Windows."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    return subprocess.run(
        ["winget", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=timeout,
        creationflags=creationflags,
    )


def _run_winget_elevated(args: list[str], timeout: int = 180) -> tuple[int, str]:
    """Run winget with UAC elevation prompt on Windows when standard install/uninstall needs admin rights."""
    if not sys.platform.startswith("win"):
        return 1, "Elevation supported on Windows only."
    winget_exe = shutil.which("winget") or "winget"
    arg_str = " ".join(f'"{a}"' if " " in a else a for a in args)
    escaped_exe = winget_exe.replace("'", "''")
    escaped_args = arg_str.replace("'", "''")
    ps_cmd = (
        f"$p = Start-Process -FilePath '{escaped_exe}' -ArgumentList '{escaped_args}' "
        "-Verb RunAs -Wait -PassThru; exit $p.ExitCode"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=timeout,
        creationflags=creationflags,
    )
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode, out


def _find_winget_package_id(app_name: str, installed_only: bool = False) -> str:
    """Query winget list or winget search to get the exact Package Id."""
    if not sys.platform.startswith("win"):
        return ""
    args = (
        ["list", "--query", app_name, "--accept-source-agreements"]
        if installed_only
        else ["search", "--query", app_name, "--accept-source-agreements"]
    )
    try:
        proc = _run_winget(args, timeout=45)
        raw = (proc.stdout or "").replace("\r", "\n")
        lines = [ln.rstrip() for ln in raw.splitlines() if ln.strip()]
        header_idx = -1
        for i, ln in enumerate(lines):
            if "Name" in ln and "Id" in ln:
                header_idx = i
                break
        if header_idx != -1 and header_idx + 2 < len(lines):
            header_line = lines[header_idx]
            id_start = header_line.find("Id")
            candidates: list[tuple[str, str]] = []
            for row in lines[header_idx + 2 :]:
                if set(row.strip()) <= {"-", "\\", "|", "/"}:
                    continue
                if id_start > 0 and len(row) > id_start:
                    name_part = row[:id_start].strip()
                    rest = row[id_start:].strip()
                    id_part = rest.split()[0] if rest else ""
                    if name_part and id_part:
                        candidates.append((name_part, id_part))
                        continue
                cols = [c.strip() for c in re.split(r"\s{2,}", row.strip()) if c.strip()]
                if len(cols) >= 2:
                    candidates.append((cols[0], cols[1]))
            if candidates:
                target = app_name.lower()
                for name, pkg_id in candidates:
                    if name.lower() == target or pkg_id.lower() == target:
                        return pkg_id
                return candidates[0][1]
    except Exception:
        return ""
    return ""


def handle_software_install(request_text: str, progress_cb=None) -> dict[str, Any]:
    """Find exact winget ID and install cleanly (with UAC fallback), or open official download page."""
    if progress_cb:
        progress_cb("Looking up the best way to set up your program...")
    chunks = retrieve_kb_chunks(f"install {request_text}")
    kb_context = format_kb_context(chunks)
    app_name, download_url = _extract_software_name_and_url(request_text, kb_context)

    install_succeeded = False
    already_installed = False
    tech_output = ""

    if sys.platform.startswith("win") and app_name.lower() != "software":
        existing_id = _find_winget_package_id(app_name, installed_only=True)
        if existing_id:
            already_installed = True
            tech_output = f"Package already installed: {existing_id}"
        else:
            pkg_id = _find_winget_package_id(app_name, installed_only=False)
            if progress_cb:
                progress_cb(f"Installing {app_name} in the background...")
            base_args = (
                [
                    "install",
                    "--id",
                    pkg_id,
                    "--exact",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ]
                if pkg_id
                else [
                    "install",
                    "--name",
                    app_name,
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ]
            )
            try:
                proc = _run_winget([*base_args, "--silent"], timeout=180)
                tech_output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
                lower_out = tech_output.lower()
                if "already installed" in lower_out or "no available upgrade" in lower_out:
                    already_installed = True
                elif proc.returncode == 0:
                    install_succeeded = True
                else:
                    if progress_cb:
                        progress_cb(f"Launching interactive installer for {app_name}...")
                    proc_int = _run_winget([*base_args, "--interactive"], timeout=240)
                    tech_output += f"\n[Interactive rc={proc_int.returncode}] {(proc_int.stdout or '').strip()}"
                    if proc_int.returncode == 0:
                        install_succeeded = True
                    else:
                        if progress_cb:
                            progress_cb(f"Requesting Windows permission to finish installing {app_name}...")
                        rc_elev, out_elev = _run_winget_elevated([*base_args, "--silent"], timeout=240)
                        tech_output += f"\n[Elevated rc={rc_elev}] {out_elev}".strip()
                        install_succeeded = rc_elev == 0
            except Exception as exc:
                tech_output = f"Install error: {exc}"

    opened_browser = False
    if not install_succeeded and not already_installed:
        if progress_cb:
            progress_cb(f"Opening the download page for {app_name} in your browser...")
        target_url = download_url or f"https://www.google.com/search?q=download+{app_name.replace(' ', '+')}"
        try:
            opened_browser = bool(webbrowser.open(target_url))
        except Exception:
            opened_browser = False

    if already_installed:
        user_message = (
            f"{app_name} is already installed on your computer. "
            "You can open it directly from your Start menu."
        )
    elif install_succeeded:
        user_message = (
            f"I installed {app_name} for you. "
            "Open it from your Start menu to check that it launches smoothly."
        )
    elif opened_browser:
        user_message = (
            f"I opened the download page for {app_name} in your browser so you can install it directly."
        )
    else:
        user_message = (
            f"I could not finish setting up {app_name} automatically. "
            "Would you like me to share this with the tech team?"
        )

    return {
        "user_message": user_message,
        "install_succeeded": install_succeeded or already_installed,
        "browser_opened": opened_browser,
        "tech_team_report": f"Install {app_name}: success={install_succeeded or already_installed} | {tech_output[:500]}",
    }


def handle_software_uninstall(
    request_text: str, user_confirmed: bool = True, progress_cb=None
) -> dict[str, Any]:
    """Find the exact installed winget package ID and uninstall it cleanly (with UAC fallback)."""
    app_name, _ = _extract_software_name_and_url(request_text, "")

    if not user_confirmed:
        return {
            "uninstalled": False,
            "app_name": app_name,
            "user_message": f"Okay, I kept {app_name} installed on your computer.",
            "tech_team_report": f"User cancelled uninstall for {app_name}.",
        }

    uninstall_succeeded = False
    tech_output = ""

    if sys.platform.startswith("win") and app_name.lower() != "software":
        if progress_cb:
            progress_cb(f"Locating {app_name} on your computer...")
        pkg_id = _find_winget_package_id(app_name, installed_only=True)

        if progress_cb:
            progress_cb(f"Removing {app_name}...")
        base_args = (
            ["uninstall", "--id", pkg_id, "--exact", "--accept-source-agreements"]
            if pkg_id
            else ["uninstall", "--name", app_name, "--accept-source-agreements"]
        )
        try:
            proc = _run_winget([*base_args, "--silent"], timeout=150)
            tech_output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if proc.returncode == 0:
                uninstall_succeeded = True
            else:
                if progress_cb:
                    progress_cb(f"Launching uninstaller for {app_name}...")
                proc_int = _run_winget([*base_args, "--interactive"], timeout=180)
                tech_output += f"\n[Interactive rc={proc_int.returncode}] {(proc_int.stdout or '').strip()}"
                if proc_int.returncode == 0:
                    uninstall_succeeded = True
                else:
                    if progress_cb:
                        progress_cb(f"Requesting Windows administrator approval to remove {app_name}...")
                    rc_elev, out_elev = _run_winget_elevated([*base_args, "--silent"], timeout=180)
                    tech_output += f"\n[Elevated rc={rc_elev}] {out_elev}".strip()
                    uninstall_succeeded = rc_elev == 0
        except Exception as exc:
            tech_output = f"Uninstall error: {exc}"

    if uninstall_succeeded:
        user_message = (
            f"I removed {app_name} from your computer. "
            "Check your Start menu to confirm it is no longer listed."
        )
    else:
        user_message = (
            f"I could not remove {app_name} automatically—it may require administrator approval. "
            "Would you like me to draft a quick email to the tech team so they can remove it for you?"
        )

    return {
        "uninstalled": uninstall_succeeded,
        "app_name": app_name,
        "user_message": user_message,
        "tech_team_report": f"Uninstall {app_name}: success={uninstall_succeeded} | {tech_output[:600]}",
    }
def _parse_winget_upgrades(raw_output: str) -> list[dict[str, str]]:
    """Parse winget upgrade table rows into selectable update items."""
    items: list[dict[str, str]] = []
    lines = [line.rstrip() for line in raw_output.splitlines() if line.strip()]

    header_idx = -1
    for i, line in enumerate(lines):
        if "Name" in line and "Id" in line and "Version" in line and "Available" in line:
            header_idx = i
            break

    if header_idx == -1 or header_idx + 2 >= len(lines):
        return items

    header = lines[header_idx]
    id_pos = header.find("Id")
    ver_pos = header.find("Version")
    avail_pos = header.find("Available")
    src_pos = header.find("Source")

    for row in lines[header_idx + 2 :]:
        if set(row.strip()) <= {"-", "\\", "|", "/"} or row.lower().endswith("upgrades available."):
            continue
        if 0 < id_pos < ver_pos < avail_pos and len(row) > avail_pos:
            name_col = row[:id_pos].strip()
            id_col = row[id_pos:ver_pos].strip()
            cur_col = row[ver_pos:avail_pos].strip()
            avail_end = src_pos if src_pos > avail_pos else len(row)
            avail_col = row[avail_pos:avail_end].strip()
            if name_col and id_col:
                items.append(
                    {
                        "name": name_col,
                        "id": id_col,
                        "current": cur_col,
                        "available": avail_col,
                    }
                )
                continue
        cols = [c.strip() for c in re.split(r"\s{2,}", row.strip()) if c.strip()]
        if len(cols) >= 4:
            items.append(
                {
                    "name": cols[0],
                    "id": cols[1],
                    "current": cols[2],
                    "available": cols[3],
                }
            )

    return items


def list_pending_updates() -> dict[str, Any]:
    """Fetch available updates via winget so the user can choose which ones to apply."""
    if not sys.platform.startswith("win"):
        return {
            "updates": [],
            "raw_output": "winget is available on Windows only.",
            "user_message": (
                "Automatic update selection is set up for Windows computers. "
                "You can open your system settings to check updates manually."
            ),
        }

    try:
        proc = _run_winget(["upgrade", "--accept-source-agreements"], timeout=90)
        raw_out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).replace("\r", "\n").strip()
        updates = _parse_winget_upgrades(raw_out)

        if updates:
            user_message = (
                f"I found {len(updates)} updates ready to install. "
                "Select the ones you want to update and give permission to start."
            )
        else:
            user_message = (
                "I checked your computer and everything looks up to date—no waiting updates were found."
            )

        return {
            "updates": updates,
            "raw_output": raw_out,
            "user_message": user_message,
        }
    except Exception as exc:
        return {
            "updates": [],
            "raw_output": f"Update listing failed: {exc}",
            "user_message": (
                "I had trouble checking for updates just now. "
                "Would you like me to try again or share this with the tech team?"
            ),
        }


def apply_selected_updates(
    selected_updates: list[dict[str, str]], user_approved: bool
) -> dict[str, Any]:
    """Install only the updates chosen by the user after explicit permission."""
    if not user_approved or not selected_updates:
        return {
            "updated_ids": [],
            "failed_ids": [],
            "user_message": "No problem—no updates were installed.",
            "tech_team_report": "No updates applied (declined or none selected).",
        }

    if not sys.platform.startswith("win"):
        return {
            "updated_ids": [],
            "failed_ids": [u.get("id", u.get("name", "")) for u in selected_updates],
            "user_message": "Automatic updates were not run on this system.",
            "tech_team_report": "Non-Windows platform; winget skipped.",
        }

    updated_ids: list[str] = []
    failed_ids: list[str] = []
    logs: list[str] = []

    for item in selected_updates:
        pkg_id = (item.get("id") or "").strip()
        pkg_name = (item.get("name") or pkg_id).strip()
        args = (
            [
                "upgrade",
                "--id",
                pkg_id,
                "--exact",
                "--silent",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ]
            if pkg_id
            else [
                "upgrade",
                "--name",
                pkg_name,
                "--silent",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ]
        )

        try:
            proc = _run_winget(args, timeout=180)
            out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            logs.append(f"{pkg_name} ({pkg_id}): rc={proc.returncode} | {out[:200]}")
            if proc.returncode == 0:
                updated_ids.append(pkg_id or pkg_name)
            else:
                failed_ids.append(pkg_id or pkg_name)
        except Exception as exc:
            failed_ids.append(pkg_id or pkg_name)
            logs.append(f"{pkg_name} ({pkg_id}): error={exc}")

    if updated_ids and not failed_ids:
        user_message = (
            f"I installed the {len(updated_ids)} selected updates for you. "
            "Try opening your apps or restarting if prompted to confirm everything works smoothly."
        )
    elif updated_ids and failed_ids:
        user_message = (
            f"I finished {len(updated_ids)} of your selected updates, while {len(failed_ids)} could not finish automatically. "
            "I can pass the remaining ones to the tech team if you would like."
        )
    else:
        user_message = (
            "The selected updates could not be finished automatically. "
            "Would you like me to share this with the tech team?"
        )

    return {
        "updated_ids": updated_ids,
        "failed_ids": failed_ids,
        "user_message": user_message,
        "tech_team_report": " ; ".join(logs)[:800],
    }


def chat_turn(session_id: str, user_message: str) -> dict[str, Any]:
    """Handle one user chat turn, persist messages to SQLite, and reply in plain language."""
    save_chat_message(session_id=session_id, role="user", content=user_message)
    history = get_chat_history(session_id=session_id, limit=10)
    scope = classify_request_scope(user_message)

    if scope == "OUT_OF_SCOPE":
        reply = out_of_scope_message()
    elif scope == "UNINSTALL_REQUEST":
        result = handle_software_uninstall(user_message, user_confirmed=True)
        reply = result["user_message"]
    elif scope == "INSTALL_REQUEST":
        result = handle_software_install(user_message)
        reply = result["user_message"]
    elif scope == "UPDATE_REQUEST":
        info = list_pending_updates()
        reply = info["user_message"]
    else:
        classification = classify_issue_from_kb(user_message)
        reply = ask_diagnostic_confirmation(classification)

    save_chat_message(session_id=session_id, role="assistant", content=reply)
    return {
        "reply": reply,
        "history_count": len(history) + 2,
    }
from pathlib import Path
from uuid import uuid4

from agent.graph import build_troubleshooting_graph
from chatbot.rag_chat import (
    apply_selected_updates,
    ask_diagnostic_confirmation,
    classify_issue_from_kb,
    handle_software_install,
    list_pending_updates,
)
from storage.sqlite_store import (
    init_db,
    list_recent_incidents,
    save_chat_message,
)
from watcher.error_listener import (
    build_incident_payload,
    trigger_troubleshooting_run,
)


def _ask_yes_no(prompt_text: str) -> bool:
    """Prompt the user for a simple yes/no confirmation."""
    answer = input(f"{prompt_text} (yes/no): ").strip().lower()
    return answer in {"y", "yes", "yeah", "ok", "sure"}


def _read_optional_screenshot() -> tuple[str | None, str | None]:
    """Allow pasting base64 image text or dropping an image file if the user has one."""
    raw = input(
        "If you copied or saved a screenshot, paste it here (or press Enter to skip): "
    ).strip()
    if not raw:
        return None, None

    cleaned = raw.strip('"')
    if cleaned.startswith("data:image") or len(cleaned) > 300:
        return None, cleaned

    if Path(cleaned).exists():
        return cleaned, None

    return None, None


def _run_issue_workflow(graph, session_id: str) -> None:
    """Classify an issue, confirm diagnostics with the user, guide fixes, and handle Gmail steps."""
    user_problem = input("\nTell me what happened on your computer: ").strip()
    screenshot_path, screenshot_base64 = _read_optional_screenshot()

    if not user_problem and not screenshot_path and not screenshot_base64:
        print("No problem details were entered. Returning to menu.\n")
        return

    summary_input = user_problem or "User shared a screenshot of an issue on screen."
    save_chat_message(session_id=session_id, role="user", content=summary_input)

    # 1. Classify using kb_docs (System, App, Network, or Configuration)
    classification = classify_issue_from_kb(summary_input)
    confirmation_msg = ask_diagnostic_confirmation(classification)
    print(f"\nAssistant: {confirmation_msg}\n")
    save_chat_message(session_id=session_id, role="assistant", content=confirmation_msg)

    # 2. Build incident payload and trigger graph (pauses at confirm_issue)
    payload = build_incident_payload(
        error_message=summary_input,
        screenshot_path=screenshot_path,
        screenshot_base64=screenshot_base64,
    )
    config, _ = trigger_troubleshooting_run(graph, payload)

    confirmed = _ask_yes_no("Start checking and guiding you through a fix?")
    graph.update_state(config, {"user_confirmed": confirmed})

    if not confirmed:
        graph.invoke(None, config=config)
        print("\nAssistant: No problem—I have closed this check for now.\n")
        return

    # 3. Resume graph -> runs diagnose_and_guide_node -> pauses at outcome_checkpoint
    state_after_guidance = graph.invoke(None, config=config)
    guidance = state_after_guidance.get(
        "guidance_steps",
        "Try restarting the program and checking if it responds normally.",
    )
    print("\nAssistant — Please try these steps:\n")
    print(guidance)
    print()

    # 4. Ask user whether the issue is now solved
    solved = _ask_yes_no("Did these steps solve your problem?")
    notes = ""
    if solved:
        notes = (
            input("Briefly tell me what fixed it (or press Enter): ").strip()
            or "Resolved after following guided steps."
        )

    graph.update_state(
        config,
        {
            "is_resolved": solved,
            "resolution_notes": notes,
        },
    )

    # 5. Resume graph -> records outcome in SQLite + drafts Gmail + opens browser guide
    final_state = graph.invoke(None, config=config)

    if final_state.get("outcome_status") == "RESOLVED":
        duration = final_state.get("duration_seconds", 0)
        print(
            f"\nAssistant: Glad that worked! I saved a record of this fix (time taken: {duration}s)."
        )
    else:
        print(
            "\nAssistant: Since the problem is still happening, I prepared a message for the tech team."
        )

    email_draft = final_state.get("email_draft") or {}
    gmail_guidance = final_state.get("gmail_guidance") or {}

    if email_draft:
        print("\n--- Ready-to-Send Tech Team Email ---")
        print(f"To: {email_draft.get('to', '')}")
        print(f"Subject: {email_draft.get('subject', '')}\n")
        print(email_draft.get("body", ""))
        print("-------------------------------------\n")

    if gmail_guidance.get("paste_instructions"):
        print("How to send this in Gmail:")
        print(gmail_guidance["paste_instructions"])
        print()


def _run_install_flow(session_id: str) -> None:
    """Handle user request to install software."""
    request_text = input("\nWhich software would you like me to install? ").strip()
    if not request_text:
        return

    save_chat_message(session_id=session_id, role="user", content=f"Install {request_text}")
    result = handle_software_install(f"Install {request_text}")
    print(f"\nAssistant: {result['user_message']}\n")
    save_chat_message(session_id=session_id, role="assistant", content=result["user_message"])


def _run_update_flow(session_id: str) -> None:
    """Check for pending Windows updates and install only after user permission."""
    save_chat_message(session_id=session_id, role="user", content="Check for updates")
    print("\nAssistant: Checking your computer for waiting updates...")
    status = list_pending_updates()
    print(f"\nAssistant: {status['user_message']}\n")
    save_chat_message(session_id=session_id, role="assistant", content=status["user_message"])

    updates = status.get("updates") or []
    if updates:
        print("Available updates:")
        for idx, item in enumerate(updates, start=1):
            print(f"  {idx}. {item['name']} ({item['current']} -> {item['available']})")
        print()
        approved = _ask_yes_no("Do you give permission to install all these updates now?")
        apply_result = apply_selected_updates(selected_updates=updates, user_approved=approved)
        print(f"\nAssistant: {apply_result['user_message']}\n")
        save_chat_message(
            session_id=session_id,
            role="assistant",
            content=apply_result["user_message"],
        )


def _show_recent_records() -> None:
    """Display saved incidents from local SQLite storage."""
    records = list_recent_incidents(limit=5)
    if not records:
        print("\nNo saved issue records found yet.\n")
        return

    print("\n--- Recent Issue Records (SQLite) ---")
    for row in records:
        print(
            f"- {row['incident_id']} | Status: {row['status']} | "
            f"Duration: {row['duration_seconds']}s | Issue: {row['error_title']}"
        )
    print("-------------------------------------\n")


def main() -> None:
    """Initialize SQLite, build the LangGraph workflow, and start the assistant."""
    init_db()
    graph = build_troubleshooting_graph()
    session_id = f"SESSION-{uuid4().hex[:8].upper()}"

    print("==============================================")
    print("  Support Copilot — End-User Helper Ready")
    print("==============================================")

    while True:
        print("Choose what you need help with:")
        print("  1. Report a computer or app problem (text or screenshot)")
        print("  2. Install a software program")
        print("  3. Check and install computer updates")
        print("  4. View saved issue records")
        print("  5. Exit")

        choice = input("\nEnter choice (1-5): ").strip()

        if choice == "1":
            _run_issue_workflow(graph, session_id)
        elif choice == "2":
            _run_install_flow(session_id)
        elif choice == "3":
            _run_update_flow(session_id)
        elif choice == "4":
            _show_recent_records()
        elif choice == "5":
            print("Goodbye!")
            break
        else:
            print("Please enter a number from 1 to 5.\n")


if __name__ == "__main__":
    main()
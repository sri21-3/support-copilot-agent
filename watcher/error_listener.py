from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any, Callable, Iterator
from uuid import uuid4

ERROR_KEYWORDS = (
    "error",
    "critical",
    "fatal",
    "exception",
    "traceback",
    "failed",
    "failure",
    "timeout",
    "not responding",
)


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def build_incident_payload(
    error_message: str = "",
    logs: str = "",
    screenshot_path: str | None = None,
    screenshot_base64: str | None = None,
    incident_id: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Create a structured initial state dictionary for the troubleshooting graph."""
    return {
        "incident_id": incident_id or f"INC-{uuid4().hex[:8].upper()}",
        "timestamp": timestamp or _utc_now_iso(),
        "error_message": (error_message or "").strip(),
        "logs": (logs or "").strip(),
        "screenshot_path": screenshot_path,
        "screenshot_base64": screenshot_base64,
    }


def is_error_line(line: str, keywords: tuple[str, ...] = ERROR_KEYWORDS) -> bool:
    """Return True if a log line matches common error or failure indicators."""
    lowered = (line or "").lower()
    return any(keyword in lowered for keyword in keywords)


def watch_log_file(
    log_path: Path,
    poll_interval: float = 1.5,
    start_at_end: bool = True,
    on_error: Callable[[dict[str, Any]], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """Tail a log file and yield incident payloads whenever new error lines appear."""
    target = Path(log_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.touch()

    with target.open("r", encoding="utf-8", errors="ignore") as handle:
        if start_at_end:
            handle.seek(0, 2)

        recent_lines: list[str] = []
        while True:
            line = handle.readline()
            if not line:
                time.sleep(poll_interval)
                continue

            clean_line = line.rstrip("\r\n")
            recent_lines.append(clean_line)
            if len(recent_lines) > 25:
                recent_lines.pop(0)

            if is_error_line(clean_line):
                payload = build_incident_payload(
                    error_message=clean_line[:160],
                    logs="\n".join(recent_lines[-10:]),
                )
                if on_error:
                    on_error(payload)
                yield payload


def trigger_troubleshooting_run(
    graph: Any,
    payload: dict[str, Any],
) -> tuple[dict[str, str], dict[str, Any]]:
    """Start a graph execution for an incident and pause at the first interrupt."""
    incident_id = payload["incident_id"]
    config = {"configurable": {"thread_id": incident_id}}
    state_after_pause = graph.invoke(payload, config=config)
    return config, state_after_pause
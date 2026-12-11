from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any

from config.settings import SQLITE_DB_PATH

MAX_STORED_INCIDENTS = 10


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path = SQLITE_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row access by column name."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = SQLITE_DB_PATH) -> None:
    """Create required SQLite tables and run lightweight schema migrations."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                error_title TEXT NOT NULL,
                issue_type TEXT NOT NULL DEFAULT 'App',
                error_logs TEXT NOT NULL,
                started_at TEXT NOT NULL,
                resolved_at TEXT,
                duration_seconds INTEGER,
                status TEXT NOT NULL,
                resolution_summary TEXT
            )
            """
        )
        # Migrate existing DBs that lack issue_type
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(incidents)").fetchall()
        }
        if "issue_type" not in cols:
            conn.execute(
                "ALTER TABLE incidents ADD COLUMN issue_type TEXT NOT NULL DEFAULT 'App'"
            )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS issue_stats (
                stat_key TEXT PRIMARY KEY,
                total_count INTEGER NOT NULL DEFAULT 0,
                solved_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        # Ensure at most MAX_STORED_INCIDENTS are kept
        conn.execute(
            """
            DELETE FROM incidents
            WHERE incident_id NOT IN (
                SELECT incident_id FROM incidents
                ORDER BY started_at DESC
                LIMIT ?
            )
            """,
            (MAX_STORED_INCIDENTS,),
        )
        conn.commit()


def _bump_stat(conn: sqlite3.Connection, stat_key: str, total_delta: int = 0, solved_delta: int = 0) -> None:
    conn.execute(
        """
        INSERT INTO issue_stats (stat_key, total_count, solved_count)
        VALUES (?, ?, ?)
        ON CONFLICT(stat_key) DO UPDATE SET
            total_count = total_count + excluded.total_count,
            solved_count = solved_count + excluded.solved_count
        """,
        (stat_key, total_delta, solved_delta),
    )


def create_incident(
    incident_id: str,
    error_title: str,
    error_logs: str,
    started_at: str | None = None,
    issue_type: str = "App",
    db_path: Path = SQLITE_DB_PATH,
) -> None:
    """Insert a newly confirmed incident into SQLite and cap stored records at 10."""
    start_ts = started_at or _utc_now_iso()
    clean_type = (issue_type or "App").strip() or "App"
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT incident_id FROM incidents WHERE incident_id = ?",
            (incident_id,),
        ).fetchone()

        conn.execute(
            """
            INSERT OR REPLACE INTO incidents (
                incident_id,
                error_title,
                issue_type,
                error_logs,
                started_at,
                resolved_at,
                duration_seconds,
                status,
                resolution_summary
            )
            VALUES (?, ?, ?, ?, ?, NULL, NULL, 'IN_PROGRESS', NULL)
            """,
            (incident_id, error_title, clean_type, error_logs, start_ts),
        )

        if not existing:
            _bump_stat(conn, "__ALL__", total_delta=1, solved_delta=0)
            _bump_stat(conn, f"type:{clean_type}", total_delta=1, solved_delta=0)

        # Keep only the 10 most recent past records
        conn.execute(
            """
            DELETE FROM incidents
            WHERE incident_id NOT IN (
                SELECT incident_id FROM incidents
                ORDER BY started_at DESC
                LIMIT ?
            )
            """,
            (MAX_STORED_INCIDENTS,),
        )
        conn.commit()


def mark_incident_resolved(
    incident_id: str,
    resolution_summary: str,
    resolved_at: str | None = None,
    db_path: Path = SQLITE_DB_PATH,
) -> int:
    """Mark an incident RESOLVED, compute duration_seconds, update solved stats, and return duration."""
    end_ts = resolved_at or _utc_now_iso()
    end_dt = datetime.fromisoformat(end_ts)

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT started_at, status, issue_type FROM incidents WHERE incident_id = ?",
            (incident_id,),
        ).fetchone()

        if row and row["started_at"]:
            start_dt = datetime.fromisoformat(row["started_at"])
            duration_seconds = max(0, int((end_dt - start_dt).total_seconds()))
        else:
            duration_seconds = 0

        already_resolved = bool(row and row["status"] == "RESOLVED")
        issue_type = (row["issue_type"] if row and row["issue_type"] else "App")

        conn.execute(
            """
            UPDATE incidents
            SET resolved_at = ?,
                duration_seconds = ?,
                status = 'RESOLVED',
                resolution_summary = ?
            WHERE incident_id = ?
            """,
            (end_ts, duration_seconds, resolution_summary, incident_id),
        )

        if not already_resolved:
            _bump_stat(conn, "__ALL__", total_delta=0, solved_delta=1)
            _bump_stat(conn, f"type:{issue_type}", total_delta=0, solved_delta=1)

        conn.commit()

    return duration_seconds


def mark_incident_escalated(
    incident_id: str,
    notes: str = "Drafted email for tech team escalation",
    db_path: Path = SQLITE_DB_PATH,
) -> None:
    """Record that an unresolved incident moved to escalation draft stage."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE incidents
            SET status = 'ESCALATED_DRAFT',
                resolution_summary = ?
            WHERE incident_id = ?
            """,
            (notes, incident_id),
        )
        conn.commit()


def list_recent_incidents(
    limit: int = MAX_STORED_INCIDENTS,
    db_path: Path = SQLITE_DB_PATH,
) -> list[dict[str, Any]]:
    """Return recent incidents (capped at MAX_STORED_INCIDENTS) ordered by start time descending."""
    capped = min(max(1, limit), MAX_STORED_INCIDENTS)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM incidents
            ORDER BY started_at DESC
            LIMIT ?
            """,
            (capped,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_issue_stats(db_path: Path = SQLITE_DB_PATH) -> dict[str, Any]:
    """Return cumulative solved counts, total issues, stored record count, and per-type breakdown."""
    with get_connection(db_path) as conn:
        all_row = conn.execute(
            "SELECT total_count, solved_count FROM issue_stats WHERE stat_key = '__ALL__'"
        ).fetchone()
        type_rows = conn.execute(
            "SELECT stat_key, total_count, solved_count FROM issue_stats WHERE stat_key LIKE 'type:%'"
        ).fetchall()
        stored_row = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()
        resolved_in_table = conn.execute(
            "SELECT COUNT(*) AS cnt FROM incidents WHERE status = 'RESOLVED'"
        ).fetchone()

    stored_count = int(stored_row["cnt"]) if stored_row else 0
    total_issues = int(all_row["total_count"]) if all_row else stored_count
    total_solved = int(all_row["solved_count"]) if all_row else (
        int(resolved_in_table["cnt"]) if resolved_in_table else 0
    )

    by_type: dict[str, dict[str, int]] = {}
    for row in type_rows:
        name = row["stat_key"].split("type:", 1)[1]
        by_type[name] = {
            "total": int(row["total_count"]),
            "solved": int(row["solved_count"]),
        }

    return {
        "total_issues": total_issues,
        "total_solved": total_solved,
        "stored_count": stored_count,
        "max_stored": MAX_STORED_INCIDENTS,
        "by_type": by_type,
    }


def save_chat_message(
    session_id: str,
    role: str,
    content: str,
    db_path: Path = SQLITE_DB_PATH,
) -> None:
    """Persist a single chatbot message (user or assistant) to SQLite."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, content, _utc_now_iso()),
        )
        conn.commit()


def get_chat_history(
    session_id: str,
    limit: int = 20,
    db_path: Path = SQLITE_DB_PATH,
) -> list[dict[str, Any]]:
    """Fetch recent messages for a given chat session in chronological order."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, role, content, created_at
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]
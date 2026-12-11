from pathlib import Path
import sqlite3
from typing import Any, Literal

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import (
    confirm_issue_node,
    diagnose_and_guide_node,
    draft_tech_email_node,
    prepare_incident_node,
    resolve_record_and_mail_node,
)
from agent.state import IncidentState
from config.settings import DATA_DIR

CHECKPOINTS_DB_PATH = Path(DATA_DIR) / "checkpoints.db"


def _outcome_checkpoint_node(state: IncidentState) -> dict[str, Any]:
    """Pass-through node placed before outcome routing so the user can test guidance."""
    return {}


def _route_after_confirm(
    state: IncidentState,
) -> Literal["diagnose_and_guide", "__end__"]:
    """Proceed to KB diagnosis if confirmed; exit if user dismissed the prompt."""
    if state.get("user_confirmed") is False:
        return "__end__"
    return "diagnose_and_guide"


def _route_after_guidance(
    state: IncidentState,
) -> Literal["resolve_record_and_mail", "draft_tech_email"]:
    """Route to resolution logging or escalation email draft based on user feedback."""
    if state.get("is_resolved") is True:
        return "resolve_record_and_mail"
    return "draft_tech_email"


def build_troubleshooting_graph(checkpoints_db_path: Path = CHECKPOINTS_DB_PATH):
    """Build and compile the human-in-the-loop troubleshooting LangGraph workflow."""
    db_file = Path(checkpoints_db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    # check_same_thread=False allows resuming checkpoints across threads/UI callbacks
    conn = sqlite3.connect(str(db_file), check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    builder = StateGraph(IncidentState)

    builder.add_node("prepare_incident", prepare_incident_node)
    builder.add_node("confirm_issue", confirm_issue_node)
    builder.add_node("diagnose_and_guide", diagnose_and_guide_node)
    builder.add_node("outcome_checkpoint", _outcome_checkpoint_node)
    builder.add_node("resolve_record_and_mail", resolve_record_and_mail_node)
    builder.add_node("draft_tech_email", draft_tech_email_node)

    builder.add_edge(START, "prepare_incident")
    builder.add_edge("prepare_incident", "confirm_issue")
    builder.add_conditional_edges("confirm_issue", _route_after_confirm)
    builder.add_edge("diagnose_and_guide", "outcome_checkpoint")
    builder.add_conditional_edges("outcome_checkpoint", _route_after_guidance)
    builder.add_edge("resolve_record_and_mail", END)
    builder.add_edge("draft_tech_email", END)

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=["confirm_issue", "outcome_checkpoint"],
    )
from typing import Literal, Optional, TypedDict

OutcomeStatus = Literal["PENDING", "DISMISSED", "RESOLVED", "ESCALATED_DRAFT"]


class IncidentState(TypedDict, total=False):
    """Shared state schema for the user-end troubleshooting LangGraph agent."""

    # Incident identity & user-reported context
    incident_id: str
    timestamp: str
    error_message: str
    screenshot_path: Optional[str]
    screenshot_base64: Optional[str]
    extracted_screen_text: str
    logs: str
    diagnostics_collected: str

    # Step 1: User confirmation after error detection / report
    user_confirmed: Optional[bool]

    # Step 2: Knowledge base retrieval & user guidance
    kb_context: str
    guidance_steps: str

    # Step 3: Resolution feedback & timing
    is_resolved: Optional[bool]
    resolution_notes: str
    duration_seconds: Optional[int]

    # Step 4: LLM-generated Gmail content & browser paste instructions
    email_draft: Optional[dict[str, str]]
    gmail_guidance: Optional[dict[str, object]]

    # Final workflow outcome
    outcome_status: OutcomeStatus
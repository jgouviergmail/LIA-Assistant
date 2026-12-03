"""Typed reply and forward cards, projected from the preparation's exact source and files."""

from collections.abc import Mapping

from src.domains.agents.drafts.models import EmailForwardDraftInput, EmailReplyDraftInput
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.email_compose import reply_subject


def reply_draft_output(result: Mapping[str, object], language: str) -> UnifiedToolOutput:
    """Retain recipients, files and private proofs while presenting the client's reply subject."""
    if "error_code" in result:
        return UnifiedToolOutput.failure(
            message=str(result["message"]), error_code=str(result["error_code"])
        )
    draft = EmailReplyDraftInput.model_validate(
        {"subject": "", **result, "user_language": language}
    )
    draft = draft.model_copy(
        update={"subject": reply_subject(draft.original_subject) if draft.original_subject else ""}
    )
    return DraftService().create_email_reply_draft(
        draft_input=draft, source_tool="reply_email_tool"
    )


def forward_draft_output(result: Mapping[str, object], language: str) -> UnifiedToolOutput:
    """Retain the selected original mail and attachments while adding its forward prefix once."""
    draft = EmailForwardDraftInput.model_validate(
        {"subject": "", **result, "body": result.get("body", ""), "user_language": language}
    )
    original = draft.original_subject
    subject = (
        f"Fwd: {original}" if original and not original.lower().startswith("fwd:") else original
    )
    draft = draft.model_copy(update={"subject": subject})
    return DraftService().create_email_forward_draft(
        draft_input=draft, source_tool="forward_email_tool"
    )

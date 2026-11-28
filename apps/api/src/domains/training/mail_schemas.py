"""Explicit selected-text handoffs, with no recipient inference or provider act."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from src.core.constants import TRAINING_POLL_SECONDS, WORKBENCH_MAIL_BODY_MAX_CHARS
from src.domains.training.mail_models import HandoffSource, HandoffState
from src.domains.training.schemas import RevisionCommand
from src.infrastructure.email.html_body import clean_message_html


class CreateMailHandoff(RevisionCommand):
    """The exact preview the person chose and edited, tied to its source revision."""

    source_kind: HandoffSource = Field(
        description="Readable attempt or independently retained selection"
    )
    selection_id: UUID | None = Field(
        default=None,
        description="Explicit eligible learner segment or saved Language target selected for this short plain-text draft",
    )
    source_id: UUID = Field(description="Owner-scoped reviewed source identity")
    body: str = Field(
        min_length=1,
        max_length=WORKBENCH_MAIL_BODY_MAX_CHARS,
        description="Reviewed plain text within the native mail composer's body limit",
    )
    html: str | None = Field(
        default=None,
        max_length=WORKBENCH_MAIL_BODY_MAX_CHARS,
        description="Optional reviewed formatting for a complete report",
    )

    @field_validator("html")
    @classmethod
    def _rebuild_html(cls, value: str | None, _info: ValidationInfo) -> str | None:
        """Only composer-safe markup can be stored and returned to the editor."""
        html = clean_message_html(value) if value else None
        if html and len(html) > WORKBENCH_MAIL_BODY_MAX_CHARS:
            raise ValueError("Formatted body exceeds the native mail body limit")
        return html or None


class MailHandoffView(BaseModel):
    """Reloads redeem the same composition; a saved draft is independently retained."""

    id: UUID = Field(description="Opaque composition identity and native submission key")
    state: HandoffState = Field(description="Explicit native adoption status")
    body: str | None = Field(
        description="Unadopted readable words; absent after a provider submission"
    )
    html: str | None = Field(
        default=None, description="Sanitized formatting for the same readable words, when present"
    )
    expires_at: datetime = Field(description="Deadline of the unadopted imported body")
    server_now: datetime = Field(description="Database time after source checks")
    draft_id: str | None = Field(description="Provider draft identity after acknowledged adoption")
    poll_seconds: int = Field(
        default=TRAINING_POLL_SECONDS, description="Read-only source revalidation interval"
    )

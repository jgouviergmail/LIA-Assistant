"""One encrypted content envelope preserves server-owned session lineage on every write."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.focus.duration import DurationClock, advance_duration, measured_duration
from src.domains.focus.errors import refuse
from src.domains.focus.policy import IntervalState
from src.domains.focus.schemas import DurationView, PrivateContent, SessionView


class StoredContent(PrivateContent):
    """Legacy words remain readable; lineage can only be supplied by the server."""

    session: SessionView | None = Field(default=None, description="Explicit session lineage")
    duration: DurationClock | None = Field(default=None, description="Server-owned active time")


def read_content(encrypted: str) -> PrivateContent:
    """Expose personal words without accepting server metadata on the write contract."""
    stored = StoredContent.model_validate_json(decrypt_data(encrypted))
    return PrivateContent.model_validate(stored.model_dump(exclude={"session", "duration"}))


def session_of(encrypted: str | None, identity: UUID) -> SessionView:
    """Legacy entries stand alone; never guess a relationship from their wording."""
    if encrypted is None:
        return SessionView(id=identity, title="")
    stored = StoredContent.model_validate_json(decrypt_data(encrypted))
    return stored.session or SessionView(id=identity, title=stored.intention)


def encrypt_content(
    content: PrivateContent, session: SessionView, duration: DurationClock | None = None
) -> str:
    """Keep the inherited title inside the same private expiry and export boundary."""
    return encrypt_data(
        StoredContent(**content.model_dump(), session=session, duration=duration).model_dump_json()
    )


def replace_content(
    encrypted: str, identity: UUID, content: PrivateContent, *, preparation: bool = False
) -> str:
    """Edit words without changing established titles or losing a continuation's lineage."""
    previous = read_content(encrypted)
    if not preparation and content.intention != previous.intention:
        refuse("focus_title_frozen")
    session = session_of(encrypted, identity)
    if preparation and session.id == identity:
        session = SessionView(id=identity, title=content.intention)
    stored = StoredContent.model_validate_json(decrypt_data(encrypted))
    return encrypt_content(content, session, stored.duration)


def advance_content_duration(
    encrypted: str, before: IntervalState | None, after: IntervalState
) -> str:
    """Persist accounting in the same atomic transition and private retention envelope."""
    stored = StoredContent.model_validate_json(decrypt_data(encrypted))
    duration = advance_duration(stored.duration, before, after)
    if duration == stored.duration:
        return encrypted
    return encrypt_data(stored.model_copy(update={"duration": duration}).model_dump_json())


def duration_of(
    encrypted: str | None, now: datetime | None = None, deadline: datetime | None = None
) -> DurationView | None:
    """Expose only measured seconds, including from a kept copy with no source left."""
    if encrypted is None:
        return None
    stored = StoredContent.model_validate_json(decrypt_data(encrypted))
    return measured_duration(stored.duration, now, deadline) if stored.duration else None

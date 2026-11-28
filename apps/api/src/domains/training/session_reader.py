"""Theatre rehearsals as LIA's own context may know them: a title, an instant, a duration.

Offered to ``domains/shared/private_sessions`` (the boot installs it). A
rehearsal counts once its owner started it, and while its words still exist.
Its title is the one the person gave the exercise; its duration runs from the
start to the person's stop, pauses included (no pause is timestamped), and is
unknown while it runs or when it lapsed instead of being stopped. Nothing else
of the preparation, the exchange or the review leaves this module.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from src.core.security.utils import decrypt_data
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.shared.display_queries import read_display_page
from src.domains.shared.private_sessions import SessionItem, SessionReading
from src.domains.training.models import TrainingAttempt, TrainingPayload
from src.domains.training.types import TrainingFeature
from src.infrastructure.database.session import get_db_context


class _Title(BaseModel):
    """The one field of a preparation this module reads."""

    model_config = ConfigDict(extra="ignore")
    title: str = Field(description="The person's rehearsal title")


class _Titled(BaseModel):
    """An attempt's stored words, of which only the preparation's title is read."""

    model_config = ConfigDict(extra="ignore")
    preparation: _Title = Field(description="Only the title of the private preparation")


def _seconds(started_at: datetime, stopped_at: datetime | None, outcome: str | None) -> int | None:
    """From the start to the person's stop; unknown while running or once lapsed."""
    if outcome != "stopped" or stopped_at is None:
        return None
    return max(round((stopped_at - started_at).total_seconds()), 0)


def _item(
    started_at: datetime | None,
    stopped_at: datetime | None,
    outcome: str | None,
    content: str,
) -> SessionItem:
    """Project a readable rehearsal without exposing its preparation or exchange."""
    if started_at is None:
        raise ValueError("A readable Theatre session must have started")
    return SessionItem(
        title=_Titled.model_validate_json(decrypt_data(content)).preparation.title,
        started_at=started_at,
        seconds=_seconds(started_at, stopped_at, outcome),
    )


async def read_theatre_sessions(
    *, user_id: UUID, since: datetime, limit: int
) -> SessionReading | None:
    """The person's rehearsals started since ``since``, newest first.

    Args:
        user_id: The person.
        since: The start of the window.
        limit: The most recent rehearsals to read; the total counts them all.

    Returns:
        The exact total and the rehearsals read, or None while Theatre is switched off.
    """
    if not await is_capability_enabled(PlatformCapability.THEATRE):
        return None
    started = (
        TrainingAttempt.user_id == user_id,
        TrainingAttempt.feature == TrainingFeature.THEATRE,
        TrainingAttempt.started_at.is_not(None),
        TrainingAttempt.started_at >= since,
        TrainingAttempt.expires_at > func.clock_timestamp(),
    )
    async with get_db_context() as db:
        items, total = await read_display_page(
            db,
            select(
                TrainingAttempt.started_at,
                TrainingAttempt.stopped_at,
                TrainingAttempt.outcome,
                TrainingPayload.content_encrypted,
            )
            .join(
                TrainingPayload,
                (TrainingPayload.id == TrainingAttempt.id)
                & (TrainingPayload.user_id == TrainingAttempt.user_id),
            )
            .where(*started)
            .order_by(TrainingAttempt.started_at.desc(), TrainingAttempt.id.desc()),
            decode=lambda row: _item(row[0], row[1], row[2], row[3]),
            query="",
            text_of=lambda _item: (),
            limit=limit,
        )
    return SessionReading(total=total, items=tuple(items))

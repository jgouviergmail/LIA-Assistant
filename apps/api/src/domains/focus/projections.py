"""Participant projections have no path to private work, coaching or usage."""

from datetime import timedelta
from typing import Literal, cast
from uuid import UUID

from src.core.constants import FOCUS_SHARED_VALID_SECONDS
from src.domains.focus.shared_repository import AuthorizedRhythm
from src.domains.focus.shared_schemas import ParticipantView, SharedView


def project_shared(reader: UUID, scope: AuthorizedRhythm) -> SharedView | None:
    """Project only a current invited/admitted reader accepted by every visible peer."""
    own = scope.member(reader)
    joined = [row for row in scope.members if row.state == "joined"]
    if own.state not in {"invited", "joined"} or not scope.accepted(
        {reader, *(row.user_id for row in joined)}
    ):
        return None
    return SharedView(
        id=scope.row.id,
        revision=scope.row.revision,
        state=scope.row.state,
        membership=cast(Literal["invited", "joined"], own.state),
        duration_seconds=scope.row.duration_seconds,
        deadline_at=scope.row.deadline_at,
        admission_closed=scope.row.admission_closed,
        valid_until=min(
            scope.row.expires_at, scope.now + timedelta(seconds=FOCUS_SHARED_VALID_SECONDS)
        ),
        participants=[
            ParticipantView(
                id=row.user_id,
                name=scope.users[row.user_id].full_name or "",
                organizer=row.organizer,
            )
            for row in joined
        ],
    )

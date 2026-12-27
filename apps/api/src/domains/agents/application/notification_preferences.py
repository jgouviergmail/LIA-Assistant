"""The assistant reads and switches the person's notification grid (ADR-406).

No model, provider or delivery is involved. A read returns the grid the settings show (the
same service, the same rows). A change names switches — an event's push, toast or banner —
and is reversible personalisation, applied without a confirmation card
(`confirmation_policy`): it is prepared from the grid as it stood, and written only if the
switches it names still hold those values (compare-and-set under the person's and the
grid's row locks), each through the settings' own door, so the screen and the assistant
change the grid the same way. That door is OFFERED through
`domains/shared/notification_grid`: `notifications` imports `agents`, so this module
importing it back would close a runtime cycle (F009).
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ResourceConflictError
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.authorization import load_actor
from src.domains.agents.application.availability import require_application_tools
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.notification_preference_schemas import (
    NotificationGridProjection,
    NotificationPreferenceField,
    NotificationPreferencesPatch,
    channel_key,
)
from src.domains.agents.application.notification_preference_spec import (
    NOTIFICATION_PREFERENCES_UPDATE_OPERATION,
)
from src.domains.shared.notification_events import NotificationChannel
from src.domains.shared.notification_grid import Grid, notification_grid
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt

_RESOURCE = "notification_preferences"
#: A change's before and after hold the named switches under the field the act declares, so
#: the screen's invalidation names it (`state_changes.publish_preference_change`).
_CHANGES = NotificationPreferenceField.CHANGES.value


async def _require(db: AsyncSession, actor_id: UUID) -> User:
    """The assistant's tools and the person, read fresh."""
    await require_application_tools(db)
    return await load_actor(db, actor_id)


def _switches(view: Grid) -> dict[str, bool]:
    """Every switch the person sees, under its name (``event.channel``)."""
    return {
        channel_key(row.event, channel): bool(getattr(row, channel.value))
        for row in view.events
        for channel in NotificationChannel
    }


async def read_notification_preferences(
    db: AsyncSession, actor_id: UUID
) -> NotificationGridProjection:
    """The grid as the settings show it: every event the account receives, its channels."""
    actor = await _require(db, actor_id)
    grid = await notification_grid().grid(db, actor_id, superuser=actor.is_superuser)
    return NotificationGridProjection.of(grid)


async def prepare_notification_preferences(
    db: AsyncSession,
    actor_id: UUID,
    patch: NotificationPreferencesPatch,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A change naming only the asked switches, with their current values beside.

    Raises:
        ValueError: A switch of an event this account does not receive (an incident for
            someone who is no administrator), or the e-mail switched on for an account
            that has no active mailbox for LIA (the settings' own door refuses it at the
            write: said here, before any change is prepared).
    """
    validated = NotificationPreferencesPatch.model_validate(patch.model_dump(exclude_unset=True))
    grid = await read_notification_preferences(db, actor_id)
    current = _switches(grid)
    requested = validated.requested()
    if not requested.keys() <= current.keys():
        raise ValueError("A notification event this account does not receive")
    if not grid.email_available and any(
        change.channel is NotificationChannel.EMAIL and change.enabled
        for change in validated.changes
    ):
        raise ValueError("The e-mail channel needs an active mailbox for LIA")
    return build_action_content(
        actor_id,
        NOTIFICATION_PREFERENCES_UPDATE_OPERATION,
        validated,
        {_CHANGES: {name: current[name] for name in requested}},
        {_CHANGES: dict(requested)},
        command_id=command_id,
    )


async def execute_notification_preferences(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Write the prepared switches if those it was prepared from still hold.

    Raises:
        ValueError: The draft does not carry exactly the prepared selection.
        ResourceConflictError: A named switch changed since the change was prepared.
        CommandRejected: The change expired, or its commit's outcome is unknown.
    """
    patch = NotificationPreferencesPatch.model_validate(draft.intent)
    requested = patch.requested()
    expected = draft.before.get(_CHANGES)
    if draft.after != {_CHANGES: requested} or not isinstance(expected, dict):
        raise ValueError("Notification preferences require the exact prepared selection")
    if expected.keys() != requested.keys():
        raise ValueError("Notification preferences require the exact prepared selection")
    actor = await _require(db, actor_id)
    # The person's row serialises two changes of a grid never stored yet; the grid's own
    # row, once it exists, against the settings' writes.
    await db.scalar(select(User.id).where(User.id == actor.id).with_for_update())
    door = notification_grid()
    await door.lock(db, actor_id)
    current = _switches(await door.grid(db, actor_id, superuser=actor.is_superuser))
    if {name: current.get(name) for name in requested} != expected:
        raise ResourceConflictError(_RESOURCE, detail={"error_code": "STALE_STATE"})
    if requested == expected:
        receipt.no_op = True
    else:
        for change in patch.changes:
            await door.switch(
                db,
                actor_id,
                event=change.event,
                channel=change.channel,
                enabled=change.enabled,
                superuser=actor.is_superuser,
            )
    await _require(db, actor_id)
    if datetime.now(UTC) >= draft.expires_at:
        raise CommandRejected("EXPIRED")
    try:
        await db.commit()
    except SQLAlchemyError as exc:
        raise CommandRejected("COMPLETION_UNKNOWN") from exc
    receipt.committed = True

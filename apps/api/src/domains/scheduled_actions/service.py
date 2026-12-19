"""
Scheduled Actions service for business logic.

Handles CRUD operations, schedule recalculation, and timezone cascade updates.
When a routine next runs is asked of ONE place, ``trigger.TriggerPlan``: a
schedule for a time routine, the system's checks for a condition routine
(ADR-322), the calls to its address for a webhook routine (ADR-386) — whose
address and secret ``webhook_address`` draws and erases.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import SCHEDULED_ACTIONS_MAX_PER_USER
from src.core.exceptions import (
    ResourceNotFoundError,
    ValidationError,
    raise_scheduled_action_already_executing,
)
from src.core.recurrence import RecurrenceError, RecurrenceSpec
from src.core.time_utils import now_utc
from src.domains.scheduled_actions.discussion_target import (
    choose_discussion,
    discussion_of,
    live_annex_titles,
)
from src.domains.scheduled_actions.errors import RoutineLimitError, refuse_mcp_preapproval
from src.domains.scheduled_actions.models import (
    ScheduledAction,
    ScheduledActionStatus,
    TriggerKind,
)
from src.domains.scheduled_actions.recurrence_limits import routine_recurrence_limits
from src.domains.scheduled_actions.repository import ScheduledActionRepository
from src.domains.scheduled_actions.run_repository import ScheduledActionRunRepository
from src.domains.scheduled_actions.schemas import (
    ScheduledActionCreate,
    ScheduledActionResponse,
    ScheduledActionUpdate,
    delivery_refusal,
    trigger_mode_refusal,
)
from src.domains.scheduled_actions.trigger import (
    CONDITION_UNTIL_KEY,
    TriggerPlan,
    condition_until,
)
from src.domains.scheduled_actions.webhook_address import (
    address_change,
    address_on_entry,
    encrypted_secret,
)
from src.domains.scheduled_actions.webhooks import draw_webhook_secret
from src.domains.scheduled_actions.week import ActionWeek, build_week, week_read_lower_bound
from src.domains.user_mcp.callable_servers import callable_mcp_servers

if TYPE_CHECKING:
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)


def _refuse_a_past_last_day(condition_config: Mapping[str, Any] | None, timezone: str) -> None:
    """A watch cannot be set to end on a day that is already over.

    Checked only where the person SETS the day (creation, an edited
    condition): renaming a watch that finished long ago must still work.

    Args:
        condition_config: The condition as it will be stored.
        timezone: The routine's zone — « today » is the routine's today.

    Raises:
        ValidationError: When the last watched day is before today.
    """
    until = condition_until(condition_config)
    if until is not None and until < now_utc().astimezone(ZoneInfo(timezone)).date():
        raise ValidationError("until cannot be a day that is already over")


def validate_routine_creation(data: ScheduledActionCreate, timezone: str) -> None:
    """What a NEW routine must meet beyond its shape, for UI writes and previews alike.

    The timezone, the watch deadline, and the schedule caps — the operator's
    (ADR-268 amendment 2026-10-30), held here rather than in the schema because
    the schema also re-reads stored routines, which a lowered cap must not make
    unreadable.

    Args:
        data: The routine being created.
        timezone: Its zone.

    Raises:
        ValidationError: On a schedule beyond the routine caps, or a watch set
            to end on a day already over.
    """
    ZoneInfo(timezone)
    if data.recurrence is not None:
        try:
            data.recurrence.validate_against(routine_recurrence_limits())
        except RecurrenceError as exc:
            raise ValidationError(str(exc)) from exc
    _refuse_a_past_last_day(
        data.condition_config.stored() if data.condition_config else None, timezone
    )


def _fact_space(condition_config: Mapping[str, Any] | None) -> dict[str, Any]:
    """What a condition watches FOR — its config without its last day.

    Moving the last day watches the same facts a little longer; anything else
    watches different facts, and the ledger of the old ones means nothing.
    """
    return {k: v for k, v in (condition_config or {}).items() if k != CONDITION_UNTIL_KEY}


@dataclass(frozen=True, slots=True)
class _TriggerEdit:
    """What an update does to a routine's clock."""

    values: dict[str, Any]
    """The column values to write, the other mode's fields dropped."""
    plan: TriggerPlan
    """The resulting routine's plan."""
    rearm: bool
    """Whether anything its clock reads changed."""


def _trigger_edit(
    action: ScheduledAction, data: ScheduledActionUpdate, values: dict[str, Any]
) -> _TriggerEdit:
    """Apply an update to the routine's clock, against the RESULTING row.

    The update schema cannot see the stored half of the pair, so the mode rule
    (``trigger_mode_refusal``) is checked here on what the row will be. Switching
    mode drops what the OTHER mode stored — never what the payload sent: a
    condition sent with a recurrence is refused, not silently trimmed.

    Args:
        action: The stored routine.
        data: The validated update.
        values: ``data.model_dump(exclude_unset=True)`` — rewritten here.

    Returns:
        The values to write, the resulting plan, and whether to re-arm.

    Raises:
        ValidationError: When the resulting row would not have exactly one clock,
            a new last day is already over, or the routine would both propose
            first and ask to be told only of something new.
    """
    rearm = not _CLOCK_FIELDS.isdisjoint(values)
    values = _serialised(data, values)
    kind, recurrence, config = _resulting_clock(action, values)
    refusal = trigger_mode_refusal(
        kind,
        has_recurrence=recurrence is not None,
        has_condition=config is not None,
        proposes_first=values.get("requires_approval", action.requires_approval),
    )
    if refusal:
        raise ValidationError(refusal)
    refusal = delivery_refusal(
        requires_approval=values.get("requires_approval", action.requires_approval),
        notify_only_when_new=values.get("notify_only_when_new", action.notify_only_when_new),
    )
    if refusal:
        raise ValidationError(refusal)
    if "condition_config" in values:
        _refuse_a_past_last_day(config, action.user_timezone)

    for key, value in (("recurrence", recurrence), ("condition_config", config)):
        if key in values or value != getattr(action, key):
            values[key] = value
    if action.condition_state is not None and _fact_space(config) != _fact_space(
        action.condition_config
    ):
        # Another fact space, or none: what was seen of the old one means nothing.
        values["condition_state"] = None
    plan = TriggerPlan(
        action_id=action.id,
        trigger_kind=kind,
        recurrence=RecurrenceSpec.model_validate(recurrence) if recurrence is not None else None,
        condition_config=config,
        timezone=action.user_timezone,
    )
    return _TriggerEdit(values=values, plan=plan, rearm=rearm)


#: What a routine's clock reads: an update touching any of them re-arms it.
_CLOCK_FIELDS: frozenset[str] = frozenset({"trigger_kind", "recurrence", "condition_config"})


def _revives(action: ScheduledAction, next_trigger_at: datetime | None) -> bool:
    return next_trigger_at is not None and action.status == ScheduledActionStatus.COMPLETED.value


#: The discussion a routine runs in, written as ONE pair (ADR-378 amendment 2026-12-18).
_TARGET_FIELDS: tuple[str, str] = ("target_conversation_id", "target_conversation_title")


def _without_target(values: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Split an update into the rest of the routine and the discussion PAIR it sent.

    Sending either half of the pair replaces both — the half not sent reads as
    null — so an identity is never left beside the name of another discussion.

    Args:
        values: ``data.model_dump(exclude_unset=True)``.

    Returns:
        The update without the pair, and the pair (None when neither half was sent).
    """
    rest = {key: value for key, value in values.items() if key not in _TARGET_FIELDS}
    if len(rest) == len(values):
        return rest, None
    return rest, {key: values.get(key) for key in _TARGET_FIELDS}


def _serialised(data: ScheduledActionUpdate, values: dict[str, Any]) -> dict[str, Any]:
    """The update's values in the columns' own types, as NEW objects (JSONB rule)."""
    values = dict(values)
    if "trigger_kind" in values:
        values["trigger_kind"] = values["trigger_kind"].value
    if data.recurrence is not None:
        # Re-serialised through the model: canonical (dates as strings).
        values["recurrence"] = data.recurrence.model_dump(mode="json")
    if "condition_config" in values:
        values["condition_config"] = (
            data.condition_config.stored() if data.condition_config is not None else None
        )
    return values


def _resulting_clock(
    action: ScheduledAction, values: Mapping[str, Any]
) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
    """The mode, schedule and condition the row will have.

    Switching mode drops what the OTHER mode stored — never what the payload
    sent, so a payload carrying both clocks still reaches the refusal.

    Returns:
        ``(trigger_kind, recurrence, condition_config)`` after the update.
    """
    kind = str(values.get("trigger_kind", action.trigger_kind))
    recurrence = values.get("recurrence", action.recurrence)
    config = values.get("condition_config", action.condition_config)
    # Only a time routine keeps a schedule, only a condition routine a
    # condition; a webhook routine keeps neither (ADR-386).
    if kind != TriggerKind.TIME.value and "recurrence" not in values:
        recurrence = None
    if kind != TriggerKind.CONDITION.value and "condition_config" not in values:
        config = None
    return kind, recurrence, config


class ScheduledActionService:
    """Service for scheduled action management business logic."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ScheduledActionRepository(db)
        self.run_repository = ScheduledActionRunRepository(db)

    @staticmethod
    def preview_configuration(
        action: ScheduledAction, data: ScheduledActionUpdate
    ) -> ScheduledActionCreate:
        """Validate the resulting clock using the exact update rule, without a write.

        The discussion pair is shown as SENT; which discussion a name designates
        is read where the change is written (``choose_discussion``).
        """
        rest, sent_target = _without_target(data.model_dump(exclude_unset=True))
        edit = _trigger_edit(action, data, rest)
        values = {name: getattr(action, name) for name in ScheduledActionCreate.model_fields}
        values.update({name: value for name, value in edit.values.items() if name in values})
        values.update(sent_target or {})
        return ScheduledActionCreate.model_validate(values)

    @staticmethod
    def preview_enabled(action: ScheduledAction, data: ScheduledActionUpdate) -> bool:
        """Expose the same completed-routine revival that the source writer applies."""
        rest, _ = _without_target(data.model_dump(exclude_unset=True))
        edit = _trigger_edit(action, data, rest)
        return action.is_enabled or (edit.rearm and _revives(action, edit.plan.first(now_utc())))

    async def describe(
        self, owner_id: UUID, actions: Sequence[ScheduledAction]
    ) -> list[ScheduledActionResponse]:
        """Every routine as a reader is shown it, its discussion as it is NOW.

        The one door of every reader (the studio, the hub, the assistant): a
        renamed discussion reads under its current name, a deleted one as
        recreated at the next run. ONE read of the discussions for the whole
        listing, never one per routine.

        Args:
            owner_id: The account the routines belong to.
            actions: Its routines.

        Returns:
            Their responses, in the order given.
        """
        live = await live_annex_titles(
            self.db,
            owner_id,
            {action.target_conversation_id for action in actions if action.target_conversation_id},
        )
        return [
            ScheduledActionResponse.model_validate(action).model_copy(
                update={
                    "target_discussion": discussion_of(
                        action.target_conversation_id, action.target_conversation_title, live
                    )
                }
            )
            for action in actions
        ]

    async def get_with_ownership_check(
        self,
        action_id: UUID,
        user_id: UUID,
    ) -> ScheduledAction:
        """
        Get scheduled action with ownership verification.

        Raises:
            ResourceNotFoundError: If action doesn't exist or belongs to another user.
        """
        action = await self.repository.get_by_id(action_id)
        if not action or action.user_id != user_id:
            raise ResourceNotFoundError("scheduled_action", str(action_id))
        return action

    async def reserve_manual_execution(
        self, action_id: UUID, user_id: UUID, *, execution_token: UUID | None = None
    ) -> ScheduledAction:
        """UI and native launches serialize with each other and the scheduler."""
        action = await self.repository.lock_owned(action_id, user_id)
        if action is None:
            raise ResourceNotFoundError("scheduled_action", str(action_id))
        if action.trigger_kind == TriggerKind.WEBHOOK.value:
            # Nothing to run without a call: its runs read what the calls sent.
            raise ValidationError(
                "a webhook routine runs when its address is called: send it a signed call"
            )
        if action.status == ScheduledActionStatus.EXECUTING.value:
            raise_scheduled_action_already_executing(action_id)
        return await self.repository.update(
            action,
            {
                "status": ScheduledActionStatus.EXECUTING.value,
                "execution_token": execution_token or uuid4(),
            },
        )

    async def create(
        self,
        user_id: UUID,
        data: ScheduledActionCreate,
        user_timezone: str,
        *,
        action_id: UUID | None = None,
    ) -> ScheduledAction:
        """
        Create a new scheduled action.

        Enforces per-user limit, computes next_trigger_at from the routine's
        clock: its schedule, or its first check (ADR-322). The id is minted
        here because a condition routine's checks are phased by it.

        Raises:
            RoutineLimitError: If the user has reached the maximum limit (a
                ``ValidationError``).
            ValidationError: If a watch is set to end on a day already over.
        """
        # UI and assistant creations serialize on the same owner row.
        await self.repository.lock_creation_owner(user_id)
        count = await self.repository.count_for_user(user_id)
        if count >= SCHEDULED_ACTIONS_MAX_PER_USER:
            raise RoutineLimitError(
                f"Maximum of {SCHEDULED_ACTIONS_MAX_PER_USER} scheduled actions per user"
            )

        condition_config = data.condition_config.stored() if data.condition_config else None
        validate_routine_creation(data, user_timezone)
        target_id, target_title = await choose_discussion(
            self.db,
            user_id,
            conversation_id=data.target_conversation_id,
            title=data.target_conversation_title,
        )
        address = (
            await address_on_entry(self.db) if data.trigger_kind is TriggerKind.WEBHOOK else {}
        )
        action_id = action_id or uuid4()
        # The first armed instant, from the plan the executor re-arms with.
        next_trigger_at = TriggerPlan(
            action_id=action_id,
            trigger_kind=data.trigger_kind.value,
            recurrence=data.recurrence,
            condition_config=condition_config,
            timezone=user_timezone,
        ).first(now_utc())

        action = await self.repository.create(
            {
                "id": action_id,
                "user_id": user_id,
                "title": data.title,
                "action_prompt": data.action_prompt,
                # A NEW dict, never a mutation: JSONB skips an in-place UPDATE.
                "recurrence": (
                    data.recurrence.model_dump(mode="json") if data.recurrence else None
                ),
                "user_timezone": user_timezone,
                # N-07: kind/condition/approval — schema-validated coherence.
                "trigger_kind": data.trigger_kind.value,
                "condition_config": condition_config,
                "requires_approval": data.requires_approval,
                "notify_only_when_new": data.notify_only_when_new,
                "execution_mode": data.execution_mode,
                "target_conversation_id": target_id,
                "target_conversation_title": target_title,
                "next_trigger_at": next_trigger_at,
                "is_enabled": True,
                "status": ScheduledActionStatus.ACTIVE.value,
                **address,
            }
        )

        logger.info(
            "scheduled_action_created",
            action_id=str(action.id),
            user_id=str(user_id),
            trigger_kind=data.trigger_kind.value,
            next_trigger_at=next_trigger_at.isoformat() if next_trigger_at else None,
        )

        return action

    async def update(
        self,
        action_id: UUID,
        user_id: UUID,
        data: ScheduledActionUpdate,
    ) -> ScheduledAction:
        """
        Update a scheduled action.

        Re-arms the routine when anything its clock reads changes — its
        schedule, its mode, or its condition (ADR-322).

        Raises:
            ResourceNotFoundError: If action not found or wrong owner.
            ValidationError: If the resulting routine would not have exactly
                one clock, or a watch's new last day is already over.
        """
        action = await self.get_with_ownership_check(action_id, user_id)

        update_data, sent_target = _without_target(data.model_dump(exclude_unset=True))
        if not update_data and sent_target is None:
            return action

        edit = _trigger_edit(action, data, update_data)
        target = await self._chosen_target(user_id, sent_target)
        address = await address_change(
            self.db,
            action_id=action.id,
            stored_kind=action.trigger_kind,
            resulting_kind=edit.plan.trigger_kind,
        )
        action = await self.repository.update(action, {**edit.values, **address, **target})

        if edit.rearm:
            next_trigger_at = edit.plan.first(now_utc())
            revived: dict[str, Any] = {"next_trigger_at": next_trigger_at}
            # Giving a CLOSED routine a future again puts it back to work
            # (ADR-281, lot 5). The executor closed it because its series had
            # nothing left; extend the series — or a watch's last day — and
            # that reason is gone, so the same authority reopens it. Without
            # this, someone pushing their watch's end date back got a
            # recomputed trigger on a row still disabled — an edit that
            # silently never runs.
            #
            # The rule is about WHO closed it: a PAUSE is the person's own
            # decision, and an edit is not a request to resume.
            if _revives(action, next_trigger_at):
                revived["is_enabled"] = True
                revived["status"] = ScheduledActionStatus.ACTIVE.value
            action = await self.repository.update(action, revived)

            logger.info(
                "scheduled_action_trigger_recalculated",
                action_id=str(action_id),
                next_trigger_at=next_trigger_at.isoformat() if next_trigger_at else None,
                reason="schedule_update",
            )

        logger.info(
            "scheduled_action_updated",
            action_id=str(action_id),
            user_id=str(user_id),
            updated_fields=[*edit.values.keys(), *target.keys()],
        )

        return action

    async def resolve_target_change(
        self, owner_id: UUID, data: ScheduledActionUpdate
    ) -> dict[str, Any]:
        """The discussion pair an update will write, resolved as its write resolves it.

        Read where a person sees the change (the assistant's card), so the card,
        the configuration it freezes and the write name ONE discussion.

        Args:
            owner_id: The routine's owner.
            data: The update.

        Returns:
            Both halves of the pair, or nothing when the update sends neither.

        Raises:
            RoutineDiscussionRefused: The pair names no discussion the routine can run in.
        """
        _, sent = _without_target(data.model_dump(exclude_unset=True))
        return await self._chosen_target(owner_id, sent)

    async def _chosen_target(
        self, owner_id: UUID, sent: Mapping[str, Any] | None
    ) -> dict[str, Any]:
        """The discussion pair to write for the pair an update sent, or nothing to write."""
        if sent is None:
            return {}
        target_id, target_title = await choose_discussion(
            self.db,
            owner_id,
            conversation_id=sent["target_conversation_id"],
            title=sent["target_conversation_title"],
        )
        return {"target_conversation_id": target_id, "target_conversation_title": target_title}

    async def new_webhook_secret(
        self, action_id: UUID, user_id: UUID
    ) -> tuple[ScheduledAction, str]:
        """Draw a new secret for a webhook routine, retiring the old one at once.

        The only time a secret leaves the server: the answer of this request.
        The address stays — a sender is reconfigured with the new secret alone.

        Args:
            action_id: The routine.
            user_id: Its owner.

        Returns:
            The routine and its new secret, in clear.

        Raises:
            ResourceNotFoundError: If the routine is not the owner's.
            ValidationError: If it does not run on calls.
        """
        action = await self.repository.lock_owned(action_id, user_id)
        if action is None:
            raise ResourceNotFoundError("scheduled_action", str(action_id))
        if action.trigger_kind != TriggerKind.WEBHOOK.value:
            raise ValidationError("only a routine started by calls has a secret")
        secret = draw_webhook_secret()
        action = await self.repository.update(action, {"webhook_secret": encrypted_secret(secret)})
        logger.info("routine_webhook_secret_drawn", action_id=str(action_id), user_id=str(user_id))
        return action, secret

    async def delete(self, action_id: UUID, user_id: UUID) -> None:
        """
        Delete a scheduled action (hard delete).

        Raises:
            ResourceNotFoundError: If action not found or wrong owner.
        """
        action = await self.get_with_ownership_check(action_id, user_id)
        await self.repository.delete(action)

        logger.info(
            "scheduled_action_deleted",
            action_id=str(action_id),
            user_id=str(user_id),
        )

    async def toggle(self, action_id: UUID, user_id: UUID) -> ScheduledAction:
        """
        Toggle is_enabled for a scheduled action.

        When re-enabling, recalculates next_trigger_at and resets error state.

        Raises:
            ResourceNotFoundError: If action not found or wrong owner.
        """
        action = await self.get_with_ownership_check(action_id, user_id)

        return await self._write_enabled(action, not action.is_enabled)

    async def set_enabled(self, action_id: UUID, user_id: UUID, enabled: bool) -> ScheduledAction:
        """Apply a desired state once; an unchanged state preserves the scheduler clock."""
        action = await self.get_with_ownership_check(action_id, user_id)
        return await self._write_enabled(action, enabled)

    async def _write_enabled(self, action: ScheduledAction, enabled: bool) -> ScheduledAction:
        if action.is_enabled == enabled:
            return action
        update_data: dict[str, Any] = {"is_enabled": enabled}

        if enabled and action.status != ScheduledActionStatus.EXECUTING.value:
            # Re-enabling: recalculate next trigger and reset error state
            update_data["next_trigger_at"] = TriggerPlan.of(action).first(now_utc())
            update_data["status"] = ScheduledActionStatus.ACTIVE.value
            update_data["consecutive_failures"] = 0
            update_data["last_error"] = None

        action = await self.repository.update(action, update_data)

        logger.info(
            "scheduled_action_toggled",
            action_id=str(action.id),
            user_id=str(action.user_id),
            is_enabled=enabled,
        )

        return action

    async def set_mcp_preapproval(
        self, action: ScheduledAction, user: User, servers: list[str] | None
    ) -> ScheduledAction:
        """Write the MCP servers a run of this routine may confirm for itself (spec D9).

        Only the routine form's REST route calls this: no schema the agent's
        routine tools build carries the field.

        Args:
            action: The routine, already owned by ``user``.
            user: The account, whose callable servers bound the selection.
            servers: The ticked keys; None or empty clears the pre-approval.

        Returns:
            The routine, written.

        Raises:
            BaseAPIException: 400 ``routine_mcp_server_not_callable`` when a key
                names a server the account cannot call — nothing is written.
        """
        stored: list[str] | None = None
        if servers:
            callable_servers = await callable_mcp_servers(self.db, user)
            refused = [key for key in servers if key not in callable_servers]
            if refused:
                refuse_mcp_preapproval(list(dict.fromkeys(refused)))
            # Once each, in the order the account's servers are listed.
            stored = [key for key in callable_servers if key in servers]
        action = await self.repository.update(action, {"mcp_preapproved_servers": stored})
        logger.info(
            "scheduled_action_mcp_preapproval_set",
            action_id=str(action.id),
            servers_count=len(stored or ()),
        )
        return action

    async def list_for_user(self, user_id: UUID) -> list[ScheduledAction]:
        """List all scheduled actions for a user."""
        return await self.repository.get_all_for_user(user_id)

    async def week_for_user(
        self, user_id: UUID, *, now: datetime | None = None, action_ids: list[UUID] | None = None
    ) -> list[ActionWeek]:
        """The current week of every routine of a user (ADR-265).

        Two reads — the routines, then the run rows since the earliest local
        Monday across their zones — folded by :func:`build_week`, which owns
        the rule and its tests.

        Args:
            user_id: Whose routines.
            now: Reference instant (UTC). Defaults to now.

        Returns:
            One entry per routine, paused ones included, in list order.
        """
        actions = (
            await self.repository.get_all_for_user(user_id, action_ids=action_ids)
            if action_ids is not None
            else await self.repository.get_all_for_user(user_id)
        )
        since = week_read_lower_bound(actions, now=now)
        runs = await self.run_repository.list_since(user_id, since) if since else []
        return build_week(actions, runs, now=now)

    async def recalculate_all_for_user(
        self,
        user_id: UUID,
        new_timezone: str,
    ) -> int:
        """
        Recalculate EVERY action of a user after a timezone change.

        The user changed their timezone, so we keep the same local time
        (e.g. 19:30) but recalculate the UTC trigger with the new timezone —
        and a watch's last day is read in the new zone too (ADR-322).

        Paused routines are covered too (ADR-265). Skipping them left their
        ``user_timezone`` on the OLD zone, and both re-enabling (``toggle``)
        and editing (``update``) re-derive the trigger from that stored
        zone: a routine paused across a move woke up on the old clock, and
        the weekly timeline drew it on a different axis from its siblings.
        A paused routine's ``next_trigger_at`` is inert until it is
        re-enabled, so recomputing it costs nothing and keeps the row
        coherent.

        Returns:
            Number of updated actions.
        """
        actions = await self.repository.get_all_for_user(user_id)

        reference = now_utc()
        # The spec is a LOCAL wall clock: moving zone keeps "08:00 where I
        # live" and only changes the instant it lands on.
        recalculated: dict[UUID, datetime | None] = {
            action.id: TriggerPlan.of(action, timezone=new_timezone).first(reference)
            for action in actions
        }

        if not recalculated:
            return 0

        count = await self.repository.update_timezone_for_user(
            user_id=user_id,
            new_timezone=new_timezone,
            recalculated_triggers=recalculated,
        )

        logger.info(
            "scheduled_actions_timezone_recalculated",
            user_id=str(user_id),
            new_timezone=new_timezone,
            recalculated_count=count,
        )

        return count

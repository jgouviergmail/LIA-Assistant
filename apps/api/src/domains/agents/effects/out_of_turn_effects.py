"""Recording an ACTION performed outside the conversation graph.

The effect register is fed by one place — the tool gate — so a surface that
acts without calling a tool records nothing. That was true of the whole
proactive pipeline: a sweep decides on its own schedule to write to someone,
sends them a push notification, and left **no action row at all**. Measured
2026-09-07: ``agent_effects`` held rows from one authorship only (``user``),
and not a single ``proactive`` one had ever been written.

The consequence was reported from production the same day: a notification
arrived, and the « À l'initiative de LIA » tab showed nothing under « Actions
menées de sa propre initiative ». It was not a filter bug — there was nothing to filter.
And it was the sharpest possible gap, because a notification is the ONE act of
LIA's own initiative a person actually experiences.

The consultation register got its own out-of-turn recorder
(:func:`record_out_of_turn_consultation`); this is its counterpart for the
action register — LIA's notifications, and the acts a PERSON asks for with a
click outside any turn (a shared image, a send by e-mail: ``USER_ACTION_RECORDER``,
installed into ``domains/shared/action_sink``) — and it keeps ADR-263's
two-stage shape rather than writing a finished row:

- **CLAIMED before the effect happens.** A push leaves the process; a claim
  written afterwards would be lost by the very crash it exists to survive.
- **SETTLED from an EXPLICIT result.** ``NotificationResult.durably_delivered``
  says whether a channel the person finds later accepted it — an SSE event
  alone is not one (audit AC-003) — so absence of an exception is never read
  as delivery.

Best-effort in full: the register must never cost the person their
notification.

A notification's authorship is its CALLER's (``effects/source.py``): a sweep is
LIA's own idea, while an alert the person turned on — an airing, a weather rule —
is their instruction, deferred, and its notification is filed beside its run's
reading and decision (2026-12-03: every notification was filed ``proactive``).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import structlog

from src.domains.shared.action_sink import (
    PEER_CAPABILITY_SHARE_CAPABILITY,
    USER_ACTION_CAPABILITIES,
    install_action_recorder,
)
from src.domains.shared.proactive_sink import NotificationAuthorship

logger = structlog.get_logger(__name__)

#: The capability name a proactive notification is recorded under. Bounded and
#: synthetic: no tool sends it, so nothing else would name it. Underscored
#: rather than colon-separated because it becomes an i18n key segment.
NOTIFICATION_CAPABILITY: str = "proactive_notification"

#: The capability a discussion LIA opened is recorded under (ADR-358): the message
#: its publication posts in the person's conversation. Measured 2026-10-21: every
#: opening was published and delivered while « Actions menées de sa propre initiative » held
#: none of them — its consultations were filed, the act itself was not.
DISCUSSION_CAPABILITY: str = "proactive_discussion"

#: What the notification path claims. ``reversible`` is the honest policy: the
#: person can dismiss it and the archived message can be deleted, but it HAS
#: reached them — which is why it is not ``read`` and not ``artefact``.
NOTIFICATION_POLICY: str = "reversible"

#: Out of the graph, like every other out-of-turn row (ADR-270).
OUT_OF_TURN_EXECUTION_MODE: str = "direct"

#: What a person's clicked act claims: it communicates to a third party, and
#: the click in its dialog IS the confirmation the owner rule asks for
#: (ADR-263, 2026-09-03; ADR-316, ADR-321).
USER_ACTION_POLICY: str = "confirm"


@dataclass
class ProactiveEffect:
    """A claimed out-of-turn act of LIA's, waiting to be told how it went.

    Attributes:
        delivered: Set by the caller from the act's explicit result (a dispatch
            that reached a channel, an opening committed to the conversation).
            Left False, the row closes as a failure — the safe direction: an
            action that may not have reached anyone must not read as done.
    """

    delivered: bool = False


@asynccontextmanager
async def proactive_notification_effect(
    *,
    user_id: uuid.UUID,
    run_id: str,
    task_type: str,
    source: NotificationAuthorship,
    occurrence: str | None = None,
) -> AsyncIterator[ProactiveEffect]:
    """Claim the right to notify, then close the row from the dispatch result.

    Args:
        user_id: Who is being notified.
        run_id: The sweep this belongs to, shared with its consultations and
            its decision row so the three registers join.
        task_type: Which sweep decided to write — a bounded value
            (``heartbeat``, ``interest``…), never user text.
        source: Who set the act in motion, declared by the call site and the
            same as its run's other rows: ``proactive`` for a sweep LIA decided,
            ``scheduled`` for an alert the person turned on. No default — one
            is how every alert came to read as LIA's own initiative.
        occurrence: Which of the run's notifications this is, when a run
            speaks more than once — a workboard run says it started, then
            that it finished, or that it waits (ADR-276). None for a sweep
            that speaks once, whose key stays what it always was.

    Yields:
        The effect, whose ``delivered`` the caller sets from the dispatch.
    """
    effect = ProactiveEffect()
    ticket = await _claim_proactive(
        user_id=user_id,
        run_id=run_id,
        source=source,
        capability=NOTIFICATION_CAPABILITY,
        # One claim per sweep AND per thing said: a retry of the same run
        # must not add a second « LIA notified you » to the person's
        # register — and the second thing a run says must not be lost as a
        # retry of the first. Measured 2026-09-09: a followed ticket's
        # « finished » was dispatched, and its row was lost to the claim
        # « started » had taken under the run.
        idempotency_key=_idempotency_key(run_id, occurrence),
        arguments={"kind": task_type},
    )
    try:
        yield effect
    finally:
        if ticket is not None:
            await _close(ticket, delivered=effect.delivered)


@asynccontextmanager
async def proactive_discussion_effect(
    *, user_id: uuid.UUID, run_id: str
) -> AsyncIterator[ProactiveEffect]:
    """Claim the opening of a discussion, then close the row from its publication.

    The act is the message the publication posts in the person's conversation: it
    is there whatever a push does afterwards, so the row settles from the
    publication's commit, never from the delivery. One run opens at most one
    discussion, so the run names the act.

    Args:
        user_id: The account the discussion is opened with.
        run_id: The run that decided it, shared with its consultations and its
            decision row so the three registers join.

    Yields:
        The effect, whose ``delivered`` the caller sets once the opening is
        committed.
    """
    from src.domains.agents.effects.models import EffectSource

    effect = ProactiveEffect()
    ticket = await _claim_proactive(
        user_id=user_id,
        run_id=run_id,
        # Nobody asked: opening a discussion is LIA's own decision (ADR-358).
        source=EffectSource.PROACTIVE.value,
        capability=DISCUSSION_CAPABILITY,
        idempotency_key=f"{run_id}:discussion",
        arguments={},
    )
    try:
        yield effect
    finally:
        if ticket is not None:
            await _close(ticket, delivered=effect.delivered)


def _idempotency_key(run_id: str, occurrence: str | None) -> str:
    """The identity of ONE notification within a run.

    A sweep that speaks once keeps the key it always had, so no row already
    written changes meaning; a run that speaks more than once names each
    thing it says.

    Args:
        run_id: The run.
        occurrence: What is being said, when the run says several things.

    Returns:
        The idempotency key.
    """
    base = f"{run_id}:notification"
    return base if occurrence is None else f"{base}:{occurrence}"


async def _claim_proactive(
    *,
    user_id: uuid.UUID,
    run_id: str,
    source: str,
    capability: str,
    idempotency_key: str,
    arguments: dict[str, Any],
) -> object | None:
    """Take the right to act out of turn, in its own committed transaction.

    Args:
        user_id: Whose register it lands in.
        run_id: The run's correlation key.
        source: Who set the act in motion, as the caller declared it.
        capability: The bounded name the act is recorded under.
        idempotency_key: What makes a retry the same row.
        arguments: Bounded values the label reads.

    Returns:
        The claim ticket, or None when the ledger could not take it — the act
        then happens unrecorded rather than not at all.
    """
    try:
        return await _claim_effect(
            user_id=user_id,
            run_id=run_id,
            source=source,
            capability=capability,
            policy=NOTIFICATION_POLICY,
            idempotency_key=idempotency_key,
            arguments=arguments,
        )
    except Exception as exc:  # noqa: BLE001 - the register never costs the act
        logger.warning(
            "proactive_effect_not_claimed",
            capability=capability,
            error_type=type(exc).__name__,
        )
        return None


async def _claim_effect(
    *,
    user_id: uuid.UUID,
    run_id: str,
    source: str,
    capability: str,
    policy: str,
    idempotency_key: str,
    arguments: dict[str, Any],
) -> object:
    """Claim one out-of-turn act in the ledger, in its own committed transaction.

    Args:
        user_id: Whose register it lands in.
        run_id: The act's run, shared with the registers it joins.
        source: Under whose authority it ran.
        capability: The bounded name it is recorded under.
        policy: The mutation policy the row carries.
        idempotency_key: What makes a retry the same row.
        arguments: Bounded values, digested and read by the label.

    Returns:
        The claim ticket.
    """
    from src.domains.agents.effects.digest import args_digest
    from src.domains.agents.effects.runtime import _LEDGER
    from src.domains.agents.effects.schemas import ClaimRequest

    return await _LEDGER.claim(
        ClaimRequest(
            user_id=user_id,
            thread_id=run_id,
            run_id=run_id,
            source=source,
            execution_mode=OUT_OF_TURN_EXECUTION_MODE,
            tool_name=capability,
            mutation_policy=policy,
            idempotency_key=idempotency_key,
            args_digest=args_digest(capability, arguments),
            label={"i18n_key": f"effects.labels.{capability}", "values": arguments},
        )
    )


async def _close(ticket: object, *, delivered: bool) -> None:
    """Close the claimed row from what the dispatch actually reported.

    Args:
        ticket: The claim taken before the dispatch.
        delivered: Whether any channel accepted the notification.
    """
    try:
        from src.domains.agents.effects.outcome import ToolOutcome
        from src.domains.agents.effects.runtime import _LEDGER

        await _LEDGER.close(
            ticket.effect_id,  # type: ignore[attr-defined]
            ticket.claim_token,  # type: ignore[attr-defined]
            outcome=ToolOutcome(succeeded=delivered, provider_ref=None, payload=None),
        )
    except Exception as exc:  # noqa: BLE001 - the notification already went out
        logger.warning(
            "proactive_effect_not_closed",
            error_type=type(exc).__name__,
        )


class _UserActionRecorder:
    """The register's side of ``domains/shared/action_sink``: a person's clicked act.

    Each act runs under a run of its own (``<capability>_<hex>``): there is no
    turn around a click, and a fresh run keeps two shares of one minute two
    rows. Only the declared capabilities are recorded — a name nobody declared
    would reach the register without a label anybody can read.
    """

    async def claim(
        self, *, user_id: Any, capability: str, arguments: dict[str, str]
    ) -> object | None:
        """Take the right to act; None when the capability is unknown or the ledger failed."""
        if capability not in USER_ACTION_CAPABILITIES:
            logger.warning("user_action_capability_unknown", capability=capability)
            return None
        try:
            from src.domains.agents.effects.models import EffectSource

            identity = uuid.uuid4().hex
            if capability == PEER_CAPABILITY_SHARE_CAPABILITY:
                receipt_id = uuid.UUID(arguments["receipt_id"])
                attempt = int(arguments["attempt"])
                if attempt < 1:
                    raise ValueError("Invalid transfer attempt")
                identity = f"{receipt_id.hex}_{attempt}"
            run_id = f"{capability}_{identity}"
            return await _claim_effect(
                user_id=user_id,
                run_id=run_id,
                source=EffectSource.USER.value,
                capability=capability,
                policy=USER_ACTION_POLICY,
                idempotency_key=f"{run_id}:{capability}",
                arguments=dict(arguments),
            )
        except Exception as exc:  # noqa: BLE001 - the register never costs the act
            logger.warning(
                "user_action_not_claimed",
                capability=capability,
                error_type=type(exc).__name__,
            )
            return None

    async def settle(self, ticket: object | None, *, succeeded: bool) -> None:
        """Close the claimed row from what the act reported; nothing claimed, nothing to close."""
        if ticket is not None:
            await _close(ticket, delivered=succeeded)


#: The one recorder of a person's clicked acts, installed into the seam here
#: (every path that imports the register) and by the boot (declared, ADR-270).
USER_ACTION_RECORDER = _UserActionRecorder()
install_action_recorder(USER_ACTION_RECORDER)


__all__ = [
    "NOTIFICATION_CAPABILITY",
    "NOTIFICATION_POLICY",
    "USER_ACTION_POLICY",
    "USER_ACTION_RECORDER",
    "ProactiveEffect",
    "proactive_notification_effect",
]

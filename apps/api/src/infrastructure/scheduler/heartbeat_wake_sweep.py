"""Serve the heartbeat wakes queued by push notifications (ADR-261).

A processed Google push notification queues ``(user, provider)`` (see
``domains/push_channels/wake.py``); this leader-elected sweep runs every
couple of minutes and, for each queued user:

0. what the person ASKED for, before any gate: a Gmail wake feeds the label
   sources (``rag_spaces/mail_sync.py``, ADR-262) and brings their mail
   watches forward (``scheduled_actions/mail_watches.py``, ADR-281). Neither
   is a decision of LIA, so neither answers to a cooldown, a switch or a
   refusal — a watch is a standing instruction the person wrote. Nor is the
   wake of a lived-in account a mail arrived for (spec 2026-12-22): one
   listing of its inbox, only while it rests;
1. wake cooldown (``SET NX``) — one served wake per user per window;
2. the user's source preference — a refused source never wakes;
3. the fresh delta: Gmail ``history.list`` from the heartbeat's consumption
   anchor (never advanced here — a refused wake must not swallow mail the
   next tick would have seen) or the calendar changes since the push. Read
   ONCE per wake: when step 0 already opened the mailbox, the messages are
   handed down rather than fetched again;
4. the deterministic pre-filter (published rules, no LLM);
5. the heartbeat task for THIS user only, under the FULL eligibility
   checker a tick runs under (window, cooldowns, activity — the heartbeat
   has no daily quota and no probabilistic smoothing, ADR-328);
6. Drive wakes are not a decision at all: they reindex the changed files of
   linked folders (``rag_spaces/drive_push.py``), under bounds (ADR-304).

Every wake ends in exactly one counted outcome; latency is measured from
the push to the decision. Nothing here bypasses a gate that applies to it —
and step 0 is not an exception to that, because none of those gates were ever
about the person's own instructions.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Any
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_HEARTBEAT_WAKE_SWEEP
from src.core.llm_config_helper import run_bound_seconds
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.push_channels.models import PushChannelProvider
from src.domains.push_channels.wake import (
    WakePayload,
    pop_next_wake,
    try_acquire_wake_cooldown,
)
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.shared.lia_own_mail import lia_addresses_of
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.locks import SchedulerLock
from src.infrastructure.locks.scheduler_lock import ttl_for_interval
from src.infrastructure.observability.metrics_push_channels import (
    push_wake_latency_seconds,
    push_wakes_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

#: What one mailbox read yields: the metadata, and the history id to store if
#: the wake is served. Named because three functions now pass it between them.
MailDelta = tuple[list[dict[str, Any]], str | None]

_PROVIDERS: tuple[str, ...] = tuple(p.value for p in PushChannelProvider)
#: A drive's wake reindexes what the person linked: it decides nothing.
_DRIVE_PROVIDERS = frozenset(
    {PushChannelProvider.GOOGLE_DRIVE.value, PushChannelProvider.MICROSOFT_ONEDRIVE.value}
)
#: Every outcome a wake is counted under (``push_wakes_total``), the Drive
#: reindex's included. Each provider × outcome series is exported from import at
#: zero: a pair's FIRST increment is invisible to ``increase()`` when the pair had
#: no sample in the window, and PushWakeSweepStalled read such a wake as « none
#: served » (pending in production on 2026-10-03, all 18 wakes served).
WAKE_OUTCOMES: tuple[str, ...] = (
    "cooldown",
    "source_disabled",
    "stale",
    "no_signal",
    "ineligible",
    "no_target",
    "notified",
    "reindexed",
    "locked",
    "rebased",
    "no_linked_folder",
    "timeout",
    "error",
)
#: The wake outcomes that produced something; every other one is a skip.
_SERVED_OUTCOMES: frozenset[str] = frozenset({"notified", "reindexed", "rebased"})


def _export_every_wake_series() -> None:
    """Export each provider × outcome series at zero (see ``WAKE_OUTCOMES``)."""
    export_at_zero(push_wakes_total, provider=_PROVIDERS, outcome=WAKE_OUTCOMES)


_export_every_wake_series()
_SOURCE_OF_PROVIDER: dict[str, str] = {
    PushChannelProvider.GOOGLE_GMAIL.value: "emails",
    PushChannelProvider.GOOGLE_CALENDAR.value: "calendar",
}


@asynccontextmanager
async def _wake_read(user_id: UUID, section: str) -> AsyncIterator[None]:
    """Record one source the wake sweep probed, around the probe itself.

    Args:
        user_id: Whose mailbox or calendar was read.
        section: ``emails`` or ``calendar``.

    Yields:
        Nothing; the block does the reading.
    """
    started = perf_counter()
    failed = False
    try:
        yield
    except Exception:
        failed = True
        raise
    finally:
        record_surface_consultations(
            surface="wake",
            user_id=user_id,
            opened=[section],
            failed=[section] if failed else (),
            duration_ms=int((perf_counter() - started) * 1000),
        )


async def _load_user(user_id: UUID) -> Any:
    from src.domains.users.models import User
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        return await db.get(User, user_id)


async def _gmail_delta(payload: WakePayload) -> MailDelta | None:
    """The messages received since the consumption anchor, read ONCE.

    Extracted so the two readers of the same mailbox share one implementation
    and one consultation row: the watch arming needs these messages BEFORE the
    heartbeat gates, and the wake decision needs them after. Those that left
    the inbox are among them: the watch awaits them, the verdict refuses them.

    The anchor is never advanced here — a refused wake must not swallow mail
    the next tick would have seen.

    Args:
        payload: The queued wake.

    Returns:
        ``(messages, new_history_id)``, or None when there is nothing to read:
        no anchor yet, no credentials, or an empty delta.
    """
    from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
    from src.domains.connectors.models import ConnectorType
    from src.domains.connectors.session_scope import DetachedConnectorService
    from src.domains.heartbeat.gmail_delta import _anchor_key
    from src.domains.heartbeat.wake_context import fetch_mail_metadata, gmail_delta_preview

    redis = await get_redis_cache()
    anchor = await redis.get(_anchor_key(payload.user_id))
    if not anchor:
        # No consumption anchor yet: the next tick anchors; nothing to serve.
        return None
    anchor_str = anchor.decode() if isinstance(anchor, bytes) else str(anchor)

    # The credentials are read in a session of their own, closed before the
    # mailbox is opened: nothing is held while Gmail answers (ADR-304).
    connectors = DetachedConnectorService()
    async with connectors.unit_of_work() as service:
        credentials = await service.get_connector_credentials(
            payload.user_id, ConnectorType.GOOGLE_GMAIL
        )
    if credentials is None:
        return None
    client = GoogleGmailClient(payload.user_id, credentials, connectors)
    try:
        # ONE row per wake and per source probed, never one per message:
        # the register names the capability, never the mail.
        async with _wake_read(payload.user_id, "emails"):
            ids, new_history_id = await gmail_delta_preview(client, anchor_str)
            if not ids:
                return None
            # Which mailbox is LIA's own, read on a short session closed before Gmail
            # answers: its own e-mail arriving wakes nothing (spec 2026-12-23, § 10).
            lia_addresses = await lia_addresses_of(payload.user_id)
            messages = await fetch_mail_metadata(client, ids, lia_addresses)
    finally:
        await client.close()
    return messages, new_history_id


async def _serve_mail_watches(payload: WakePayload) -> MailDelta | None:
    """Bring this account mail watches forward, BEFORE any heartbeat gate.

    A watch is a standing instruction the person wrote — « tell me when Marie
    replies » — not a decision LIA takes. It therefore answers to none of the
    heartbeat controls, exactly like the label-source indexing beside it: not
    the wake cooldown (mail arrives in bursts, so a watch would routinely be
    dropped because LIA spoke a quarter of an hour ago), not
    ``heartbeat_enabled``, and not a refusal of the ``emails`` source, which
    says « do not interrupt me ABOUT my mail », never « stop watching for the
    reply I asked for ».

    The mailbox is opened only for an account that HOLDS a watch: a Gmail read
    spends the person own quota, and one indexed row lookup answers first.

    Args:
        payload: The queued wake.

    Returns:
        The delta it read, so the wake decision below reuses it instead of
        opening the mailbox a second time. None when nothing was read.
    """
    from src.domains.scheduled_actions.mail_watches import arm_mail_watches, has_mail_watches

    try:
        if not await has_mail_watches(payload.user_id):
            return None
        delta = await _gmail_delta(payload)
        if delta is None:
            return None
        await arm_mail_watches(payload.user_id, delta[0])
        return delta
    except Exception as exc:  # noqa: BLE001 — a watch never costs the wake
        logger.warning(
            "push_wake_mail_watch_failed",
            user_id=str(payload.user_id),
            error_type=type(exc).__name__,
        )
        return None


async def _serve_lived_in_account(payload: WakePayload) -> None:
    """Wake a lived-in account sooner than it asked when a mail reached its inbox.

    A push says the mailbox changed, not that a mail arrived: the account's own sending, a
    label or an archiving push too. So the inbox is asked ONE thing: the id of a mail
    received since the account last woke, its own and LIA's left out. Nothing more is read:
    that something arrived is all its holder is told, and it reads its mail through LIA.

    Provider calls: none for an account that is not lived in, or that nothing may wake
    sooner (one indexed row answers); otherwise one listing of one id. Nothing runs here:
    the sweep of the lived-in accounts starts the session, never under the minimal rest.

    Args:
        payload: The queued wake.
    """
    if not getattr(settings, "resident_enabled", False):
        return
    if not await is_capability_enabled(PlatformCapability.RESIDENT):
        return
    from src.domains.connectors.active_client import ClientUnavailable, open_client_by_type
    from src.domains.connectors.models import ConnectorType
    from src.domains.resident.repository import ResidentRepository
    from src.domains.resident.vocabulary import WakeTrigger
    from src.infrastructure.database.session import get_db_context

    now = datetime.now(UTC)
    try:
        async with get_db_context() as db:
            since = await ResidentRepository(db).rests_since(payload.user_id, now)
        if since is None:
            return
        not_from = ["me", *sorted(await lia_addresses_of(payload.user_id))]
        query = " ".join(
            [f"in:inbox after:{int(since.timestamp())}", *(f"-from:{one}" for one in not_from)]
        )
        async with open_client_by_type(ConnectorType.GOOGLE_GMAIL, payload.user_id) as opened:
            if isinstance(opened, ClientUnavailable):
                return
            async with _wake_read(payload.user_id, "emails"):
                arrived = await opened.client.list_message_refs(query, max_results=1)
        if not arrived.ids:
            return
        async with get_db_context() as db:
            brought = await ResidentRepository(db).bring_wake_forward(
                payload.user_id, now, WakeTrigger.MAIL
            )
    except Exception as exc:  # noqa: BLE001 — never costs the push its own wake
        logger.warning(
            "push_wake_lived_in_account_failed",
            user_id=str(payload.user_id),
            error_type=type(exc).__name__,
        )
        return
    if brought:
        logger.info("resident_wake_brought_forward", user_id=str(payload.user_id), trigger="mail")


async def _gmail_signal(
    payload: WakePayload,
    delta: MailDelta | None = None,
) -> tuple[str, WakePayload]:
    """Decide whether this delta is worth waking the heartbeat.

    Args:
        payload: The queued wake.
        delta: What the watch pass already read, when it read anything. Handed
            down rather than re-read: one wake opens the mailbox once.
    """
    from src.domains.heartbeat.wake_context import mail_verdict
    from src.domains.push_channels.wake_filter import mail_rules_from_settings

    if delta is None:
        delta = await _gmail_delta(payload)
    if delta is None:
        return "no_signal", payload
    messages, new_history_id = delta

    verdict = mail_verdict(messages, mail_rules_from_settings(settings))
    if not verdict.passes:
        logger.debug("push_wake_mail_refused", reason=verdict.reason)
        return "no_signal", payload
    return "signal", WakePayload(
        user_id=payload.user_id,
        provider=payload.provider,
        enqueued_at=payload.enqueued_at,
        history_id=payload.history_id,
        messages=tuple(messages),
        new_history_id=new_history_id,
    )


async def _calendar_signal(payload: WakePayload, user: Any) -> tuple[str, WakePayload]:
    from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
    from src.domains.connectors.models import ConnectorType
    from src.domains.connectors.preferences.owner_defaults import (
        CALENDAR,
        read_owner_container_name,
        resolve_owner_container_id,
    )
    from src.domains.connectors.session_scope import DetachedConnectorService
    from src.domains.heartbeat.wake_context import calendar_verdict, fetch_calendar_changes
    from src.domains.push_channels.wake_filter import calendar_rules_from_settings

    rules = calendar_rules_from_settings(settings)
    # Credentials AND the configured calendar name in one short session,
    # closed before any calendar call: nothing is held while Google answers.
    connectors = DetachedConnectorService()
    async with connectors.unit_of_work() as service:
        credentials = await service.get_connector_credentials(
            payload.user_id, ConnectorType.GOOGLE_CALENDAR
        )
        calendar_name = (
            await read_owner_container_name(
                service.db, payload.user_id, ConnectorType.GOOGLE_CALENDAR, CALENDAR
            )
            if credentials is not None
            else None
        )
    if credentials is None:
        return "source_disabled", payload
    client = GoogleCalendarClient(payload.user_id, credentials, connectors)
    try:
        async with _wake_read(payload.user_id, "calendar"):
            calendar_id = await resolve_owner_container_id(
                client=client, name=calendar_name, owner_id=payload.user_id, container=CALENDAR
            )
            since = payload.enqueued_at - timedelta(minutes=rules.recent_update_minutes)
            events = await fetch_calendar_changes(
                client,
                calendar_id=calendar_id,
                since=since,
                lookahead_hours=rules.lookahead_hours,
            )
    finally:
        await client.close()
    verdict = calendar_verdict(events, user_email=str(getattr(user, "email", "")), rules=rules)
    if not verdict.passes:
        logger.debug("push_wake_calendar_refused", reason=verdict.reason)
        return "no_signal", payload
    return "signal", WakePayload(
        user_id=payload.user_id,
        provider=payload.provider,
        enqueued_at=payload.enqueued_at,
        events=tuple(events),
    )


async def _serve_heartbeat(payload: WakePayload) -> str:
    """Run the heartbeat task for this user under the full eligibility checker."""
    from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
    from src.infrastructure.proactive.runner import execute_proactive_task
    from src.infrastructure.proactive.runner_stats import FAILURE_SELECTION, SKIP_NO_TARGET
    from src.infrastructure.scheduler.heartbeat_notification import (
        _create_heartbeat_eligibility_checker,
    )

    stats = await execute_proactive_task(
        task=HeartbeatProactiveTask(wake=payload),
        eligibility_checker=_create_heartbeat_eligibility_checker(),
        batch_size=1,
        user_ids=[payload.user_id],
    )
    if stats.success > 0:
        return "notified"
    if stats.skip_reasons.get(SKIP_NO_TARGET):
        return "no_target"
    if stats.failure_reasons.get(FAILURE_SELECTION):
        # The decision could not be taken: neither a model choosing silence nor
        # an account that was not eligible (ADR-303).
        return "error"
    return "ineligible"


async def _serve_mail_sources(payload: WakePayload) -> None:
    """A Gmail wake also feeds the user's label sources (ADR-262), before any gate.

    Indexing is not a decision: it answers to no cooldown or window,
    and its outcome is counted on its own metric. Best-effort — it must never
    cost the heartbeat wake.
    """
    if not getattr(settings, "rag_spaces_mail_sync_enabled", False):
        return
    from src.domains.rag_spaces.mail_sync import index_mail_sources_from_push

    try:
        await index_mail_sources_from_push(payload.user_id)
    except Exception as exc:  # noqa: BLE001 — indexing never costs the wake
        logger.warning("push_wake_mail_index_failed", error=str(exc))


async def _serve_drive(payload: WakePayload) -> str:
    from src.domains.rag_spaces.drive_push import reindex_from_push

    return await reindex_from_push(payload.user_id, payload.provider)


async def _serve_one(redis: Any, payload: WakePayload) -> str:
    """One queued wake → one bounded outcome."""
    ttl = timedelta(seconds=settings.push_wake_payload_ttl_seconds)
    if datetime.now(UTC) - payload.enqueued_at > ttl:
        return "stale"
    if payload.provider in _DRIVE_PROVIDERS:
        return await _serve_drive(payload)
    delta: MailDelta | None = None
    if payload.provider == PushChannelProvider.GOOGLE_GMAIL.value:
        await _serve_mail_sources(payload)
        # Before every gate below, and for the same reason indexing is: a watch
        # is an instruction the person wrote, not a decision of LIA (ADR-281).
        delta = await _serve_mail_watches(payload)
        await _serve_lived_in_account(payload)
    if not await try_acquire_wake_cooldown(
        redis, payload.user_id, settings.push_wake_cooldown_minutes
    ):
        return "cooldown"
    user = await _load_user(payload.user_id)
    if user is None or not getattr(user, "heartbeat_enabled", False):
        return "ineligible"
    from src.domains.heartbeat.source_policy import is_source_enabled

    source = _SOURCE_OF_PROVIDER.get(payload.provider)
    if source is None or not is_source_enabled(user, source):
        return "source_disabled"
    if payload.provider == PushChannelProvider.GOOGLE_GMAIL.value:
        outcome, enriched = await _gmail_signal(payload, delta)
    else:
        outcome, enriched = await _calendar_signal(payload, user)
    if outcome != "signal":
        return outcome
    return await _serve_heartbeat(enriched)


def _serve_bound_seconds() -> float:
    """One wake's ceiling: it never ends before the model calls of a heartbeat may."""
    return run_bound_seconds(
        settings.push_wake_serve_timeout_seconds,
        "heartbeat_decision",
        "interest_content",
        "heartbeat_message",
    )


async def _serve_counted(redis: Any, payload: WakePayload) -> bool:
    """Serve one wake under the ceiling; count and log its one outcome.

    Returns:
        True when the wake produced something (a notification, a reindex).
    """
    started = time.monotonic()
    try:
        outcome = await asyncio.wait_for(_serve_one(redis, payload), timeout=_serve_bound_seconds())
    except TimeoutError:
        # A wake that stopped moving: cut, so the next account is served.
        outcome = "timeout"
        logger.warning(
            "push_wake_timed_out",
            provider=payload.provider,
            user_id=str(payload.user_id),
            timeout_seconds=_serve_bound_seconds(),
        )
    except Exception as exc:  # noqa: BLE001 — one wake must not kill the sweep
        outcome = "error"
        # The type, never the message: it may quote what the provider read (ADR-303).
        logger.warning(
            "push_wake_failed",
            provider=payload.provider,
            user_id=str(payload.user_id),
            error_type=type(exc).__name__,
        )
    push_wakes_total.labels(provider=payload.provider, outcome=outcome).inc()
    served = outcome in _SERVED_OUTCOMES
    if served:
        push_wake_latency_seconds.observe((datetime.now(UTC) - payload.enqueued_at).total_seconds())
    logger.info(
        "push_wake_served",
        provider=payload.provider,
        outcome=outcome,
        duration_ms=int((time.monotonic() - started) * 1000),
    )
    return served


async def run_heartbeat_wake_sweep() -> dict[str, int]:
    """Scheduler job body: serve the queued wakes (leader-elected, bounded).

    Accounts are popped ONE at a time (``pop_next_wake``) and every wake runs
    under ``push_wake_serve_timeout_seconds``: a wake that stops moving is cut
    and holds nobody else's — the sweep used to pop ten accounts at once and
    serve them behind a 22-minute Drive drain (ADR-304).
    """
    if not (
        settings.push_channels_enabled
        and settings.push_wake_enabled
        and getattr(settings, "heartbeat_enabled", False)
    ):
        return {"served": 0, "skipped": 0}
    if not await is_capability_enabled(PlatformCapability.HEARTBEAT):
        return {"served": 0, "skipped": 0, "capability_disabled": 1}
    redis = await get_redis_cache()
    # Sized for the sweep's own period: at the default five-minute TTL a
    # 120 s sweep found its previous lock still held on every other tick.
    async with SchedulerLock(
        redis,
        SCHEDULER_JOB_HEARTBEAT_WAKE_SWEEP,
        ttl_seconds=ttl_for_interval(settings.push_wake_sweep_interval_seconds),
    ) as lock:
        if not lock.acquired:
            return {"served": 0, "skipped": 0, "lock_busy": 1}
        served = skipped = 0
        for _ in range(settings.push_wake_max_users_per_sweep):
            payloads = await pop_next_wake(redis, _PROVIDERS)
            if payloads is None:
                break
            for payload in payloads:
                if await _serve_counted(redis, payload):
                    served += 1
                else:
                    skipped += 1
        return {"served": served, "skipped": skipped}

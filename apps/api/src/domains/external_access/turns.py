"""A person's own device talks to LIA: submit a message, observe its request, stop it (spec §6).

Transport-agnostic: the REST door renders what this returns as plain text; a later MCP door would
render the same views. Every method takes the principal its key resolved to.

A message runs as the person's own turn in the discussion it names, in a supervised task that
outlives the request (``safe_fire_and_forget``, joined at shutdown with every held execution).
The device waits in two bounds, holding nothing: for the admission, then for the result. A
handle is given only for an admitted run. An ``Idempotency-Key`` is claimed before anything runs,
bound to the handle BY THE TURN'S TASK at admission, and released by whoever knows no turn ran:
the submission before the task exists, the task when it settles unadmitted.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Final, Literal

import structlog
from fastapi import status

from src.core.config import settings
from src.core.conversation_execution import ExecutionPhase
from src.core.field_names import FIELD_RUN_ID
from src.core.hitl_question import drafts_asked, first_action_request
from src.domains.agents.api.schemas import BrowserContext, BrowserGeolocation
from src.domains.agents.services.hitl.question_kinds import answerable_by_next_message
from src.domains.agents.utils.helpers import generate_run_id
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.external_access import errors, idempotency
from src.domains.external_access.admission import require_external_admission
from src.domains.external_access.discussions import ResolvedDiscussion, resolve_discussion
from src.domains.external_access.handles import RequestHandle, open_handle, seal_handle
from src.domains.external_access.idempotency import ClaimKind
from src.domains.external_access.latest import latest_handle, remember_latest
from src.domains.external_access.observation import (
    collect_turn_facts,
    derive_turn_status,
    pending_question_text,
    question_pending_view,
    running_view,
    view_from_result,
)
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.views import TurnStatus, TurnView
from src.infrastructure.async_utils import cancel_and_join, safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.scheduler.external_turn_run import ExternalTurnRequest, run_external_turn
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult, resolve_run_context
from src.infrastructure.streaming.run_stream_broker import request_cancel

logger = structlog.get_logger(__name__)

ExecutionMode = Literal["auto", "pipeline", "react"]

#: What an admission that never comes is waited for beyond its own bound.
_ADMISSION_GRACE_SECONDS: Final = 1.0
#: A run refused because its discussion changed after it was resolved: the device sends again.
_DISCUSSION_CHANGED_CODES: Final = frozenset({"ResourceConflictError", "ResourceNotFoundError"})


@dataclass(frozen=True, slots=True)
class Location:
    """Where the device was when it sent the message, as it said."""

    lat: float
    lon: float
    accuracy: float | None = None


@dataclass(frozen=True, slots=True)
class SubmitCommand:
    """One message from a device, as its request said it (spec §6.1)."""

    text: str
    discussion: str | None = None
    create_discussion_if_missing: bool = False
    wait_seconds: int | None = None
    execution_mode: ExecutionMode | None = None
    location: Location | None = None
    idempotency_key: str | None = None


def _wait(seconds: int | None) -> int:
    wanted = settings.external_access_default_wait_seconds if seconds is None else seconds
    return max(0, min(wanted, settings.external_access_max_wait_seconds))


def _digest(command: SubmitCommand) -> str:
    return idempotency.payload_digest(
        text=command.text,
        discussion=command.discussion,
        create=command.create_discussion_if_missing,
        mode=command.execution_mode,
        location=command.location,
    )


def _browser_context(location: Location | None) -> BrowserContext | None:
    if location is None:
        return None
    return BrowserContext(
        geolocation=BrowserGeolocation(
            lat=location.lat, lon=location.lon, accuracy=location.accuracy
        )
    )


class ExternalTurnService:
    """Submit, observe and stop a device's requests."""

    async def submit(self, principal: ExternalPrincipal, command: SubmitCommand) -> TurnView:
        """Run a device's message as the person's own turn, and wait for it within its bounds.

        Args:
            principal: Who sends.
            command: The message and its options.

        Returns:
            The answer, the question, or where the request stands.

        Raises:
            BaseAPIException: A refusal said by its code (rates, ceilings, idempotency,
                discussion, a changed discussion).
        """
        await require_external_admission(principal)
        claim = await self._claim(principal, command)
        if claim is not None and claim.kind is ClaimKind.REPLAY and claim.handle is not None:
            return await self._observe(
                principal, open_handle(claim.handle, principal), claim.handle, command.wait_seconds
            )
        owner = claim.owner if claim is not None else None
        launch = _Launch()
        try:
            return await self._start(principal, command, owner, launch)
        finally:
            # Once the turn's task exists, it owns the key: it binds it at admission and
            # releases it when it settles unadmitted, a device gone or not.
            if owner is not None and not launch.spawned and command.idempotency_key is not None:
                await idempotency.release(
                    principal.user_id, principal.grant_id, command.idempotency_key, owner
                )

    async def observe(
        self, principal: ExternalPrincipal, request: str, *, wait_seconds: int | None
    ) -> TurnView:
        """Where a request stands, waiting while it runs, within the device's bound.

        Args:
            principal: Who asks.
            request: The sealed handle.
            wait_seconds: How long the device may wait for a change.

        Returns:
            The view derived from what LIA recorded.
        """
        handle = open_handle(request, principal)
        await require_external_admission(principal, spends=False)
        return await self._observe(principal, handle, request, wait_seconds)

    async def _observe(
        self,
        principal: ExternalPrincipal,
        handle: RequestHandle,
        request: str,
        wait_seconds: int | None,
    ) -> TurnView:
        """The long poll itself, counted by whoever called the door."""
        deadline = time.monotonic() + _wait(wait_seconds)
        while True:
            facts = await collect_turn_facts(handle)
            view = derive_turn_status(
                facts,
                handle,
                request=request,
                language=principal.language,
                concise=principal.concise_answers,
            )
            remaining = deadline - time.monotonic()
            if view.status is not TurnStatus.RUNNING or remaining <= 0:
                return view
            await asyncio.sleep(min(settings.external_access_poll_interval_seconds, remaining))

    async def observe_latest(
        self, principal: ExternalPrincipal, *, wait_seconds: int | None
    ) -> TurnView:
        """Where the latest request of this key stands, for a device that cannot read headers.

        Args:
            principal: Who asks.
            wait_seconds: How long the device may wait for a change.

        Returns:
            The view of the key's latest admitted request.
        """
        await require_external_admission(principal, spends=False)
        request = await latest_handle(principal.user_id, principal.grant_id)
        return await self._observe(
            principal, open_handle(request, principal), request, wait_seconds
        )

    async def cancel(self, principal: ExternalPrincipal, request: str) -> TurnView:
        """Stop a request's run, as the chat's Stop does, then say where it stands.

        Args:
            principal: Who asks.
            request: The sealed handle.

        Returns:
            The view; the run closes as interrupted once its task unwinds.
        """
        handle = open_handle(request, principal)
        await require_external_admission(principal, spends=False)
        async with get_db_context() as db:
            snapshot = await ConversationExecutionRepository(db).snapshot_for_owner(
                principal.user_id
            )
        busy = snapshot.busy if snapshot is not None else None
        if (
            snapshot is not None
            and busy is not None
            and busy.run_id == handle.run_id
            and busy.phase is ExecutionPhase.RUNNING
            and busy.cancellable
        ):
            await request_cancel(await get_redis_cache(), snapshot.stream_id)
            logger.info(
                "external_access_stop_requested",
                user_id=str(principal.user_id),
                key_id=str(principal.grant_id),
            )
        return await self._observe(principal, handle, request, 0)

    async def _claim(
        self, principal: ExternalPrincipal, command: SubmitCommand
    ) -> idempotency.Claim | None:
        if command.idempotency_key is None:
            return None
        claim = await idempotency.claim(
            principal.user_id, principal.grant_id, command.idempotency_key, _digest(command)
        )
        if claim.kind is ClaimKind.MISMATCH:
            errors.raise_external_access_refused(errors.IDEMPOTENCY_KEY_REUSED)
        if claim.kind is ClaimKind.IN_PROGRESS:
            errors.raise_external_access_refused(
                errors.REQUEST_IN_PROGRESS,
                status.HTTP_409_CONFLICT,
                headers={"Retry-After": str(idempotency.IN_PROGRESS_RETRY_SECONDS)},
            )
        return claim

    async def _start(
        self,
        principal: ExternalPrincipal,
        command: SubmitCommand,
        owner: str | None,
        launch: _Launch,
    ) -> TurnView:
        """Resolve, check the pending question, spawn the turn and wait for it."""
        target = await resolve_discussion(
            principal.user_id,
            command.discussion,
            create_if_missing=command.create_discussion_if_missing,
            request_id=self._creation_id(principal, command),
        )
        pending = await self._pending(target)
        resume_run: str | None = None
        if pending is not None:
            run = str(pending.get(FIELD_RUN_ID) or "")
            if not answerable_by_next_message(pending) or not run:
                question = await pending_question_text(target.ref.id, run)
                return question_pending_view(
                    question=question,
                    discussion=target.view,
                    language=principal.language,
                    concise=principal.concise_answers,
                    drafts=drafts_asked(first_action_request(pending)),
                )
            resume_run = run
        async with get_db_context() as db:
            context = await resolve_run_context(db, principal.user_id)
        if context is None:
            errors.raise_external_access_refused(
                errors.KEY_REFUSED,
                status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Bearer"},
            )
        run_id = resume_run or generate_run_id()
        handle = RequestHandle(
            user_id=principal.user_id,
            grant_id=principal.grant_id,
            conversation_id=target.ref.id,
            revision=target.ref.revision,
            run_id=run_id,
            issued_at=datetime.now(UTC),
        )
        token = seal_handle(handle)
        admitted = asyncio.Event()
        turn = ExternalTurnRequest(
            principal=principal,
            target=target,
            prompt=command.text,
            run_id=run_id,
            original_run_id=resume_run,
            resume_pending=resume_run is not None,
            browser_context=_browser_context(command.location),
            execution_mode=command.execution_mode or context.execution_mode,
            context=context,
            admitted=admitted,
            after_admission=self._on_admission(principal, command, owner, token),
        )
        task = safe_fire_and_forget(
            self._supervised(turn, principal, command, owner), name=f"external_turn_{run_id}"
        )
        launch.spawned = True
        return await self._await(task, admitted, handle, token, target, principal, command)

    async def _await(
        self,
        task: asyncio.Task[RunResult],
        admitted: asyncio.Event,
        handle: RequestHandle,
        token: str,
        target: ResolvedDiscussion,
        principal: ExternalPrincipal,
        command: SubmitCommand,
    ) -> TurnView:
        """The device's two waits: admission, then the result; the turn is never cancelled."""
        admission = await _admission(admitted, task)
        if admission is _Admission.PENDING:
            # Neither admitted nor settled within the bound (a race at the very end of the busy
            # retries): the turn may still land; the device is given its handle to observe it.
            return running_view(request=token, discussion=target.view, language=principal.language)
        if admission is _Admission.SETTLED:
            result = task.result()
            if (
                result.outcome is RunOutcome.FAILED
                and result.attempts == 0
                and result.error_code in _DISCUSSION_CHANGED_CODES
            ):
                errors.raise_external_access_refused(
                    errors.DISCUSSION_CHANGED, status.HTTP_409_CONFLICT
                )
            return view_from_result(
                result,
                request=None,
                discussion=target.view,
                language=principal.language,
                concise=principal.concise_answers,
            )
        try:
            async with asyncio.timeout(_wait(command.wait_seconds)):
                result = await asyncio.shield(task)
        except TimeoutError:
            return await self._observe(principal, handle, token, 0)
        return view_from_result(
            result,
            request=token,
            discussion=target.view,
            language=principal.language,
            concise=principal.concise_answers,
        )

    @staticmethod
    async def _supervised(
        turn: ExternalTurnRequest,
        principal: ExternalPrincipal,
        command: SubmitCommand,
        owner: str | None,
    ) -> RunResult:
        """The turn's task: it releases the key itself when no turn ran."""
        try:
            return await run_external_turn(turn)
        finally:
            if (
                owner is not None
                and command.idempotency_key is not None
                and not turn.admitted.is_set()
            ):
                await idempotency.release(
                    principal.user_id, principal.grant_id, command.idempotency_key, owner
                )

    @staticmethod
    def _on_admission(
        principal: ExternalPrincipal, command: SubmitCommand, owner: str | None, token: str
    ) -> Callable[[], Awaitable[None]]:
        """What admission does before the waiting device is told: the key's latest, its binding."""
        key = command.idempotency_key

        async def admitted() -> None:
            await remember_latest(principal.user_id, principal.grant_id, token)
            if owner is not None and key is not None:
                await idempotency.bind(principal.user_id, principal.grant_id, key, owner, token)

        return admitted

    @staticmethod
    def _creation_id(principal: ExternalPrincipal, command: SubmitCommand) -> uuid.UUID:
        if command.idempotency_key is None:
            return uuid.uuid4()
        return uuid.uuid5(
            uuid.NAMESPACE_URL, f"lia:external:{principal.grant_id}:{command.idempotency_key}"
        )

    @staticmethod
    async def _pending(target: ResolvedDiscussion) -> dict[str, object] | None:
        from src.domains.agents.api.hitl_pending import check_pending_hitl_uncached

        try:
            record = await check_pending_hitl_uncached(
                str(target.ref.runtime_id), raise_on_error=True
            )
        except Exception:  # noqa: BLE001 — an unreadable store is said, never read as « none »
            errors.raise_external_access_refused(
                errors.ADMISSION_UNAVAILABLE,
                status.HTTP_503_SERVICE_UNAVAILABLE,
                headers={"Retry-After": "60"},
            )
        return record or None


@dataclass(slots=True)
class _Launch:
    """Whether a submission's turn task exists: from then on, the task owns the key."""

    spawned: bool = False


class _Admission(Enum):
    """What the device's first wait found."""

    ADMITTED = "admitted"
    SETTLED = "settled"
    PENDING = "pending"


async def _admission(admitted: asyncio.Event, task: asyncio.Task[RunResult]) -> _Admission:
    """Wait for the turn's admission, or for it to settle without one; holds nothing."""
    waiter = asyncio.ensure_future(admitted.wait())
    try:
        await asyncio.wait(
            {waiter, task},
            timeout=settings.external_access_admission_wait_seconds + _ADMISSION_GRACE_SECONDS,
            return_when=asyncio.FIRST_COMPLETED,
        )
    finally:
        await cancel_and_join(waiter)
    if admitted.is_set():
        return _Admission.ADMITTED
    return _Admission.SETTLED if task.done() else _Admission.PENDING

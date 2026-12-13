"""A message from a person's own device, run as their own turn (external access, spec §7).

The precedent is the voice delegation: one ``StreamRequest`` through ``stream_instruction``, the
person's own words (``spoken_by_person``), their preference flags, one attempt (a turn whose
outcome is unknown is never relaunched, ADR-221), stoppable by the chat's Stop, the position the
device shared. Two context variables say for the whole run that its answer goes to a surface
that draws no markup and which key it came through; both are set inside the run's task and
reset whatever happens.

A busy account is asked again every second while the admission wait lasts; the waiting caller
holds nothing in the meantime.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

from src.core.config import settings
from src.core.constants import EXTERNAL_ACCESS_SESSION_PREFIX, RESPONSE_DISPLAY_MODE_MARKDOWN
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.api.schemas import BrowserContext
from src.domains.external_access.discussions import ResolvedDiscussion
from src.domains.external_access.principal import ExternalPrincipal
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunOutcome,
    RunResult,
    StreamRequest,
    stream_instruction,
    unattended_turn_seconds,
)

#: Between two admissions of a busy account.
_BUSY_RETRY_SECONDS: Final = 1.0


@dataclass(frozen=True)
class ExternalTurnRequest:
    """One message from a device, resolved and ready to run."""

    principal: ExternalPrincipal
    target: ResolvedDiscussion
    prompt: str
    run_id: str
    original_run_id: str | None
    resume_pending: bool
    browser_context: BrowserContext | None
    execution_mode: str
    context: RunContext
    admitted: asyncio.Event
    #: What admission must do before the waiting device is told (bind its Idempotency-Key).
    after_admission: Callable[[], Awaitable[None]] | None = None


def build_stream_request(request: ExternalTurnRequest) -> StreamRequest:
    """The instruction a device's message runs as. Pure.

    Args:
        request: The resolved message.

    Returns:
        The stream request.
    """
    context = request.context
    return StreamRequest(
        user_id=request.principal.user_id,
        prompt=request.prompt,
        session_id=f"{EXTERNAL_ACCESS_SESSION_PREFIX}{request.principal.grant_id}",
        language=context.language,
        timezone=context.timezone,
        display_name=context.display_name,
        display_mode=RESPONSE_DISPLAY_MODE_MARKDOWN,
        timeout_seconds=unattended_turn_seconds(settings.external_access_run_timeout_seconds),
        max_attempts=1,
        retry_delay_seconds=0,
        run_id=request.run_id,
        execution_mode=request.execution_mode,
        spoken_by_person=True,
        memory_enabled=context.memory_enabled,
        journals_enabled=context.journals_enabled,
        psyche_enabled=context.psyche_enabled,
        original_run_id=request.original_run_id,
        person_waiting=True,
        conversation_id=request.target.ref.id,
        conversation_revision=request.target.ref.revision,
        resume_pending=request.resume_pending,
        browser_context=request.browser_context,
        cancellable=True,
    )


async def run_external_turn(request: ExternalTurnRequest) -> RunResult:
    """Run a device's message as the person's own turn.

    Args:
        request: The resolved message; its ``admitted`` event is set once the turn is admitted.

    Returns:
        How the turn ended; ``BUSY`` when the account stayed busy past the admission wait.
    """
    principal = request.principal
    surface = answer_surface_ctx.set(AnswerSurface.EXTERNAL)
    access = external_access_ctx.set(
        ExternalAccessContext(
            grant_id=principal.grant_id,
            kind=principal.kind.value,
            level=principal.level,
            concise=principal.concise_answers,
        )
    )
    try:
        stream_request = build_stream_request(request)

        async def admitted() -> None:
            if request.after_admission is not None:
                await request.after_admission()
            request.admitted.set()

        deadline = time.monotonic() + settings.external_access_admission_wait_seconds
        while True:
            result = await stream_instruction(stream_request, before_run=admitted)
            if result.outcome is not RunOutcome.BUSY or time.monotonic() >= deadline:
                return result
            await asyncio.sleep(_BUSY_RETRY_SECONDS)
    finally:
        external_access_ctx.reset(access)
        answer_surface_ctx.reset(surface)

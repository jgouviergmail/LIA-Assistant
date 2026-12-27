"""The follow-up chips, written beside the answer (ADR-062 amendment 2026-12-26).

The initiative's evaluation wrote the chips and their motivation in the call that blocks the
answer, though nothing the answer writes reads them: they are drawn under it, from the
stream's extras (``followup_metadata``). Measured on 2026-12-26 under production's slot (24
alternated pairs over four fictional turns), taking them out of that call started the answer
2.0 s earlier at the median, every decision unchanged.

So the evaluation decides, and writes the one suggestion the answer carries; this module
writes the chips from what it was handed, beside the checks and the answer:

- **one owner.** A call is registered under its run. The stream settles it just before it
  pops the run's extras, waiting at most ``initiative_followups_await_seconds`` once the
  answer ended; the turn's scope (:class:`FollowupScope`, entered after the tracker) cancels
  and awaits whatever is left on every other exit, before the tracker files.
- **one ledger.** The call is filed with the turn under way through a callback of its own
  (``current_tracker``), never the graph's: the node that started it has ended, and the
  graph's stream may have ended with it. With no turn to file it with, no call starts.
- **late is dropped.** Chips that arrive after the bound are never shown; the call is
  cancelled, awaited and counted (``initiative_followup_calls_total``): what it cost is a
  count there, never a zero row in a ledger.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, Final, Protocol, Self

import structlog
from langchain_core.runnables import RunnableConfig
from pydantic import ConfigDict, Field

from src.core.config import settings
from src.core.constants import (
    INITIATIVE_FOLLOWUP_CALLS_MAX_PENDING,
    INITIATIVE_FOLLOWUP_CANCEL_WAIT_SECONDS,
    NODE_INITIATIVE,
)
from src.core.context import current_tracker
from src.core.field_names import FIELD_RUN_ID, FIELD_USER_ID
from src.core.i18n import get_language_name
from src.core.llm_config_helper import get_llm_config_for_agent, llm_call_timeout_seconds
from src.core.prompt_layout import single_call_messages
from src.domains.agents.prompts import get_current_datetime_context
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.services.streaming.followup_metadata import (
    push_followups,
    push_motivation,
    sanitize_followups,
    sanitize_motivation,
)
from src.infrastructure.async_utils import cancel_and_wait
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.metrics_initiative import (
    initiative_followup_calls_total,
    initiative_followups_total,
)

if TYPE_CHECKING:
    from src.domains.chat.service import TrackingContext
    from src.infrastructure.llm.factory import LLMType

logger = structlog.get_logger(__name__)

#: The slot the chips are written on: the evaluation's own (``NODE_INITIATIVE``), so the model,
#: its reasoning depth and its timeout are the ones admin-llm-config shows for the initiative.
_SLOT: Final[LLMType] = "initiative"

#: What the model reads where no check is under way, or no suggestion was written: the value
#: the call was measured with (2026-12-26).
_NOTHING: Final = "None"


class FollowupChips(OutputSchema):
    """The chips under an answer, and the one sentence saying what motivated them."""

    model_config = ConfigDict(extra="forbid")

    followup_suggestions: list[str] = Field(
        default_factory=list,
        description=(
            "0-3 short follow-up requests (max ~12 words each) the user might send next, "
            "phrased as user messages in the user's language"
        ),
    )
    motivation: str | None = Field(
        default=None,
        description=(
            "One short sentence in the user's language naming the stored memory, interest "
            "or visible result behind the chips or the suggestion (null when there are neither)"
        ),
    )


@dataclass(frozen=True, slots=True)
class PlannedCheck:
    """One read-only check the evaluation started, as the chips are told of it.

    Attributes:
        tool_name: The tool the check calls.
        rationale: Why the evaluation started it, in its own words.
    """

    tool_name: str
    rationale: str


@dataclass(frozen=True, slots=True)
class FollowupInputs:
    """What the chips are written from: the evaluation's own context and what it decided.

    Attributes:
        original_query: The person's message.
        execution_summary: The turn's results, as the evaluation read them.
        memory_facts: The memories the evaluation was shown, rendered.
        user_interests: The interests the evaluation was shown, rendered.
        owner_identity: Who the person is, as ``owner_identity_block`` rendered it.
        language: The person's language code.
        timezone: The person's zone.
        checks: The checks the evaluation started (empty when it started none).
        suggestion: The question the answer will close on, when the evaluation wrote one.
    """

    original_query: str
    execution_summary: str
    memory_facts: str
    user_interests: str
    owner_identity: str
    language: str
    timezone: str
    checks: Sequence[PlannedCheck]
    suggestion: str | None


@dataclass(frozen=True, slots=True)
class _Pending:
    """A run's call in flight, and the suggestion its motivation may stand beside."""

    task: asyncio.Task[FollowupChips | None]
    suggestion: str | None


_pending: OrderedDict[str, _Pending] = OrderedDict()


def _count(outcome: str) -> None:
    """Count how one call ended; a metric never fails what it measures."""
    with suppress(Exception):
        initiative_followup_calls_total.labels(outcome=outcome).inc()


def _render(inputs: FollowupInputs) -> str:
    """The chips prompt: its rules above the marker, the turn's data below.

    Args:
        inputs: What the chips are written from.

    Returns:
        The rendered prompt.
    """
    user_timezone = inputs.timezone
    checks = "\n".join(f"- {check.tool_name}: {check.rationale}" for check in inputs.checks)
    return load_prompt("initiative_followups_prompt", version="v1").format(
        owner_identity=inputs.owner_identity,
        user_interests=inputs.user_interests,
        memory_facts=inputs.memory_facts,
        user_timezone=user_timezone,
        user_language=get_language_name(inputs.language),
        current_datetime=get_current_datetime_context(user_timezone, inputs.language),
        original_query=inputs.original_query,
        execution_summary=inputs.execution_summary,
        checks_under_way=checks or _NOTHING,
        suggestion=inputs.suggestion or _NOTHING,
    )


async def _write(prompt: str, run_id: str, turn: TrackingContext) -> FollowupChips | None:
    """The call itself, filed with the turn under way; a failure is counted and reads None.

    Args:
        prompt: The rendered chips prompt.
        run_id: The turn's run, under which the spend is filed.
        turn: The turn's tracker.

    Returns:
        What the model wrote, or None when the call failed.
    """
    try:
        provider = get_llm_config_for_agent(settings, _SLOT).provider
        config = RunnableConfig(
            callbacks=[TokenTrackingCallback(turn, run_id)],
            metadata={FIELD_RUN_ID: run_id, FIELD_USER_ID: str(turn.user_id)},
        )
        return await asyncio.wait_for(
            get_structured_output(
                llm=get_llm(_SLOT),
                messages=single_call_messages(prompt),
                schema=FollowupChips,
                provider=provider,
                node_name=NODE_INITIATIVE,
                config=config,
                user_id=turn.user_id,
            ),
            timeout=llm_call_timeout_seconds(_SLOT),
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — chips are a courtesy: the answer never pays for one
        _count("failed")
        logger.warning("initiative_followups_failed", run_id=run_id, error_type=type(exc).__name__)
        return None


def _written(task: asyncio.Task[FollowupChips | None]) -> FollowupChips | None:
    """What a finished call wrote; None when it failed or was cancelled."""
    if task.cancelled() or task.exception() is not None:
        return None
    return task.result()


async def _close(pending: _Pending) -> None:
    """Close a call nobody will show: cancelled and awaited when it still runs.

    A call that already failed was counted then; a finished one is written and unshown.
    """
    if not pending.task.done():
        await cancel_and_wait(pending.task, timeout_seconds=INITIATIVE_FOLLOWUP_CANCEL_WAIT_SECONDS)
        _count("discarded")
    elif _written(pending.task) is not None:
        _count("discarded")


async def start_followup_call(run_id: str, inputs: FollowupInputs) -> None:
    """Start writing a run's chips beside its answer; a later start for the run replaces it.

    Nothing starts outside a turn's books (no ``current_tracker``) or without a run to settle
    it under. Never raises: the evaluation that hands the inputs over never pays for them.

    Args:
        run_id: The turn's run.
        inputs: What the chips are written from.
    """
    turn = current_tracker.get()
    if turn is None or not run_id or run_id == "unknown":
        return
    try:
        previous = _pending.pop(run_id, None)
        if previous is not None:
            await _close(previous)
        task = asyncio.create_task(
            _write(_render(inputs), run_id, turn), name=f"initiative_followups_{run_id}"
        )
        _pending[run_id] = _Pending(task, inputs.suggestion)
        while len(_pending) > INITIATIVE_FOLLOWUP_CALLS_MAX_PENDING:
            evicted_run, evicted = _pending.popitem(last=False)
            logger.warning("initiative_followups_evicted", run_id=evicted_run)
            await _close(evicted)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — chips are a courtesy: the evaluation goes on
        _count("failed")
        logger.warning(
            "initiative_followups_start_failed", run_id=run_id, error_type=type(exc).__name__
        )


def _deliver(run_id: str, chips: FollowupChips | None, suggestion: str | None) -> None:
    """Hand the stream what a finished call wrote, under the rules the chips always had.

    The provenance line stands only next to an actual proposal (Lot 1-A3): chips, or the
    suggestion the answer carries.
    """
    if chips is None:
        return  # counted as failed where it failed
    followups = sanitize_followups(chips.followup_suggestions)
    motivation = sanitize_motivation(chips.motivation)
    if followups:
        push_followups(run_id, followups)
        with suppress(Exception):
            initiative_followups_total.inc(len(followups))
    shown = motivation if motivation and (followups or suggestion) else None
    if shown:
        push_motivation(run_id, shown)
    _count("rendered" if followups or shown else "empty")


async def settle_followups(run_id: str) -> None:
    """Hand the stream a run's chips, waiting at most the setting's seconds for them.

    Called once the answer ended, just before the stream pops its extras. Late chips are
    dropped: the call is cancelled and awaited. Never raises but the turn's own cancellation.

    Args:
        run_id: The turn's run.
    """
    pending = _pending.pop(run_id, None)
    if pending is None:
        return
    try:
        chips = await asyncio.wait_for(
            asyncio.shield(pending.task), timeout=settings.initiative_followups_await_seconds
        )
    except TimeoutError:
        await cancel_and_wait(pending.task, timeout_seconds=INITIATIVE_FOLLOWUP_CANCEL_WAIT_SECONDS)
        _count("late")
        logger.info("initiative_followups_late", run_id=run_id)
        return
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            # The turn itself stops: its call goes with it, closed before the tracker files.
            await _close(pending)
            raise
        _count("discarded")  # the call alone was cancelled: the turn goes on without chips
        return
    _deliver(run_id, chips, pending.suggestion)


async def discard_followups(run_id: str) -> None:
    """Close a run's call the stream never settled: never shown, cancelled and awaited.

    Args:
        run_id: The turn's run.
    """
    pending = _pending.pop(run_id, None)
    if pending is not None:
        await _close(pending)


class FollowupScope:
    """A turn's hold on its chips call: whatever the stream did not settle is closed at exit.

    Entered after the turn's tracker, so it exits before it (last in, first out): a call
    still running when the turn fails or is cancelled is cancelled and awaited before the
    tracker files, and none writes into a closed ledger.
    """

    def __init__(self, run_id: str) -> None:
        """Hold the run whose call is closed at exit.

        Args:
            run_id: The turn's run.
        """
        self._run_id = run_id

    async def __aenter__(self) -> Self:
        """Enter the turn's scope.

        Returns:
            The scope.
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the run's call, if the stream left one.

        Args:
            exc_type: The exception leaving the scope, if any.
            exc: Its value.
            traceback: Its traceback.
        """
        await discard_followups(self._run_id)


class CheckedAction(Protocol):
    """What the chips read of an initiative action: the tool it calls and why."""

    @property
    def tool_name(self) -> str:
        """The tool the action calls."""
        ...

    @property
    def rationale(self) -> str:
        """Why the evaluation proposed it."""
        ...


def planned_checks(actions: Sequence[CheckedAction]) -> tuple[PlannedCheck, ...]:
    """The checks an evaluation started, as the chips are told of them.

    Args:
        actions: The validated initiative actions.

    Returns:
        One check per action, in the order they run.
    """
    return tuple(PlannedCheck(action.tool_name, action.rationale) for action in actions)


async def reset_followup_calls() -> None:
    """Close every call still held (test isolation)."""
    while _pending:
        _, pending = _pending.popitem(last=False)
        if not pending.task.done():
            await cancel_and_wait(
                pending.task, timeout_seconds=INITIATIVE_FOLLOWUP_CANCEL_WAIT_SECONDS
            )


__all__ = [
    "CheckedAction",
    "FollowupChips",
    "FollowupInputs",
    "FollowupScope",
    "PlannedCheck",
    "discard_followups",
    "planned_checks",
    "reset_followup_calls",
    "settle_followups",
    "start_followup_call",
]

"""The loop of a lived-in account's holder, on the agents' side of the port (spec 2026-12-22).

The resident's domain imports nothing of the agents: it hands plain data — what its model
reads first, the gestures it may make, a bound of steps, and a question asked before every
model call — and reads back how the loop ended. The loop is the runner LIA's other loops
use (``tools/react_runner``): it holds for every provider an administrator may put on the
slot (a declined, a cut or an unreadable reply runs no gesture).

What is this module's own:

- **The accounting.** No parent turn carries this loop, so it opens its own
  (``out_of_turn_spend``) and hands the runner the callback that bills each call to the
  account. What a call cost is written BEFORE the next one is asked for, so the account's
  ceilings read the session's own spend, and a worker that dies loses no known bill.
- **The watch between the loop and its model.** Before each call the session is asked
  whether it may go on; a no ends the loop with no call. The runner's closing pass is not
  asked for either: it writes an answer, and nobody would read one.
- **The order.** The gestures of one reply are made one after the other, as it made them:
  a note written before a rest is written.
- **The register.** A session files ONE decision, its holder's, once a model was called:
  no model spend, no turn (ADR-263).
- **The clock.** A session lasts at most every step at its bound, one reply of the slot
  then one turn (ADR-221 amendment 2026-11-05: a call's time is its slot's).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Final

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from src.core.config import settings
from src.core.constants import RESIDENT_MIND_LLM_TYPE
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome
from src.domains.agents.tools.react_runner import (
    ReactSubAgentResult,
    ReactSubAgentRunner,
    SubAgentOutcome,
)
from src.domains.agents.tools.react_runner_budget import recursion_limit_for_rounds
from src.domains.agents.tools.react_runner_closing import ClosingState
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.proactive.tracking import out_of_turn_spend
from src.infrastructure.resident.assistant_gateway import (
    Gesture,
    MindOutcome,
    MindReading,
    MindRun,
)
from src.infrastructure.scheduler.out_of_turn_run import unattended_turn_seconds

logger = get_logger(__name__)

#: What the ledger and the decision register call a session's run.
_ROUTE: Final = "resident_session"
#: The code of a loop that outlasted its clock.
_LOOP_TIMEOUT: Final = "loop_timeout"
#: What stands for the reply that is not asked for. The runner reads it, nobody else does.
_NOT_ASKED: Final = "(the session is over)"

#: The ends that say a call of the loop did not give what it was asked for.
_FAILED: Final = frozenset({MindOutcome.FAILED, MindOutcome.REFUSED, MindOutcome.TRUNCATED})


class _Watch(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Stands between the loop and its model: asked before each call, told of each reply.

    Innermost of the runner's middleware, so it wraps the provider's call itself and adds
    no graph step (the runner's step arithmetic is unchanged). One instance per run.
    """

    def __init__(
        self, *, may_go_on: Callable[[], Awaitable[bool]], spent: Callable[[], Awaitable[None]]
    ) -> None:
        """Bind the watch of one run.

        Args:
            may_go_on: Whether the session may ask its model once more.
            spent: Writes what the calls made so far cost.
        """
        super().__init__()
        self._may_go_on = may_go_on
        self._spent = spent
        self.asked = 0
        self.replies = 0
        self.stopped = False
        self.truncated = False

    async def awrap_model_call(
        self,
        request: ModelRequest[LiaRuntimeContext],
        handler: Callable[[ModelRequest[LiaRuntimeContext]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        """Ask for the reply, or end the loop in its place."""
        if not request.tools:
            # The runner's closing pass writes an answer from what the loop gathered.
            return _not_asked()
        await self._spent()
        if not await self._may_go_on():
            self.stopped = True
            return _not_asked()
        self.asked += 1
        reply = await handler(request)
        self.replies += 1
        self.truncated = any(is_output_truncated(message) for message in reply.result)
        return reply


def _not_asked() -> ModelResponse[Any]:
    """A reply that calls no tool: the loop ends on it, and no provider was asked."""
    return ModelResponse(result=[AIMessage(content=_NOT_ASKED)])


def _tool(gesture: Gesture[Any]) -> StructuredTool:
    """A gesture as the loop offers it to its model.

    Args:
        gesture: The gesture.

    Returns:
        The tool: its arguments held to the gesture's own shape before it runs.
    """
    shape: type[BaseModel] = gesture.arguments

    async def made(**arguments: Any) -> str:
        return await gesture.run(shape(**arguments))

    return StructuredTool.from_function(
        coroutine=made, name=gesture.name, description=gesture.description, args_schema=shape
    )


def loop_bound_seconds(max_steps: int) -> float:
    """The longest a session's loop may last: every step at its bound.

    Args:
        max_steps: The most replies it may be asked for.

    Returns:
        One reply of the slot then one turn, for each step, in seconds. A reply that makes
        several gestures spends the time of the steps it did not use.
    """
    turn = unattended_turn_seconds(settings.resident_turn_timeout_seconds)
    return max_steps * (llm_call_timeout_seconds(RESIDENT_MIND_LLM_TYPE) + turn)


async def think(run: MindRun) -> MindReading:
    """Run the holder's loop once, and say how it ended.

    Args:
        run: What its model reads, what it may do, and when it must stop.

    Returns:
        How it ended. Every failure is a reading.

    Raises:
        asyncio.CancelledError: The session was cancelled; what was spent is written and
            the run is filed interrupted first.
    """
    outcome = DecisionOutcome.INTERRUPTED
    watch: _Watch | None = None
    try:
        async with out_of_turn_spend(run.run_id, run.user_id, _ROUTE) as tracker:
            watch = _Watch(may_go_on=run.may_go_on, spent=tracker.commit)
            reading = await _loop(run, watch, TokenTrackingCallback(tracker, run.run_id))
        outcome = DecisionOutcome.FAILED if reading.outcome in _FAILED else DecisionOutcome.ANSWERED
        return reading
    finally:
        if watch is not None and watch.asked:
            await _file(run, outcome)


async def _loop(run: MindRun, watch: _Watch, billed: TokenTrackingCallback) -> MindReading:
    """The loop itself, under its clock.

    Args:
        run: What its model reads and may do.
        watch: What stands before each model call.
        billed: Accounts each call to the account.

    Returns:
        How it ended.
    """
    try:
        async with asyncio.timeout(loop_bound_seconds(run.max_steps)):
            result = await ReactSubAgentRunner(RESIDENT_MIND_LLM_TYPE, "resident_charter").run(
                task=run.opening,
                tools=[_tool(gesture) for gesture in run.gestures],
                prompt_vars=dict(run.charter_values),
                thread_prefix=_ROUTE,
                recursion_limit=recursion_limit_for_rounds(run.max_steps),
                callbacks=[billed],
                middleware=[watch],
                in_order=True,
            )
    except TimeoutError:
        logger.warning(
            "resident_loop_timeout", user_id=str(run.user_id), run_id=run.run_id, asked=watch.asked
        )
        return MindReading(MindOutcome.FAILED, watch.replies, _LOOP_TIMEOUT)
    return _reading(result, watch)


def _reading(result: ReactSubAgentResult, watch: _Watch) -> MindReading:
    """What a finished loop means. Pure.

    Args:
        result: How the runner says it ended.
        watch: What its watch saw: only the last reply can be a cut one, since the loop
            ends on it.

    Returns:
        The reading.
    """
    if watch.stopped:
        return MindReading(MindOutcome.STOPPED, watch.replies)
    if result.outcome is SubAgentOutcome.ERROR:
        return MindReading(MindOutcome.FAILED, watch.replies, result.failure_kind)
    if result.refusal is not None:
        return MindReading(MindOutcome.REFUSED, watch.replies, result.refusal)
    if watch.truncated:
        return MindReading(MindOutcome.TRUNCATED, watch.replies)
    if result.closed_on_budget:
        return MindReading(MindOutcome.BOUND, watch.replies)
    return MindReading(MindOutcome.NO_GESTURE, watch.replies)


async def _file(run: MindRun, outcome: DecisionOutcome) -> None:
    """File the session's one decision: its holder's own act, once a model was called.

    Args:
        run: The session.
        outcome: How it ended.
    """
    decision = out_of_turn_decision(
        run_id=run.run_id, user_id=run.user_id, thread_id=run.run_id, source="user"
    )
    decision.outcome = outcome
    decision.route = _ROUTE
    await record_decision_once(decision)


__all__ = ["loop_bound_seconds", "think"]

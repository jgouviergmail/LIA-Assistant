"""A ReAct call that asked the person goes on once they answered (ADR-059 amendment (k)).

A call can be a journey: a browsing task reaches an act that commits the person, asks, and
has more to do once they agreed. Its first part does not end the loop
(``react_call_execution._draft_update``): the state keeps the call and its record, the card
is asked by the shared dispatch node, and the graph comes back to the tools node, where:

1. the decision is executed, once, through the door every decided draft takes;
2. the record's waiting part is given what became of its acts;
3. when every act ran, the SAME call is invoked again — inside ``resumed_calls`` so that
   the tool finds its record, inside ``later_parts`` so that it claims as the part it runs
   instead of being served its first part's record (a HITL resume keeps its run and its
   call id). When an act was refused or failed, NOTHING is invoked: no tool runs and no
   effect is filed for an act that did not happen — the call's result becomes the notice
   of what the person decided (``call_resume.stopped_notice``);
4. either way the result takes the place of the first part's, under the same message id:
   a tool call has one answer.

A part that goes on may ask again — the graph then pauses on the next card. Otherwise the
loop goes on, and the settled record stays in the state until the turn ends: it is what
closes the call's exclusive scope for the turn (``_journey_guard``).
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import structlog
from langchain_core.messages import BaseMessage, ToolMessage
from langchain_core.messages.tool import ToolCall

from src.core.run_config import run_id_of
from src.domains.agents.constants import (
    STATE_KEY_EXECUTED_DRAFTS,
    STATE_KEY_REACT_ASKING_CALL,
    STATE_KEY_REACT_MESSAGE_HANDOFF,
)
from src.domains.agents.effects.scope import later_parts
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_decision import execute_decided_draft
from src.domains.agents.nodes.draft_sequence import STATE_KEY_DRAFT_ACTION_RESULT, executed_with
from src.domains.agents.nodes.react_execution import RunPart, resume_checkpointed_call
from src.domains.agents.nodes.react_message_handoff import MessageHandoff, message_answer_due
from src.domains.agents.tools.call_resume import (
    CallResume,
    resumed_calls,
    settled_acts,
    stopped_notice,
)

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

__all__ = ["answer_due", "answer_resumes_loop", "resume_asking_call", "resume_message"]

logger = structlog.get_logger(__name__)


def answer_due(state: MessagesState) -> bool:
    """Whether the person just answered the acts the asking call waits on.

    The call stays in the state, settled, after it went on: a decision that arrives THEN
    is another draft's (an e-mail the loop prepared afterwards), and takes its own way.
    """
    asking = state.get(STATE_KEY_REACT_ASKING_CALL)
    if not asking or state.get(STATE_KEY_DRAFT_ACTION_RESULT) is None:
        return False
    try:
        return CallResume.from_state(asking["record"]).waiting
    except ValueError, KeyError, TypeError, AttributeError:
        # A record this version cannot read (written by another one, across a
        # deployment): the journey does not go on, and the decision keeps the way every
        # decided draft takes — its card tells the act. Said, never a crashed route.
        logger.warning("react_asking_call_unreadable", tool_name=_tool_name(asking))
        return False


def answer_resumes_loop(state: MessagesState) -> bool:
    """Whether the person's answer goes back to the tools node: the ONE door the router reads.

    Two kinds of answers resume the loop: an act a journey asked (``answer_due``), and the
    drafts of a model message that carried other calls, or whose turn has more to tell than
    its cards (ADR-288 amendment 2026-12-12, ``react_message_handoff.message_answer_due``).

    Args:
        state: The graph state after the confirmation sequence settled.

    Returns:
        True when the tools node takes the answer.
    """
    return answer_due(state) or message_answer_due(state)


async def resume_message(state: MessagesState, config: RunnableConfig) -> dict[str, object]:
    """Execute the person's decisions on a message's drafts, once; its waiting calls run next.

    The decisions run through the door every decided draft takes, and their record tells the
    response they ran (spec D7): it writes its answer instead of answering with the cards.
    The calls that waited for the answers are still pending: the router sends them to the next
    segment, and the loop ends once they ran (``react_message_handoff.message_concluded``).

    Args:
        state: The graph state: the message's hand-off, and the settled decision.
        config: The node's config.

    Returns:
        The decision consumed, its record, and the hand-off marked resumed.
    """
    decision = dict(state.get(STATE_KEY_DRAFT_ACTION_RESULT) or {})
    shown = await execute_decided_draft(state, config, run_id_of(config) or "")
    update: dict[str, object] = {
        STATE_KEY_DRAFT_ACTION_RESULT: None,
        STATE_KEY_EXECUTED_DRAFTS: executed_with(state, decision, shown),
    }
    handoff = MessageHandoff.from_state(state.get(STATE_KEY_REACT_MESSAGE_HANDOFF))
    if handoff is None:
        return update
    logger.info(
        "react_message_resumed",
        drafts=len(handoff.drafted),
        calls=len(handoff.calls),
        action=decision.get("action"),
    )
    update[STATE_KEY_REACT_MESSAGE_HANDOFF] = replace(handoff, resumed=True).to_state()
    return update


def _tool_name(asking: object) -> str | None:
    call = asking.get("call") if isinstance(asking, dict) else None
    return str(call.get("name")) if isinstance(call, dict) and call.get("name") else None


async def resume_asking_call(
    state: MessagesState, config: RunnableConfig, run_part: RunPart
) -> dict[str, object]:
    """Execute the person's decision, then let the call that asked it run its next part.

    Args:
        state: The graph state: the asking call, and the settled decision.
        config: The node's config.
        run_part: Runs the next part of a call (``react_call_execution.run_next_part``).

    Returns:
        The tools node's state update: the call's new result in place of the earlier one
        (what its next part returned, or the notice of an act that did not run), the
        decision's record for the response, and the call's record — waiting again when
        the part asked another act, settled otherwise.
    """
    asking = state[STATE_KEY_REACT_ASKING_CALL] or {}
    decision = dict(state.get(STATE_KEY_DRAFT_ACTION_RESULT) or {})
    shown = await execute_decided_draft(state, config, run_id_of(config) or "")
    record = CallResume.from_state(asking["record"]).settled(settled_acts(decision, shown))
    asked = asking["call"]
    logger.info(
        "react_call_resumed",
        tool_name=asked["name"],
        part=record.part,
        acts=[act.outcome for act in record.last_acts],
    )
    update: dict[str, object]
    if record.went_through:
        call = ToolCall(
            name=asked["name"], args=dict(asked["args"]), id=asked["id"], type="tool_call"
        )
        with resumed_calls([record]), later_parts({asked["id"]: record.part}):
            update = await resume_checkpointed_call(call, state, config, run_part)
    else:
        # The act's own card tells its outcome (ADR-303: one fact, one channel): this
        # message states it for the loop's model, without the mark of a tool failure.
        stopped = ToolMessage(
            content=stopped_notice(record), tool_call_id=asked["id"], name=asked["name"]
        )
        update = {"messages": [stopped]}
    update["messages"] = _in_place(update.get("messages"), asked["id"], state)
    update[STATE_KEY_DRAFT_ACTION_RESULT] = None
    update[STATE_KEY_EXECUTED_DRAFTS] = executed_with(state, decision, shown)
    # Asking again, the part wrote the call's new waiting record itself.
    update.setdefault(STATE_KEY_REACT_ASKING_CALL, {"call": asked, "record": record.to_state()})
    return update


def _in_place(messages: object, call_id: str, state: MessagesState) -> list[BaseMessage]:
    """The part's messages, the call's answer taking the earlier answer's place.

    The reducer replaces a message that carries an id the state already holds: without it
    the call would have two answers, and every provider refuses that on the next request.
    """
    earlier = next(
        (
            message.id
            for message in reversed(state.get("messages") or [])
            if isinstance(message, ToolMessage) and message.tool_call_id == call_id
        ),
        None,
    )
    result: list[BaseMessage] = []
    for message in messages if isinstance(messages, list) else []:
        if earlier and isinstance(message, ToolMessage) and message.tool_call_id == call_id:
            message = message.model_copy(update={"id": earlier})
        result.append(message)
    return result

"""A ReAct message whose calls prepare drafts is honoured whole (ADR-288 amendment 2026-12-12).

Measured on the real nodes (audit of 2026-12-12): the first draft of a model message ended the
loop, and every call AFTER it in that message was never run, never queued, never said — a second
draft, a read, an act that needed no confirmation. The message is now carried to its end:

- while its drafts await, a call that prepares a draft joins the one-at-a-time sequence of
  ADR-288, a read runs, and any other call WAITS for the person's answers, as a pipeline step
  ordered after a pending act waits (spec D7) — decided on the manifest, never guessed;
- once the message has nothing else to run, or a budget stops the loop, the hand-off records
  every call it carried (``react_execution.handoff_closing``);
- a message of drafts alone keeps the way it had: the response answers with the cards; a message
  that carried anything else, or a turn whose request asks to be told something (a ``read``
  requirement, ADR-336 — its reads may have run in an earlier message) or names an act no call
  of the turn touched (``react_observed_gaps.unprepared_actions``), comes back to the tools node
  once answered (``react_call_resume``), its waiting calls run, and the loop ends without asking
  its model again (``message_concluded``): the response writes the answer, what remains included.

The record lives one turn (``react_turn_reset``). A journey (ADR-059 (k)) never writes it: its call
asks and goes on through its own record.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from langchain_core.messages.tool import ToolCall

from src.domains.agents.constants import (
    STATE_KEY_REACT_ASKING_CALL,
    STATE_KEY_REACT_MESSAGE_HANDOFF,
)
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_CONFIRMED_DRAFTS,
    STATE_KEY_DRAFT_ACTION_RESULT,
    STATE_KEY_PENDING_DRAFT_CRITIQUE,
    STATE_KEY_PENDING_DRAFTS_GROUPED,
    STATE_KEY_PENDING_DRAFTS_QUEUE,
)
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.manifest_semantics import available_manifest

__all__ = [
    "MessageHandoff",
    "handoff_report",
    "loop_exit_status",
    "may_run_now",
    "message_answer_due",
    "message_concluded",
    "queued_drafts",
    "waits_for_answers",
]


@dataclass(frozen=True, slots=True)
class MessageHandoff:
    """The drafts of one model message, on their way to the person's cards.

    Attributes:
        drafted: The calls that prepared a draft, in order.
        calls: Every call of the message, written at the hand-off (empty until then).
        resumed: The person answered and the decisions ran.
        report: What cut the message, when a budget did (``truncation``, ``abandoned_calls``,
            as the finalize node writes them).
        tells: The turn's request asks to be told something besides its cards — a ``read``
            requirement, or an act the turn never prepared — written at the hand-off.
    """

    drafted: tuple[str, ...]
    calls: tuple[str, ...] = ()
    resumed: bool = False
    report: Mapping[str, Any] = field(default_factory=dict)
    tells: bool = False

    @classmethod
    def from_state(cls, value: object) -> MessageHandoff | None:
        """The record a state holds, or None — for a value this version cannot read too.

        Args:
            value: ``state["react_message_handoff"]``, as the checkpoint gave it back.

        Returns:
            The record, or None when there is none or it is not one.
        """
        if not isinstance(value, Mapping):
            return None
        drafted, calls = value.get("drafted"), value.get("calls", [])
        report, resumed = value.get("report", {}), value.get("resumed", False)
        tells = value.get("tells", False)
        if not (_ids(drafted) and _ids(calls, empty=True)):
            return None
        if not (
            isinstance(report, Mapping) and isinstance(resumed, bool) and isinstance(tells, bool)
        ):
            return None
        return cls(tuple(drafted), tuple(calls), resumed, dict(report), tells)

    def to_state(self) -> dict[str, Any]:
        """The record as the checkpoint keeps it (JSON-compatible)."""
        return {
            "drafted": list(self.drafted),
            "calls": list(self.calls),
            "resumed": self.resumed,
            "report": dict(self.report),
            "tells": self.tells,
        }

    @property
    def handed_off(self) -> bool:
        """The message reached the person's cards."""
        return bool(self.calls)

    @property
    def beside(self) -> bool:
        """The message carried a call that is not one of its drafts."""
        return bool(set(self.calls) - set(self.drafted))

    @property
    def resumes(self) -> bool:
        """The answers come back to the tools node: something besides the acts is to be told."""
        return self.beside or self.tells


def _ids(value: object, *, empty: bool = False) -> bool:
    """Whether a stored value is a list of call ids (non-empty unless ``empty``)."""
    return (
        isinstance(value, list)
        and (empty or bool(value))
        and all(isinstance(item, str) and item for item in value)
    )


def _handoff(state: Mapping[str, Any]) -> MessageHandoff | None:
    return MessageHandoff.from_state(state.get(STATE_KEY_REACT_MESSAGE_HANDOFF))


def waits_for_answers(state: Mapping[str, Any]) -> bool:
    """Whether drafts of the current message await the person's answers.

    Args:
        state: The graph state.

    Returns:
        True from the message's first draft until the person answered them all.
    """
    handoff = _handoff(state)
    return (
        handoff is not None
        and not handoff.resumed
        and bool(state.get(STATE_KEY_PENDING_DRAFT_CRITIQUE))
    )


def may_run_now(call: ToolCall, state: Mapping[str, Any]) -> bool:
    """Whether a call runs before the person answered the drafts of its message.

    A read changes nothing and a draft is not an act: both run. Every other call waits for
    the answers, whatever its policy — an act, a confirmation of its own, a journey, a
    delegation (spec D7: a step ordered after a pending act waits). A tool no manifest
    declares answers « not found » and acts on nothing.

    Args:
        call: A pending call of the message.
        state: The graph state.

    Returns:
        True when the call may run now.
    """
    if not waits_for_answers(state):
        return True
    manifest = available_manifest(call["name"])
    return manifest is None or manifest.mutation_policy == "draft" or is_pure_read_tool(manifest)


def queued_drafts(
    state: Mapping[str, Any], call_id: str, drafts: Sequence[Mapping[str, object]]
) -> dict[str, object]:
    """The state update of a call that prepared drafts outside a journey.

    The message's first drafts open its hand-off; a later call's join the sequence behind them
    (ADR-288: never a pre-approved lot, each draft on its own card).

    Args:
        state: The graph state when the call returned.
        call_id: The call that prepared them.
        drafts: Its drafts, in order (at least one).

    Returns:
        The draft keys and the hand-off record to write.
    """
    handoff = _handoff(state)
    if handoff is not None and waits_for_answers(state):
        return {
            STATE_KEY_PENDING_DRAFTS_QUEUE: [
                *(state.get(STATE_KEY_PENDING_DRAFTS_QUEUE) or []),
                *drafts,
            ],
            STATE_KEY_REACT_MESSAGE_HANDOFF: replace(
                handoff, drafted=(*handoff.drafted, call_id)
            ).to_state(),
        }
    return {
        STATE_KEY_PENDING_DRAFT_CRITIQUE: drafts[0],
        STATE_KEY_PENDING_DRAFTS_QUEUE: list(drafts[1:]),
        STATE_KEY_PENDING_DRAFTS_GROUPED: False,
        STATE_KEY_CONFIRMED_DRAFTS: [],
        STATE_KEY_REACT_MESSAGE_HANDOFF: MessageHandoff(drafted=(call_id,)).to_state(),
    }


def message_answer_due(state: Mapping[str, Any]) -> bool:
    """Whether the person just answered drafts whose turn has more to tell than their cards.

    Args:
        state: The graph state after the confirmation sequence settled.

    Returns:
        True when the answers go back to the tools node.
    """
    handoff = _handoff(state)
    return (
        handoff is not None
        and handoff.resumes
        and not handoff.resumed
        and state.get(STATE_KEY_DRAFT_ACTION_RESULT) is not None
        and not state.get(STATE_KEY_PENDING_DRAFT_CRITIQUE)
    )


def message_concluded(state: Mapping[str, Any]) -> bool:
    """Whether a resumed message ran out of calls: the loop ends without asking its model again.

    The model's plan for the turn was that message; what its calls returned is the response's
    to write (spec D7). A journey of the message that asked and went on keeps its own rule — the
    loop goes on once it ends (ADR-059 (k)) — so the call its record names is looked up.

    Args:
        state: The graph state, its message's calls all answered.

    Returns:
        True when the loop finalizes now.
    """
    handoff = _handoff(state)
    if handoff is None or not handoff.resumed:
        return False
    asking = state.get(STATE_KEY_REACT_ASKING_CALL)
    call = asking.get("call") if isinstance(asking, Mapping) else None
    journey = call.get("id") if isinstance(call, Mapping) else None
    return journey not in handoff.calls


def handoff_report(state: Mapping[str, Any], written: Mapping[str, Any]) -> dict[str, Any]:
    """What the hand-off's cut adds to the finalize node's result, where it says nothing itself.

    Args:
        state: The graph state.
        written: The result the finalize node built.

    Returns:
        The hand-off's ``truncation`` and ``abandoned_calls`` the result does not carry.
    """
    handoff = _handoff(state)
    if handoff is None:
        return {}
    return {key: value for key, value in handoff.report.items() if key not in written}


def loop_exit_status(state: Mapping[str, Any], final_content: str) -> str:
    """The label a ReAct exit is counted under (``react_agent_executions_total``), once a turn.

    A message handed to its cards is counted ``draft`` — at the hand-off when the response
    answers with the cards, at the finalize node when the message was resumed.

    Args:
        state: The graph state.
        final_content: The loop's answer, empty when withheld.

    Returns:
        ``draft``, ``success`` or ``empty``.
    """
    handoff = _handoff(state)
    if handoff is not None and handoff.resumed:
        return "draft"
    return "success" if final_content else "empty"

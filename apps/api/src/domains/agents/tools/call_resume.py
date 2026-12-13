"""A call that asked the person goes on once they answered: its record, and who reads it.

Some calls are journeys: a browsing task reaches an act that commits the person, asks, and
has more to do once they agreed (ADR-059 amendment (k)). Such a call returns twice or more:
each time with a report of the part it ran and the acts it asks to confirm. Between two
parts its record lives in the graph's state, so it survives the wait and the worker:

- the TOOL states its round beside its drafts (:func:`asking`, under
  :data:`CALL_REPORT_KEY` of its output's metadata), carrying the rounds it was resumed with;
- the ENGINE keeps that record, gives the waiting round the acts the person decided
  (:func:`settled_acts`), and — only when every one of them ran — invokes the same call
  again inside :func:`resumed_calls`. An act refused or failed resumes nothing: no tool
  runs for it, and the call's result becomes :func:`stopped_notice`;
- the tool recognises its record by its own arguments (:func:`resume_for`): two calls
  resumed in one pass never read each other's.

The record holds what the call REPORTED, which may quote a third party's page: it belongs
to the graph's state like any tool result, never to a draft, a card or a log line.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, Final, Literal, get_args

from src.core.external_content import wrap_external_content
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.drafts.models import DraftAction, is_persons_own_act

__all__ = [
    "CALL_REPORT_FIELD",
    "CALL_REPORT_KEY",
    "CallResume",
    "Outcome",
    "Round",
    "SettledAct",
    "asking",
    "call_report_of",
    "records_by_draft",
    "resume_for",
    "resumed_calls",
    "settled_acts",
    "stopped_notice",
]

#: Where an output that asks states its call's record (``tool_metadata``).
CALL_REPORT_KEY: Final = "call_report"
#: The same record on a pending draft, from the output to the engine's state.
CALL_REPORT_FIELD: Final = "call_report"

#: What names a stopped call's earlier reports in their external-content envelope.
_NOTICE_SOURCE: Final = "resumed_call"
_NOTICE_SOURCE_TYPE: Final = "tool_report"

#: What became of an act the person was asked to confirm.
Outcome = Literal["done", "refused", "failed"]
_OUTCOMES: Final = frozenset(get_args(Outcome))


@dataclass(frozen=True, slots=True)
class SettledAct:
    """One act the call asked, once the person decided and the decision was executed.

    Attributes:
        draft_type: The draft's type.
        content: What the person was shown (the draft's content).
        outcome: ``done`` when it was confirmed AND ran, ``refused`` when the person said
            no, ``failed`` for anything else — never done by default.
        result: What its execution returned (the page reached), without the draft.
    """

    draft_type: str
    content: Mapping[str, Any]
    outcome: Outcome
    result: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Round:
    """One part of a call: what it reported, and the acts it asked once they are settled."""

    report: str
    acts: tuple[SettledAct, ...] = ()


@dataclass(frozen=True, slots=True)
class CallResume:
    """A call's parts so far, in order; the last one waits until its acts are settled.

    Attributes:
        arguments: The call's arguments as the TOOL read them: how it recognises its record.
        rounds: One entry per part the call ran.
    """

    arguments: Mapping[str, Any]
    rounds: tuple[Round, ...]

    @property
    def reports(self) -> tuple[str, ...]:
        """What each part reported, in order."""
        return tuple(part.report for part in self.rounds)

    @property
    def last_acts(self) -> tuple[SettledAct, ...]:
        """The acts of the last part, empty while the person has not answered."""
        return self.rounds[-1].acts if self.rounds else ()

    @property
    def waiting(self) -> bool:
        """Whether the last part still waits for the person's answer on its acts."""
        return bool(self.rounds) and not self.last_acts

    @property
    def went_through(self) -> bool:
        """Whether every act the last part asked was done: only then does the journey go on."""
        return bool(self.last_acts) and all(act.outcome == "done" for act in self.last_acts)

    @property
    def part(self) -> int:
        """The number of the part the call runs next (the first invocation is part 1)."""
        return len(self.rounds) + 1

    def settled(self, acts: Iterable[SettledAct]) -> CallResume:
        """The record once the person decided the acts its waiting part asked.

        A record that never asked has nothing to settle: it is returned as it is.
        """
        if not self.rounds:
            return self
        *earlier, waiting = self.rounds
        return replace(self, rounds=(*earlier, replace(waiting, acts=tuple(acts))))

    def to_state(self) -> dict[str, Any]:
        """Plain data for the graph's state (it crosses a checkpoint)."""
        return {
            "arguments": dict(self.arguments),
            "rounds": [
                {
                    "report": part.report,
                    "acts": [
                        {
                            "draft_type": act.draft_type,
                            "content": dict(act.content),
                            "outcome": act.outcome,
                            "result": dict(act.result),
                        }
                        for act in part.acts
                    ],
                }
                for part in self.rounds
            ],
        }

    @classmethod
    def from_state(cls, state: Mapping[str, Any]) -> CallResume:
        """The record :meth:`to_state` wrote.

        Raises:
            ValueError: An act's outcome is outside :data:`Outcome` — a record another
                version wrote is refused, never read as done.
        """
        rounds = tuple(
            Round(str(part.get("report") or ""), tuple(map(_act, part.get("acts") or ())))
            for part in state.get("rounds") or ()
        )
        return cls(dict(state.get("arguments") or {}), rounds)


def _act(state: Mapping[str, Any]) -> SettledAct:
    outcome = state.get("outcome")
    if outcome not in _OUTCOMES:
        raise ValueError(f"unknown act outcome: {outcome!r}")
    return SettledAct(
        str(state.get("draft_type") or ""),
        dict(state.get("content") or {}),
        outcome,
        dict(state.get("result") or {}),
    )


_RESUMED: ContextVar[tuple[CallResume, ...]] = ContextVar("resumed_calls", default=())


@contextmanager
def resumed_calls(records: Iterable[CallResume]) -> Iterator[None]:
    """Invoke, inside, the calls these records belong to: each finds its own.

    Args:
        records: The records of the calls resumed in this pass.

    Raises:
        ValueError: A record whose last acts were not ALL done. A call goes on only from
            an act that ran: the tool is never handed a journey the person stopped.
    """
    resumed = tuple(records)
    if not all(record.went_through for record in resumed):
        raise ValueError("a call resumes only once every act it asked was done")
    token = _RESUMED.set(resumed)
    try:
        yield
    finally:
        _RESUMED.reset(token)


def resume_for(arguments: Mapping[str, Any]) -> CallResume | None:
    """The record of the call being invoked, None when it is a first invocation.

    Args:
        arguments: The call's arguments as the tool read them.
    """
    mine = dict(arguments)
    return next((record for record in _RESUMED.get() if dict(record.arguments) == mine), None)


def asking(arguments: Mapping[str, Any], report: str) -> dict[str, Any]:
    """What a tool that asks states of its call: the rounds so far, and this part's report.

    Args:
        arguments: The call's arguments as the tool read them.
        report: What this part did and found.

    Returns:
        The waiting record's state, for :data:`CALL_REPORT_KEY` of the output's metadata.
    """
    earlier = resume_for(arguments)
    rounds = (*(earlier.rounds if earlier else ()), Round(report))
    return CallResume(dict(arguments), rounds).to_state()


def call_report_of(output: object) -> dict[str, Any] | None:
    """The record an output states, None when its call ends with it.

    Args:
        output: A tool's output, of any shape.
    """
    metadata = getattr(output, "tool_metadata", None)
    stated = metadata.get(CALL_REPORT_KEY) if isinstance(metadata, Mapping) else None
    return dict(stated) if isinstance(stated, Mapping) else None


def records_by_draft(
    decision: Mapping[str, Any], shown: Mapping[str, Any] | None
) -> dict[str, dict[str, Any]]:
    """Each decided draft's own execution record, by draft id.

    Args:
        decision: The settled decision (one entry, or a ``confirm_batch``).
        shown: The record its execution returned, None when it executed nothing.
    """
    if shown is None:
        return {}
    data = shown.get("data")
    batch = data.get("batch_results") if isinstance(data, Mapping) else None
    if isinstance(batch, list):
        return {str(entry.get("draft_id")): entry for entry in batch if isinstance(entry, dict)}
    return {str(decision.get("draft_id")): dict(shown)}


def settled_acts(
    decision: Mapping[str, Any],
    shown: Mapping[str, Any] | None,
    *,
    only: Collection[str] | None = None,
) -> tuple[SettledAct, ...]:
    """What became of each act a decision covers, in the order the person decided them.

    Args:
        decision: The settled decision (one entry, or a ``confirm_batch``).
        shown: The record its execution returned, None when it executed nothing.
        only: The drafts ONE call asked, when the decision covers several calls' (a plan
            whose steps asked in the same round); None for every draft it covers.

    Returns:
        One act per decided draft: ``done`` only when it was confirmed and its own record
        says it succeeded.
    """
    records = records_by_draft(decision, shown)
    batch = decision.get("batch")
    entries = batch if isinstance(batch, list) else [decision]
    acts: list[SettledAct] = []
    for entry in entries:
        draft_id = str(entry.get("draft_id"))
        if only is None or draft_id in only:
            acts.append(_settled(entry, records.get(draft_id)))
    return tuple(acts)


def _settled(entry: Mapping[str, Any], record: Mapping[str, Any] | None) -> SettledAct:
    data = (record or {}).get("data")
    outcome: Outcome = "failed"
    if entry.get("action") == DraftAction.CANCEL.value:
        outcome = "refused"
    elif (record or {}).get("status") == "success":
        outcome = "done"
    returned = data if isinstance(data, Mapping) and outcome == "done" else {}
    return SettledAct(
        str(entry.get("draft_type") or ""),
        dict(entry.get("draft_content") or {}),
        outcome,
        {key: value for key, value in returned.items() if not str(key).startswith("_")},
    )


@cache
def _lines() -> dict[str, str]:
    return dict(parse_prompt_sections(read_prompt_file("call_resume_lines"), 2))


def stopped_notice(record: CallResume) -> str:
    """What the model reads of a call the person's answer did not resume.

    The engine invokes nothing for an act that did not run: the call's earlier result is
    replaced by what it had reported — as data, it quotes its sources — followed by what
    the person decided. The verdict comes LAST: an earlier report says its act « awaits
    confirmation », and a model reads last what it believes. It never denies what WAS done
    in the person's name: an act an earlier part asked and that ran is stated where it
    happened, and a round answered in part is counted exactly.

    Args:
        record: The call's record, one of its last acts refused or failed.

    Returns:
        The notice, in technical English (only the model reads it).
    """
    lines = _lines()
    told = [lines["earlier"]]
    for part in record.rounds[:-1]:
        told.append(part.report)
        told.extend(
            lines["handed_back" if is_persons_own_act(act.draft_type) else "performed"]
            for act in part.acts
            if act.outcome == "done"
        )
    told.extend(record.reports[-1:])
    block = wrap_external_content(
        "\n\n".join(part for part in told if part), _NOTICE_SOURCE, _NOTICE_SOURCE_TYPE
    )
    return f"{block}\n\n{_verdict(record.last_acts, lines)}"


def _verdict(acts: tuple[SettledAct, ...], lines: Mapping[str, str]) -> str:
    """What the person decided of the acts a call last asked, counted when there are several."""
    counts = {outcome: sum(act.outcome == outcome for act in acts) for outcome in _OUTCOMES}
    if acts and not counts["done"] and all(is_persons_own_act(act.draft_type) for act in acts):
        # Not an act of LIA's that was refused or failed: something the person was to do
        # themself, and did not (they declined, or what waited for them stopped waiting).
        return lines["not_taken"]
    if len(acts) == 1 and not counts["done"]:
        return lines["failed" if counts["failed"] else "refused"]
    return lines["mixed"].format(asked=len(acts), **counts)

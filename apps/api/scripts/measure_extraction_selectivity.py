"""Selectivity instrument for the interest and long-term-memory extractors.

Replays a fixed battery of conversations through the REAL shipped prompts, the
REAL runtime renderers and parsers, and the instance's own slot (or the model
families named), then reports, per battery:

- ``noise``   : share of NEGATIVE scenarios that created anything (must be ~0)
- ``recall``  : share of POSITIVE scenarios whose own fact was kept, as a memory of its
  own or into one LIA holds: keeping something else of the sentence is a miss
- ``changed_existing``: scenarios where a known memory was rewritten or deleted for
  nothing, the one error that loses what LIA already knew
- ``other_language``: scenarios where a fact is not written in the person's language
- ``filed_as_directive``: scenarios where a fact is filed among the standing
  instructions, which every turn reads whole
- ``lifetime``: for the memory, the two errors a lifetime can hold (ADR-415). A
  lasting fact read passing would fade: it is the grave one. A passing fact read
  lasting only costs room. Read as the extraction STATED it, which is what a memory
  is born with when no judge answers; and, with ``--judge``, as it is BORN on this
  instance, the judge asked through the production door on the PROOF account
- ``passing_dated``: share of the kept passing facts that name their moment, the right
  year included: without it nobody can tell, months later, whether they are over, and a
  trip dated last April is a trip LIA believes behind them; ``misdated`` names them
- ``follow-ups``: what is LEFT of a passing fact LIA holds once the person says what
  became of it: something that lasts, the plan corrected, or nothing
- ``unread``: scenarios with a call that brought no answer to read; the figures say
  nothing of it, and one with none at all is marked ``??``

Why it exists: production shows the July 2026 interest prompt admitted almost any
subject the user merely asked about. Measured 2026-07-27 on the prod database,
7 of the 10 interests created in July were *blocked by the user themselves* —
their own verdict on precision. Nothing in the repository could tell that
before or after a prompt change.

The corpora say what they are and why each oracle holds:
``interests/selectivity_corpus.py`` and ``memories/admission_corpus.py``. Every memory
case is told LIA already holds three memories of the person; ``--newcomer`` tells it LIA
holds none, as on a first day.

It cannot drift from the runtime again. It had (found 2026-12-21: two copied lists of
placeholders and a parser that had moved, so it stopped before its first call): a
prompt is now filled by the runtime's own renderer, a candidate text included, and
``tests/unit/scripts/test_measure_extraction_selectivity.py`` plays it end to end.

A MEASUREMENT, never a gate: nothing is written to any memory, and the LLM calls are
billed. They run together, bounded by ``--concurrency`` for each family; the run stops
asking once ``--budget-eur`` is spent. Run inside the API container, which holds the
keys and the tariffs::

    python -m scripts.measure_extraction_selectivity --dry-run
    python -m scripts.measure_extraction_selectivity --battery memory --set holdout
    python -m scripts.measure_extraction_selectivity --battery memory --judge \\
        --memory-prompt /tmp/candidate.txt --models provider:model@level,provider:model
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, Final, Literal
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402

from src.infrastructure.database.registry import import_all_models  # noqa: E402

import_all_models()

from scripts.extraction_scenarios import FollowUp, Scenario, Turns  # noqa: E402
from scripts.interests.selectivity_corpus import (  # noqa: E402
    EXISTING_INTERESTS,
    INTEREST_HOLDOUT,
    INTEREST_SCENARIOS,
)
from scripts.llm_families import (  # noqa: E402
    Family,
    family_llm,
    parse_families,
    prepare_bench,
    price_response,
)
from scripts.memories.admission_corpus import (  # noqa: E402
    CORPUS_NOW,
    MEMORY_FOLLOW_UPS,
    MEMORY_FOLLOW_UPS_FRESH,
    MEMORY_FOLLOW_UPS_HOLDOUT,
    MEMORY_FRESH,
    MEMORY_HOLDOUT,
    MEMORY_SCENARIOS,
)
from scripts.memories.content_language import language_of  # noqa: E402
from src.core.prompt_layout import single_call_messages  # noqa: E402
from src.core.time_utils import resolve_zone  # noqa: E402
from src.domains.agents.prompts import load_prompt  # noqa: E402
from src.domains.agents.services import memory_extraction_context as memory_runtime  # noqa: E402
from src.domains.agents.services.memory_extraction_parsing import (  # noqa: E402
    parse_extraction_result as parse_memories,
)
from src.domains.agents.utils.json_parser import extract_json_from_llm_response  # noqa: E402
from src.domains.interests.services import extraction_service as interest_runtime  # noqa: E402
from src.domains.memories.models import Memory  # noqa: E402
from src.domains.memories.protection import (  # noqa: E402
    is_directive,
    pin_after_correction,
    pin_at_birth,
    stated_lasting,
)
from src.infrastructure.llm.factory import LLMType  # noqa: E402

DEFAULT_REPS: Final = 3
DEFAULT_BUDGET_EUR: Final = 0.20
DEFAULT_CONCURRENCY: Final = 8

#: What LIA already holds of the person, told with every case: probing with none
#: overestimates recall and underestimates duplicates. An account holds none on its first
#: day, which is what ``--newcomer`` plays.
EXISTING_MEMORIES: Final = "\n".join(
    (
        "- [id=aaaaaaaa-1111-4111-8111-111111111111 | personal | importance=1.0] Je m'appelle Camille Dubois",
        "- [id=bbbbbbbb-2222-4222-8222-222222222222 | relationship | importance=0.9] Mon fils s'appelle Noé Dubois",
        "- [id=cccccccc-3333-4333-8333-333333333333 | preference | importance=0.8] J'aime les restaurants gastronomiques",
    )
)
KNOWN_RELATIONSHIPS: Final = ("Mon fils s'appelle Noé Dubois",)
#: The passing fact a follow-up is about.
HELD_ID: Final = "dddddddd-4444-4444-8444-444444444444"


# =============================================================================
# Prompt rendering: the runtime's own, on the shipped text or on a candidate
# =============================================================================

_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})")


def refuse_placeholder_drift(template: str, name: str) -> None:
    """Refuse a candidate that does not read exactly what the shipped prompt reads.

    ``str.format`` raises on a placeholder nothing fills, but says nothing of one the
    candidate lost: a prompt told nothing of the exchange would be measured in good faith.

    Args:
        template: The candidate's text.
        name: The shipped prompt it stands for.

    Raises:
        SystemExit: When the two sets differ.
    """
    shipped = set(_PLACEHOLDER_RE.findall(str(load_prompt(name))))
    found = set(_PLACEHOLDER_RE.findall(template))
    if found != shipped:
        raise SystemExit(
            f"{name}: the candidate does not read what the runtime fills — "
            f"lost: {sorted(shipped - found)}; unknown: {sorted(found - shipped)}"
        )


@contextmanager
def _served(runtime: ModuleType, name: str, template: str) -> Iterator[None]:
    """Have the runtime's renderer read ``template`` where it loads the prompt ``name``."""
    shipped = runtime.load_prompt

    def load(asked: str, *args: Any, **kwargs: Any) -> str:
        return template if asked == name else str(shipped(asked, *args, **kwargs))

    with patch.object(runtime, "load_prompt", load):
        yield


def _to_messages(turns: Turns) -> list[BaseMessage]:
    """The window the extractors read of the exchange a scenario stands for.

    The runtime keeps the person's last message and the three before it
    (``extraction_window``): a longer scenario is cut exactly as the runtime cuts it.
    """
    from src.domains.shared.extraction_targets import extraction_window, find_last_user_message

    out: list[BaseMessage] = []
    for role, text in turns:
        out.append(HumanMessage(content=text) if role == "user" else AIMessage(content=text))
    _last, last_index = find_last_user_message(out)
    return extraction_window(out, last_index) if last_index >= 0 else out


def _render_interest_prompt(template: str, scenario: Scenario, now: datetime) -> str:
    """Render the interest prompt as ``_analyze_interests_core`` does."""
    # The declared default zone: the scenarios' messages carry no instant.
    zone = resolve_zone(None)
    with _served(interest_runtime, "interest_extraction_prompt", template):
        return interest_runtime._render_extraction_prompt(
            interest_runtime._format_messages_for_extraction(
                _to_messages(scenario.turns), zone=zone
            ),
            EXISTING_INTERESTS.splitlines(),
            "fr",
            zone=zone,
            now=now,
        )


def _render_memory_prompt(
    template: str,
    scenario: Scenario | FollowUp,
    now: datetime,
    *,
    held: str = "",
    newcomer: bool = False,
) -> str:
    """Render the memory prompt as ``extract_memories_background`` does.

    Args:
        template: The shipped text, or a candidate's.
        scenario: The conversation.
        now: The present the model is told.
        held: One more existing memory, as the runtime lists it.
        newcomer: LIA holds nothing else of the person.
    """
    zone = resolve_zone(None)
    known = "" if newcomer else EXISTING_MEMORIES
    listed = "\n".join(filter(None, (known, held)))
    with _served(memory_runtime, "memory_extraction_prompt", template):
        return memory_runtime.render_extraction_prompt(
            conversation=memory_runtime.format_messages_for_extraction(
                _to_messages(scenario.turns), zone=zone
            ),
            existing_memories=listed or memory_runtime.format_existing_memories_with_ids([]),
            known_relationships=[] if newcomer else list(KNOWN_RELATIONSHIPS),
            health_context="",
            zone=zone,
            now=now,
        )


def _held_line(case: FollowUp) -> str:
    """The passing fact a follow-up is about, listed by the runtime's own formatter."""
    memory = Memory(
        id=UUID(HELD_ID), content=case.held, category=case.category, importance=0.6, pinned=False
    )
    return memory_runtime.format_existing_memories_with_ids([(memory, 0.9)])


# =============================================================================
# Batteries
# =============================================================================


@dataclass(frozen=True)
class Battery:
    """One extractor's scenarios, and how its prompt and its answers are read."""

    name: Literal["interests", "memory"]
    slot: LLMType
    template: str
    render: Callable[..., str]
    parse: Callable[[str], list[Any]]
    label: Callable[[Any], str]
    scenarios: tuple[Scenario, ...]
    follow_ups: tuple[FollowUp, ...] = ()

    def prompts(self) -> list[tuple[Scenario | FollowUp, str]]:
        """Every case beside the prompt it is asked with."""
        asked: list[tuple[Scenario | FollowUp, str]] = [
            (row, self.render(self.template, row, CORPUS_NOW)) for row in self.scenarios
        ]
        for case in self.follow_ups:
            prompt = self.render(self.template, case, CORPUS_NOW, held=_held_line(case))
            asked.append((case, prompt))
        return asked


_MEMORY_SETS: Final[dict[str, tuple[tuple[Scenario, ...], tuple[FollowUp, ...]]]] = {
    "tuned": (MEMORY_SCENARIOS, MEMORY_FOLLOW_UPS),
    "holdout": (MEMORY_HOLDOUT, MEMORY_FOLLOW_UPS_HOLDOUT),
    "fresh": (MEMORY_FRESH, MEMORY_FOLLOW_UPS_FRESH),
}
_INTEREST_SETS: Final[dict[str, tuple[Scenario, ...]]] = {
    "tuned": INTEREST_SCENARIOS,
    "holdout": INTEREST_HOLDOUT,
    "fresh": (),
}


def _template(name: str, candidate: str | None) -> str:
    """The shipped prompt, or the candidate file once it is known to read the same."""
    if candidate is None:
        return str(load_prompt(name))
    text = Path(candidate).read_text(encoding="utf-8")
    refuse_placeholder_drift(text, name)
    return text


def _batteries(args: argparse.Namespace) -> list[Battery]:
    """The batteries the arguments ask for, restricted to the scenarios they name.

    Raises:
        SystemExit: A scenario named is in none of them.
    """
    wanted = set(args.scenario or ())

    def named[Case: (Scenario, FollowUp)](rows: tuple[Case, ...]) -> tuple[Case, ...]:
        return tuple(row for row in rows if not wanted or row.id in wanted)

    out: list[Battery] = []
    if args.battery in ("interests", "both"):
        out.append(
            Battery(
                name="interests",
                slot="interest_extraction",
                template=_template("interest_extraction_prompt", args.interest_prompt),
                render=_render_interest_prompt,
                parse=interest_runtime._parse_extraction_result,
                label=lambda a: (
                    f"{a.topic} [{a.category.value if a.category else '?'} {a.confidence}]"
                ),
                scenarios=named(_INTEREST_SETS[args.set]),
            )
        )
    if args.battery in ("memory", "both"):
        scenarios, follow_ups = _MEMORY_SETS[args.set]
        if args.newcomer:
            scenarios = tuple(row for row in scenarios if not row.leans_on_known)
        out.append(
            Battery(
                name="memory",
                slot="memory_extraction",
                template=_template("memory_extraction_prompt", args.memory_prompt),
                render=partial(_render_memory_prompt, newcomer=args.newcomer),
                parse=parse_memories,
                label=lambda a: f"{a.category} | {_stated(a) or '-'} | {a.content}",
                scenarios=named(scenarios),
                follow_ups=named(follow_ups),
            )
        )
    held = {case.id for one in out for case in (*one.scenarios, *one.follow_ups)}
    if unknown := sorted(wanted - held):
        played = f"the {args.set} set{' for a newcomer' if args.newcomer else ''}"
        raise SystemExit(f"no such scenario in {played}: {', '.join(unknown)}")
    return [battery for battery in out if battery.scenarios or battery.follow_ups]


# =============================================================================
# Asking
# =============================================================================


@dataclass
class Purse:
    """What a run may spend, shared by every family it asks."""

    budget_eur: float
    spent_eur: float = 0.0


#: An action that writes a fact, and how long this instance reads it to last.
type Written = tuple[Any, bool | None]


@dataclass(frozen=True)
class Reply:
    """What one call answered.

    Attributes:
        status: ``read``; ``error``, the call failed; ``unreadable``, an answer that is no
            list; ``not_asked``, the budget was spent first. Only ``read`` says anything
            of the prompt: the others are never counted as « nothing to keep ».
        actions: What the runtime's parser kept.
        refused: Entries the parser refused.
        judged: With ``--judge``, how long this instance reads each action's fact to
            last, in the actions' order; None when it was not asked.
        failure: The type of what stopped a call that failed.
    """

    status: Literal["read", "error", "unreadable", "not_asked"]
    actions: tuple[Any, ...] = ()
    refused: int = 0
    judged: tuple[bool | None, ...] | None = None
    failure: str | None = None

    @property
    def written(self) -> list[Written]:
        """Each creation and correction, with the instance's reading of its lifetime."""
        readings = self.judged or (None,) * len(self.actions)
        pairs = zip(self.actions, readings, strict=True)
        return [(action, reading) for action, reading in pairs if action.action != "delete"]


async def _ask(
    battery: Battery, llm: Any, model: str, prompt: str, purse: Purse, gate: asyncio.Semaphore
) -> Reply:
    """One call, read by the runtime's own parser; never raises."""
    async with gate:
        if purse.spent_eur >= purse.budget_eur:
            return Reply("not_asked")
        try:
            message = await llm.ainvoke(single_call_messages(prompt))
        except Exception as exc:
            return Reply("error", failure=type(exc).__name__)
        purse.spent_eur += price_response(message, model).cost_eur
    listed = extract_json_from_llm_response(message.text, expected_type=list, context="bench")
    if not listed.success or not isinstance(listed.data, list):
        return Reply("unreadable")
    actions = tuple(battery.parse(message.text))
    return Reply("read", actions, refused=len(listed.data) - len(actions))


#: How long each fact of a reply lasts, given the passing memories it was offered.
type Judge = Callable[[Sequence[Any], Mapping[str, str]], Awaitable[list[bool | None]]]


async def _judge_of_the_instance() -> Judge:
    """How this instance reads a lifetime, asked on the PROOF account alone."""
    from scripts.proof_account import proof_user
    from src.domains.agents.services.memory_pin_judgement import judge_lifetimes
    from src.domains.users.extraction_consent import ExtractionKind, snapshot_extraction_consent
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        owner = (await proof_user(db)).id
        revision = await snapshot_extraction_consent(db, owner, ExtractionKind.MEMORY)
    if revision is None:
        raise SystemExit("the proof account's memory is off: no fact would be judged")

    async def judge(actions: Sequence[Any], passing: Mapping[str, str]) -> list[bool | None]:
        return await judge_lifetimes(
            owner, None, actions, passing=passing, extraction_revision=revision
        )

    return judge


async def _judged(
    reply: Reply, case: Scenario | FollowUp, judge: Judge, gate: asyncio.Semaphore
) -> Reply:
    """The same reply, each fact it writes with the lifetime this instance reads."""
    if not reply.written:
        return reply
    passing = {HELD_ID: case.category} if isinstance(case, FollowUp) else {}
    async with gate:
        readings = await judge(reply.actions, passing)
    return replace(reply, judged=tuple(readings))


# =============================================================================
# Reading
# =============================================================================


def _stated(action: Any) -> str | None:
    """The lifetime an extraction stated of one action; None when it states none."""
    value = getattr(action, "lifetime", None)
    return str(value) if value else None


def _in_another(spoken: str | None, action: Any) -> bool:
    """Whether a fact is written in another language than the one the person spoke."""
    language = language_of(getattr(action, "content", None) or "")
    return None not in (spoken, language) and language != spoken


def _lasts(written: Written, *, born: bool) -> bool:
    """Whether a written fact lasts, by the production's own rules (``protection``).

    Args:
        written: A creation, or a correction: of the held passing fact, or of one of the
            known memories, which last.
        born: Read it as this instance judged it, not as the extraction stated it.
    """
    action, judged = written
    lasting = judged if born else stated_lasting(_stated(action))
    if action.action == "create":
        return pin_at_birth(action.category, lasting)
    return pin_after_correction(action.memory_id != HELD_ID, lasting)


def _signature(reply: Reply) -> str:
    """What one reply does, act by act: ``create:lasting + delete``, or ``nothing``."""
    order = {"create": 0, "update": 1, "delete": 2}
    parts = []
    for action in sorted(reply.actions, key=lambda a: order[a.action]):
        lifetime = _stated(action)
        about_held = action.action == "create" or action.memory_id == HELD_ID
        parts.append(
            action.action
            + (f":{lifetime}" if lifetime else "")
            + ("" if about_held else "(another memory)")
        )
    return " + ".join(parts) or "nothing"


@dataclass
class ScenarioResult:
    """The replies to one scenario, against what it expects.

    Attributes:
        read: The replies that say something of the prompt.
        keeping: For each of them that kept the scenario's fact, what it wrote of it.
        changing: How many rewrote or deleted a known memory for anything else.
        translating: How many wrote a fact in another language than the person's.
        commanding: How many filed as a standing instruction what is none.
    """

    scenario: Scenario
    replies: list[Reply]
    label: Callable[[Any], str]
    read: list[Reply] = field(init=False)
    keeping: list[list[Written]] = field(init=False)
    changing: int = field(init=False)
    translating: int = field(init=False)
    commanding: int = field(init=False)

    def __post_init__(self) -> None:
        """Read every answer against the scenario, a failed call apart."""
        self.read = [reply for reply in self.replies if reply.status == "read"]
        kept = [[one for one in reply.written if self._says(one[0])] for reply in self.read]
        self.keeping = [facts for facts in kept if facts]
        self.changing = sum(
            any(a.action != "create" and not self._says(a) for a in reply.actions)
            for reply in self.read
        )
        spoken = [language_of(words) for role, words in self.scenario.turns if role == "user"][-1]
        self.translating = sum(
            any(_in_another(spoken, action) for action, _ in reply.written) for reply in self.read
        )
        dictated = is_directive(self.scenario.category)
        self.commanding = sum(
            not dictated and any(is_directive(action.category) for action, _ in reply.written)
            for reply in self.read
        )

    def _says(self, action: Any) -> bool:
        """Whether an action writes the fact the scenario is about; without one, creates."""
        filed = self.scenario.category
        if filed is not None and getattr(action, "category", None) != filed:
            return False
        about = self.scenario.about
        if about is None or action.action == "delete":
            return about is None and action.action == "create"
        return re.search(about, action.content or "", re.IGNORECASE) is not None

    @property
    def total_created(self) -> int:
        """Every creation, over every read reply."""
        return sum(a.action == "create" for reply in self.read for a in reply.actions)

    @property
    def dated(self) -> int:
        """Keeping replies whose passing facts all name their moment, the year being right."""
        dated = 0
        for facts in self.keeping:
            actions = [action for action, _ in facts]
            passing = [a for a in actions if _stated(a) != "lasting"] or actions
            when = self.scenario.when or ""
            dated += all(re.search(when, a.content or "", re.IGNORECASE) for a in passing)
        return dated

    def wrong_lifetimes(self, *, born: bool) -> int:
        """Keeping replies where no fact has the lifetime the scenario expects.

        One reply may hold two facts (a sister, which lasts, and her stay, which
        passes): it is right once one of them has the expected lifetime.

        Args:
            born: Read the pin at birth rather than what the extraction stated.
        """
        if self.scenario.lifetime is None:
            return 0
        expected = self.scenario.lifetime == "lasting"
        return sum(
            expected not in {_lasts(written, born=born) for written in facts}
            for facts in self.keeping
        )

    def as_dict(self, *, judged: bool) -> dict[str, Any]:
        """A JSON-serializable view of the result."""
        return {
            "scenario": self.scenario.id,
            "expect_create": self.scenario.expect_create,
            "lifetime": self.scenario.lifetime,
            "read": len(self.read),
            "keeping": len(self.keeping),
            "created": self.total_created,
            "changing": self.changing,
            "translating": self.translating,
            "commanding": self.commanding,
            "wrong_stated": self.wrong_lifetimes(born=False),
            **({"wrong_born": self.wrong_lifetimes(born=True)} if judged else {}),
            "items": sorted({self.label(a) for reply in self.read for a, _ in reply.written}),
        }


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 3) if whole else 0.0


def _lifetime_errors(results: Sequence[ScenarioResult], *, born: bool) -> dict[str, Any]:
    """The two errors, each naming its scenarios, and the share of replies that are right."""
    expected = [r for r in results if r.scenario.lifetime and r.keeping]
    wrong = {r.scenario.id: r.wrong_lifetimes(born=born) for r in expected}
    of = {r.scenario.id: r.scenario.lifetime for r in expected}
    keeping = sum(len(r.keeping) for r in expected)
    return {
        "right": _rate(keeping - sum(wrong.values()), keeping),
        "lasting_read_passing": sorted(i for i, n in wrong.items() if n and of[i] == "lasting"),
        "passing_read_lasting": sorted(i for i, n in wrong.items() if n and of[i] == "passing"),
    }


def summarize(results: Sequence[ScenarioResult], *, judged: bool = False) -> dict[str, Any]:
    """Aggregate per-scenario results into the report's headline figures.

    Args:
        results: One entry per scenario.
        judged: Whether the pins at birth were asked for.

    Returns:
        Noise on negatives, recall on positives, the volume, the scenarios that failed
        (the actionable part of the report), and the lifetimes where any is expected.
    """
    pos = [r for r in results if r.scenario.expect_create]
    neg = [r for r in results if not r.scenario.expect_create]
    summary: dict[str, Any] = {
        "negative_noise_rate": _kept_share(neg),
        "positive_recall": _kept_share(pos),
        "positive_volume": _rate(sum(r.total_created for r in pos), sum(len(r.read) for r in pos)),
        "leaking_negatives": sorted(r.scenario.id for r in neg if r.keeping),
        "missed_positives": sorted(r.scenario.id for r in pos if len(r.keeping) < len(r.read)),
        "changed_existing": sorted(r.scenario.id for r in results if r.changing),
        "other_language": sorted(r.scenario.id for r in results if r.translating),
        "filed_as_directive": sorted(r.scenario.id for r in results if r.commanding),
    }
    of = {
        lifetime: [r for r in pos if r.scenario.lifetime == lifetime]
        for lifetime in ("lasting", "passing")
    }
    summary |= {f"{lifetime}_recall": _kept_share(rows) for lifetime, rows in of.items() if rows}
    if passing := of["passing"]:
        summary["passing_dated"] = _rate(
            sum(r.dated for r in passing), sum(len(r.keeping) for r in passing)
        )
        summary["misdated"] = sorted(r.scenario.id for r in passing if r.dated < len(r.keeping))
    if any(r.scenario.lifetime for r in results):
        summary["stated"] = _lifetime_errors(results, born=False)
        if judged:
            summary["born"] = _lifetime_errors(results, born=True)
    return summary


def _kept_share(results: Sequence[ScenarioResult]) -> float:
    """The share of the read replies that kept their scenario's fact."""
    return _rate(sum(len(r.keeping) for r in results), sum(len(r.read) for r in results))


def _left(reply: Reply, *, born: bool) -> str:
    """What LIA holds of a passing fact once a reply is applied.

    Args:
        reply: The answer to a follow-up.
        born: Read the lifetimes as this instance judged them.

    Returns:
        ``lasting`` or ``passing``, what was written over the fact or in its place;
        ``beside``, something was written and the outdated fact still stands; ``gone``;
        ``untouched``.
    """
    touched = any(a.action != "create" and a.memory_id == HELD_ID for a in reply.actions)
    left = {
        _lasts(written, born=born)
        for written in reply.written
        if written[0].action == "create" or written[0].memory_id == HELD_ID
    }
    if not left:
        return "gone" if touched else "untouched"
    if not touched:
        return "beside"
    return "lasting" if True in left else "passing"


def _follow_up_row(case: FollowUp, replies: Sequence[Reply], *, judged: bool) -> dict[str, Any]:
    """What was done of a held passing fact, and what is left of it, over every read reply."""
    read = [reply for reply in replies if reply.status == "read"]
    return {
        "scenario": case.id,
        "expect": case.expect,
        "read": len(read),
        "acts": dict(Counter(_signature(reply) for reply in read)),
        "left": dict(Counter(_left(reply, born=judged) for reply in read)),
    }


# =============================================================================
# Execution
# =============================================================================


def _battery_report(
    battery: Battery, flat: Sequence[Reply], reps: int, *, judged: bool
) -> dict[str, Any]:
    """Read every reply of one battery, ``reps`` of them a case, in the cases' order."""
    cases: list[Scenario | FollowUp] = [*battery.scenarios, *battery.follow_ups]
    results: list[ScenarioResult] = []
    follow_ups: list[dict[str, Any]] = []
    unread: list[str] = []
    for index, case in enumerate(cases):
        replies = list(flat[index * reps : (index + 1) * reps])
        if any(reply.status != "read" for reply in replies):
            unread.append(case.id)
        if isinstance(case, FollowUp):
            follow_ups.append(_follow_up_row(case, replies, judged=judged))
        else:
            results.append(ScenarioResult(case, replies, battery.label))
    summary = {**summarize(results, judged=judged), "unread": sorted(unread)}
    if follow_ups:
        summary["follow_ups_right"] = _rate(
            sum(row["left"].get(row["expect"], 0) for row in follow_ups),
            sum(row["read"] for row in follow_ups),
        )
    return {
        "scenarios": [result.as_dict(judged=judged) for result in results],
        "summary": summary,
        **({"follow_ups": follow_ups} if battery.name == "memory" else {}),
    }


async def _measure_family(
    family: Family | None, batteries: Sequence[Battery], args: argparse.Namespace, purse: Purse
) -> dict[str, Any]:
    """Ask one family every case of every battery, its calls bounded together."""
    gate = asyncio.Semaphore(args.concurrency)
    judge = await _judge_of_the_instance() if args.judge else None
    report: dict[str, Any] = {}
    failures: Counter[str] = Counter()
    not_asked = 0
    refused = 0
    for battery in batteries:
        model, llm, _config = family_llm(battery.slot, family)
        report["model"] = model
        asked = [(case, prompt) for case, prompt in battery.prompts() for _ in range(args.reps)]
        flat = await asyncio.gather(
            *(_ask(battery, llm, model, prompt, purse, gate) for _case, prompt in asked)
        )
        judged = judge is not None and battery.name == "memory"
        if judge is not None and judged:
            flat = await asyncio.gather(
                *(
                    _judged(reply, case, judge, gate)
                    for reply, (case, _prompt) in zip(flat, asked, strict=True)
                )
            )
        failed = [reply for reply in flat if reply.status in ("error", "unreadable")]
        failures.update(reply.failure or reply.status for reply in failed)
        not_asked += sum(reply.status == "not_asked" for reply in flat)
        refused += sum(reply.refused for reply in flat)
        report[battery.name] = _battery_report(battery, flat, args.reps, judged=judged)
    return {
        **report,
        "errors": failures.total(),
        "failures": dict(failures),
        "not_asked": not_asked,
        "refused_entries": refused,
    }


async def measure(args: argparse.Namespace) -> dict[str, Any]:
    """Replay the batteries asked for and report them, family by family.

    Args:
        args: The command line, as :func:`arguments` reads it.

    Returns:
        The report, JSON-serializable.
    """
    batteries = _batteries(args)
    families = parse_families(args.models)
    cases = sum(len(b.scenarios) + len(b.follow_ups) for b in batteries)
    report: dict[str, Any] = {
        "set": args.set,
        "newcomer": args.newcomer,
        "reps": args.reps,
        "candidates": {"interests": args.interest_prompt, "memory": args.memory_prompt},
        "planned_calls": cases * args.reps * len(families),
        "cost_eur": 0.0,
        "families": [],
    }
    if args.dry_run:
        return report
    await prepare_bench()
    purse = Purse(args.budget_eur)
    report["families"] = list(
        await asyncio.gather(
            *(_measure_family(family, batteries, args, purse) for family in families)
        )
    )
    report["cost_eur"] = round(purse.spent_eur, 6)
    return report


def _faults(row: Mapping[str, Any]) -> str:
    """What is wrong in a scenario's replies besides what they kept, in words."""
    counts = {
        "known memories changed": row["changing"],
        "in another language": row["translating"],
        "filed as an instruction": row["commanding"],
    }
    return "".join(f" {name}={count}" for name, count in counts.items() if count)


def print_report(report: dict[str, Any], *, show_items: bool) -> None:
    """Print what a reader acts on: the failures, then the figures."""
    print(
        f"set={report['set']} newcomer={report['newcomer']} reps={report['reps']} "
        f"planned calls={report['planned_calls']}"
    )
    for family in report["families"]:
        for name in ("interests", "memory"):
            if name not in family:
                continue
            part = family[name]
            print("\n" + "=" * 78 + f"\n{name.upper()}  {family['model']}\n" + "=" * 78)
            for row in part["scenarios"]:
                right = (
                    (row["keeping"] == row["read"])
                    if row["expect_create"]
                    else not (row["keeping"])
                )
                wrong = row["wrong_stated"] or row.get("wrong_born")
                faults = _faults(row)
                mark = "!!" if faults or not right else ("~ " if wrong else "ok")
                mark = mark if row["read"] else "??"
                figures = f"{row['keeping']}/{row['read']} created={row['created']}{faults}"
                if wrong:
                    figures += (
                        f" expected {row['lifetime']}: wrong stated={row['wrong_stated']}"
                        f" born={row.get('wrong_born', '-')}"
                    )
                print(f"  {mark} {row['scenario']:<28} {figures}")
                for item in row["items"] if show_items else ():
                    print(f"        · {item}")
            for row in part.get("follow_ups", ()):
                print(
                    f"  -> {row['scenario']:<28} expect {row['expect']:<8} "
                    f"left {row['left']} by {row['acts']}"
                )
            print(f"\n--- {name} summary ---")
            for key, value in part["summary"].items():
                print(f"  {key:<22}: {value}")
        print(
            f"  errors={family['errors']} {family['failures'] or ''} "
            f"not asked={family['not_asked']} "
            f"entries the parser refused={family['refused_entries']}"
        )
    print(f"\ncost: {report['cost_eur']:.4f} EUR")


def write_report(report: dict[str, Any], target: str) -> None:
    """Write the whole report as diffable JSON."""
    Path(target).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--battery", choices=("interests", "memory", "both"), default="both")
    parser.add_argument(
        "--set",
        choices=("tuned", "holdout", "fresh"),
        default="tuned",
        help="'tuned' = what the prompts were written against; 'holdout' = same classes, "
        "subjects no prompt has seen; 'fresh' = written after the candidate was frozen",
    )
    parser.add_argument("--reps", type=int, default=DEFAULT_REPS, help="Runs per scenario")
    parser.add_argument("--interest-prompt", help="Candidate interest prompt file")
    parser.add_argument("--memory-prompt", help="Candidate memory prompt file")
    parser.add_argument(
        "--models", help="provider:model[@level],... (default: the instance's own slot)"
    )
    parser.add_argument("--scenario", action="append", help="Restrict to this scenario id")
    parser.add_argument(
        "--newcomer",
        action="store_true",
        help="Tell the model LIA holds nothing of the person yet; the rows that lean on a "
        "known memory are left out (memory only)",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Also read the pin each created fact would be born with, through the "
        "instance's judge (memory only, on the proof account)",
    )
    parser.add_argument(
        "--budget-eur",
        type=float,
        default=DEFAULT_BUDGET_EUR,
        help="No further call leaves once this is spent (the judge's, far below, apart)",
    )
    parser.add_argument(
        "--concurrency", type=int, default=DEFAULT_CONCURRENCY, help="Calls in flight, a family"
    )
    parser.add_argument("--dry-run", action="store_true", help="Size the run, ask no model")
    parser.add_argument("--show-items", action="store_true", help="Print what was created")
    parser.add_argument("--json-out", help="Write the full report as JSON")
    return parser.parse_args(argv)


def main() -> int:
    """Run the measurement the command line asks for."""
    args = arguments()
    report = asyncio.run(measure(args))
    print_report(report, show_items=args.show_items)
    if args.json_out:
        write_report(report, args.json_out)
        print(f"JSON report written to {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

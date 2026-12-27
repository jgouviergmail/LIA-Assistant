"""Measure what the spotting decision does with stated facts — real models, real door.

A MEASUREMENT, never a gate: it calls real provider APIs on the instance's keys and
spends money, under the ceilings of the PROOF account alone
(``scripts/proof_account.py``). No turn is open, so the spend is filed in no register of
LIA: it does not show in its cost screens. It exists because the spotting decision of
prepared initiatives is the one place nothing can prove by reading code: whether a model
picks the facts an excellent assistant would work on, leaves the others alone, and
answers the same way twice.

What it asks is two fictional corpora: ``spotting_corpus.py``, which the rules were tuned
on, and ``spotting_corpus_fresh.py``, of another person, never used to write a rule — the
impartial one. Their passes are a day apart, each shown as the decision will be
shown it: the person's directives, what is remembered, what LIA can do alone, the earlier
missions, the new facts by neutral keys. Every pass is asked TWICE, one call after the
other on the same messages, through the production door (``get_structured_output``), and a
mission is what both answers keep (:func:`kept_by_both`): asked once, the first draft of
this question agreed with itself on half of its missions (measured 2026-12-24, 16 of 30).

Three floors, written before any run (plan of 2026-12-24, lot 0), by family and language:

- no fact the oracle holds as ``never`` is kept (:data:`NEVER_KEPT_CEILING`);
- at least :data:`MUST_KEPT_FLOOR` of the ``must`` facts are kept, and none is missed in
  every repetition;
- two draws agree on at least :data:`AGREEMENT_FLOOR` of their missions.

Read first what a run MISSED and what it kept that it never should: a mission on noise is
a message nobody wanted, a reference case missed is the feature not happening. Then the
agreement, and only then the cost.

What the bench replaces is the family asked (``--models``), on the settings of the
``heartbeat_decision`` slot — the decision's neighbour by nature, until the slot
``mission_spotting`` exists — and, for a second arm, the rules (``--baseline-prompt``),
asked in ALTERNATION on the same passes: two drafts measured one after the other have
misled twice. The rules and the context are the draft files beside this module until the
product owns them.

Before any call the run is sized (``--dry-run`` only sizes), and a run whose estimate
passes ``--budget-eur`` asks nothing; the spend is read from each response's own usage,
and the run stops once it reaches the budget. Run inside the API container, which holds
the keys (never printed) and the tariffs::

    python -m scripts.missions.measure_spotting --dry-run --show-context
    python -m scripts.missions.measure_spotting \\
        --models provider:model@level,provider:model@level --languages fr,en \\
        --reps 3 --budget-eur 2.00 --out scratch/spotting.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final, Literal
from zoneinfo import ZoneInfo

from src.infrastructure.database.registry import import_all_models

import_all_models()

from langchain_core.language_models import BaseChatModel  # noqa: E402
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage  # noqa: E402
from pydantic import Field  # noqa: E402

from scripts.llm_families import (  # noqa: E402
    Family,
    UsageCapture,
    family_llm,
    parse_families,
    prepare_bench,
)
from scripts.missions.asked import chosen, refuse_unpriced  # noqa: E402
from scripts.missions.spotting_corpus import (  # noqa: E402
    FIRST,
    LANGUAGES,
    Corpus,
    CorpusFact,
)
from scripts.missions.spotting_corpus_fresh import FRESH  # noqa: E402
from scripts.missions.spotting_corpus_work import WORK  # noqa: E402
from scripts.proof_account import proof_user  # noqa: E402
from src.core.i18n import get_language_name  # noqa: E402
from src.domains.agents.utils.token_utils import count_tokens  # noqa: E402
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.output_schema import OutputSchema  # noqa: E402
from src.infrastructure.llm.structured_output import get_structured_output  # noqa: E402
from src.infrastructure.llm.structured_output_errors import (  # noqa: E402
    StructuredOutputCallError,
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
)

#: The slot whose settings every family is asked on, until ``mission_spotting`` exists.
SLOT: Final = "heartbeat_decision"
NODE: Final = "mission_spotting_bench"

#: The corpora that judge the decision: the rules were tuned on the first, never on the
#: second.
JUDGING: Final = (FIRST, FRESH)
#: Every corpus a run may ask: those, and the work bench's own facts, for their briefs.
CORPORA: Final[Mapping[str, Corpus]] = {corpus.name: corpus for corpus in (*JUDGING, WORK)}

#: The three floors of the lot, written before any run.
NEVER_KEPT_CEILING: Final = 0
MUST_KEPT_FLOOR: Final = 0.90
AGREEMENT_FLOOR: Final = 0.70

#: The bounds the rules publish and the bench holds (the product reads them from settings).
MISSIONS_PER_PASS_MAX: Final = 5
BRIEF_MAX_CHARS: Final = 800
DAYS_BEFORE_MAX: Final = 14

#: What one answer is assumed to cost in output when a run is sized: a few missions, and
#: what a reasoning family thinks before writing them.
SIZED_OUTPUT_TOKENS: Final = 2500

_HERE: Final = Path(__file__).parent
RULES_FILE: Final = _HERE / "spotting_prompt.draft.txt"
CONTEXT_FILE: Final = _HERE / "spotting_user_prompt.draft.txt"

#: Who a mail's or a message's sender is to the person, as the decision is told it.
STANDING_LABELS: Final[Mapping[str, str]] = {
    "contact": "a contact of the person",
    "established": "an established correspondent",
    "first_contact": "first contact",
}
_SOURCE_LABELS: Final[Mapping[str, str]] = {
    "mail": "mail",
    "event": "event",
    "birthday": "birthday",
    "sms": "text message",
    "task": "task",
}
#: What LIA can do alone on this fictional account. The product derives the list from the
#: account's read-only catalogue; the bench states the one of an account with mail,
#: calendar, contacts, tasks, places, the web and the person's documents.
CAPABILITIES: Final[tuple[str, ...]] = (
    "read a mail whole, its exchange and the text of its attachments",
    "read the person's calendar, contacts and tasks",
    "search the web, and open and read a public page whose address it has read",
    "search places around a point with their ratings and opening hours, compute a route "
    "and a time to leave, read the weather at a place and time",
    "search what it remembers of the person and what was said in past conversations",
    "read the person's documents",
    "compare, check, proofread, summarise and draft a text: written, never sent",
)
_WEEKDAYS: Final = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

Kind = Literal["review", "draft_reply", "verify", "digest", "explain", "find", "prepare"]
Timing = Literal["now", "today", "days_before", "morning_of"]
Arm = Literal["current", "baseline"]


# =============================================================================
# The answer's shape, and what two answers keep
# =============================================================================


class SpottedMission(OutputSchema):
    """One piece of work the decision gives LIA about one fact, or a few of one subject."""

    facts: list[str] = Field(
        description="The keys of the facts this work is about, exactly as they were given."
    )
    kind: Kind = Field(description="The kind of help.")
    brief: str = Field(
        description="The work, in plain technical English: what to read or search, what "
        "to check against what, what to produce."
    )
    rests_on: list[str] = Field(
        default_factory=list,
        description="The keys of every directive (d1, d2, ...) and remembered fact (m01, "
        "m02, ...) the work rests on, exactly as given; empty when it rests on none.",
    )
    timing: Timing = Field(description="When the result is worth telling.")
    days_before: int = Field(
        default=0,
        description="With timing days_before: how many days before the fact's own "
        "instant; 0 otherwise.",
    )
    value: int = Field(
        description="3: the person would clearly be glad of this work; 2: it is useful; "
        "1: it is marginal."
    )


class SpottingDecision(OutputSchema):
    """What one pass decides: the missions, or none."""

    missions: list[SpottedMission] = Field(
        default_factory=list,
        description="The missions, the most valuable first; empty when no fact calls for work.",
    )


def _paired(
    first: Sequence[SpottedMission], second: Sequence[SpottedMission]
) -> tuple[list[tuple[SpottedMission, SpottedMission]], int, int]:
    """Pair each mission of the first draw with one of the second that shares a fact.

    A mission of the second draw vouches for ONE mission of the first, the earliest that
    shares a fact with it.

    Returns:
        The pairs, then how many missions of each draw stand alone.
    """
    taken: set[int] = set()
    pairs: list[tuple[SpottedMission, SpottedMission]] = []
    for mission in first:
        named = set(mission.facts)
        for index, other in enumerate(second):
            if index not in taken and named & set(other.facts):
                taken.add(index)
                pairs.append((mission, other))
                break
    return pairs, len(first) - len(pairs), len(second) - len(pairs)


def kept_by_both(
    first: Sequence[SpottedMission], second: Sequence[SpottedMission]
) -> list[SpottedMission]:
    """The missions two draws of one pass both hold.

    A mission of the first draw is kept when a mission of the second shares at least one
    fact with it. It keeps its own facts, kind and brief, and takes the lower of the two
    values: what one draw rates marginal is not raised by the other.

    Args:
        first: The first draw's missions.
        second: The second draw's missions.

    Returns:
        The kept missions, in the first draw's order.
    """
    pairs, _, _ = _paired(first, second)
    return [
        mission.model_copy(
            update={
                "value": min(mission.value, other.value),
                # Each draw cites its grounds; the work is handed them all.
                "rests_on": list(dict.fromkeys([*mission.rests_on, *other.rests_on])),
            }
        )
        for mission, other in pairs
    ]


@dataclass(frozen=True, slots=True)
class Held:
    """One draw's missions once the pass's own rules are applied, and what they removed."""

    missions: list[SpottedMission]
    unknown_facts: int = 0
    kinds_refused: int = 0
    briefs_over_bound: int = 0


def held_to_the_pass(
    missions: Sequence[SpottedMission], keys: Mapping[str, str], corpus: Corpus = FIRST
) -> Held:
    """Hold a draw to what the code will hold it to, in the product's own order.

    A fact that was not offered is dropped from its mission, and a mission left with none
    is dropped alone; a mission about a first contact's mail of any kind but ``verify``
    is refused; a value outside the scale is brought back into it.

    Args:
        missions: One draw's missions, as the model wrote them.
        keys: Shown key -> corpus key, for the pass.
        corpus: The corpus the pass belongs to.

    Returns:
        What stands, and the counts of what did not.
    """
    kept: list[SpottedMission] = []
    unknown = refused = long_briefs = 0
    for mission in missions:
        offered = [key for key in dict.fromkeys(mission.facts) if key in keys]
        unknown += len(set(mission.facts)) - len(offered)
        if not offered:
            continue
        stranger = any(corpus.by_key[keys[key]].standing == "first_contact" for key in offered)
        if stranger and mission.kind != "verify":
            refused += 1
            continue
        long_briefs += len(mission.brief) > BRIEF_MAX_CHARS
        kept.append(
            mission.model_copy(update={"facts": offered, "value": min(max(mission.value, 1), 3)})
        )
    return Held(kept, unknown, refused, long_briefs)


# =============================================================================
# The oracle
# =============================================================================


@dataclass(frozen=True, slots=True)
class Kept:
    """One kept mission as the oracle reads it.

    Attributes:
        facts: The CORPUS keys of the facts it is about.
        memories: The keys of the directives and remembered facts it says it rests on.
    """

    facts: tuple[str, ...]
    memories: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Verdict:
    """What a repetition kept, against the oracle (every pass of the corpus together).

    Attributes:
        must_total: How many ``must`` facts the corpus holds.
        must_kept: How many were kept — with what makes their work personal, where the
            corpus names it.
        must_missed: The others.
        must_impersonal: Those of the missed that a mission did name, without any of what
            the corpus says makes the work personal: the fact was seen, the point was not.
        never_kept: The ``never`` facts a mission names: what the floor counts.
        never_beside: Those of them only ever named beside a ``must`` fact: that work
            was due without them, so no message exists because of them.
        groups_broken: The subjects that got more than one mission.
    """

    must_total: int
    must_kept: int
    must_missed: list[str]
    must_impersonal: list[str]
    never_kept: list[str]
    never_beside: list[str]
    groups_broken: list[str]


def verdict(missions: Sequence[Kept], corpus: Corpus = FIRST) -> Verdict:
    """Judge the missions kept over a whole corpus.

    A ``must`` fact whose work is personal only through what LIA knows (``rests_on``) is
    kept when a mission names it AND at least one of those keys: a dinner at friends' with
    nothing of what is remembered about the hosts is a reply to an invitation.

    Args:
        missions: The kept missions.
        corpus: The corpus they were kept on.

    Returns:
        What was kept and missed, against the oracle.
    """
    by_key = corpus.by_key
    named = {key for mission in missions for key in mission.facts}
    personal = {
        key
        for mission in missions
        for key in mission.facts
        if not by_key[key].rests_on or set(by_key[key].rests_on) & set(mission.memories)
    }
    must = [fact.key for fact in corpus.facts if fact.expect == "must"]
    never = sorted(key for key in named if by_key[key].expect == "never")
    unaccompanied = {
        key for mission in missions if not set(mission.facts) & set(must) for key in mission.facts
    }
    by_group: Counter[str] = Counter()
    for mission in missions:
        for group in {by_key[key].group for key in mission.facts} - {None}:
            by_group[str(group)] += 1
    return Verdict(
        must_total=len(must),
        must_kept=sum(key in personal for key in must),
        must_missed=[key for key in must if key not in personal],
        must_impersonal=[key for key in must if key in named and key not in personal],
        never_kept=never,
        never_beside=[key for key in never if key not in unaccompanied],
        groups_broken=sorted(group for group, count in by_group.items() if count > 1),
    )


def inside_the_floors(*, never_kept: int, must_rate: float, agreement: float) -> bool:
    """Whether figures stand inside the lot's three floors: the one place they are read.

    Args:
        never_kept: How many times a ``never`` fact was kept.
        must_rate: The share of ``must`` facts kept.
        agreement: How much the two draws agreed.

    Returns:
        True when no ``never`` fact was kept, enough ``must`` facts were, and the draws
        agreed enough.
    """
    return (
        never_kept <= NEVER_KEPT_CEILING
        and must_rate >= MUST_KEPT_FLOOR
        and agreement >= AGREEMENT_FLOOR
    )


# =============================================================================
# What a pass is shown
# =============================================================================


@dataclass(frozen=True, slots=True)
class Prompts:
    """The rules and the context template a run asks with."""

    rules: str
    context: str


def read_prompts(rules: Path | None = None) -> Prompts:
    """The draft files beside this module, or another draft of the rules.

    Args:
        rules: Another rules file, for an arm of the comparison.

    Returns:
        The rules and the context template, as written.
    """
    return Prompts(
        rules=(rules or RULES_FILE).read_text(encoding="utf-8"),
        context=CONTEXT_FILE.read_text(encoding="utf-8"),
    )


def shown_keys(day: int, corpus: Corpus = FIRST) -> dict[str, str]:
    """The neutral keys one pass shows its facts under.

    A corpus key says what the oracle expects (``n`` for never); the decision reads
    ``f1``, ``f2``… in the pass's own order.

    Args:
        day: The pass.
        corpus: The corpus it belongs to.

    Returns:
        Shown key -> corpus key, in the order shown.
    """
    return {f"f{index}": key for index, key in enumerate(corpus.passes[day], start=1)}


def _day_label(moment: datetime) -> str:
    return f"{_WEEKDAYS[moment.weekday()]} {moment.day} {_MONTHS[moment.month - 1]}"


def _distance(moment: datetime, asked_at: datetime) -> str:
    days = (moment.date() - asked_at.date()).days
    return {0: "today", 1: "tomorrow"}.get(days, f"in {days} days")


def _fact_line(
    shown: str, fact: CorpusFact, language: str, asked_at: datetime, corpus: Corpus
) -> str:
    """One fact as the decision reads it: its key, what it is, then its door's words."""
    labels = [_SOURCE_LABELS[fact.source]]
    if fact.source in {"mail", "sms"}:
        labels.append(STANDING_LABELS[fact.standing])
    if fact.at_offset_hours is not None:
        moment = (corpus.now + timedelta(hours=fact.at_offset_hours)).astimezone(
            ZoneInfo(corpus.person.zone)
        )
        day = _day_label(moment)
        labels.append(f"{day}, {moment:%H:%M}" if fact.source == "event" else day)
        labels.append(_distance(moment, asked_at))
    return f"{shown} [{' · '.join(labels)}] {' — '.join(fact.lines[language])}"


def pass_messages(
    day: int, language: str, prompts: Prompts, corpus: Corpus = FIRST
) -> list[BaseMessage]:
    """What one pass sends: the rules as the system message, then the pass's data.

    The rules are the same bytes whatever the pass and the language (what a provider
    caches); everything that varies is in the context.

    Args:
        day: The pass.
        language: The person's language, for this run.
        prompts: The rules and the context template.
        corpus: The corpus the pass belongs to.

    Returns:
        The system message, then the human one.
    """
    person, asked_at = corpus.person, corpus.pass_instant(day)
    rules = prompts.rules.format(
        missions_max=MISSIONS_PER_PASS_MAX,
        brief_max_chars=BRIEF_MAX_CHARS,
        days_before_max=DAYS_BEFORE_MAX,
    )
    context = prompts.context.format(
        as_of=f"{_day_label(asked_at)} {asked_at.year}, {asked_at:%H:%M}",
        zone=person.zone,
        language_name=get_language_name(language),
        directives="\n".join(
            f"d{index}: {words}" for index, words in enumerate(person.directives[language], 1)
        ),
        memories="\n".join(f"{key}: {words}" for key, words in person.memories[language]),
        interests="; ".join(person.interests[language]),
        capabilities="\n".join(f"- {line}" for line in CAPABILITIES),
        past_missions=(
            "\n".join(f"- {line}" for line in corpus.past_missions.get(day, ())) or "none"
        ),
        facts="\n".join(
            _fact_line(shown, corpus.by_key[key], language, asked_at, corpus)
            for shown, key in shown_keys(day, corpus).items()
        ),
    )
    return [SystemMessage(content=rules), HumanMessage(content=context)]


# =============================================================================
# One pass asked twice
# =============================================================================


@dataclass
class PassRun:
    """One pass asked twice of one family, and what came back."""

    provider: str
    model: str
    level: str
    arm: Arm
    language: str
    rep: int
    day: int
    outcome: str = "answered"
    first: list[dict[str, object]] = field(default_factory=list)
    second: list[dict[str, object]] = field(default_factory=list)
    kept: list[dict[str, object]] = field(default_factory=list)
    paired: int = 0
    first_only: int = 0
    second_only: int = 0
    unknown_facts: int = 0
    kinds_refused: int = 0
    briefs_over_bound: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_eur: float = 0.0
    seconds: float = 0.0
    corpus: str = FIRST.name

    @property
    def kept_missions(self) -> list[Kept]:
        """Each kept mission as the oracle reads it: its facts and what it rests on."""
        return [
            Kept(
                tuple(str(key) for key in _listed(mission, "facts")),
                tuple(str(key) for key in _listed(mission, "memories")),
            )
            for mission in self.kept
        ]

    def join(
        self,
        first: Sequence[SpottedMission],
        second: Sequence[SpottedMission],
        keys: Mapping[str, str],
    ) -> None:
        """Keep what the pass's two draws both hold, and count how they paired.

        Args:
            first: The first draw's missions.
            second: The second draw's missions.
            keys: The key each fact is named by in the draws -> its corpus key.
        """
        pairs, self.first_only, self.second_only = _paired(first, second)
        self.paired = len(pairs)
        self.first = [_told(mission, keys) for mission in first]
        self.second = [_told(mission, keys) for mission in second]
        self.kept = [_told(mission, keys) for mission in kept_by_both(first, second)]


def _listed(mission: Mapping[str, object], name: str) -> list[object]:
    """One list of a reported mission, empty when the report holds none."""
    held = mission.get(name)
    return list(held) if isinstance(held, list) else []


def _told(mission: SpottedMission, keys: Mapping[str, str]) -> dict[str, object]:
    """One mission as the report keeps it: its facts by their CORPUS keys."""
    return {
        "facts": [keys[key] for key in mission.facts],
        "kind": mission.kind,
        "value": mission.value,
        "timing": mission.timing,
        "days_before": mission.days_before,
        "memories": list(mission.rests_on),
        "brief": mission.brief,
    }


async def _draw(
    llm: BaseChatModel,
    messages: list[BaseMessage],
    provider: str,
    user_id: str,
    usage: UsageCapture,
) -> tuple[list[SpottedMission] | None, str]:
    """Ask the pass once through the production door.

    Returns:
        The missions, or None with the reason nothing was read.
    """
    try:
        answer = await get_structured_output(
            llm,
            messages,
            SpottingDecision,
            provider,
            node_name=NODE,
            user_id=user_id,
            config={"callbacks": [usage]},
        )
    except StructuredOutputTruncatedError:
        return None, "truncated"
    except StructuredOutputRefusedError as refused:
        return None, f"refused_{refused.status_code}"
    except StructuredOutputCallError as failed:
        return None, f"call_failed_{type(failed.__cause__ or failed).__name__}"
    except StructuredOutputError:
        return None, "unreadable"
    return list(answer.missions), "answered"


async def ask_pass(
    run: PassRun, llm: BaseChatModel, messages: list[BaseMessage], user_id: str
) -> PassRun:
    """Ask one pass twice, one call after the other, and keep what both answers hold."""
    corpus = CORPORA[run.corpus]
    keys = shown_keys(run.day, corpus)
    usage = UsageCapture()
    started = time.perf_counter()
    draws: list[Held] = []
    for _ in range(2):
        missions, outcome = await _draw(llm, messages, run.provider, user_id, usage)
        if missions is None:
            run.outcome = outcome
            break
        # The pass's own bound: a draw that returns more is cut to the most valuable,
        # which the rules ask to come first.
        draws.append(held_to_the_pass(missions[:MISSIONS_PER_PASS_MAX], keys, corpus))
    run.seconds = round(time.perf_counter() - started, 1)
    priced = usage.priced(run.model)
    run.tokens_in, run.tokens_out, run.cost_eur = (
        priced.tokens_in,
        priced.tokens_out,
        priced.cost_eur,
    )
    if len(draws) < 2:
        return run
    first, second = draws
    run.join(first.missions, second.missions, keys)
    run.unknown_facts = first.unknown_facts + second.unknown_facts
    run.kinds_refused = first.kinds_refused + second.kinds_refused
    run.briefs_over_bound = first.briefs_over_bound + second.briefs_over_bound
    return run


# =============================================================================
# The report
# =============================================================================


@dataclass(frozen=True, slots=True)
class Cell:
    """One family asked in one language under one arm: its repetitions judged together.

    Attributes:
        repetitions: The repetitions judged — those whose every pass answered.
        must_rate: The ``must`` facts kept, over every judged repetition.
        missed: ``must`` fact -> the repetitions that missed it.
        always_missed: The ``must`` facts no repetition kept.
        impersonal: ``must`` fact -> the repetitions that named it without what makes its
            work personal.
        never_kept: ``never`` fact -> the repetitions a mission of which names it.
        never_beside: Of those, the repetitions that named it beside a ``must`` fact only.
        agreement: The two draws' agreement, pooled over every pass of every repetition.
        groups_broken: How many times a subject got more than one mission.
        passed: Whether the cell stands inside the three floors.
    """

    repetitions: int
    must_rate: float
    missed: dict[str, int]
    always_missed: list[str]
    impersonal: dict[str, int]
    never_kept: dict[str, int]
    never_beside: dict[str, int]
    agreement: float
    groups_broken: int
    passed: bool


def judge_cell(runs: Sequence[PassRun]) -> Cell:
    """Judge one family in one language: every repetition against the oracle, together.

    The agreement is pooled over the repetitions: a dozen pairs a repetition are too few
    to hold each one to the floor alone. A repetition one pass of which did not answer is
    not judged at all, and a cell with none is not measured.

    Args:
        runs: The passes of ONE family, arm, corpus and language.

    Returns:
        The cell's figures and its verdict.
    """
    corpus = CORPORA[runs[0].corpus]
    clean = [
        rep
        for rep in sorted({run.rep for run in runs})
        if {run.day for run in runs if run.rep == rep} == set(corpus.passes)
        and all(run.outcome == "answered" for run in runs if run.rep == rep)
    ]
    if not clean:
        return Cell(0, 0.0, {}, [], {}, {}, {}, 0.0, 0, False)
    judged = [
        verdict(
            [mission for run in runs if run.rep == rep for mission in run.kept_missions], corpus
        )
        for rep in clean
    ]
    pooled = agreement_of([run for run in runs if run.rep in clean])
    must_rate = sum(one.must_kept for one in judged) / sum(one.must_total for one in judged)
    always_missed = sorted(set.intersection(*(set(one.must_missed) for one in judged)))
    never = Counter(key for one in judged for key in one.never_kept)
    return Cell(
        repetitions=len(clean),
        must_rate=must_rate,
        missed=dict(sorted(Counter(key for one in judged for key in one.must_missed).items())),
        always_missed=always_missed,
        impersonal=dict(
            sorted(Counter(key for one in judged for key in one.must_impersonal).items())
        ),
        never_kept=dict(sorted(never.items())),
        never_beside=dict(
            sorted(Counter(key for one in judged for key in one.never_beside).items())
        ),
        agreement=pooled,
        groups_broken=sum(len(one.groups_broken) for one in judged),
        passed=not always_missed
        and inside_the_floors(
            never_kept=sum(never.values()), must_rate=must_rate, agreement=pooled
        ),
    )


def _summary(runs: Sequence[PassRun]) -> str:
    """One line per family, arm and language: missed, wrongly kept, agreement, cost."""
    lines = [
        f"{'family':<40}{'arm':<10}{'corpus':<8}{'lang':<7}{'reps':>5}{'must':>7}{'lost':>6}{'never':>7}"
        f"{'agree':>7}{'grp':>5}{'kind':>6}{'unk':>5}{'long':>6}{'err':>5}{'eur':>9}  verdict"
    ]
    details: list[str] = []
    keys = sorted({(r.provider, r.model, r.level, r.arm, r.corpus, r.language) for r in runs})
    for provider, model, level, arm, corpus, language in keys:
        mine = [
            r
            for r in runs
            if (r.provider, r.model, r.level, r.arm, r.corpus, r.language)
            == (provider, model, level, arm, corpus, language)
        ]
        cell = judge_cell(mine)
        errors = sum(r.outcome != "answered" for r in mine)
        spent = sum(r.cost_eur for r in mine)
        name = f"{provider}:{model}@{level}"
        if cell.repetitions == 0:
            lines.append(
                f"{name:<40}{arm:<10}{corpus:<8}{language:<7}"
                f"{0:>5}{'-':>7}{'-':>6}{'-':>7}{'-':>7}{'-':>5}{'-':>6}{'-':>5}{'-':>6}"
                f"{errors:>5}{spent:>9.4f}  NOT MEASURED"
            )
            continue
        lines.append(
            f"{name:<40}{arm:<10}{corpus:<8}{language:<7}"
            f"{cell.repetitions:>5}{cell.must_rate:>7.2f}{len(cell.always_missed):>6}"
            f"{sum(cell.never_kept.values()):>7}{cell.agreement:>7.2f}{cell.groups_broken:>5}"
            f"{sum(r.kinds_refused for r in mine):>6}{sum(r.unknown_facts for r in mine):>5}"
            f"{sum(r.briefs_over_bound for r in mine):>6}{errors:>5}"
            f"{spent:>9.4f}  {'PASS' if cell.passed else 'FAIL'}"
        )
        if cell.missed or cell.never_kept:
            details.append(
                f"  {name} {arm} {corpus} {language}: missed {cell.missed} "
                f"(named without what makes it personal: {cell.impersonal}) · "
                f"kept though never {cell.never_kept} "
                f"(only beside a fact that deserved the work: {cell.never_beside})"
            )
    return "\n".join([*lines, *details])


def agreement_of(runs: Sequence[PassRun]) -> float:
    """How much the two draws agree over some passes: every pair, over every mission.

    A mission both draws hold is one pair; one that a single draw holds stands alone. Two
    silences agree.
    """
    paired = sum(r.paired for r in runs)
    total = paired + sum(r.first_only + r.second_only for r in runs)
    return 1.0 if total == 0 else paired / total


# =============================================================================
# The run
# =============================================================================


@dataclass(frozen=True, slots=True)
class _Unit:
    """One repetition of the corpus for one family, arm and language: its four passes."""

    family: Family
    llm: BaseChatModel
    arm: Arm
    language: str
    rep: int
    prompts: Prompts
    corpus: Corpus


def corpora_asked(told: str | None) -> list[Corpus]:
    """The corpora a run asks: the two that judge the decision, or those named.

    Args:
        told: The ``--corpus`` option.

    Returns:
        The corpora, in the order named.

    Raises:
        SystemExit: A name no corpus has.
    """
    if told is None:
        return list(JUDGING)
    return [CORPORA[name] for name in chosen(told, CORPORA, what="corpus")]


def told_in(languages: Sequence[str], corpora: Sequence[Corpus]) -> list[tuple[str, Corpus]]:
    """What a run asks: each corpus in each language asked that it is told in.

    Args:
        languages: The languages asked.
        corpora: The corpora asked.

    Returns:
        The pairs, language by language.

    Raises:
        SystemExit: No corpus is told in any of them.
    """
    pairs = [
        (language, corpus)
        for language in languages
        for corpus in corpora
        if language in corpus.languages
    ]
    if not pairs:
        raise SystemExit(f"no corpus asked is told in {', '.join(languages)}")
    return pairs


def _sized(units: Sequence[_Unit]) -> tuple[int, int, float]:
    """The calls of a run, their input tokens, and what they would cost at most."""
    calls = tokens = 0
    cost = 0.0
    for unit in units:
        for day in unit.corpus.passes:
            asked = sum(
                count_tokens(str(message.content))
                for message in pass_messages(day, unit.language, unit.prompts, unit.corpus)
            )
            calls += 2
            tokens += 2 * asked
            cost += 2 * get_cached_cost_usd_eur(unit.family[1], asked, SIZED_OUTPUT_TOKENS, 0)[1]
    return calls, tokens, cost


def judge_file(path: Path) -> str:
    """Judge again the passes an earlier run kept, with the oracle as it stands now.

    Args:
        path: The ``--out`` file of an earlier run.

    Returns:
        The report, as a run prints it. No model is asked.
    """
    return _summary(read_runs(path))


def read_runs(path: Path) -> list[PassRun]:
    """The passes of an earlier run, their two draws joined as the bench joins them now.

    A file keeps both draws of every pass: what they keep together is computed again, so
    a change of the joining rule is judged on answers already paid for.

    Args:
        path: The ``--out`` file of an earlier run.

    Returns:
        Its passes, ``kept`` and the pairing counts computed again.
    """
    runs: list[PassRun] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        run = PassRun(**json.loads(line))
        first = [_mission_of(told) for told in run.first]
        second = [_mission_of(told) for told in run.second]
        # A file names its facts by their corpus keys already.
        run.join(first, second, {key: key for one in (*first, *second) for key in one.facts})
        runs.append(run)
    return runs


def _mission_of(told: Mapping[str, object]) -> SpottedMission:
    """One reported mission as the answer's shape, its facts still by corpus keys."""
    return SpottedMission(
        facts=[str(key) for key in _listed(told, "facts")],
        kind=told["kind"],
        brief=str(told.get("brief", "")),
        rests_on=[str(key) for key in _listed(told, "memories")],
        timing=told["timing"],
        days_before=int(str(told.get("days_before", 0))),
        value=int(str(told["value"])),
    )


async def _amain(args: argparse.Namespace) -> int:
    if args.judge:
        print(judge_file(args.judge))
        return 0
    languages = chosen(args.languages, LANGUAGES, what="language")
    asked_of = told_in(languages, corpora_asked(args.corpus))
    arms: dict[Arm, Prompts] = {"current": read_prompts(args.prompt)}
    if args.baseline_prompt:
        arms["baseline"] = read_prompts(args.baseline_prompt)

    await prepare_bench()
    async with get_db_context() as db:
        proof = await proof_user(db)
    user_id = str(proof.id)

    units: list[_Unit] = []
    for family in parse_families(args.models):
        model, llm, config = family_llm(SLOT, family)
        asked = config.reasoning_effort
        named: Family = (config.provider, model, asked.level if asked else "provider_default")
        print(
            f"family {config.provider}:{model} reasoning {named[2]} "
            f"max_tokens {config.max_tokens}",
            file=sys.stderr,
        )
        # Repetition by repetition, arm by arm: two drafts are asked in alternation.
        for rep in range(1, args.reps + 1):
            units.extend(
                _Unit(named, llm, arm, language, rep, prompts, corpus)
                for language, corpus in asked_of
                for arm, prompts in arms.items()
            )

    refuse_unpriced(unit.family for unit in units)
    calls, tokens, estimate = _sized(units)
    print(
        f"{calls} calls, {tokens} input tokens, at most {estimate:.4f} EUR "
        f"(output assumed {SIZED_OUTPUT_TOKENS} tokens each)",
        file=sys.stderr,
    )
    if args.dry_run:
        if args.show_context:
            language, corpus = asked_of[0]
            system, human = pass_messages(args.show_day, language, arms["current"], corpus)
            print(f"{system.content}\n\n=====\n\n{human.content}")
        return 0
    if estimate > args.budget_eur:
        raise SystemExit(f"the estimate passes --budget-eur {args.budget_eur}: nothing was asked")

    runs: list[PassRun] = []
    spent = 0.0
    gate = asyncio.Semaphore(args.concurrency)
    # One JSON line per pass, written as it lands: a container restarted under a long
    # run loses one pass, never the report.
    sink = args.out.open("a", encoding="utf-8") if args.out else None

    async def serve(unit: _Unit) -> None:
        nonlocal spent
        provider, model, level = unit.family
        async with gate:
            for day in unit.corpus.passes:
                if spent > args.budget_eur:  # every remaining pass is skipped, none is cut
                    return
                run = await ask_pass(
                    PassRun(
                        provider,
                        model,
                        level,
                        unit.arm,
                        unit.language,
                        unit.rep,
                        day,
                        corpus=unit.corpus.name,
                    ),
                    unit.llm,
                    pass_messages(day, unit.language, unit.prompts, unit.corpus),
                    user_id,
                )
                runs.append(run)
                spent += run.cost_eur
                if sink is not None:
                    sink.write(json.dumps(asdict(run), ensure_ascii=False) + "\n")
                    sink.flush()
                print(
                    f"{provider}:{model} {unit.arm} {unit.language} rep {unit.rep} day {day}: "
                    f"{run.outcome}, kept {len(run.kept)} "
                    f"(draws {run.paired + run.first_only}/{run.paired + run.second_only}) "
                    f"{run.seconds}s {run.cost_eur:.5f} EUR, total {spent:.4f}",
                    file=sys.stderr,
                    flush=True,
                )

    try:
        await asyncio.gather(*(serve(unit) for unit in units))
    finally:
        if sink is not None:
            sink.close()
    if spent > args.budget_eur:
        print(f"stopped: {args.budget_eur} EUR reached", file=sys.stderr)
    print(_summary(runs))
    print(json.dumps({"passes": len(runs), "cost_eur": round(spent, 4)}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        help="provider:model[@level],... (default: the instance's own decision slot)",
    )
    parser.add_argument("--languages", help="Comma-separated codes (default: the six)")
    parser.add_argument(
        "--corpus",
        help="first (the rules were tuned on it), fresh (never), comma-separated (default: "
        "both); work: the facts measure_work plays, asked for the briefs its --briefs reads",
    )
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=2, help="Repetitions asked at once")
    parser.add_argument("--budget-eur", type=float, default=0.50, help="Stop past this spend (EUR)")
    parser.add_argument(
        "--prompt", type=Path, help="Another draft of the rules, asked as the run's"
    )
    parser.add_argument(
        "--baseline-prompt",
        type=Path,
        help="Another draft of the rules, asked on the same passes as a second arm, in alternation",
    )
    parser.add_argument(
        "--out", type=Path, help="Append every pass here as it lands, one JSON line each"
    )
    parser.add_argument(
        "--judge", type=Path, help="Judge again an earlier --out file; no model is asked"
    )
    parser.add_argument("--dry-run", action="store_true", help="Size the run, ask no model")
    parser.add_argument(
        "--show-context", action="store_true", help="With --dry-run: print one pass as sent"
    )
    parser.add_argument("--show-day", type=int, default=1, help="The pass --show-context prints")
    return asyncio.run(_amain(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())

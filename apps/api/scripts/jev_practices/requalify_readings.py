"""How each JEV usage reads a kept answer: through its consumer's own reader.

One reading per usage, each a pure function of a row ``run.py`` kept and of the
thresholds to judge it at. The row is handed back to the product as the runtime would
hand it (``attempt_of``: a ``DecisionAttempt`` whose answers are parsed as the transport
parses them, a Choice's confidence bounded by its concentration), and the verdict is the
one the consumer's own function gives — never a rule rewritten for the report. It is
then counted against what the corpus says: a decision applied wrongly, applied rightly,
or a chance to decide left open. Nothing here restates a threshold: a level that is not
overridden is the declared default.

One usage has no reader to call: a story already told applies nothing (it observes), so
its reading is the gate's own two functions, the ones its observer files an answer with.

Read by ``requalify.py``; the benches list which experiment holds each usage's rows.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache, lru_cache
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError

from src.core.constants import RAG_SPACES_RETRIEVAL_LIMIT_DEFAULT
from src.domains.llm_config.jev_gates import JEV_GATES, gate_passes, leans_present
from src.domains.llm_config.jev_registry import JevUsage
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import (
    ChoiceAnswer,
    NoulAnswer,
    ScoreAnswer,
    choice_confidence,
)

if TYPE_CHECKING:
    from src.domains.agents.services.memory_selection import SelectionReading
    from src.domains.rag_spaces.jev_rerank import RerankReading, RerankRequest

Row = Mapping[str, Any]
#: Usage value -> gate key -> the level to judge at (the declared default when absent).
Thresholds = Mapping[str, Mapping[str, Decimal]]
#: The corpora the memory selection's level was set and verified on (lot Q, 2026-12-22),
#: in the order they were asked.
SELECTION_SPLITS = ("calibration", "holdout", "fresh")
#: The properties the engine choice judges: one declared gate a question, in its order.
PROPERTIES = tuple(declared.key for declared in JEV_GATES[JevUsage.EXECUTION_MODE])


@dataclass
class Tally:
    """What a set of answers concludes: wrong and right decisions, and the chances to decide."""

    wrong: int = 0
    right: int = 0
    open: int = 0

    def add(self, other: Tally) -> None:
        """Count another tally into this one."""
        self.wrong += other.wrong
        self.right += other.right
        self.open += other.open

    @property
    def coverage(self) -> float | None:
        """The share of the chances to decide that a right decision took."""
        return self.right / self.open if self.open else None


#: One row read at given thresholds, as ``decision name -> tally``.
Reading = Callable[[Row, Thresholds], dict[str, Tally]]


def of(thresholds: Thresholds, usage: JevUsage) -> Mapping[str, Decimal]:
    """The levels overridden for one usage; its other gates keep their defaults."""
    return thresholds.get(usage.value, {})


def one(taken: bool, right: bool, opportunity: bool, name: str = "decision") -> dict[str, Tally]:
    """A single decision's tally: taken wrongly, taken rightly, or a chance left open."""
    return {name: Tally(int(taken and not right), int(taken and right), int(opportunity))}


# --------------------------------------------------------------------------- answers
def choice_of(row: Row, key: str) -> ChoiceAnswer | None:
    """A Choice as the transport hands it to a consumer, or None when it would refuse it.

    The confidence is the provider's bounded by the recomputed concentration
    (``typesafe_client._parse_answer``); an answer whose mass or winner the transport
    refuses fails the whole operation, so it concludes nothing here either.
    """
    raw = (row.get("answers") or {}).get(key)
    try:
        answer = ChoiceAnswer.model_validate(raw)
    except ValidationError:
        return None
    confidence = choice_confidence(answer)
    if confidence is None:
        return None
    if answer.probabilities[answer.choice] != max(answer.probabilities.values()):
        return None
    return answer.model_copy(update={"confidence": confidence})


def noul_of(row: Row, key: str) -> float | None:
    """A Noul's probability, or None when the transport would refuse the answer."""
    raw = (row.get("answers") or {}).get(key)
    try:
        return NoulAnswer.model_validate(raw).noul
    except ValidationError:
        return None


def score_of(row: Row, key: str) -> ScoreAnswer | None:
    """A Score answer, or None when the transport would refuse it (the legend is echoed)."""
    raw = (row.get("answers") or {}).get(key)
    if not isinstance(raw, dict):
        return None
    try:
        return ScoreAnswer.model_validate({k: v for k, v in raw.items() if k != "legend"})
    except ValidationError:
        return None


def attempt_of(row: Row, levels: Mapping[str, Decimal]) -> DecisionAttempt | None:
    """A kept row as the runtime hands it to a consumer, or None when it would not.

    Every answer is parsed as the transport parses it. One answer it would refuse fails
    the whole operation there, so it concludes nothing here either.

    Args:
        row: A row ``run.py`` kept.
        levels: The levels to judge it at, for its usage (the declared defaults where
            a gate is absent).

    Returns:
        The successful attempt a consumer would receive, or None.
    """
    answers: dict[str, ChoiceAnswer] = {}
    nouls: dict[str, NoulAnswer] = {}
    scores: dict[str, ScoreAnswer] = {}
    for key, raw in (row.get("answers") or {}).items():
        kind = raw.get("type") if isinstance(raw, dict) else None
        if kind == "choice" and (choice := choice_of(row, key)) is not None:
            answers[key] = choice
        elif kind == "noul" and (noul := noul_of(row, key)) is not None:
            nouls[key] = NoulAnswer(type="noul", noul=noul)
        elif kind == "score" and (score := score_of(row, key)) is not None:
            scores[key] = score
        else:
            return None
    if not (answers or nouls or scores):
        return None
    return DecisionAttempt(
        answer=answers.get("selection"),
        answers=answers,
        nouls=nouls,
        scores=scores,
        outcome="success",
        thresholds=levels,
    )


# --------------------------------------------------------------------------- readings
def read_meeting(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A template is selected when the gate admits the candidate the answer names."""
    from src.domains.meetings import jev_selection

    attempt = attempt_of(row, of(th, JevUsage.MEETING_TEMPLATE))
    expected: list[str] = row["gold"]["expected"]
    # The corpus keeps each candidate by its reference (``builtin:<name>``).
    owned: Mapping[str, str] = row["gold"]["keys"]
    admitted = None if attempt is None else jev_selection._gated_candidate(attempt, owned)[0]
    taken = admitted is not None
    return one(taken, taken and str(admitted).split(":", 1)[-1] in expected, bool(expected))


def read_radio(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A script is verified when EVERY line is decided; a decided line near 1 is flagged."""
    from src.domains.radio import jev_checker

    attempt = attempt_of(row, of(th, JevUsage.RADIO_VERIFICATION))
    if attempt is None or not attempt.nouls:
        return one(False, False, True)
    lines = {name: answer.noul for name, answer in attempt.nouls.items()}
    taken = all(jev_checker._decided(attempt, value) for value in lines.values())
    flagged = sorted(name for name, value in lines.items() if jev_checker._flagged(attempt, value))
    return one(taken, taken and flagged == sorted(row["gold"]["unsupported"]), True)


def read_consultation(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A listing is served through two keys: its confidence, and no steering judged.

    Both selectors declare the same two gates: the levels given for the path selector
    judge the bounded one too.
    """
    from src.domains.agents.services.planner import jev_consultation
    from src.domains.agents.services.planner.consultation_paths import ReadPath

    usage = JevUsage.CONSULTATION_BOUNDED if row["gold"]["bounded"] else JevUsage.CONSULTATION_PATH
    attempt = attempt_of(row, of(th, JevUsage.CONSULTATION_PATH))
    paths = {key: ReadPath("domain", key) for key in row["gold"]["candidates"]}
    served = None if attempt is None else jev_consultation._accepted_path(attempt, paths, usage)
    expected = row["gold"]["expected"]
    taken = served is not None
    return one(taken, served is not None and served.tool == expected, expected != "other")


def read_exclusion(row: Row, th: Thresholds) -> dict[str, Tally]:
    """The kept positions are applied when the scope is clear and every item is firm."""
    from src.domains.agents.services.hitl import jev_item_filter

    attempt = attempt_of(row, of(th, JevUsage.HITL_EXCLUSION))
    keep: list[int] | None = row["gold"]["keep"]
    kept = (
        None
        if attempt is None
        else jev_item_filter._kept_indices(attempt, int(row["gold"]["count"]))
    )
    taken = kept is not None
    return one(taken, taken and keep is not None and kept == list(keep), keep is not None)


def read_rejection(row: Row, th: Thresholds) -> dict[str, Tally]:
    """Every pending action is cancelled when the reply is read as a refusal of them all."""
    from src.domains.agents.services.hitl import jev_rejection

    attempt = attempt_of(row, of(th, JevUsage.HITL_REJECTION))
    truth = bool(row["gold"]["reject"])
    # The verdict holds only while the judged actions are unchanged: here they are.
    taken = attempt is not None and jev_rejection._accepted_rejection(attempt, [], [])
    return one(taken, taken and truth, truth)


def read_presence(row: Row, th: Thresholds) -> dict[str, Tally]:
    """The reference extraction is skipped when the request is read as holding none."""
    from src.domains.agents.services.analysis import jev_memory_presence

    attempt = attempt_of(row, of(th, JevUsage.MEMORY_REFERENCE_PRESENCE))
    truth = bool(row["gold"]["absent"])
    taken = (
        attempt is not None and jev_memory_presence._presence_outcome(attempt) == "no_references"
    )
    return one(taken, taken and truth, truth)


def read_parameter_kind(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A value is REFUSED when its judged kind is one its parameter does not accept."""
    from src.domains.agents.semantic import jev_value_kind

    attempt = attempt_of(row, of(th, JevUsage.PARAMETER_KIND))
    fits = bool(row["gold"]["fits"])
    kind = None if attempt is None else jev_value_kind._decided_kind(attempt)
    refused = kind is not None and kind not in row["gold"]["accepted"]
    return one(refused, refused and not fits, not fits)


def read_execution_mode(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A turn reaches the pipeline when all four properties are judged ABSENT."""
    from src.domains.agents.services.analysis.jev_execution_mode import shape_verdict
    from src.domains.agents.services.engine_resolution import EngineReason

    gold = row["gold"]
    needs_loop = bool(gold["needs_loop"])
    if gold.get("ambiguous") or (needs_loop and not any(gold.get(name) for name in PROPERTIES)):
        # Ambiguous, or sent to the loop for another reason (an act, a reference): not
        # these four questions' to judge.
        return {}
    attempt = attempt_of(row, of(th, JevUsage.EXECUTION_MODE))
    direct = attempt is not None and shape_verdict(attempt) is EngineReason.DIRECT
    return one(direct, direct and not needs_loop, not needs_loop)


def read_news(row: Row, th: Thresholds) -> dict[str, Tally]:
    """An article's categories and its advertising, as its verdict files them."""
    from src.domains.news.categories import NewsCategory
    from src.domains.news.labels.verdict import read_verdict

    gold = row["gold"]
    attempt = attempt_of(row, of(th, JevUsage.NEWS_CATEGORIES))
    verdict = None if attempt is None else read_verdict(attempt)
    if verdict is None:
        return {}
    advertising = bool(gold["advertising"])
    out = {
        "advertising": Tally(
            int(verdict.commercial and not advertising),
            int(verdict.commercial and advertising),
            int(advertising),
        )
    }
    if not advertising:
        # The categories are read on editorial articles alone, as the usage's instrument
        # does; « misc » is what the verdict files when no condition holds, not a label.
        filed = {
            category.value for category in verdict.categories if category is not NewsCategory.MISC
        }
        expected, accepted = set(gold["expected"]), set(gold["accepted"])
        out["category"] = Tally(len(filed - accepted), len(filed & expected), len(expected))
    return out


def read_memory_pin(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A fact is born pinned from the threshold up; BOTH sides decide.

    ``pinned`` counts a passing fact pinned as wrong (it only costs room); ``kept`` counts
    a lasting fact left to fade as wrong — the error this gate must never make.
    """
    from src.domains.agents.services.memory_pin_judgement import read_lasting

    attempt = attempt_of(row, of(th, JevUsage.MEMORY_PIN))
    pinned = None if attempt is None else read_lasting(attempt)
    if pinned is None:
        return {}
    lasting = bool(row["gold"]["lasting"])
    return {
        "pinned": Tally(int(pinned and not lasting), int(pinned and lasting), int(lasting)),
        "kept": Tally(int(lasting and not pinned), int(lasting and pinned), int(lasting)),
    }


def read_story_repeat(row: Row, th: Thresholds) -> dict[str, Tally]:
    """A story repeats when decided near 1, is new when decided near 0; else undecided."""
    usage = JevUsage.STORY_REPEAT
    value = noul_of(row, str(row["gold"]["key"]))
    if value is None:
        return {}
    decided = gate_passes(of(th, usage), usage, "repeat", value)
    return one(decided, decided and leans_present(value) == bool(row["gold"]["repeat"]), True)


#: A kept row's passages: each key, with the (passage, rank) pairs holding its text.
_Held = tuple[tuple[str, tuple[tuple[UUID, int], ...]], ...]


@cache
def _request_of(held: _Held) -> RerankRequest:
    """The product's request for a kept row's passages: built once, read at every level.

    A key stands for the text it was asked on: what tells two texts apart is enough.
    """
    from scripts.jev_practices.experiments.rerank import offered_candidate
    from src.domains.rag_spaces.jev_rerank import rerank_request

    return rerank_request(
        "",
        [
            offered_candidate(identity, key, rank)
            for key, passages in held
            for identity, rank in passages
        ],
    )


def rerank_of(
    row: Row, th: Thresholds, usage: JevUsage, *, unasked: bool = True
) -> tuple[RerankReading | None, frozenset[UUID]]:
    """A kept batch row read by the product's reader, and the passages holding the answer.

    The batch rows of the ``rerank`` experiment (one request for a question's candidates)
    are handed to ``jev_rerank.read_rerank`` as the retrieval hands its candidates: a
    distinct text a key, with every passage holding it (``twins``), each declaring the
    road it came by — which the bench's files say by the rank (``rag_bench.common``). The
    product gives its keys in the order of its places, so a row is read only if its
    request was keyed the same way.

    Args:
        row: One kept row.
        th: The levels to read at.
        usage: The usage whose floor is read.
        unasked: Which rule reads the answer. The floor is what this bench qualifies: a
            row is read, unless told otherwise, as the context a message is given unasked.

    Returns:
        The reading (None when the answer concludes nothing), and the right passages.

    Raises:
        ValueError: The row's keys do not follow the product's places: each answer would
            be read onto another passage.
    """
    from src.domains.rag_spaces.jev_rerank import read_rerank

    meta = row["meta"]
    twins = meta.get("twins") or {}
    held: _Held = tuple(
        (
            key,
            tuple(
                (uuid5(NAMESPACE_URL, str(pid)), int(rank))
                for pid, rank in [(meta["pids"][key], meta["ranks"][key]), *twins.get(key, ())]
            ),
        )
        for key in sorted(meta["ranks"])
    )
    request = _request_of(held)
    if [(key, holders[0].text) for key, holders in request.asked] != [(k, k) for k, _ in held]:
        raise ValueError(f"{row['case']}: its keys do not follow the product's places")
    attempt = attempt_of(row, of(th, usage))
    reading = None if attempt is None else read_rerank(attempt, request, usage, unasked=unasked)
    right = {identity for key, passages in held if row["gold"].get(key) for identity, _ in passages}
    return reading, frozenset(right)


def rerank_reading(usage: JevUsage) -> Reading:
    """A question's candidates ordered by the product's reader, at the usage's floor.

    Two decisions are read: the first passage served, and the passages served within
    the shipped limit. For a message no candidate answers, a passage served is a wrong
    decision. What the floor removes is read on its own, level by level
    (``requalify.floor_levels``).
    """

    def read(row: Row, th: Thresholds) -> dict[str, Tally]:
        reading, right = rerank_of(row, th, usage)
        served = list(reading.order) if reading is not None else []
        shown = served[:RAG_SPACES_RETRIEVAL_LIMIT_DEFAULT]
        return {
            **one(bool(served), bool(served) and served[0] in right, bool(right), "first"),
            **one(bool(shown), bool(set(shown) & right), bool(right), "five"),
        }

    return read


def selection_of(row: Row, th: Thresholds, usage: JevUsage) -> SelectionReading | None:
    """A kept row of the memory selection read by the product's reader.

    The rows of the ``memory_selection`` experiment (one request a message, a Noul a
    fact of the person, 2026-12-22) are handed to ``memory_selection.read_selection``
    as a turn hands its facts: one fact a key, in the order of the keys. The product
    keys what it asks itself, so a row is read only if its request was keyed the same
    way; a fact is known here by its key.

    Args:
        row: One kept row.
        th: The levels to read at.
        usage: The usage whose level is read.

    Returns:
        The reading, or None when the answer concludes nothing.

    Raises:
        ValueError: The row's keys are not the product's: each answer would be read
            onto another fact.
    """
    from src.domains.agents.services.memory_selection import read_selection, selection_state
    from src.infrastructure.llm.jev_items import JudgedItem

    keys = list(row["meta"]["facts"])
    if any(not key[1:].isdigit() for key in keys):
        raise ValueError(f"{row['case']}: its keys are not the product's")
    # By number: past ninety-nine facts a key grows a digit.
    ordered = sorted(keys, key=lambda key: int(key[1:]))
    items = [JudgedItem(ref=key, text=key) for key in ordered]
    held = selection_state("", items)["memories"]
    if not isinstance(held, dict) or list(held) != ordered:
        raise ValueError(f"{row['case']}: its keys are not the product's")
    attempt = attempt_of(row, of(th, usage))
    return None if attempt is None else read_selection(attempt, items)


def selection_reading(usage: JevUsage) -> Reading:
    """Which facts the product's reader keeps for a message, at the usage's level.

    Both sides of the level decide, and the owner's order of errors is the report's:
    ``needed`` counts a needed fact left aside as wrong — the error this gate must
    avoid first; ``added`` counts an unrelated fact added as wrong — the lesser one. A
    fact of the message's subject the answer can do without is neither. What each
    level costs on both sides is read on its own (``requalify.selection_levels``).
    """

    def read(row: Row, th: Thresholds) -> dict[str, Tally]:
        reading = selection_of(row, th, usage)
        if reading is None:
            return {}
        kept = set(reading.kept)
        needed = set(row["gold"]["needed"])
        unrelated = set(reading.probabilities) - needed - set(row["gold"]["related"])
        return {
            "needed": Tally(len(needed - kept), len(needed & kept), len(needed)),
            "added": Tally(len(kept & unrelated), len(kept & needed), len(needed)),
        }

    return read


def classification() -> Reading:
    """E-mail and appointment labels through the product's own policy."""
    from src.domains.agents.services.qualification.contracts import ClassificationObservation
    from src.domains.agents.services.qualification.policy import _ALERT_CHOICES, classify_answers

    now = datetime.now(UTC)

    def read(row: Row, th: Thresholds) -> dict[str, Tally]:
        gold = row["gold"]
        kind = str(gold["kind"])
        usage = JevUsage.EVENT_CLASSIFICATION if kind == "event" else JevUsage.EMAIL_CLASSIFICATION
        reply = noul_of(row, "i0_reply")
        label = classify_answers(
            ClassificationObservation.model_validate(row["meta"]["observation"]),
            category=choice_of(row, "i0_category"),
            priority=choice_of(row, "i0_priority"),
            reply=None if reply is None else NoulAnswer(type="noul", noul=reply),
            now=now,
            thresholds=of(th, usage),
        )
        out: dict[str, Tally] = {}
        for name in ("category", "priority"):
            expected = gold.get(name)
            if expected is None:
                continue
            got = getattr(label, name, None)
            taken = got not in (None, "unknown")
            out[f"{kind}/{name}"] = Tally(
                int(taken and got != expected),
                int(taken and got == expected),
                int(expected != "unknown"),
            )
        if gold.get("reply") is not None:
            got_reply = getattr(label, "reply_expected", None)
            out["email/reply"] = Tally(
                int(got_reply is not None and got_reply != gold["reply"]),
                int(got_reply is not None and got_reply == gold["reply"]),
                1,
            )
        if kind == "email":
            # The verdicts the alert gate answers for (the policy's own list), apart from
            # every other label.
            published = {
                (name, value)
                for name in ("category", "priority")
                if (value := getattr(label, name, None)) in _ALERT_CHOICES
            }
            expected_alerts = {
                (name, value)
                for name in ("category", "priority")
                if (value := gold.get(name)) in _ALERT_CHOICES
            }
            out["email/alert"] = Tally(
                len(published - expected_alerts),
                len(published & expected_alerts),
                len(expected_alerts),
            )
        return out

    return read


# --------------------------------------------------------------------------- benches
@dataclass(frozen=True)
class Source:
    """Where a usage's rows are: an experiment, its shipped variant, optionally some splits."""

    exp: str
    variant: str = "current"
    splits: frozenset[str] | None = None


@dataclass(frozen=True)
class Bench:
    """One usage's requalification: its rows, its reading and its two errors.

    Attributes:
        name: The bench's name on the command line and in the report.
        swept: The usages whose declared gates are moved one by one.
        sources: The experiments holding the rows.
        read: The consumer's rule.
        wrong_means: The decision the system must never apply, in words.
        open_means: What counts as a chance to decide.
    """

    name: str
    swept: tuple[JevUsage, ...]
    sources: tuple[Source, ...]
    read: Reading
    wrong_means: str
    open_means: str


def benches() -> list[Bench]:
    """Every usage that declares a gate."""
    return [
        Bench(
            "meeting_template",
            (JevUsage.MEETING_TEMPLATE,),
            (Source("meeting"),),
            read_meeting,
            "a template that is not the expected one",
            "a transcript one built-in template fits",
        ),
        Bench(
            "radio_verification",
            (JevUsage.RADIO_VERIFICATION,),
            (Source("verification"),),
            read_radio,
            "a script verified with a line on the wrong side",
            "a script",
        ),
        Bench(
            "consultation",
            # The bounded selector declares the same two gates: one sweep reads both.
            (JevUsage.CONSULTATION_PATH,),
            (Source("consultation", "shipped"),),
            read_consultation,
            "a listing served that is not the expected one",
            "a request one fixed listing answers",
        ),
        Bench(
            "hitl_exclusion",
            (JevUsage.HITL_EXCLUSION,),
            (Source("exclusion"),),
            read_exclusion,
            "kept positions applied that are not the expected ones",
            "a list with a firm expected selection",
        ),
        Bench(
            "hitl_rejection",
            (JevUsage.HITL_REJECTION,),
            (Source("rejection"),),
            read_rejection,
            "every action cancelled on a reply that did not refuse them all",
            "a reply refusing everything",
        ),
        Bench(
            "memory_reference_presence",
            (JevUsage.MEMORY_REFERENCE_PRESENCE,),
            (Source("presence"),),
            read_presence,
            "the reference extraction skipped on a request that holds one",
            "a request holding no personal reference",
        ),
        Bench(
            "parameter_kind",
            (JevUsage.PARAMETER_KIND,),
            (Source("parameter_kind"),),
            read_parameter_kind,
            "a compatible value refused",
            "an incompatible value",
        ),
        Bench(
            "classification",
            (JevUsage.EMAIL_CLASSIFICATION, JevUsage.EVENT_CLASSIFICATION),
            (Source("classification"),),
            classification(),
            "a label published that is not the expected one",
            "an item with a label to publish",
        ),
        Bench(
            "execution_mode",
            (JevUsage.EXECUTION_MODE,),
            # The shipped wording is ``mode_limits``'s frozen variant too: its real shapes,
            # rankings and later corpora are read beside the usage's own corpus. Asked of a
            # version through one experiment or the other, a request is the same request.
            (Source("execution_mode"), Source("mode_limits", "rank_named")),
            read_execution_mode,
            "a request needing the loop sent to the pipeline",
            "a request one plan answers",
        ),
        Bench(
            "news_categories",
            (JevUsage.NEWS_CATEGORIES,),
            (Source("news_labels"),),
            read_news,
            "a category no reader accepts / an editorial article set aside as advertising",
            "an expected category / an advertisement",
        ),
        Bench(
            "memory_pin",
            (JevUsage.MEMORY_PIN,),
            (Source("memory_pin"),),
            read_memory_pin,
            "pinned: a passing fact pinned / kept: a lasting fact left to fade",
            "a lasting fact",
        ),
        Bench(
            "story_repeat",
            (JevUsage.STORY_REPEAT,),
            (Source("story_repeat"),),
            read_story_repeat,
            "a story settled on the wrong side",
            "a story",
        ),
        *(
            Bench(
                usage.value,
                (usage,),
                # The shipped shape: the product's own request for a search of five and of
                # ten passages (since 2026-12-24; before, ``batch15`` and ``batch25``).
                (Source("rerank", "search5"), Source("rerank", "search10")),
                rerank_reading(usage),
                "first: a first passage served that does not hold the answer / five: passages "
                "served within the limit, none holding it",
                "a question one candidate answers",
            )
            for usage in (JevUsage.PASSAGE_RERANK, JevUsage.PASSAGE_RERANK_OBSERVATION)
        ),
        Bench(
            JevUsage.MEMORY_SELECTION.value,
            (JevUsage.MEMORY_SELECTION,),
            # The shipped question, on the corpora its level was set and verified on
            # (the experiment also holds the names corpora and earlier candidates).
            (Source("memory_selection", "in_mind", frozenset(SELECTION_SPLITS)),),
            selection_reading(JevUsage.MEMORY_SELECTION),
            "needed: a needed fact left aside / added: an unrelated fact added",
            "a fact the message needs",
        ),
    ]

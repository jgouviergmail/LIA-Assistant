"""A set of documents transcribed into one record type: what is asked, kept, and said.

The model door is a double that answers like a transcriber would, with the faults each
test names. Every other piece is real: the windows, the prompts, the built schema, the
check and the rule that guards a repair.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import BaseMessage
from prometheus_client import REGISTRY

from src.core.config import settings
from src.core.constants import (
    DOCUMENT_EXTRACTION_LLM_TYPE,
    RAG_DATASET_DOCUMENT_ROUNDS,
    RAG_DATASET_WINDOW_CHARS_PER_CALL_SECOND,
    RAG_DATASET_WINDOW_CHARS_PER_OUTPUT_TOKEN,
    RAG_DATASET_WINDOW_MIN_CHARS,
)
from src.core.exceptions import UsageLimitExceededError
from src.domains.rag_spaces.datasets import transcription
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType
from src.domains.rag_spaces.datasets.transcription import (
    Source,
    Untranscribed,
    decide_record_type,
    transcribe_documents,
    window_chars,
)
from src.domains.rag_spaces.datasets.windows import LINE_CHARS, windows_of, wrapped_lines
from src.infrastructure.llm.structured_output import (
    StructuredOutputCallError,
    StructuredOutputTruncatedError,
)

pytestmark = pytest.mark.unit

SHEET_TYPE = RecordType(
    record_is="one discipline of one evaluation sheet",
    document_fields=[
        FieldSpec(name="member", meaning="whom the sheet is about"),
        FieldSpec(name="season", meaning="the season"),
    ],
    record_fields=[
        FieldSpec(name="discipline", meaning="the discipline"),
        FieldSpec(name="score", meaning="the score, as written"),
    ],
)
PURPOSE = "Every score of every sheet"
_LISTING = "\n\nLines your answer does not hold:\n"


def _sheet(member: str, *rows: tuple[str, str], season: str = "2023-2024") -> str:
    head = f"Fiche de {member} — saison {season}"
    return "\n".join([head, *(f"{discipline} | {score}" for discipline, score in rows)])


CAMILLE = _sheet(
    "Camille Vasseur", ("Nage libre", "16,28"), ("Dos", "14,72"), ("Papillon", "15,04")
)
NOE = _sheet("Noé Marchand", ("Brasse", "12,5"), ("Nage libre", "13,75"))


def _source(text: str, name: str = "fiche.pdf") -> Source:
    return Source(document_id=str(uuid4()), filename=name, space_name="Club", text=text)


def _faithful(document: str) -> dict[str, Any]:
    """What an exact transcriber answers for a sheet (or a window of one)."""
    lines = document.splitlines()
    head = next((line for line in lines if line.startswith("Fiche de ")), "")
    member, _, season = head.removeprefix("Fiche de ").partition(" — saison ")
    return {
        "document": {"member": member, "season": season},
        "records": [
            {"discipline": discipline.strip(), "score": score.strip()}
            for discipline, _, score in (line.partition("|") for line in lines if "|" in line)
        ],
    }


@dataclass
class _Asked:
    """One request the door received."""

    system: str
    document: str
    listing: str
    schema: type
    kwargs: dict[str, Any]

    @property
    def listed(self) -> list[int]:
        return [int(line[1 : line.index("]")]) for line in self.listing.splitlines() if line]


@dataclass
class _Door:
    """The structured door, answered by ``reply`` (which may raise)."""

    reply: Callable[[_Asked], dict[str, Any]]
    asked: list[_Asked] = field(default_factory=list)
    in_flight: int = 0
    peak: int = 0

    async def __call__(self, *, messages: list[BaseMessage], schema: type, **kwargs: Any) -> Any:
        human = str(messages[-1].content).removeprefix("Document:\n")
        document, _, listing = human.partition(_LISTING)
        asked = _Asked(str(messages[0].content), document, listing, schema, kwargs)
        self.asked.append(asked)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(0)
            return schema.model_validate(self.reply(asked))
        finally:
            self.in_flight -= 1


@pytest.fixture
def door() -> Iterator[Callable[[Callable[[_Asked], dict[str, Any]]], _Door]]:
    """Install a door double in the module under test."""
    installed: list[_Door] = []

    async def relay(**kwargs: Any) -> Any:
        return await installed[-1](**kwargs)

    def install(reply: Callable[[_Asked], dict[str, Any]]) -> _Door:
        installed.append(_Door(reply))
        return installed[-1]

    with (
        patch.object(transcription, "get_llm", return_value=object()),
        patch.object(transcription, "get_structured_output_with_retry", new=relay),
    ):
        yield install


def _clock(*instants: float) -> Callable[[], float]:
    """A clock that reads the given instants in turn, then stays on the last."""
    remaining = list(instants)
    return lambda: remaining.pop(0) if len(remaining) > 1 else remaining[0]


async def _run(sources: list[Source], *, user: UUID | None = None, **kwargs: Any) -> list[Any]:
    return await transcribe_documents(
        sources, SHEET_TYPE, PURPOSE, user_id=user or uuid4(), config=None, **kwargs
    )


# --------------------------------------------------------------------------- the record type


async def test_the_record_type_is_decided_on_the_set_and_made_usable(door: Any) -> None:
    double = door(
        lambda asked: {
            "record_is": "one discipline",
            "document_fields": [{"name": "Member Name", "meaning": "who"}],
            "record_fields": [{"name": "Score", "meaning": "the score"}, {"name": "score"}],
        }
    )
    user = uuid4()

    decided = await decide_record_type(PURPOSE, [CAMILLE, NOE], user_id=user, config=None)

    assert [f.name for f in decided.document_fields] == ["member_name"]
    assert [f.name for f in decided.record_fields] == ["score", "score_2"]
    (asked,) = double.asked
    assert asked.schema is RecordType
    # Billed to the account, on the slot, through the caller's config.
    assert (
        asked.kwargs["user_id"] == user
        and asked.kwargs["node_name"] == DOCUMENT_EXTRACTION_LLM_TYPE
    )
    assert "config" in asked.kwargs


# --------------------------------------------------------------------------- transcription


async def test_each_document_is_transcribed_and_checked_and_a_whole_one_is_not_asked_twice(
    door: Any,
) -> None:
    double = door(lambda asked: _faithful(asked.document))
    sources = [_source(CAMILLE, "camille.pdf"), _source(NOE, "noe.pdf")]
    user = uuid4()

    first, second = await _run(sources, user=user)

    # Every call is billed to the account, on the slot.
    assert all(
        asked.kwargs["user_id"] == user
        and asked.kwargs["node_name"] == DOCUMENT_EXTRACTION_LLM_TYPE
        for asked in double.asked
    )
    assert (first.source, second.source) == (sources[0], sources[1])
    assert first.transcript.document == {"member": "Camille Vasseur", "season": "2023-2024"}
    assert [record["score"] for record in first.transcript.records] == ["16,28", "14,72", "15,04"]
    assert [record["discipline"] for record in second.transcript.records] == [
        "Brasse",
        "Nage libre",
    ]
    assert first.check.missing == () and first.left is None and not first.repaired
    assert len(double.asked) == 2 and all(not asked.listing for asked in double.asked)


async def test_a_line_left_out_is_asked_again_by_its_number_and_the_repair_is_kept(
    door: Any,
) -> None:
    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        return whole if asked.listing else {**whole, "records": whole["records"][:-1]}

    double = door(reply)

    (result,) = await _run([_source(CAMILLE)])

    _, repair = double.asked
    # The repair reads the same document and is told the one line it left out.
    assert repair.document == CAMILLE and repair.listed == [3]
    assert "Papillon | 15,04" in repair.listing
    assert "A check found lines" in repair.system
    assert [record["score"] for record in result.transcript.records] == ["16,28", "14,72", "15,04"]
    assert result.check.missing == () and result.repaired


async def test_a_repair_that_holds_less_is_refused_and_its_furniture_is_still_counted(
    door: Any,
) -> None:
    text = CAMILLE + "\nPiscine municipale, 12 rue des Bassins, 03 20 00 00 00"

    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        if not asked.listing:
            return {**whole, "records": whole["records"][:-1]}
        # Worse than the first answer: it drops two records, and declares the address
        # line page furniture — with a line nobody listed.
        return {**whole, "records": whole["records"][:1], "furniture": [4, 1]}

    door(reply)

    (result,) = await _run([_source(text)])

    assert [record["score"] for record in result.transcript.records] == ["16,28", "14,72"]
    assert not result.repaired
    # The line it left out stays missing; the address it was listed is furniture; the
    # line it was never listed is not.
    assert result.check.missing == (3, 4)
    assert (result.check.furniture, result.check.unresolved) == ((4,), (3,))
    # No record holds the line it left out: the line itself is kept, word for word.
    assert result.kept == ("Papillon | 15,04",)


async def test_a_repair_that_writes_what_the_document_does_not_is_refused(door: Any) -> None:
    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        if not asked.listing:
            return {**whole, "records": whole["records"][:-1]}
        invented = {"discipline": "Plongeon de haut vol", "score": "15,04"}
        return {**whole, "records": [*whole["records"][:-1], invented]}

    door(reply)

    (result,) = await _run([_source(CAMILLE)])

    assert [record["discipline"] for record in result.transcript.records] == ["Nage libre", "Dos"]
    assert result.check.unwritten == () and not result.repaired


async def test_a_repair_cannot_declare_away_a_line_it_was_not_asked_about(door: Any) -> None:
    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        first, second, third = whole["records"]
        if not asked.listing:
            return {**whole, "records": [first, second]}
        # It gives the record it had left out, drops another one, and calls the line of
        # the one it dropped page furniture: that line was never listed.
        return {**whole, "records": [first, third], "furniture": [2]}

    door(reply)

    (result,) = await _run([_source(CAMILLE)])

    # It holds as much as before, so it is kept; the line it dropped is a gap, said.
    assert [record["discipline"] for record in result.transcript.records] == [
        "Nage libre",
        "Papillon",
    ]
    assert result.check.missing == (2,)
    assert (result.check.furniture, result.check.unresolved) == ((), (2,))
    assert result.kept == ("Dos | 14,72",)


async def test_a_line_the_document_repeats_is_kept_once(door: Any) -> None:
    """The footer of each page is one thing left out, not one per page, whatever its margin."""
    footer = "Club nautique, 14 quai des Brumes"
    door(lambda asked: _faithful(asked.document))

    text = "\n".join([CAMILLE, footer, "Brasse | 12,5", f"    {footer}"])
    (result,) = await _run([_source(text)])

    assert result.check is not None and len(result.check.unresolved) == 2
    assert result.kept == (footer,)


async def test_a_repair_that_only_names_the_page_s_furniture_is_kept(door: Any) -> None:
    text = CAMILLE + "\nPiscine municipale, 12 rue des Bassins, 03 20 00 00 00"

    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        return {**whole, "furniture": asked.listed}

    double = door(reply)

    (result,) = await _run([_source(text)])

    assert [asked.listed for asked in double.asked] == [[], [4]]
    assert len(result.transcript.records) == 3 and result.repaired
    assert result.check.missing == result.check.furniture == (4,)
    # Declared page furniture, the address is no line of the data.
    assert (result.check.unresolved, result.kept) == ((), ())


async def test_a_long_document_is_read_window_by_window_and_repaired_where_a_line_is_missing(
    door: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [(f"Discipline {number:02d}", f"{number},5") for number in range(40)]
    text = _sheet("Camille Vasseur", *rows)
    monkeypatch.setattr(transcription, "window_chars", lambda: 300)

    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        dropped = "Discipline 20" in asked.document and not asked.listing
        return {**whole, "records": whole["records"][:-1]} if dropped else whole

    double = door(reply)

    (result,) = await _run([_source(text)])

    first_pass = [asked for asked in double.asked if not asked.listing]
    (repair,) = [asked for asked in double.asked if asked.listing]
    assert len(first_pass) > 2 and all(len(asked.document) <= 300 for asked in first_pass)
    # Every line was read once, in order, and the windows make one transcription.
    assert "\n".join(asked.document for asked in first_pass) == text
    assert [record["discipline"] for record in result.transcript.records] == [r[0] for r in rows]
    assert result.transcript.document == {"member": "Camille Vasseur", "season": "2023-2024"}
    # The repair reads the one window that left a line out, told that line by its number
    # in the DOCUMENT.
    assert "Discipline 20" in repair.document and len(repair.document) <= 300
    (number,) = repair.listed
    assert text.splitlines()[number] in repair.listing
    assert result.check.missing == () and result.repaired


async def test_of_a_text_on_one_line_only_the_piece_left_out_is_listed_and_kept(
    door: Any,
) -> None:
    opening, end = " ".join(["ouverture"] * 200), " ".join(["conclusion"] * 200)
    text = f"{opening} Le score final est de 16,28 points. {end}"

    def reply(_asked: _Asked) -> dict[str, Any]:
        remarks = [{"about": "", "text": opening}, {"about": "", "text": end}]
        return {"document": {}, "records": [], "remarks": remarks}

    double = door(reply)

    (result,) = await _run([_source(text)])

    _, repair = double.asked
    assert len(repair.listed) == 1 and len(repair.listing) < LINE_CHARS + 20
    (kept,) = result.kept
    assert "16,28" in kept and len(kept) <= LINE_CHARS < len(text) / 3


async def test_a_document_whose_answer_is_cut_is_said_refused_and_the_others_are_kept(
    door: Any,
) -> None:
    def reply(asked: _Asked) -> dict[str, Any]:
        if "Noé" in asked.document:
            raise StructuredOutputTruncatedError("cut", provider="p", schema_name="s")
        return _faithful(asked.document)

    door(reply)

    kept, cut = await _run([_source(CAMILLE), _source(NOE)])

    assert kept.left is None and len(kept.transcript.records) == 3
    assert (cut.left, cut.transcript, cut.check) == (Untranscribed.REFUSED, None, None)


async def test_a_call_that_fails_leaves_its_document_and_no_other(door: Any) -> None:
    def reply(asked: _Asked) -> dict[str, Any]:
        if "Noé" in asked.document:
            raise StructuredOutputCallError("503", provider="p", schema_name="s")
        return _faithful(asked.document)

    door(reply)

    kept, failed = await _run([_source(CAMILLE), _source(NOE)])

    assert kept.left is None and failed.left is Untranscribed.FAILED


async def test_a_spend_ceiling_stops_what_was_not_started(
    door: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_dataset_concurrency", 1)

    def reply(asked: _Asked) -> dict[str, Any]:
        if "Noé" in asked.document:
            raise UsageLimitExceededError(limit_name="tokens", reason="over")
        return _faithful(asked.document)

    double = door(reply)

    first, second, third = await _run([_source(CAMILLE), _source(NOE), _source(CAMILLE)])

    assert first.left is None
    assert (second.left, third.left) == (Untranscribed.USAGE_LIMIT, Untranscribed.USAGE_LIMIT)
    # The third document was never sent.
    assert len(double.asked) == 2


async def test_no_call_starts_once_the_time_to_finish_it_is_gone(
    door: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_dataset_concurrency", 1)
    double = door(lambda asked: _faithful(asked.document))

    # The run starts at 0 s; the first document is asked at 0 s, the second at 11 s.
    first, second = await _run(
        [_source(CAMILLE), _source(NOE)], launch_until=10.0, clock=_clock(0.0, 0.0, 11.0)
    )

    # The second came after the bound: it is left, said, and nothing was sent for it.
    assert first.left is None and len(first.transcript.records) == 3
    assert (second.left, second.transcript) == (Untranscribed.OUT_OF_TIME, None)
    assert len(double.asked) == 1


async def test_every_document_is_transcribed_before_any_is_repaired(
    door: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_dataset_concurrency", 1)

    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        return whole if asked.listing else {**whole, "records": whole["records"][:-1]}

    double = door(reply)

    # Two first passes in time (0 s, 5 s); the bound falls before the repairs (11 s).
    first, second = await _run(
        [_source(CAMILLE), _source(NOE)], launch_until=10.0, clock=_clock(0.0, 0.0, 5.0, 11.0)
    )

    # Short of time, both documents have a transcription and neither its repair: the
    # gap of each is said.
    assert [asked.listing for asked in double.asked] == ["", ""]
    assert (first.left, second.left) == (None, None)
    assert (first.repaired, second.repaired) == (False, False)
    assert (first.check.unresolved, second.check.unresolved) == ((3,), (2,))
    assert (first.kept, second.kept) == (("Papillon | 15,04",), ("Nage libre | 13,75",))


async def test_documents_are_transcribed_a_bounded_few_at_a_time(door: Any) -> None:
    double = door(lambda asked: _faithful(asked.document))
    count = settings.rag_dataset_concurrency * 3

    results = await _run([_source(CAMILLE) for _ in range(count)])

    assert len(results) == count and all(result.left is None for result in results)
    assert double.peak == settings.rag_dataset_concurrency


async def test_a_document_with_no_text_is_said_empty_and_nothing_is_asked(door: Any) -> None:
    double = door(lambda asked: _faithful(asked.document))

    (result,) = await _run([_source(" \n ")])

    assert (result.left, result.transcript) == (Untranscribed.EMPTY, None)
    assert double.asked == []


async def test_a_document_too_long_to_end_in_one_call_s_time_is_left_before_any_call(
    door: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    double = door(lambda asked: _faithful(asked.document))
    monkeypatch.setattr(transcription, "window_chars", lambda: 300)
    most = settings.rag_dataset_concurrency * RAG_DATASET_DOCUMENT_ROUNDS
    row = ("Discipline", "12,5")
    # A document of fewer windows than can be started in time, and one of more.
    fits = _sheet("Camille Vasseur", *[row] * 16 * (most - 1))
    too_long = _sheet("Camille Vasseur", *[row] * 16 * (most + 2))
    assert len(windows_of(wrapped_lines(fits, 300), 300)) <= most
    assert len(windows_of(wrapped_lines(too_long, 300), 300)) > most

    kept, left = await _run([_source(fits), _source(too_long)])

    assert kept.left is None
    assert (left.left, left.transcript) == (Untranscribed.TOO_LONG, None)
    # Not one window of the long document was paid for.
    assert all(len(asked.document) <= 300 for asked in double.asked)
    assert "\n".join(asked.document for asked in double.asked if not asked.listing) == fits


# --------------------------------------------------------------------------- the window


_SMALL_BUDGET = RAG_DATASET_WINDOW_MIN_CHARS * 2
_SHORT_CALL = RAG_DATASET_WINDOW_MIN_CHARS * 3 / RAG_DATASET_WINDOW_CHARS_PER_CALL_SECOND


@pytest.mark.parametrize(
    ("max_tokens", "timeout_seconds", "expected"),
    [
        # A slot that bounds nothing leaves the configured window.
        (None, None, settings.rag_dataset_window_chars),
        (10**9, 10**9, settings.rag_dataset_window_chars),
        # A transcription writes about as much as it reads: the window yields to what the
        # slot can write back within its output budget...
        (_SMALL_BUDGET, None, int(_SMALL_BUDGET * RAG_DATASET_WINDOW_CHARS_PER_OUTPUT_TOKEN)),
        # ... and within the time of one call, whichever is tighter.
        (None, _SHORT_CALL, RAG_DATASET_WINDOW_MIN_CHARS * 3),
        (
            _SMALL_BUDGET,
            _SHORT_CALL,
            int(_SMALL_BUDGET * RAG_DATASET_WINDOW_CHARS_PER_OUTPUT_TOKEN),
        ),
        # Never below the smallest window: a slot sized too small sends no storm of calls.
        (10, 1.0, RAG_DATASET_WINDOW_MIN_CHARS),
    ],
)
def test_a_window_is_held_to_what_the_slot_can_write_back_in_one_call(
    max_tokens: int | None, timeout_seconds: float | None, expected: int
) -> None:
    config = SimpleNamespace(max_tokens=max_tokens, timeout_seconds=timeout_seconds, provider="p")

    with patch.object(transcription, "get_llm_config_for_agent", return_value=config):
        assert window_chars() == expected


def _counted(outcome: str) -> float:
    return REGISTRY.get_sample_value("rag_dataset_documents_total", {"outcome": outcome}) or 0.0


async def test_what_became_of_each_document_is_counted(door: Any) -> None:
    lou = _sheet("Lou Perrin", ("Dos crawlé", "12,10"), ("Brasse", "13,40"))

    def reply(asked: _Asked) -> dict[str, Any]:
        whole = _faithful(asked.document)
        short = {**whole, "records": whole["records"][:-1]}
        if asked.document == NOE:
            return whole
        if asked.document == CAMILLE:
            return whole if asked.listing else short
        return short

    door(reply)
    outcomes = ("whole", "repaired", "unresolved", "empty")
    before = {outcome: _counted(outcome) for outcome in outcomes}

    results = await _run(
        [
            _source(NOE, "noe.pdf"),
            _source(CAMILLE),
            _source(lou, "lou.pdf"),
            _source("", "vide.pdf"),
        ]
    )

    assert [transcription.outcome_of(result) for result in results] == list(outcomes)
    assert {outcome: _counted(outcome) - before[outcome] for outcome in outcomes} == dict.fromkeys(
        outcomes, 1.0
    )

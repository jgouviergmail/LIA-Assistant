"""What a writing assist tells the registers (ADR-263): what it read, and the run it made.

What must hold: an admitted request files, under ONE run — the one its spend is recorded under —
and under the person's authorship, the document it read, every source it opened (a source that
did not answer as failed) and its act, once, by how it ended: answered when its proposal was
published, interrupted when the person withdrew it or the request was cancelled, failed
otherwise. A request that lost its authority before it started reads nothing and files nothing.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

import pytest
from docx import Document
from docx.oxml.ns import qn
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import WRITING_ASSIST_SLOT
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.agents.effects.decisions import OUT_OF_TURN_EXECUTION_MODE, TurnDecision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.agents.effects.treatment_labels import treatment_domain
from src.domains.agents.effects.treatments import Treatment, treatment_collector
from src.domains.chat.service import TrackingContext
from src.domains.writing import assist_runner
from src.domains.writing.assist_jobs import WritingDispatch, assist_run_id
from src.domains.writing.assist_model import WritingModel
from src.domains.writing.assist_schemas import AssistCommand, AssistReceipt
from src.domains.writing.proposal_word import WordPassage
from src.domains.writing.research import WritingEvidence
from src.domains.writing.review_schemas import (
    EditAnchor,
    ProposedEdit,
    SourceStatus,
    WordParagraphPlan,
    WordRangeEdit,
    WritingScope,
)
from src.domains.writing.review_scope import capture_scope
from src.domains.writing.schemas import DocumentSummary, DocumentView
from src.domains.writing.word_files import import_word
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData

pytestmark = pytest.mark.unit

STARTED = datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
JobState = Literal["running", "ready", "failed", "cancelled", "unknown"]


def _dispatch() -> WritingDispatch:
    document = uuid4()
    return WritingDispatch(
        owner=uuid4(),
        document=document,
        job=uuid4(),
        started_at=STARTED,
        snapshot=DocumentView(
            document=DocumentSummary(
                id=document,
                format="md",
                title="Note",
                revision=1,
                created_at=STARTED,
                updated_at=STARTED,
                archived=False,
                has_original=False,
            ),
            text="Un paragraphe à reprendre.",
        ),
        anchor=EditAnchor(block_id=None, start=0, end=13, before="Un paragraphe"),
        command=AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite"),
    )


def _model() -> WritingModel:
    config = get_llm_config_for_agent(settings, WRITING_ASSIST_SLOT).model_copy(deep=True)
    pricing = PricingCacheData({config.model: CachedModelPrice(0, 0, 0)}, 1, 1)
    # Room for the writing prompt: the runner refuses a passage the model could not be given.
    return WritingModel(config, pricing, input_limit=16_000, reserved_micros=0)


@dataclass
class _Harness:
    """What a run did to the three ledgers it reaches: registers, spend, and its own job."""

    state: JobState = "running"
    published: bool = True
    consultations: list[Treatment] = field(default_factory=list)
    decisions: list[TurnDecision] = field(default_factory=list)
    spend_runs: list[tuple[str, UUID]] = field(default_factory=list)
    closed: list[tuple[str, str]] = field(default_factory=list)
    proposals: list[ProposedEdit] = field(default_factory=list)


async def _proposes(*args: object) -> ProposedEdit:
    return ProposedEdit(note="Une proposition.")


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> _Harness:
    """The runner's real register seams, with its database, model and sources replaced."""
    kept = _Harness()

    class _Jobs:
        def __init__(self, db: AsyncSession) -> None:
            self.db = db

        async def read(self, owner: UUID, document: UUID, job: UUID) -> AssistReceipt:
            return AssistReceipt(id=job, state=kept.state, proposal_id=None, error_code=None)

        async def publish(self, call: WritingDispatch, proposal: ProposedEdit) -> bool:
            kept.proposals.append(proposal)
            return kept.published

        async def fail(self, call: WritingDispatch, state: str, reason: str) -> None:
            kept.closed.append((state, reason))

    @asynccontextmanager
    async def detached() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            yield db

    @asynccontextmanager
    async def collecting(run_id: str) -> AsyncIterator[list[Treatment]]:
        # The register's own collector, its batch kept instead of written to PostgreSQL.
        with treatment_collector(run_id=run_id) as rows:
            try:
                yield rows
            finally:
                kept.consultations.extend(rows)

    @asynccontextmanager
    async def spending(
        run_id: str, user_id: UUID, session_id: str
    ) -> AsyncIterator[TrackingContext]:
        kept.spend_runs.append((run_id, user_id))
        try:
            yield TrackingContext(run_id, user_id, session_id, None, auto_commit=False)
        finally:
            TrackingContext.cleanup_run_records(run_id)

    async def sources(*args: object, **kwargs: object) -> WritingEvidence:
        return WritingEvidence(
            evidence=(),
            status=SourceStatus(web="used", knowledge="unavailable"),
            opened=("brave", "knowledge"),
            failed=("knowledge",),
        )

    async def file(decision: TurnDecision) -> None:
        kept.decisions.append(decision)

    monkeypatch.setattr(assist_runner, "WritingJobs", _Jobs)
    monkeypatch.setattr(assist_runner, "get_db_context", detached)
    monkeypatch.setattr(assist_runner, "consultation_collector", collecting)
    monkeypatch.setattr(assist_runner, "out_of_turn_spend", spending)
    monkeypatch.setattr(assist_runner, "collect_writing_sources", sources)
    monkeypatch.setattr(assist_runner, "record_decision_once", file)
    monkeypatch.setattr(assist_runner, "generate_writing_proposal", _proposes)
    return kept


def _only(decisions: list[TurnDecision]) -> TurnDecision:
    assert len(decisions) == 1, "the act is filed once"
    return decisions[0]


async def test_a_published_proposal_files_what_it_read_and_its_act_under_one_run(
    harness: _Harness,
) -> None:
    call = _dispatch()
    run_id = assist_run_id(call.job)

    await assist_runner.run_writing_assist(call, _model(), "fr")

    # The document first, then each source that was opened; one that did not answer is failed.
    assert [(row.tool_name, row.outcome) for row in harness.consultations] == [
        ("writing:document", "ok"),
        ("writing:brave", "ok"),
        ("writing:knowledge", "failed"),
    ]
    assert [treatment_domain(row.tool_name) for row in harness.consultations] == [
        "document",
        "brave",
        "document",
    ]
    # One run for the three ledgers: the reads, the spend and the act join on it.
    assert {row.run_id for row in harness.consultations} == {run_id}
    assert {(row.source, row.user_id) for row in harness.consultations} == {
        ("user", str(call.owner))
    }
    assert harness.spend_runs == [(run_id, call.owner)]

    decision = _only(harness.decisions)
    assert (decision.run_id, decision.thread_id, decision.user_id) == (run_id, run_id, call.owner)
    assert (decision.source, decision.route) == (EffectSource.USER.value, WRITING_ASSIST_SLOT)
    assert decision.execution_mode == OUT_OF_TURN_EXECUTION_MODE
    assert decision.outcome is DecisionOutcome.ANSWERED and decision.started_at == STARTED
    assert harness.closed == []


async def test_a_proposal_the_person_withdrew_is_filed_interrupted(harness: _Harness) -> None:
    harness.published = False

    await assist_runner.run_writing_assist(_dispatch(), _model(), "fr")

    assert _only(harness.decisions).outcome is DecisionOutcome.INTERRUPTED
    assert harness.closed == [("unknown", "writing_assist_unknown")]


async def test_a_model_that_failed_is_filed_failed_with_what_was_read(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: object) -> ProposedEdit:
        raise RuntimeError("provider failure")

    monkeypatch.setattr(assist_runner, "generate_writing_proposal", broken)

    await assist_runner.run_writing_assist(_dispatch(), _model(), "fr")

    # Never read as answered — and what was opened before the failure stays said.
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED
    assert [row.tool_name for row in harness.consultations] == [
        "writing:document",
        "writing:brave",
        "writing:knowledge",
    ]
    assert harness.closed == [("failed", "writing_assist_failed")]


async def test_a_cancelled_request_is_filed_interrupted_and_stays_cancelled(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()

    async def waiting(*args: object) -> ProposedEdit:
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("never answered")

    monkeypatch.setattr(assist_runner, "generate_writing_proposal", waiting)
    task = asyncio.create_task(assist_runner.run_writing_assist(_dispatch(), _model(), "fr"))
    # Bounded: a run refused before the model would otherwise leave this test waiting forever.
    await asyncio.wait_for(entered.wait(), timeout=10)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert _only(harness.decisions).outcome is DecisionOutcome.INTERRUPTED
    assert harness.closed == [("unknown", "writing_assist_unknown")]


async def test_a_stop_that_lands_while_the_act_is_filed_is_not_lost(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The register write finishes through the stop, and the run that was stopped ends
    cancelled: ``write_through_cancellation`` answers that one arrived, and its caller says so."""
    filing = asyncio.Event()
    release = asyncio.Event()

    async def slow_file(decision: TurnDecision) -> None:
        filing.set()
        await release.wait()
        harness.decisions.append(decision)

    monkeypatch.setattr(assist_runner, "record_decision_once", slow_file)
    task = asyncio.create_task(assist_runner.run_writing_assist(_dispatch(), _model(), "fr"))
    await asyncio.wait_for(filing.wait(), timeout=10)

    task.cancel()
    await asyncio.sleep(0)  # delivered while the register write is still running
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task

    # Published before the stop: the act is filed once, as what it was.
    assert _only(harness.decisions).outcome is DecisionOutcome.ANSWERED


async def test_a_request_that_lost_its_authority_reads_and_files_nothing(
    harness: _Harness,
) -> None:
    harness.state = "cancelled"

    await assist_runner.run_writing_assist(_dispatch(), _model(), "fr")

    assert harness.consultations == [] and harness.decisions == [] and harness.spend_runs == []


def _word_dispatch(*texts: str, held: bool = False) -> tuple[WritingDispatch, bytes]:
    """A Word edit on a whole document, with the package its revision retained.

    ``held`` records every paragraph mark as inserted by another author, still pending.
    """
    document = Document()
    for text in texts:
        paragraph = document.add_paragraph(text)
        if held:
            props = paragraph._p.get_or_add_pPr()
            mark = props.makeelement(qn("w:rPr"), {})
            mark.append(mark.makeelement(qn("w:ins"), {qn("w:id"): "1", qn("w:author"): "Ana"}))
            props.append(mark)
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    imported = import_word(uuid4(), "draft.docx", raw)
    identity = uuid4()
    snapshot = DocumentView(
        document=DocumentSummary(
            id=identity,
            format="docx",
            title="Draft",
            revision=1,
            created_at=STARTED,
            updated_at=STARTED,
            archived=False,
            has_original=True,
        ),
        text=imported.text,
        word_blocks=imported.word_blocks,
    )
    command = AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite")
    anchor = capture_scope(snapshot.to_content(), WritingScope())
    return (
        WritingDispatch(uuid4(), identity, uuid4(), STARTED, snapshot, anchor, command),
        raw,
    )


def _retained(monkeypatch: pytest.MonkeyPatch, source: bytes | None) -> list[UUID]:
    """The revision's native source, read in the runner's first session."""
    read: list[UUID] = []

    class _Documents:
        def __init__(self, db: AsyncSession) -> None:
            self.db = db

        async def native_source(self, owner: UUID, snapshot: DocumentView) -> bytes | None:
            read.append(snapshot.document.id)
            return source

    monkeypatch.setattr(assist_runner, "WritingService", _Documents)
    return read


class _Answer:
    """A model answering paragraph edits, keeping which passages it was given."""

    def __init__(self, *edits: WordRangeEdit) -> None:
        self.edits = edits
        self.passages: list[list[int]] = []

    async def __call__(self, *args: object) -> ProposedEdit:
        word = args[5]
        assert isinstance(word, WordPassage)
        self.passages.append([paragraph.id for paragraph in word.paragraphs])
        return ProposedEdit(word_edits=self.edits, revised_at=STARTED, note="Revu.")


async def test_a_word_edit_reads_its_passage_and_is_checked_before_it_is_published(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    call, raw = _word_dispatch("Premier paragraphe.", "Second paragraphe.")
    read = _retained(monkeypatch, raw)
    edit = WordRangeEdit(
        first=0, last=1, paragraphs=(WordParagraphPlan(text="Un seul paragraphe.", like=0),)
    )
    answer = _Answer(edit)
    monkeypatch.setattr(assist_runner, "generate_writing_proposal", answer)

    await assist_runner.run_writing_assist(call, _model(), "fr")

    assert read == [call.document]
    assert answer.passages == [[0, 1]]
    assert [proposal.word_edits for proposal in harness.proposals] == [(edit,)]
    assert _only(harness.decisions).outcome is DecisionOutcome.ANSWERED
    assert harness.closed == []


async def test_a_word_proposal_its_acceptance_could_not_write_is_never_published(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    call, raw = _word_dispatch("Premier.", "Second.")
    _retained(monkeypatch, raw)
    # More paragraphs than a document may hold: refused at publication, never stored.
    edits = (
        WordRangeEdit(
            first=index,
            last=index,
            paragraphs=tuple(WordParagraphPlan(text="x", like=index) for _ in range(1000)),
        )
        for index in (0, 1)
    )
    monkeypatch.setattr(assist_runner, "generate_writing_proposal", _Answer(*edits))

    await assist_runner.run_writing_assist(call, _model(), "fr")

    assert harness.proposals == []
    assert harness.closed == [("failed", "writing_word_too_many_blocks")]
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED


async def test_a_word_edit_without_its_native_source_spends_nothing(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    call, _raw = _word_dispatch("Seul paragraphe.")
    _retained(monkeypatch, None)

    async def never(*args: object) -> ProposedEdit:
        raise AssertionError("no model is asked without the document it would edit")

    monkeypatch.setattr(assist_runner, "generate_writing_proposal", never)

    await assist_runner.run_writing_assist(call, _model(), "fr")

    assert harness.consultations == [] and harness.spend_runs == []
    assert harness.closed == [("failed", "writing_word_scope_conflict")]
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED


async def test_a_word_edit_whose_paragraphs_are_all_held_spends_nothing(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    call, raw = _word_dispatch("Relu par Ana.", "Encore Ana.", held=True)
    _retained(monkeypatch, raw)

    async def never(*args: object) -> ProposedEdit:
        raise AssertionError("no model is asked to rewrite paragraphs it may not touch")

    monkeypatch.setattr(assist_runner, "generate_writing_proposal", never)

    await assist_runner.run_writing_assist(call, _model(), "fr")

    assert harness.consultations == [] and harness.spend_runs == []
    assert harness.closed == [("failed", "writing_word_locked")]


async def test_a_passage_the_model_cannot_be_given_is_refused_before_any_source(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _dispatch()
    text = "Une phrase qui revient. " * 4000
    call = replace(
        call,
        snapshot=call.snapshot.model_copy(update={"text": text}),
        anchor=EditAnchor(block_id=None, start=0, end=len(text), before=text),
    )

    async def never(*args: object) -> ProposedEdit:
        raise AssertionError("a rewrite longer than the window is never sent")

    monkeypatch.setattr(assist_runner, "generate_writing_proposal", never)

    await assist_runner.run_writing_assist(call, _model(), "fr")

    assert harness.consultations == [] and harness.spend_runs == []
    assert harness.closed == [("failed", "writing_selection_too_long")]

"""What a figure tells the registers and the ledger (ADR-263), and how it ends.

What must hold: an admitted figure files its act once, under the run its spend is recorded
under and the person's authorship, by how it ended; a chart files the document its model
read, an image reads nothing; the picture is kept BEFORE the job is asked whether it may
still publish, so a paid image is never lost to a request that was withdrawn; every failure
closes the job with a bounded code, never with a vendor's or a model's words.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    WRITING_ASSIST_SLOT,
    WRITING_FIGURE_CHART_ROUTE,
    WRITING_FIGURE_IMAGE_ROUTE,
)
from src.core.exceptions import UsageLimitExceededError
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.agents.effects.decisions import OUT_OF_TURN_EXECUTION_MODE, TurnDecision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.agents.effects.treatments import Treatment, treatment_collector
from src.domains.chat.service import TrackingContext
from src.domains.image_generation.encoding import DeliveredImage
from src.domains.image_generation.options_cache import ModelOptions
from src.domains.image_generation.providers.base import ImageGenerationError, ImageResult
from src.domains.writing import figure_runner
from src.domains.writing.assist_jobs import assist_run_id
from src.domains.writing.assist_model import WritingModel
from src.domains.writing.figure_chart import UNFAITHFUL
from src.domains.writing.figure_image import ImagePlan
from src.domains.writing.figure_jobs import FigureDispatch
from src.domains.writing.figure_schemas import (
    ChartSelection,
    FigureCommand,
    ModelChartPoint,
    ModelChartReading,
    ModelChartSeries,
)
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData

pytestmark = pytest.mark.unit

STARTED = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SELECTION = ChartSelection(rows=[["Mois", "Ventes"], ["Janvier", "12"], ["Février", "15"]])
GENERATED = ImageResult(b"image-bytes", "image/png", "controlled-image-model", "controlled")


def _image_call() -> FigureDispatch:
    command = FigureCommand(command_id=uuid4(), kind="image", description="Un phare au crépuscule")
    return FigureDispatch(uuid4(), uuid4(), uuid4(), STARTED, command)


def _chart_call() -> FigureDispatch:
    command = FigureCommand(command_id=uuid4(), kind="chart", selection=SELECTION)
    return FigureDispatch(uuid4(), uuid4(), uuid4(), STARTED, command)


def _image_plan() -> ImagePlan:
    options = ModelOptions(
        model="image-model", provider="vendor", family=None, qualities=(), sizes=()  # type: ignore[arg-type]
    )
    return ImagePlan(
        options=options,
        quality="medium",
        size="1024x1024",
        output_format="png",
        enhance=False,
        reserved_micros=40_000,
    )


def _chart_model() -> WritingModel:
    config = get_llm_config_for_agent(settings, WRITING_ASSIST_SLOT).model_copy(deep=True)
    pricing = PricingCacheData({config.model: CachedModelPrice(0, 0, 0)}, 1, 1)
    return WritingModel(config, pricing, input_limit=16_000, reserved_micros=0)


def _reading(february: str = "15") -> ModelChartReading:
    return ModelChartReading(
        title="Ventes",
        intent="compare",
        form="",
        category="Mois",
        series=[ModelChartSeries(name="Ventes", kind="quantity", unit="")],
        points=[
            ModelChartPoint(label="Janvier", values=["12"]),
            ModelChartPoint(label="Février", values=[february]),
        ],
        overflow=False,
    )


@dataclass
class _Harness:
    """What a run did to the ledgers it reaches: registers, spend, its job, the files."""

    running: bool = True
    publishes: bool = True
    consultations: list[Treatment] = field(default_factory=list)
    decisions: list[TurnDecision] = field(default_factory=list)
    spend_runs: list[tuple[str, UUID]] = field(default_factory=list)
    closed: list[tuple[str, str]] = field(default_factory=list)
    stored: list[tuple[bytes, str, str, str]] = field(default_factory=list)
    published: list[UUID] = field(default_factory=list)
    asked_ceilings: list[tuple[UUID, str]] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> _Harness:
    """The runner's real register seams, with its database, model and vendors replaced."""
    kept = _Harness()

    class _Jobs:
        def __init__(self, db: AsyncSession) -> None:
            self.db = db

        async def running(self, call: FigureDispatch) -> bool:
            return kept.running

        async def publish_figure(self, call: FigureDispatch, attachment: UUID) -> bool:
            kept.events.append("publish")
            kept.published.append(attachment)
            return kept.publishes

        async def close_job(self, owner: UUID, job: UUID, state: str, reason: str) -> None:
            kept.closed.append((state, reason))

    @asynccontextmanager
    async def detached() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            yield db

    @asynccontextmanager
    async def collecting(run_id: str) -> AsyncIterator[list[Treatment]]:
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

    async def file(decision: TurnDecision) -> None:
        kept.decisions.append(decision)

    async def store(
        call: FigureDispatch, data: bytes, mime_type: str, extension: str, title: str
    ) -> UUID:
        kept.events.append("store")
        kept.stored.append((data, mime_type, extension, title))
        return uuid4()

    async def ceilings(user_id: UUID, *, layer: str) -> None:
        kept.asked_ceilings.append((user_id, layer))

    async def generated(*args: object, **kwargs: object) -> ImageResult:
        kept.events.append("vendor")
        return GENERATED

    async def delivered(plan: ImagePlan, result: ImageResult) -> DeliveredImage:
        return DeliveredImage(result.data, result.mime_type, "png")

    async def read(*args: object, **kwargs: object) -> ModelChartReading:
        return _reading()

    monkeypatch.setattr(figure_runner, "FigureJobs", _Jobs)
    monkeypatch.setattr(figure_runner, "get_db_context", detached)
    monkeypatch.setattr(figure_runner, "consultation_collector", collecting)
    monkeypatch.setattr(figure_runner, "out_of_turn_spend", spending)
    monkeypatch.setattr(figure_runner, "record_decision_once", file)
    monkeypatch.setattr(figure_runner, "_store", store)
    monkeypatch.setattr(figure_runner, "enforce_usage_limit", ceilings)
    monkeypatch.setattr(figure_runner, "generate_image", generated)
    monkeypatch.setattr(figure_runner, "deliver_image", delivered)
    monkeypatch.setattr(figure_runner, "read_chart_selection", read)
    return kept


def _only(decisions: list[TurnDecision]) -> TurnDecision:
    assert len(decisions) == 1, "the act is filed once"
    return decisions[0]


async def test_an_image_is_kept_then_published_and_filed_under_its_spend_run(
    harness: _Harness,
) -> None:
    call = _image_call()
    run_id = assist_run_id(call.job)

    await figure_runner.run_writing_figure(call, _image_plan(), "fr")

    # Both ceilings are asked before the vendor is: the image is on the deployment's key.
    assert harness.asked_ceilings == [(call.owner, "writing_figure")]
    # The picture is titled by the person's own words, and kept before it is published.
    assert harness.stored == [(b"image-bytes", "image/png", "png", "Un phare au crépuscule")]
    assert harness.events == ["vendor", "store", "publish"]
    # An image reads nothing of the person's: its description is their request.
    assert harness.consultations == []
    assert harness.spend_runs == [(run_id, call.owner)]
    decision = _only(harness.decisions)
    assert (decision.run_id, decision.thread_id, decision.user_id) == (run_id, run_id, call.owner)
    assert (decision.source, decision.route) == (
        EffectSource.USER.value,
        WRITING_FIGURE_IMAGE_ROUTE,
    )
    assert decision.execution_mode == OUT_OF_TURN_EXECUTION_MODE
    assert decision.outcome is DecisionOutcome.ANSWERED and decision.started_at == STARTED
    assert harness.closed == []


async def test_a_chart_files_the_document_it_read_and_is_drawn_by_the_renderer(
    harness: _Harness,
) -> None:
    call = _chart_call()
    run_id = assist_run_id(call.job)

    await figure_runner.run_writing_figure(call, _chart_model(), "fr")

    assert [(row.tool_name, row.outcome, row.run_id) for row in harness.consultations] == [
        ("writing:document", "ok", run_id)
    ]
    assert {(row.source, row.user_id) for row in harness.consultations} == {
        ("user", str(call.owner))
    }
    # No image ceiling for a chart: its model call asks them itself at the structured door.
    assert harness.asked_ceilings == []
    data, mime_type, extension, title = harness.stored[0]
    assert data.startswith(PNG_MAGIC)
    assert (mime_type, extension, title) == ("image/png", "png", "Ventes")
    decision = _only(harness.decisions)
    assert (decision.route, decision.outcome) == (
        WRITING_FIGURE_CHART_ROUTE,
        DecisionOutcome.ANSWERED,
    )
    assert harness.spend_runs == [(run_id, call.owner)]


async def test_a_reading_that_states_a_figure_the_selection_does_not_is_refused_whole(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def invented(*args: object, **kwargs: object) -> ModelChartReading:
        return _reading(february="16")

    monkeypatch.setattr(figure_runner, "read_chart_selection", invented)

    await figure_runner.run_writing_figure(_chart_call(), _chart_model(), "fr")

    assert harness.stored == [] and harness.published == []
    assert harness.closed == [("failed", UNFAITHFUL)]
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED
    # The selection was read all the same: that stays said.
    assert [row.tool_name for row in harness.consultations] == ["writing:document"]


async def test_a_picture_kept_for_a_request_withdrawn_meanwhile_is_filed_interrupted(
    harness: _Harness,
) -> None:
    harness.publishes = False

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    # The image was paid for: it stays among the person's generated files.
    assert len(harness.stored) == 1
    assert _only(harness.decisions).outcome is DecisionOutcome.INTERRUPTED
    assert harness.closed == [("unknown", "writing_assist_unknown")]


async def test_a_request_that_lost_its_authority_spends_and_files_nothing(
    harness: _Harness,
) -> None:
    harness.running = False

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    assert harness.spend_runs == [] and harness.decisions == [] and harness.stored == []
    assert harness.asked_ceilings == []
    assert harness.closed == [("unknown", "writing_assist_unknown")]


async def test_an_image_the_vendor_did_not_draw_closes_with_a_code_never_its_words(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(*args: object, **kwargs: object) -> ImageResult:
        raise ImageGenerationError("the vendor quoted the description", status_code=400)

    monkeypatch.setattr(figure_runner, "generate_image", refused)

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    assert harness.closed == [("failed", figure_runner.IMAGE_FAILED)]
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED
    assert harness.stored == []


@pytest.mark.parametrize(
    ("limit_code", "expected"),
    [
        (INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, "writing_assist_instance_quota"),
        # The account's own ceiling carries no code: the historical plain refusal.
        (None, "writing_assist_account_quota"),
    ],
)
async def test_an_exhausted_ceiling_refuses_the_image_before_the_vendor_is_asked(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch, limit_code: str | None, expected: str
) -> None:
    asked: list[str] = []

    async def exhausted(user_id: UUID, *, layer: str) -> None:
        raise UsageLimitExceededError(error_code=limit_code)

    async def generated(*args: object, **kwargs: object) -> ImageResult:
        asked.append("vendor")
        return GENERATED

    monkeypatch.setattr(figure_runner, "enforce_usage_limit", exhausted)
    monkeypatch.setattr(figure_runner, "generate_image", generated)

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    assert asked == []
    assert harness.closed == [("failed", expected)]


async def test_a_generation_past_its_wall_clock_closes_unknown(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def never(*args: object, **kwargs: object) -> ImageResult:
        await asyncio.Event().wait()
        raise AssertionError("never drawn")

    monkeypatch.setattr(figure_runner, "generate_image", never)
    monkeypatch.setattr(ImagePlan, "timeout_seconds", lambda self: 0.01)

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    # Whether the vendor finished is not known: neither answered nor failed is claimed.
    assert harness.closed == [("unknown", "writing_assist_unknown")]
    assert _only(harness.decisions).outcome is DecisionOutcome.FAILED


async def test_an_image_the_vendor_delivered_outlives_its_wall_clock(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock bounds the vendor's calls; a paid image is then written and kept, unhurried."""

    async def slow_delivery(plan: ImagePlan, result: ImageResult) -> DeliveredImage:
        # Longer than the whole wall clock: the encoding of a paid image is never cut.
        await asyncio.sleep(0.2)
        return DeliveredImage(result.data, result.mime_type, "png")

    monkeypatch.setattr(figure_runner, "deliver_image", slow_delivery)
    monkeypatch.setattr(ImagePlan, "timeout_seconds", lambda self: 0.05)

    await figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr")

    assert harness.events == ["vendor", "store", "publish"]
    assert harness.closed == []
    assert _only(harness.decisions).outcome is DecisionOutcome.ANSWERED


async def test_a_cancelled_figure_is_filed_interrupted_and_closed(
    harness: _Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()

    async def waiting(*args: object, **kwargs: object) -> ImageResult:
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("never drawn")

    monkeypatch.setattr(figure_runner, "generate_image", waiting)
    task = asyncio.create_task(figure_runner.run_writing_figure(_image_call(), _image_plan(), "fr"))
    await asyncio.wait_for(entered.wait(), timeout=10)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert _only(harness.decisions).outcome is DecisionOutcome.INTERRUPTED
    assert harness.closed == [("unknown", "writing_assist_unknown")]

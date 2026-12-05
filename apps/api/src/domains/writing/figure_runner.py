"""Own one figure's generation: its accounting, its registers and its close.

The assists' road, for another product. A figure runs out of any turn, so it opens its own
accounting on the run its job names (the workspace's usage history reads that run), files
its act once by how it ended, and — for a chart, whose selection a model read — files the
document it read. An image reads nothing of the person's: its description is their own
request.

A picture that was produced is stored among the person's generated files BEFORE the job is
asked whether it may still publish: an image paid for is never lost to a request that timed
out or was withdrawn meanwhile.
"""

import asyncio
from functools import partial
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

import structlog

from src.core.constants import (
    WRITING_ASSIST_SLOT,
    WRITING_FIGURE_CHART_ROUTE,
    WRITING_FIGURE_IMAGE_ROUTE,
)
from src.core.exceptions import BaseAPIException
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.attachments.file_contracts import UploadMetadata
from src.domains.attachments.generated_publication import publish_generated_files
from src.domains.attachments.models import AttachmentContentType, AttachmentOrigin
from src.domains.image_generation.image_store import sanitize_alt_text
from src.domains.image_generation.providers.base import ImageGenerationError
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.writing.assist_jobs import assist_run_id
from src.domains.writing.assist_model import WritingModel
from src.domains.writing.assist_runner import failure_code, validation_codes
from src.domains.writing.figure_chart import draw_selection_chart
from src.domains.writing.figure_image import ImagePlan, deliver_image, generate_image
from src.domains.writing.figure_jobs import FigureDispatch, FigureJobs
from src.domains.writing.figure_model import read_chart_selection
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.proactive.tracking import out_of_turn_spend

logger = structlog.get_logger(__name__)

#: The layer the usage guard counts an image's admission under.
_USAGE_LAYER = "writing_figure"
#: The image model produced no picture.
IMAGE_FAILED = "writing_image_failed"
_CHART_MIME = "image/png"
_CHART_EXTENSION = "png"

#: A figure's plan: the image the person will get, or the slot that reads their selection.
FigurePlan = ImagePlan | WritingModel


async def _close(call: FigureDispatch, state: Literal["failed", "unknown"], reason: str) -> None:
    async with get_db_context() as db:
        await FigureJobs(db).close_job(call.owner, call.job, state, reason)


async def _file(call: FigureDispatch, run_id: str, outcome: DecisionOutcome) -> None:
    decision = out_of_turn_decision(
        run_id=run_id, user_id=call.owner, thread_id=run_id, source=EffectSource.USER.value
    )
    decision.route = (
        WRITING_FIGURE_IMAGE_ROUTE if call.command.kind == "image" else WRITING_FIGURE_CHART_ROUTE
    )
    decision.started_at = call.started_at
    decision.outcome = outcome
    await record_decision_once(decision)


async def _still_running(call: FigureDispatch) -> bool:
    async with get_db_context() as db:
        return await FigureJobs(db).running(call)


async def _store(
    call: FigureDispatch, data: bytes, mime_type: str, extension: str, title: str
) -> UUID:
    """Keep the picture among the person's generated files; return the file's identity."""
    async with get_db_context() as db:
        attachment = (
            await publish_generated_files(
                db,
                owner_id=call.owner,
                files=[
                    (
                        UploadMetadata(
                            filename=f"writing_{call.command.kind}_{uuid4()}.{extension}",
                            mime_type=mime_type,
                            content_type=AttachmentContentType.IMAGE,
                            suffix=f".{extension}",
                            origin=AttachmentOrigin.GENERATED_IMAGE,
                            title=sanitize_alt_text(title),
                        ),
                        data,
                    )
                ],
            )
        )[0]
        return attachment.id


async def _image(call: FigureDispatch, plan: ImagePlan, callback: TokenTrackingCallback) -> UUID:
    """Draw the image on the account's ceilings and keep it."""
    await enforce_usage_limit(call.owner, layer=_USAGE_LAYER)
    async with asyncio.timeout(plan.timeout_seconds()):
        generated = await generate_image(
            plan,
            call.command.description,
            user_id=str(call.owner),
            config={"callbacks": [callback]},
        )
    # Paid for from here on: no wall clock stands between the image and the person's files.
    delivered = await deliver_image(plan, generated)
    return await _store(
        call, delivered.data, delivered.mime_type, delivered.extension, call.command.description
    )


async def _chart(
    call: FigureDispatch,
    model: WritingModel,
    language: str,
    callback: TokenTrackingCallback,
    *,
    run_id: str,
    started: float,
) -> UUID:
    """Read the selection, hold the reading to it, draw the chart and keep it."""
    selection = call.command.selection
    assert selection is not None  # A chart command carries its data (``FigureCommand``).
    record_surface_consultations(
        surface=WRITING_ASSIST_SLOT,
        user_id=call.owner,
        opened=("document",),
        duration_ms=int((perf_counter() - started) * 1000),
        run_id=run_id,
    )
    reading = await read_chart_selection(
        selection, call.command.description, language, model, callback, owner=call.owner
    )
    chart = await asyncio.to_thread(draw_selection_chart, reading, selection, language)
    return await _store(call, chart.png, _CHART_MIME, _CHART_EXTENSION, chart.title)


async def _produce(
    call: FigureDispatch, plan: FigurePlan, language: str, *, run_id: str, started: float
) -> UUID:
    """Produce the picture inside the run's own accounting; return the file it was kept as."""
    async with (
        consultation_collector(run_id),
        out_of_turn_spend(run_id, call.owner, run_id) as tracker,
    ):
        if isinstance(plan, ImagePlan):
            return await _image(call, plan, TokenTrackingCallback(tracker, run_id))
        callback = TokenTrackingCallback(tracker, run_id, pricing_snapshot=plan.pricing)
        return await _chart(call, plan, language, callback, run_id=run_id, started=started)


async def _publish(call: FigureDispatch, attachment: UUID) -> DecisionOutcome:
    """Name the picture on its job; a job that no longer runs keeps its file and says so."""
    async with get_db_context() as db:
        published = await FigureJobs(db).publish_figure(call, attachment)
    if published:
        return DecisionOutcome.ANSWERED
    await _close(call, "unknown", "writing_assist_unknown")
    return DecisionOutcome.INTERRUPTED


async def _fail(call: FigureDispatch, error: Exception) -> None:
    """Close the job on the bounded reason of a failure, logged by its facts alone."""
    if isinstance(error, BaseAPIException):
        await _close(call, "failed", failure_code(error))
        return
    if isinstance(error, ImageGenerationError):
        # Codes alone: what a vendor said may quote the person's description.
        logger.warning(
            "writing_figure_image_failed",
            job_id=str(call.job),
            error_type=type(error).__name__,
            status_code=error.status_code,
            vendor_code=error.vendor_code,
        )
        await _close(call, "failed", IMAGE_FAILED)
        return
    logger.warning(
        "writing_figure_failed",
        job_id=str(call.job),
        kind=call.command.kind,
        error_type=type(error).__name__,
        validation_codes=validation_codes(error),
    )
    await _close(call, "failed", "writing_assist_failed")


async def run_writing_figure(call: FigureDispatch, plan: FigurePlan, language: str) -> None:
    """Produce one figure, or record a bounded reason why none was published.

    Args:
        call: The admitted request.
        plan: What admission decided: the image to draw, or the slot that reads the data.
        language: The person's backend-canonical language (a chart's words and headers).
    """
    run_id = assist_run_id(call.job)
    started = perf_counter()
    outcome: DecisionOutcome | None = None
    try:
        if not await _still_running(call):
            await _close(call, "unknown", "writing_assist_unknown")
            return
        outcome = DecisionOutcome.FAILED
        attachment = await _produce(call, plan, language, run_id=run_id, started=started)
        outcome = await _publish(call, attachment)
    except asyncio.CancelledError:
        outcome = DecisionOutcome.INTERRUPTED
        await write_through_cancellation(
            lambda: _close(call, "unknown", "writing_assist_unknown"),
            attempts=3,
            label=WRITING_ASSIST_SLOT,
        )
        raise
    except TimeoutError:
        await _close(call, "unknown", "writing_assist_unknown")
    except Exception as error:
        await _fail(call, error)
    finally:
        # A stop that lands while the act is filed stays a stop, once the act is filed.
        if outcome is not None and await write_through_cancellation(
            partial(_file, call, run_id, outcome), attempts=3, label=WRITING_ASSIST_SLOT
        ):
            raise asyncio.CancelledError


__all__ = ["IMAGE_FAILED", "FigurePlan", "run_writing_figure"]

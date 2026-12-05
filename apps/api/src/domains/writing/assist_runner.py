"""Own one out-of-turn generation, its accounting and its close."""

import asyncio
from functools import partial
from time import perf_counter
from typing import Literal

import structlog
from pydantic import ValidationError

from src.core.constants import INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, WRITING_ASSIST_SLOT
from src.core.exceptions import BaseAPIException, UsageLimitExceededError
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.writing.assist_jobs import WritingDispatch, WritingJobs, assist_run_id
from src.domains.writing.assist_model import (
    WritingModel,
    generate_writing_proposal,
    needs_word_passage,
    require_passage_fits,
)
from src.domains.writing.errors import refuse
from src.domains.writing.proposal_word import WordPassage, check_word_proposal, read_word_passage
from src.domains.writing.research import collect_writing_sources
from src.domains.writing.review_schemas import ProposedEdit
from src.domains.writing.service import WritingService
from src.domains.writing.word_source import NativeWordSource
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.structured_output_errors import StructuredOutputError
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.proactive.tracking import out_of_turn_spend

logger = structlog.get_logger(__name__)


async def _close(call: WritingDispatch, state: Literal["failed", "unknown"], reason: str) -> None:
    async with get_db_context() as db:
        await WritingJobs(db).fail(call, state, reason)


async def _file(call: WritingDispatch, run_id: str, outcome: DecisionOutcome) -> None:
    decision = out_of_turn_decision(
        run_id=run_id, user_id=call.owner, thread_id=run_id, source=EffectSource.USER.value
    )
    decision.route = WRITING_ASSIST_SLOT
    decision.started_at = call.started_at
    decision.outcome = outcome
    await record_decision_once(decision)


async def _running_source(call: WritingDispatch) -> tuple[bool, bytes | NativeWordSource | None]:
    """Whether the job may still publish, and the native source a Word edit is written on."""
    async with get_db_context() as db:
        status = await WritingJobs(db).read(call.owner, call.document, call.job)
        if status.state != "running" or not needs_word_passage(call):
            return status.state == "running", None
        return True, await WritingService(db).native_source(call.owner, call.snapshot)


async def _passage(
    call: WritingDispatch, model: WritingModel, source: bytes | NativeWordSource | None
) -> WordPassage | None:
    """Read the passage on a CPU worker and refuse what the model could not take, before any
    source is collected or the model is paid."""
    word: WordPassage | None = None
    if needs_word_passage(call):
        if source is None:
            refuse("writing_word_scope_conflict")
        word = await asyncio.to_thread(
            read_word_passage, source, call.snapshot.to_content(), call.anchor
        )
        if not any(paragraph.editable for paragraph in word.paragraphs):
            # Every paragraph is held (by the parser, a phrase or another author's revision).
            refuse("writing_word_locked")
    await asyncio.to_thread(require_passage_fits, call, model, word)
    return word


async def _check(call: WritingDispatch, word: WordPassage | None, proposal: ProposedEdit) -> None:
    """Refuse, before publication, a Word proposal its acceptance could not write."""
    if word is None or not proposal.word_edits:
        return
    await asyncio.to_thread(
        check_word_proposal,
        word,
        call.snapshot.to_content(),
        call.anchor,
        proposal,
        command_id=call.command.command_id,
    )


async def run_writing_assist(call: WritingDispatch, model: WritingModel, language: str) -> None:
    """Generate an inert proposal or record a bounded reason why none was published."""
    run_id = assist_run_id(call.job)
    started = perf_counter()
    outcome: DecisionOutcome | None = None
    try:
        running, source = await _running_source(call)
        if not running:
            await _close(call, "unknown", "writing_assist_unknown")
            return
        outcome = DecisionOutcome.FAILED
        word = await _passage(call, model, source)
        async with (
            consultation_collector(run_id),
            out_of_turn_spend(run_id, call.owner, run_id) as tracker,
        ):
            record_surface_consultations(
                surface=WRITING_ASSIST_SLOT,
                user_id=call.owner,
                opened=("document",),
                duration_ms=int((perf_counter() - started) * 1000),
                run_id=run_id,
            )
            callback = TokenTrackingCallback(tracker, run_id, pricing_snapshot=model.pricing)
            evidence = await collect_writing_sources(
                call.owner,
                run_id,
                language,
                call.command,
                passage=call.anchor.before,
                document_text=call.snapshot.text,
            )
            record_surface_consultations(
                surface=WRITING_ASSIST_SLOT,
                user_id=call.owner,
                opened=evidence.opened,
                failed=evidence.failed,
                duration_ms=int((perf_counter() - started) * 1000),
                run_id=run_id,
            )
            proposal = (
                await generate_writing_proposal(
                    call, model, language, evidence.evidence, callback, word
                )
            ).model_copy(update={"source_status": evidence.status})
        await _check(call, word, proposal)
        async with get_db_context() as db:
            published = await WritingJobs(db).publish(call, proposal)
        if published:
            outcome = DecisionOutcome.ANSWERED
        else:
            outcome = DecisionOutcome.INTERRUPTED
            await _close(call, "unknown", "writing_assist_unknown")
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
    except BaseAPIException as error:
        await _close(call, "failed", failure_code(error))
    except Exception as error:
        logger.warning(
            "writing_assist_failed",
            job_id=str(call.job),
            error_type=type(error).__name__,
            validation_codes=validation_codes(error),
        )
        await _close(call, "failed", "writing_assist_failed")
    finally:
        # A stop that lands while the act is filed stays a stop, once the act is filed.
        if outcome is not None and await write_through_cancellation(
            partial(_file, call, run_id, outcome), attempts=3, label=WRITING_ASSIST_SLOT
        ):
            raise asyncio.CancelledError


def failure_code(error: BaseAPIException) -> str:
    """Keep only an authored machine verdict, never the provider's prose."""
    detail = error.detail
    code = detail.get("error_code") if isinstance(detail, dict) else None
    if isinstance(error, UsageLimitExceededError):
        return (
            "writing_assist_instance_quota"
            if code == INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE
            else "writing_assist_account_quota"
        )
    return code if isinstance(code, str) and len(code) <= 48 else "writing_assist_failed"


def validation_codes(error: Exception) -> tuple[str, ...]:
    """Record validator codes without recording model text or untrusted field paths."""
    original = error.original_error if isinstance(error, StructuredOutputError) else error
    if not isinstance(original, ValidationError):
        return ()
    errors = original.errors(include_input=False, include_context=False, include_url=False)
    return tuple(sorted({item["type"] for item in errors}))

"""The one door of what the Media section's AI asks a model (lot H, the ADR-372 precedent).

A click asks a model on the instance's key, so whatever it is, it goes through here:

- what is already HELD is served first and costs nothing: no ceiling is asked, the answer
  carries no usage and says so (``held``);
- otherwise both ceilings are asked before any model (ADR-272), the spend is captured and
  billed to the account whatever happens (task type ``media_ai``), and the answer is kept for
  whoever asks the same thing next;
- every click's outcome is counted under closed labels (``media_ai_requests_total``) and told
  in the page's stable words (``errors.py``). This surface never replays an uncertain act:
  a new attempt requires an explicit gesture. The native provider policy alone owns safe
  transient transport retries (ADR-221).

A click is a context (``media_ai_click``): what the feature reads before asking — a guide, a
film — happens inside it (``MediaAIClick.read``), so a refusal there is counted too. No session
is held across the model's answer (ADR-304): the reads open and close their own.

What the click read is filed in the consultation register (surface ``media_ai``) once a model
was paid to write about it, under the run its decision is filed under; a kept answer asked no
model and files nothing (ADR-263; a non-reader until 2026-12-03).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from time import perf_counter
from typing import Literal, NoReturn, TypedDict
from uuid import UUID

import structlog
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, MEDIA_AI_TASK_TYPE
from src.core.exceptions import BaseAPIException
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.llm_usage import LLMUsage
from src.domains.media.ai.errors import MEDIA_AI_FAILED, MEDIA_AI_PAUSED, MEDIA_AI_QUOTA, refuse
from src.domains.media.ai.request_context import current_request, read_source
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.llm.token_capture import TokenCaptureHandler, captured_usage
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.observability.metrics_media import media_ai_requests_total
from src.infrastructure.proactive.tracking import (
    bill_captured_usage,
    capture_spend_on_failure,
    generate_proactive_run_id,
)

logger = structlog.get_logger(__name__)

#: The section's two slots: the curator (reasons, filters, briefs) and the translation.
MediaSlot = Literal["media_curator", "media_translation"]

#: What a click read, as the consultation register names it (surface ``media_ai``): tonight's
#: evening, the TV guide, TMDB's films, TMDB's series, and what « Why watch it » researched —
#: the public search that served (the person's Brave key or the instance's) and the pages read.
type MediaAISection = Literal["tonight", "guide", "film", "series", "brave", "searxng", "page"]

#: The register's surface of what a click read (``domains/shared/consultation_surfaces``).
MEDIA_AI_SURFACE = "media_ai"


@dataclass(slots=True)
class _Read:
    """What a click has read so far, filed only if a model is asked about it."""

    sections: dict[MediaAISection, None] = field(default_factory=dict)
    failed: dict[MediaAISection, None] = field(default_factory=dict)
    duration_ms: int = 0


class NoUsableAnswer(Exception):
    """The model answered, and nothing in it can be shown: a failure, told as one."""


class MediaAIFeature(StrEnum):
    """What a click of the section's AI asks (the ``feature`` label)."""

    TONIGHT = "tonight"
    SEARCH = "search"
    WHY = "why"
    TRANSLATE = "translate"


class MediaAIOutcome(StrEnum):
    """How a click ended (the ``outcome`` label, closed)."""

    OK = "ok"
    HELD = "held"
    EMPTY = "empty"
    QUOTA = "quota"
    PAUSED = "paused"
    REFUSED = "refused"
    #: The model was asked and gave nothing usable (or its call broke).
    FAILED = "failed"
    #: Something the click needed failed before any model was asked (a read, the store).
    ERROR = "error"
    ABANDONED = "abandoned"


@dataclass(frozen=True, slots=True)
class MediaAIRun:
    """What one model call of a click works with.

    Attributes:
        user_id: The account it runs for: it pays.
        language: The reader's language, canonical.
        slot: The slot that answers it, and what it is billed under.
        config: What the call hands the client: its callback captures the spend.
    """

    user_id: UUID
    language: str
    slot: MediaSlot
    config: RunnableConfig


@dataclass(frozen=True, slots=True)
class Answered[T]:
    """A click's answer and what it cost now; no usage when nothing was spent on it now."""

    value: T
    usage: LLMUsage | None
    #: Served from what was kept: no model was asked for it now.
    held: bool = False


@dataclass(frozen=True, slots=True)
class Kept[T: BaseModel]:
    """Where an answer is kept for whoever asks the same thing, and for how long.

    Attributes:
        key: Its Redis key, under a declared family (``cache/key_families.py``).
        model: What it is read back as.
        ttl_seconds: How long it is kept.
    """

    key: str
    model: type[T]
    ttl_seconds: int


class _Bill(TypedDict):
    """What a capture is billed under, on success as on failure."""

    user_id: UUID
    task_type: str
    target_id: str
    model_name: str
    source: str
    run_id: str
    llm_type: str


def slot_model(slot: str) -> str:
    """The model a slot resolves to now: what a capture prices."""
    return str(get_llm_config_for_agent(settings, slot).model)


async def _read_kept[T: BaseModel](kept: Kept[T]) -> T | None:
    """The kept answer, or ``None``: an unreadable store or entry is a miss, never an error."""
    try:
        raw = await (await get_redis_cache()).get(kept.key)
    except RedisError as error:
        logger.warning("media_ai_kept_unreadable", error_type=type(error).__name__)
        return None
    if raw is None:
        return None
    try:
        return kept.model.model_validate_json(raw)
    except ValidationError:
        # Written by another version of the answer: asked again, then overwritten.
        logger.debug("media_ai_kept_stale", model=kept.model.__name__)
        return None


async def _keep[T: BaseModel](kept: Kept[T], value: T) -> None:
    """Keep a paid answer; a store that refuses costs the next reader a new answer, nothing else."""
    try:
        await (await get_redis_cache()).set(
            kept.key, value.model_dump_json(), ex=max(1, kept.ttl_seconds)
        )
    except RedisError as error:
        logger.warning("media_ai_kept_unwritable", error_type=type(error).__name__)


class MediaAIClick:
    """One click of the section's AI, its outcome settled once (see ``media_ai_click``)."""

    def __init__(self, feature: MediaAIFeature) -> None:
        self.feature = feature
        self.outcome = MediaAIOutcome.ABANDONED
        #: A model is being asked: what breaks now is the model's call, not a read before it.
        self.asking = False
        self._read = _Read()

    async def read[T](self, work: Awaitable[T], *sections: MediaAISection) -> T:
        """Read what the model will be given, bounded like every source read of a click.

        Args:
            work: The read, through the section's own doors.
            sections: The catalogues it opens, as the register names them.

        Returns:
            What was read.
        """
        started = perf_counter()
        value = await read_source(work)
        self._read.duration_ms += int((perf_counter() - started) * 1000)
        self._read.sections = {**self._read.sections, **dict.fromkeys(sections)}
        return value

    def note(
        self,
        *,
        opened: tuple[MediaAISection, ...],
        failed: tuple[MediaAISection, ...] = (),
        duration_ms: int = 0,
    ) -> None:
        """Note what a read the click ran itself consulted, and what it could not.

        Args:
            opened: What it consulted (a search, the pages it asked for).
            failed: What of it could not be read: filed as failed, never as « nothing ».
            duration_ms: How long it took.
        """
        self._read.sections = {**self._read.sections, **dict.fromkeys(opened)}
        self._read.failed = {**self._read.failed, **dict.fromkeys(failed)}
        self._read.duration_ms += duration_ms

    async def held[T: BaseModel](self, kept: Kept[T]) -> Answered[T] | None:
        """The answer already kept, served before anything is read for a new one.

        Args:
            kept: Where an answer to the same question is kept.

        Returns:
            It, costing nothing now; None when nothing is kept.
        """
        value = await _read_kept(kept)
        if value is None:
            return None
        self.settle(MediaAIOutcome.HELD)
        return Answered(value, None, held=True)

    def settle(self, outcome: MediaAIOutcome) -> None:
        """Settle the outcome; the first one stands (a ceiling stays a ceiling once refused)."""
        if self.outcome is MediaAIOutcome.ABANDONED:
            self.outcome = outcome

    def without_a_model[T](self, value: T) -> Answered[T]:
        """An answer no model was asked for: nothing to ask about, nothing spent."""
        self.settle(MediaAIOutcome.EMPTY)
        return Answered(value, None)

    async def ask[T: BaseModel](
        self,
        *,
        user_id: UUID,
        language: str,
        slot: MediaSlot,
        work: Callable[[MediaAIRun], Awaitable[T]],
        kept: Kept[T] | None = None,
    ) -> Answered[T]:
        """Serve what is kept, else ask the slot once under both ceilings, billed and kept.

        Args:
            user_id: The account that clicked: it pays.
            language: The reader's language, canonical.
            slot: The slot the work asks.
            work: The model call, handed its run.
            kept: Where an answer to the same question is kept, when it may be shared.

        Returns:
            The answer and what it cost now.

        Raises:
            BaseAPIException: A ceiling closed (no model asked), or a refusal of the work.
        """
        if kept is not None:
            held = await self.held(kept)
            if held is not None:
                return held
        try:
            await enforce_usage_limit(user_id, layer=MEDIA_AI_TASK_TYPE)
            # The structured door asks the ceilings again: a race spent the last of the day.
            self.asking = True
            done = await _billed(self.feature, user_id, language, slot, work, read=self._read)
        except UsageLimitExceededError as limit:
            self._refuse_ceiling(limit)
        self.settle(MediaAIOutcome.OK)
        if kept is not None:
            await _keep(kept, done.value)
        return done

    def _refuse_ceiling(self, limit: UsageLimitExceededError) -> NoReturn:
        """Tell the instance's pause from the account's own ceiling."""
        if limit.error_code == INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE:
            self.settle(MediaAIOutcome.PAUSED)
            wait = (limit.headers or {}).get("Retry-After")
            refuse(MEDIA_AI_PAUSED, **({"retry_after": int(wait)} if wait else {}))
        self.settle(MediaAIOutcome.QUOTA)
        refuse(MEDIA_AI_QUOTA)


async def _file_read(read: _Read, *, user_id: UUID, run_id: str) -> None:
    """File what the click read, under the run its decision is filed under.

    Best-effort: a failed write is the register's to log. A cancellation delivered while the
    rows are written is raised again once they are, as the register's writes all do.
    """
    async with consultation_collector(run_id):
        record_surface_consultations(
            surface=MEDIA_AI_SURFACE,
            user_id=user_id,
            run_id=run_id,
            opened=tuple(read.sections),
            failed=tuple(read.failed),
            duration_ms=read.duration_ms,
        )


def _spent(capture: TokenCaptureHandler) -> bool:
    """Whether the provider reported anything spent: what bills the click and files its act."""
    return bool(
        capture.tokens_in
        or capture.tokens_out
        or capture.tokens_cache
        or capture.tokens_cache_write
    )


async def _billed[T](
    feature: MediaAIFeature,
    user_id: UUID,
    language: str,
    slot: MediaSlot,
    work: Callable[[MediaAIRun], Awaitable[T]],
    *,
    read: _Read,
) -> Answered[T]:
    """Run the work with its spend captured, billed to the account whatever happens.

    What the click read is filed whenever a model was paid, its answer usable or not.
    """
    execution = current_request()
    model = execution.owner.config.llm.model if execution else slot_model(slot)
    capture = TokenCaptureHandler(model)
    bill = _Bill(
        user_id=user_id,
        task_type=MEDIA_AI_TASK_TYPE,
        target_id=feature.value,
        model_name=model,
        source="user",
        run_id=(
            execution.owner.run_id
            if execution
            else generate_proactive_run_id(MEDIA_AI_TASK_TYPE, feature.value)
        ),
        llm_type=slot,
    )
    run = MediaAIRun(
        user_id=user_id,
        language=language,
        slot=slot,
        config=RunnableConfig(
            callbacks=[capture], metadata={"run_id": bill["run_id"], "user_id": str(user_id)}
        ),
    )
    try:
        async with capture_spend_on_failure(capture, **bill):
            value = await work(run)
    except BaseException:
        # Billed already, on the way out of the capture: only the register's write is left.
        if _spent(capture):
            await _file_read(read, user_id=user_id, run_id=bill["run_id"])
        raise
    finally:
        if execution and _spent(capture):
            execution.usage = captured_usage(capture, model)
    # The bill first: a cancellation reaching the register's write may lose a read, never a euro.
    await bill_captured_usage(capture, **bill)
    if _spent(capture):
        await _file_read(read, user_id=user_id, run_id=bill["run_id"])
    return Answered(value, captured_usage(capture, model) if _spent(capture) else None)


@asynccontextmanager
async def media_ai_click(feature: MediaAIFeature) -> AsyncIterator[MediaAIClick]:
    """One click, counted whatever happens, a failure told in the page's words.

    Args:
        feature: What the click asks.

    Yields:
        The click: the feature reads inside it, then answers through ``ask`` or
        ``without_a_model``.

    Raises:
        BaseAPIException: A refusal (a ceiling, a bound, a read the route refuses), or
            ``media_ai_failed`` when anything else went wrong: the type alone is logged,
            since what a provider or a model said may quote the person's words.
    """
    click = MediaAIClick(feature)
    started = perf_counter()
    try:
        yield click
    except BaseAPIException:
        click.settle(MediaAIOutcome.REFUSED)
        raise
    except Exception as failure:
        click.settle(MediaAIOutcome.FAILED if click.asking else MediaAIOutcome.ERROR)
        logger.warning(
            "media_ai_failed",
            feature=feature.value,
            outcome=click.outcome.value,
            error_type=type(failure).__name__,
        )
        refuse(MEDIA_AI_FAILED)
    finally:
        media_ai_requests_total.labels(feature=feature.value, outcome=click.outcome.value).inc()
        logger.info(
            "media_ai_done",
            feature=feature.value,
            outcome=click.outcome.value,
            duration_ms=int((perf_counter() - started) * 1000),
        )


__all__ = [
    "Answered",
    "Kept",
    "MediaAIClick",
    "MediaAIFeature",
    "MediaAIOutcome",
    "MediaAIRun",
    "MediaSlot",
    "NoUsableAnswer",
    "media_ai_click",
    "slot_model",
]

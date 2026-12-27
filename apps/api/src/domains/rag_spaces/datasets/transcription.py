"""A set of documents transcribed into one record type by the ``document_extraction`` slot.

Two kinds of call, both through the structured door: ONE decides the record type of the
set, from the opening of its documents; then each document is transcribed into it, a
window of whole lines per call. Code holds every transcription to its document
(``control.check_transcript``) and, where lines are missing, asks ONCE more for the window
that holds them, naming the lines. A repair is kept only when it holds at least as much of
the document and writes no more than the document does: one that drops records and calls
their lines page furniture is refused, and the first answer stands. A line still missing is
kept as the document writes it (``kept``): said, and never lost.

What a document ends as is said, never guessed: transcribed (with its check), or left,
with why — no text, a call that failed (a later attempt may succeed), an answer cut at the
output budget or declined (asked again, it would be again: ADR-275), a spend ceiling, the
time of the tool's step, which no call is started past (``launch_until``), or a length no
attempt could end within that time: such a document is refused before any call.

Calls run a bounded few at a time (``rag_dataset_concurrency``), first passes before
repairs: when time is short, every document is transcribed before any is refined. Nothing
is held across a call: the texts are read before, no session is open (ADR-304). Whose euros
these are is the caller's: its ``RunnableConfig`` carries the turn's tracker, and the door
asks both ceilings with the account it is given.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final
from uuid import UUID

import structlog
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import (
    DOCUMENT_EXTRACTION_LLM_TYPE,
    RAG_DATASET_DOCUMENT_ROUNDS,
    RAG_DATASET_WINDOW_CHARS_PER_CALL_SECOND,
    RAG_DATASET_WINDOW_CHARS_PER_OUTPUT_TOKEN,
    RAG_DATASET_WINDOW_MIN_CHARS,
)
from src.core.exceptions import UsageLimitExceededError
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.rag_spaces.datasets.control import Check, Transcript, check_transcript
from src.domains.rag_spaces.datasets.prompting import transcription_messages, type_messages
from src.domains.rag_spaces.datasets.record_type import (
    RecordType,
    TranscriptAnswer,
    merged,
    transcript_of,
    transcript_schema,
    usable,
)
from src.domains.rag_spaces.datasets.windows import Window, extracts_of, windows_of, wrapped_lines
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.structured_output import (
    StructuredOutputCallError,
    StructuredOutputError,
    get_structured_output_with_retry,
)
from src.infrastructure.observability.metrics_rag_spaces import rag_dataset_documents_total

logger = structlog.get_logger(__name__)

LLM_TYPE: Final = DOCUMENT_EXTRACTION_LLM_TYPE
#: An answer the door could not use is asked once more (measured 2026-12-23: 1 to 2
#: free-form answers out of 13 could not be read); a cut or declined one never is.
_ATTEMPTS: Final = 2


class Untranscribed(StrEnum):
    """Why a document has no transcription."""

    #: The document holds no text.
    EMPTY = "empty"
    #: A call failed (the provider raised): a later attempt may transcribe it.
    FAILED = "failed"
    #: An answer was cut at the output budget, declined or unusable.
    REFUSED = "refused"
    #: A spend ceiling stood in the way.
    USAGE_LIMIT = "usage_limit"
    #: The time of the tool's step was too short to start it.
    OUT_OF_TIME = "out_of_time"
    #: The document has more windows than can be started in that time: no call was made.
    TOO_LONG = "too_long"


@dataclass(frozen=True, slots=True)
class Source:
    """A document to transcribe.

    Attributes:
        document_id: Its identifier, as a listing gives it.
        filename: Its display name.
        space_name: The knowledge space it belongs to.
        text: Its whole text.
    """

    document_id: str
    filename: str
    space_name: str
    text: str


@dataclass(frozen=True, slots=True)
class Transcription:
    """What became of one document.

    Attributes:
        source: The document.
        transcript: Its transcription; None when it was left.
        check: What the transcription holds of the document; None when it was left.
        left: Why it has no transcription; None when it has one.
        repaired: Whether a repair was asked and kept.
        kept: The lines the transcription does not hold and nobody accounted for, as the
            document writes them, in its order; one it repeats (the footer of each page)
            is kept once.
    """

    source: Source
    transcript: Transcript | None = None
    check: Check | None = None
    left: Untranscribed | None = None
    repaired: bool = False
    kept: tuple[str, ...] = ()


def outcome_of(result: Transcription) -> str:
    """What became of one document, as it is counted.

    Args:
        result: What a run returned for it.

    Returns:
        The reason it was left untranscribed; else ``unresolved`` when lines of it are kept
        as written, its transcription holding them nowhere, ``repaired`` when one repair
        made it whole, ``whole`` when the first answer held it.
    """
    if result.left is not None:
        return result.left.value
    if result.check is not None and result.check.unresolved:
        return "unresolved"
    return "repaired" if result.repaired else "whole"


def window_chars() -> int:
    """The most characters of a document one transcription call reads.

    Returns:
        The configured window, held to what the slot can write back in ONE call (a
        transcription writes about as much as it reads): within its output budget, and
        within its call time. Never below the smallest window.
    """
    slot = get_llm_config_for_agent(settings, LLM_TYPE)
    size = float(settings.rag_dataset_window_chars)
    if slot.max_tokens:
        size = min(size, slot.max_tokens * RAG_DATASET_WINDOW_CHARS_PER_OUTPUT_TOKEN)
    if slot.timeout_seconds:
        size = min(size, slot.timeout_seconds * RAG_DATASET_WINDOW_CHARS_PER_CALL_SECOND)
    return max(RAG_DATASET_WINDOW_MIN_CHARS, int(size))


def _provider() -> str:
    return get_llm_config_for_agent(settings, LLM_TYPE).provider


async def _checked(
    text: str, pieces: Sequence[Transcript], furniture: frozenset[int] = frozenset()
) -> Check:
    """Hold a document's transcription, its windows as one, to its text.

    Off the event loop: the check reads the whole text against every value (measured: 50 ms
    for a full window, 130 ms for two), which would hold every other request of the worker.
    """
    return await asyncio.to_thread(check_transcript, text, merged(pieces), furniture)


async def decide_record_type(
    purpose: str, texts: Sequence[str], *, user_id: UUID, config: RunnableConfig | None
) -> RecordType:
    """Decide the ONE record type the documents of a set are transcribed into.

    Args:
        purpose: What the records will serve: it tells what kind of thing a record is.
        texts: The whole text of each document of the set.
        user_id: The account the call is billed to; both ceilings see it.
        config: The caller's ``RunnableConfig``: the tracker its euros reach.

    Returns:
        The record type, safe to build a schema from.

    Raises:
        UnusableRecordType: The decided type names no record field, or more fields than a
            schema carries.
        StructuredOutputError: The call failed, or its answer was cut, declined or unusable.
        UsageLimitExceededError: A spend ceiling stood in the way.
    """
    extracts = extracts_of(
        texts,
        count=settings.rag_dataset_type_extracts,
        chars=settings.rag_dataset_type_extract_chars,
    )
    decided = await get_structured_output_with_retry(
        llm=get_llm(LLM_TYPE),
        messages=type_messages(purpose, extracts),
        schema=RecordType,
        provider=_provider(),
        node_name=LLM_TYPE,
        config=config,
        max_retries=_ATTEMPTS,
        user_id=user_id,
    )
    return usable(decided)


@dataclass(slots=True)
class _Run:
    """One set's transcription: what every call of it shares."""

    llm: BaseChatModel
    provider: str
    record_type: RecordType
    schema: type[TranscriptAnswer]
    purpose: str
    user_id: UUID
    config: RunnableConfig | None
    window: int
    #: The most windows one document may have: more could not all be started in time.
    max_windows: int
    gate: asyncio.Semaphore
    launch_until: float | None
    clock: Callable[[], float]
    #: Set once a spend ceiling refused a call: nothing more is started.
    stopped: Untranscribed | None = None
    calls: int = 0
    repairs: Counter[str] = field(default_factory=Counter)

    async def ask(
        self, document: str, missing: Sequence[tuple[int, str]] = ()
    ) -> TranscriptAnswer | Untranscribed:
        """One call: a window's transcription, or why there is none."""
        async with self.gate:
            if self.stopped is not None:
                return self.stopped
            if self.launch_until is not None and self.clock() > self.launch_until:
                return Untranscribed.OUT_OF_TIME
            self.calls += 1
            try:
                return await get_structured_output_with_retry(
                    llm=self.llm,
                    messages=transcription_messages(
                        self.record_type, self.purpose, document, missing
                    ),
                    schema=self.schema,
                    provider=self.provider,
                    node_name=LLM_TYPE,
                    config=self.config,
                    max_retries=_ATTEMPTS,
                    user_id=self.user_id,
                )
            except UsageLimitExceededError:
                self.stopped = Untranscribed.USAGE_LIMIT
                return self.stopped
            except StructuredOutputCallError as failure:
                logger.warning(
                    "document_dataset_call_failed",
                    error_type=type(failure.original_error or failure).__name__,
                )
                return Untranscribed.FAILED
            except StructuredOutputError as refusal:
                logger.warning("document_dataset_answer_refused", kind=type(refusal).__name__)
                return Untranscribed.REFUSED
            # Whatever else a call raises is one document's failure: said, never fatal to
            # the others.
            except Exception as failure:  # noqa: BLE001
                logger.warning("document_dataset_call_failed", error_type=type(failure).__name__)
                return Untranscribed.FAILED

    async def first_pass(self, windows: Sequence[Window]) -> list[Transcript] | Untranscribed:
        """Every window's transcription, or why the document has none."""
        async with asyncio.TaskGroup() as group:
            asked = [group.create_task(self.ask(window.text)) for window in windows]
        pieces: list[Transcript] = []
        for task in asked:
            answer = task.result()
            if isinstance(answer, Untranscribed):
                return answer
            pieces.append(transcript_of(answer)[0])
        return pieces

    async def document(self, source: Source) -> Transcription:
        """Transcribe one document, check it, and repair where lines are missing."""
        lines = wrapped_lines(source.text, self.window)
        if not lines:
            return Transcription(source, left=Untranscribed.EMPTY)
        windows = windows_of(lines, self.window)
        if len(windows) > self.max_windows:
            return Transcription(source, left=Untranscribed.TOO_LONG)
        pieces = await self.first_pass(windows)
        if isinstance(pieces, Untranscribed):
            return Transcription(source, left=pieces)
        text = "\n".join(lines)
        check = await _checked(text, pieces)
        furniture: frozenset[int] = frozenset()
        repaired = False
        for at, window in enumerate(windows):
            missing = [number for number in check.missing if window.holds(number)]
            if not missing:
                continue
            answer = await self.ask(window.text, [(number, lines[number]) for number in missing])
            if isinstance(answer, Untranscribed):
                self.repairs["unanswered"] += 1
                continue
            piece, declared = transcript_of(answer)
            # A line is page furniture only if it was listed: the answer names no other.
            furniture |= declared & frozenset(missing)
            candidate = [*pieces[:at], piece, *pieces[at + 1 :]]
            again = await _checked(text, candidate, furniture)
            if again.held >= check.held and len(again.unwritten) <= len(check.unwritten):
                pieces, check, repaired = candidate, again, True
                self.repairs["kept"] += 1
            else:
                check = await _checked(text, pieces, furniture)
                self.repairs["refused"] += 1
        return Transcription(
            source,
            transcript=merged(pieces),
            check=check,
            repaired=repaired,
            kept=tuple(dict.fromkeys(lines[number].strip() for number in check.unresolved)),
        )


async def transcribe_documents(
    sources: Sequence[Source],
    record_type: RecordType,
    purpose: str,
    *,
    user_id: UUID,
    config: RunnableConfig | None,
    launch_until: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[Transcription]:
    """Transcribe each document of a set into its record type, and check each.

    Args:
        sources: The documents, already read.
        record_type: The set's record type (``decide_record_type``).
        purpose: What the records will serve.
        user_id: The account the calls are billed to; both ceilings see it.
        config: The caller's ``RunnableConfig``: the tracker its euros reach.
        launch_until: The instant, on ``clock``, past which no call is started: what was
            not started by then is left, and said. None starts every call.
        clock: A monotonic clock, in seconds.

    Returns:
        What became of each document, in the order given.
    """
    if not sources:
        return []
    started = clock()
    run = _Run(
        llm=get_llm(LLM_TYPE),
        provider=_provider(),
        record_type=record_type,
        schema=transcript_schema(record_type),
        purpose=purpose,
        user_id=user_id,
        config=config,
        window=window_chars(),
        max_windows=settings.rag_dataset_concurrency * RAG_DATASET_DOCUMENT_ROUNDS,
        gate=asyncio.Semaphore(settings.rag_dataset_concurrency),
        launch_until=launch_until,
        clock=clock,
    )
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(run.document(source)) for source in sources]
    results = [task.result() for task in tasks]
    for result in results:
        rag_dataset_documents_total.labels(outcome=outcome_of(result)).inc()
    left = Counter(result.left.value for result in results if result.left is not None)
    logger.info(
        "document_dataset_transcribed",
        documents=len(results),
        transcribed=len(results) - sum(left.values()),
        left=dict(left),
        calls=run.calls,
        repairs=dict(run.repairs),
        unresolved_lines=sum(len(result.kept) for result in results),
        seconds=round(clock() - started, 1),
    )
    return results


__all__ = [
    "LLM_TYPE",
    "Source",
    "Transcription",
    "Untranscribed",
    "decide_record_type",
    "transcribe_documents",
    "window_chars",
]

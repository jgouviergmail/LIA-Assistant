"""Documents transcribed into a dataset — what an artefact made from whole documents reads.

A request about EVERYTHING a set of documents gives (every line of every invoice, every
decision of every meeting) cannot be served from excerpts, nor by a model copying thirteen
documents' figures into the request of a page (measured 2026-12-23: most were left out).
``extract_documents_data_tool`` transcribes each document WHOLE into one record type,
holds every transcription to its document by code, keeps the dataset under a reference
and says what it holds: counts and the check's verdict for every document, the records
themselves when they are few, a sample when they are many.

The tool reads the bound of its own step: it starts no model call it could not finish
before it, and names the documents it left, which a later call adds to the same dataset
(``dataset``). A dataset never says more than its transcriptions: a document that failed,
was refused, or ran out of time is in ``not_transcribed`` with why, never in the data.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Final
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.core.constants import DOCUMENT_EXTRACTION_LLM_TYPE, LLM_RUN_BOUND_MARGIN_SECONDS
from src.core.exceptions import UsageLimitExceededError
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.agents.constants import AGENT_DOCUMENT
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.documents.dataset_manifest import (
    EXTRACT_DATASET_DESCRIPTION,
    EXTRACT_DOCUMENT_IDS_DESCRIPTION,
    EXTRACT_DOCUMENTS_DESCRIPTION,
    EXTRACT_PURPOSE_DESCRIPTION,
    EXTRACT_TOOL_NAME,
)
from src.domains.agents.orchestration.step_timeouts import compute_step_timeout
from src.domains.agents.tools.asked_documents import asked_documents
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.dataset_reading import (
    carried_bytes,
    left_by_the_check,
    told_by_document,
)
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.rag_spaces.datasets.dataset import Dataset, document_data
from src.domains.rag_spaces.datasets.material import artefact_data, told_whole
from src.domains.rag_spaces.datasets.record_type import RecordType, UnusableRecordType
from src.domains.rag_spaces.datasets.store import keep_dataset, new_reference, read_dataset
from src.domains.rag_spaces.datasets.transcription import (
    Source,
    Untranscribed,
    decide_record_type,
    transcribe_documents,
)
from src.domains.rag_spaces.document_text import DocumentText
from src.infrastructure.llm.structured_output import StructuredOutputError

logger = structlog.get_logger(__name__)

TOOL_NAME: Final = EXTRACT_TOOL_NAME
#: How many records and remarks of one document a large dataset's result shows.
_SAMPLE_ITEMS: Final = 5
#: What a call that transcribed nothing fails with, the first reason met in this order.
_NOTHING_CODES: Final[Mapping[Untranscribed, ToolErrorCode]] = {
    Untranscribed.USAGE_LIMIT: ToolErrorCode.RATE_LIMIT_EXCEEDED,
    Untranscribed.OUT_OF_TIME: ToolErrorCode.TIMEOUT,
    Untranscribed.FAILED: ToolErrorCode.EXTERNAL_API_ERROR,
    Untranscribed.REFUSED: ToolErrorCode.EXTERNAL_API_ERROR,
    Untranscribed.TOO_LONG: ToolErrorCode.CONSTRAINT_VIOLATION,
    Untranscribed.EMPTY: ToolErrorCode.EMPTY_RESULT,
}
#: What a document too long for the transcription is read with instead.
_TOO_LONG_SAID: Final = (
    "too long to be transcribed into records: read it whole with read_user_document_tool"
)
#: What tells why documents were left (technical English, ADR-256).
_NOTHING_SAID: Final[Mapping[Untranscribed, str]] = {
    Untranscribed.USAGE_LIMIT: "a spending ceiling refused the transcription: try later",
    Untranscribed.OUT_OF_TIME: "the time of the call ran out before it could start: call again",
    Untranscribed.FAILED: "the model call failed: a later call may succeed",
    Untranscribed.REFUSED: (
        "the answer was cut at the model's output budget or declined: the same call "
        "would end the same way"
    ),
    Untranscribed.TOO_LONG: _TOO_LONG_SAID,
    Untranscribed.EMPTY: "the documents hold no text",
}


def _launch_until(started: float) -> float:
    """The instant past which no model call is started.

    The step that runs the tool waits ``compute_step_timeout``; a call started later than
    one whole call of the slot before that bound, less the margin of the work around the
    calls, could be cut with everything the tool has paid for.
    """
    bound = compute_step_timeout(TOOL_NAME, None)
    call = llm_call_timeout_seconds(DOCUMENT_EXTRACTION_LLM_TYPE)
    return started + bound - LLM_RUN_BOUND_MARGIN_SECONDS - call


async def _record_type(
    base: Dataset | None,
    purpose: str,
    sources: Sequence[Source],
    owner: UUID,
    config: RunnableConfig | None,
) -> RecordType | UnifiedToolOutput:
    """The record type the documents are transcribed into, or why none could be decided."""
    if base is not None:
        return base.record_type
    try:
        return await decide_record_type(
            purpose, [source.text for source in sources], user_id=owner, config=config
        )
    except UsageLimitExceededError:
        return UnifiedToolOutput.failure(
            message="A spending ceiling refused the transcription: nothing was transcribed.",
            error_code=ToolErrorCode.RATE_LIMIT_EXCEEDED.value,
        )
    except UnusableRecordType:
        return UnifiedToolOutput.failure(
            message=(
                "No record type could be decided for these documents: say in purpose what "
                "ONE record is. Nothing was transcribed."
            ),
            error_code=ToolErrorCode.INVALID_RESPONSE_FORMAT.value,
        )
    except StructuredOutputError as failure:
        logger.warning("document_dataset_type_failed", kind=type(failure).__name__)
        return UnifiedToolOutput.failure(
            message="The record type could not be decided. Nothing was transcribed.",
            error_code=ToolErrorCode.EXTERNAL_API_ERROR.value,
        )


def _nothing_transcribed(left: Mapping[str, Untranscribed]) -> UnifiedToolOutput:
    """The failure of a call that transcribed nothing: how many documents, for each reason."""
    met = [reason for reason in _NOTHING_CODES if reason in left.values()]
    said = "; ".join(
        f"{sum(1 for given in left.values() if given is reason)} document(s): "
        f"{_NOTHING_SAID[reason]}"
        for reason in met
    )
    return UnifiedToolOutput.failure(
        message=f"No document was transcribed. {said}.",
        error_code=_NOTHING_CODES[met[0]].value,
    )


def _view(dataset: Dataset) -> dict[str, Any]:
    """What the result shows of a dataset: every record when they are few, else a sample.

    Every document is always named with its counts, those of what the check found included;
    the dataset kept under the reference is whole either way.
    """
    documents = dataset.payload()["documents"]
    # ONE notion of a small dataset: the result shows every record exactly when the
    # writer of an artefact would be handed all of them.
    whole = told_whole(artefact_data(dataset), limit_chars=settings.rag_dataset_inline_chars)
    shown: list[dict[str, Any]] = []
    for document in documents:
        records, remarks = document.pop("records"), document.pop("remarks")
        entry = {
            **document,
            "unresolved": len(document["unresolved"]),
            "unwritten": len(document["unwritten"]),
            "record_count": len(records),
            "remark_count": len(remarks),
        }
        if whole:
            entry |= {"records": records, "remarks": remarks}
        shown.append(entry)
    view: dict[str, Any] = {"documents": shown, "shown": "all" if whole else "sample"}
    if not whole:
        first = next((d for d in dataset.documents if d.records), dataset.documents[0])
        sampled = first.model_dump(mode="json")
        view["sample"] = {
            "document_id": first.document_id,
            "filename": first.filename,
            "records": sampled["records"][:_SAMPLE_ITEMS],
            "remarks": sampled["remarks"][:_SAMPLE_ITEMS],
        }
    return view


def _said(
    dataset: Dataset, data: Mapping[str, Any], not_transcribed: Sequence[Mapping[str, str]]
) -> str:
    """The header of a result: the counts, what the check left, and how to go on.

    The reference is in the data alone, told for what it is: said in these words, an answer
    gave it to the person (measured 2026-12-25).
    """
    said = [
        f"{len(dataset.documents)} document(s) transcribed into {dataset.record_count} "
        f"record(s) and {dataset.remark_count} remark(s)."
    ]
    if gaps := told_by_document(data):
        said.append(gaps)
    said.append(
        "The records are in documents."
        if data["shown"] == "all"
        else "sample shows the first records of one document."
    )
    said.append(
        "dataset is the reference the whole data is kept under: tools read it, the person "
        "never sees it."
    )
    if not_transcribed:
        said.append(
            f"{len(not_transcribed)} document(s) asked are not in the dataset "
            "(not_transcribed says why). Those left for out_of_time, failed or usage_limit "
            "can be added: call again with their document_ids and this dataset."
        )
    if any(left["reason"] == Untranscribed.TOO_LONG for left in not_transcribed):
        said.append(f"A document left for too_long is {_TOO_LONG_SAID}.")
    return " ".join(said)


def _output(dataset: Dataset, not_transcribed: Sequence[dict[str, str]]) -> UnifiedToolOutput:
    """The result of a call that transcribed documents."""
    record_type = dataset.record_type.model_dump()
    data: dict[str, Any] = {
        "dataset": dataset.reference,
        "record_is": record_type["record_is"],
        "document_fields": record_type["document_fields"],
        "record_fields": record_type["record_fields"],
        **_view(dataset),
        "document_count": len(dataset.documents),
        "record_count": dataset.record_count,
        "remark_count": dataset.remark_count,
        # What the data weighs where a page carries it: what a page's bound is read against.
        "data_bytes": carried_bytes(artefact_data(dataset)),
        **left_by_the_check(dataset.documents),
        # The marker a request for everything reads (ADR-336): documents asked are missing.
        "truncated": bool(not_transcribed),
    }
    if not_transcribed:
        data["not_transcribed"] = list(not_transcribed)
    return UnifiedToolOutput.data_success(
        message=_said(dataset, data, not_transcribed), structured_data=data
    )


async def _base(owner: UUID, reference: str) -> Dataset | UnifiedToolOutput | None:
    """The dataset documents are added to: None for a new one, a failure for no such one."""
    if not reference:
        return None
    kept = await read_dataset(owner, reference)
    if kept is None:
        return UnifiedToolOutput.failure(
            message=(
                "No dataset has this reference (a dataset is kept for a limited time): "
                "call again without dataset to make a new one. Nothing was transcribed."
            ),
            error_code=ToolErrorCode.NOT_FOUND.value,
        )
    return kept


@dataclass(frozen=True, slots=True)
class _Made:
    """What a call made.

    Attributes:
        dataset: The dataset to keep: a new one, or the one the documents were added to.
        left: The documents read that it does not hold, each with why.
    """

    dataset: Dataset
    left: dict[str, Untranscribed]


async def _transcribed(
    read: Sequence[DocumentText],
    base: Dataset | None,
    purpose: str,
    *,
    owner: UUID,
    config: RunnableConfig | None,
    launch_until: float,
) -> _Made | UnifiedToolOutput:
    """Transcribe the documents read into a dataset, or say why none was.

    Args:
        read: The documents, with their text.
        base: The dataset they are added to; None makes a new one.
        purpose: What the data is for, when a new dataset is made.
        owner: The account the calls are billed to.
        config: The turn's ``RunnableConfig``: the tracker its euros reach.
        launch_until: The instant past which no model call is started.

    Returns:
        The dataset and the documents left, or the failure to return as is.
    """
    sources = [
        Source(document.document_id, document.filename, document.space_name, document.text)
        for document in read
    ]
    if not any(source.text.strip() for source in sources):
        # No record type is decided on documents that say nothing.
        blank = (source.document_id for source in sources)
        return _nothing_transcribed(dict.fromkeys(blank, Untranscribed.EMPTY))
    record_type = await _record_type(base, purpose, sources, owner, config)
    if isinstance(record_type, UnifiedToolOutput):
        return record_type
    dataset = base
    if dataset is None:
        dataset = Dataset(reference=new_reference(), purpose=purpose, record_type=record_type)
    results = await transcribe_documents(
        sources,
        record_type,
        # A dataset keeps the purpose it was made for: its documents are of one making.
        dataset.purpose,
        user_id=owner,
        config=config,
        launch_until=launch_until,
    )
    left = {result.source.document_id: result.left for result in results if result.left}
    documents = [document_data(result) for result in results if result.left is None]
    if not documents:
        return _nothing_transcribed(left)
    return _Made(dataset.with_documents(documents), left)


def _not_transcribed(
    refused: Mapping[str, object], left: Mapping[str, Untranscribed]
) -> list[dict[str, str]]:
    """The documents asked that the dataset does not hold: those not read, then those left."""
    return [
        {"document_id": given, "reason": str(why)}
        for given, why in (*refused.items(), *left.items())
    ]


@connector_tool(
    name="extract_documents_data",
    agent_name=AGENT_DOCUMENT,
    category="expensive",
    # A document tool's own burst bound: transcribing a set is of that family, and the
    # account's and the instance's ceilings bound what it spends.
    rate_limit_max_calls=lambda: settings.document_generation_rate_limit_calls,
    rate_limit_window_seconds=lambda: settings.document_generation_rate_limit_window,
)
async def extract_documents_data_tool(
    document_ids: Annotated[list[str], EXTRACT_DOCUMENT_IDS_DESCRIPTION],
    purpose: Annotated[str, EXTRACT_PURPOSE_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    dataset: Annotated[str, EXTRACT_DATASET_DESCRIPTION] = "",
) -> UnifiedToolOutput:
    """Transcribe documents into a dataset (see ``EXTRACT_DOCUMENTS_DESCRIPTION``).

    Args:
        document_ids: The documents, as a listing or a search excerpt names them.
        purpose: What the data is for: it tells what one record is.
        runtime: LangChain tool runtime.
        dataset: The reference of a dataset to add the documents to; empty makes one.

    Returns:
        UnifiedToolOutput with the dataset's reference, its record type, every document
        with its counts and what the check found, the records or a sample of them, and
        ``not_transcribed`` naming the documents left, with why.
    """
    started = time.monotonic()
    if not purpose.strip():
        return UnifiedToolOutput.failure(
            message="purpose is required: say what the data is for (what ONE record is).",
            error_code=ToolErrorCode.MISSING_REQUIRED_PARAM.value,
        )
    asked = await asked_documents(runtime, TOOL_NAME, document_ids, done="transcribed")
    if isinstance(asked, UnifiedToolOutput):
        return asked
    owner = UUID(asked.user_id)
    base = await _base(owner, dataset.strip())
    if isinstance(base, UnifiedToolOutput):
        return base
    made = await _transcribed(
        asked.read,
        base,
        purpose,
        owner=owner,
        config=runtime.config if runtime else None,
        launch_until=_launch_until(started),
    )
    if isinstance(made, UnifiedToolOutput):
        return made
    await keep_dataset(owner, made.dataset)
    logger.info(
        "documents_data_extracted",
        user_id=asked.user_id,
        documents=len(made.dataset.documents),
        left=len(made.left),
        not_read=len(asked.refused),
        records=made.dataset.record_count,
        extended=base is not None,
        seconds=round(time.monotonic() - started, 1),
    )
    return _output(made.dataset, _not_transcribed(asked.refused, made.left))


# The loop binds this schema, never the manifest: one wording for both.
extract_documents_data_tool.description = EXTRACT_DOCUMENTS_DESCRIPTION

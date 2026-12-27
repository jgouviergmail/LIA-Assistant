"""LangChain tool for AI document generation (ADR-226).

Mirrors ``image_generation_tools.py``: runtime context extraction, the
capability's effective state (deployment flag AND operator switch — unlike
images, no per-user opt-in), validated inputs, dedicated internal LLM (via
``DocumentGenerationService``), Attachment storage (TTL cleanup),
pending-store card delivery, honest failure semantics — a failure after the
paid LLM call returns an explicit error, never a phantom success.
"""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Annotated, Any, Final

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.core.document_preferences import DocumentPreferences, document_preferences
from src.core.i18n import normalize_language
from src.domains.agents.constants import AGENT_DOCUMENT_GENERATION
from src.domains.agents.context.runtime_context import (
    LiaRuntimeContext,
    tool_runtime_context,
    tool_user_id_str,
)
from src.domains.agents.document_generation.catalogue_manifests import (
    DOCUMENT_SOURCE_DATASET_DESCRIPTION,
)
from src.domains.agents.tools.dataset_reading import (
    ReadDataset,
    built_on_said,
    read_artefact_dataset,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.source_material import SourceMaterial, handed_said, source_text
from src.domains.agents.tools.tool_registry import registered_tool
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.document_generation.dataset_tables import TablesFilled
from src.domains.document_generation.illustrations import IllustrationReport
from src.domains.document_generation.schemas import DocumentType
from src.domains.document_generation.service import (
    DocumentBuiltOn,
    DocumentOutputTruncatedError,
    GeneratedDocumentResult,
    generate_document_for_user,
)
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.shared.artefact_fields import RECORDS, REMARKS
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

if TYPE_CHECKING:
    from src.domains.users.models import User

logger = get_logger(__name__)

#: Which documents of a dataset a document is told by when its tables keep some of them.
_IN_ITS_TABLES: Final = "the ones its tables take rows from"


async def _load_user(user_id: uuid.UUID) -> User | None:
    """Load the user row (module-level seam for tests).

    Args:
        user_id: The authenticated user's id.

    Returns:
        The ``User`` row, or ``None`` when it does not exist.
    """
    from src.domains.users.models import User
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        return await db.get(User, user_id)


async def _preferences_of(user: User) -> DocumentPreferences:
    """What the person asked of their documents, read once per generation.

    An illustration is an image generation: it needs the person's own opt-in
    AND the operator's switch, and the instance is asked only when the person
    said yes.

    Args:
        user: The loaded account.

    Returns:
        The stored choices, read through their one door, and whether images may be made.
    """
    images_allowed = bool(user.image_generation_enabled) and await is_capability_enabled(
        PlatformCapability.IMAGE_GENERATION
    )
    return document_preferences(
        illustrations=user.document_illustrations,
        animations=user.document_animations,
        images_allowed=images_allowed,
        image_quality=user.image_generation_default_quality,
        image_size=user.image_generation_default_size,
    )


def _illustration_note(report: IllustrationReport) -> str:
    """What became of the pictures, told to the model by their facts (ADR-256, ADR-303).

    Args:
        report: The document's illustration report.

    Returns:
        A sentence for the tool message, empty when no picture was asked for.
    """
    if report.requested == 0:
        return ""
    if report.skipped == "usage_limit":
        return (
            f" Its {report.requested} illustration(s) were not drawn: the usage limit is "
            "reached, and the document was laid out without them."
        )
    if report.skipped == "model_not_served":
        return (
            f" Its {report.requested} illustration(s) were not drawn: no image model is "
            "available, and the document was laid out without them."
        )
    if not report.failures:
        return f" It carries {report.drawn} illustration(s)."
    reasons = ", ".join(sorted(set(report.failures)))
    return (
        f" {report.drawn} of {report.requested} illustrations were drawn; the others failed "
        f"({reasons}) and the document was laid out without them."
    )


def _data_shown(read: ReadDataset, tables: TablesFilled) -> tuple[str, dict[str, Any]]:
    """What a document built on a dataset shows of it, said and counted (ADR-185, ADR-256).

    A document is built on ALL the data only if its tables took their rows from it: a
    writer that patterned none holds none of the records, and the result says so with
    the figures rather than passing for the whole data. One whose tables keep the rows of
    some documents is told by those, and counted on them.

    Args:
        read: The dataset, as it was read for this document.
        tables: What the document's tables took from it.

    Returns:
        The sentences for the model, and the facts of the result.
    """
    shown, facts = tables.shown, read.shown(tables.documents)
    records, remarks = shown.get(RECORDS, 0), shown.get(REMARKS, 0)
    unknown = sorted({name for table in tables.tables for name in table.unknown})
    said = (
        f"{built_on_said(facts, found=_IN_ITS_TABLES)} Its tables hold {records} of its "
        f"{facts['records']} record(s) and {remarks} of its {facts['remarks']} remark(s)."
    )
    if unknown:
        said += f" Fields the data does not have were left out: {', '.join(unknown)}."
    return said, {
        **facts,
        "records_in_tables": records,
        "remarks_in_tables": remarks,
        "unknown_fields": unknown,
    }


async def _dataset_asked(
    user_id: uuid.UUID, reference: str
) -> ReadDataset | UnifiedToolOutput | None:
    """The dataset a call names, read for its account before any writer is paid.

    Args:
        user_id: The account of the call.
        reference: The value of ``source_dataset``, blank for a document built on none.

    Returns:
        The dataset; None for a call that names none; the failure to return as is when
        the account keeps no dataset under that reference.
    """
    named = reference.strip()
    return await read_artefact_dataset(user_id, named) if named else None


def _built_on(read: ReadDataset | None) -> DocumentBuiltOn | None:
    """What the writer is told, and the renderer given, of the dataset a call names."""
    if read is None:
        return None
    return DocumentBuiltOn(entries=read.data, told=read.told())


def _success(
    result: GeneratedDocumentResult, read: ReadDataset | None, handed: str
) -> UnifiedToolOutput:
    """The honest success: what was made, what became of its pictures, what data it holds.

    Args:
        result: The stored document.
        read: The dataset it was built on, None for a document built on none.
        handed: What a document built on no dataset says its writer was handed
            (``source_material.handed_said``).

    Returns:
        The output the model reads, with the facts of the result.
    """
    truncation_note = (
        " Note: the provided source data exceeded the configured limit and was truncated."
        if result.truncated_source
        else ""
    )
    report = result.illustrations
    structured: dict[str, Any] = {
        "document_url": result.url,
        "filename": result.filename,
        "doc_type": result.doc_type,
        "size_bytes": result.size_bytes,
        "illustrations": {
            "requested": report.requested,
            "drawn": report.drawn,
            "failures": list(report.failures),
            "skipped": report.skipped,
        },
    }
    data_said = handed
    if read is not None:
        data_said, structured["data"] = _data_shown(read, result.tables)
    return UnifiedToolOutput.action_success(
        message=(
            f"Document '{result.filename}' generated successfully and displayed as a "
            f"downloadable card below the response.{truncation_note}"
            f"{_illustration_note(report)}{data_said}\n"
            "Do NOT include any markdown link to the document — the card is already shown."
        ),
        structured_data=structured,
    )


@registered_tool
@track_tool_metrics(
    tool_name="generate_document",
    agent_name=AGENT_DOCUMENT_GENERATION,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.document_generation_rate_limit_calls,
    window_seconds=lambda: settings.document_generation_rate_limit_window,
    scope="user",
)
async def generate_document(
    instructions: str,
    doc_type: str,
    source_data: SourceMaterial = "",
    source_dataset: Annotated[str, DOCUMENT_SOURCE_DATASET_DESCRIPTION] = "",
    filename: str = "",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Create a downloadable document (csv, xlsx, docx, pptx, pdf, md, txt).

    The document content is written by a dedicated AI writer from your
    instructions and the optional source data, then rendered to the requested
    format and displayed as a downloadable card below the assistant response.

    A document that presents what a SET of the user's documents gives (every
    invoice line, every decision) is built on a dataset: transcribe the documents
    with extract_documents_data_tool, then pass the reference it returns as
    source_dataset. Its tables then hold ALL the records; never copy them into
    source_data.

    Args:
        instructions: What the document must contain — subject, structure,
            level of detail, audience. Be specific.
        doc_type: Target format. One of: csv, xlsx, docx, pptx, pdf, md, txt.
        source_data: Optional raw material (e.g. research results from an
            earlier step) the document must be grounded in.
        source_dataset: Optional reference of a dataset: the document's tables
            are written from ALL its records.
        filename: Optional filename (without extension) requested by the user.
    """
    start_time = time.time()

    # --- 1. Extract runtime context ---
    user_id_raw = tool_user_id_str(runtime)
    if not user_id_raw:
        logger.warning("document_generation_no_user_id", has_runtime=runtime is not None)
        return UnifiedToolOutput.failure(
            message="Could not identify user. Please try again.",
            error_code="AUTH_ERROR",
        )

    # --- 2. The capability's EFFECTIVE state (deployment flag AND admin switch) ---
    # The flag alone let a switched-off capability run in ReAct mode.
    if not await is_capability_enabled(PlatformCapability.DOCUMENT_GENERATION):
        return UnifiedToolOutput.failure(
            message="Document generation is currently disabled by the administrator.",
            error_code="CONFIGURATION_ERROR",
        )

    # --- 3. Validate doc_type (normalize the repairable, reject the rest) ---
    # " .PDF " and "pdf" are the same intent: mechanically repairable, so
    # repaired. An unknown format cannot be repaired without inventing intent
    # (ADR-184) — it stays an error, with the full enum published.
    try:
        parsed_type = DocumentType(doc_type.strip().lower().lstrip("."))
    except ValueError:
        valid = ", ".join(t.value for t in DocumentType)
        return UnifiedToolOutput.failure(
            message=f"Invalid doc_type '{doc_type}'. Must be one of: {valid}",
            error_code="TOOL_ERROR",
        )

    # --- 4. Load user (content language, document preferences) ---
    # No per-user opt-in (owner decision 2026-08-18): whether documents exist is
    # governed by the deployment flag and the admin platform capability only;
    # the person's preferences shape a document, never whether it is made.
    from src.domains.agents.tools.runtime_helpers import parse_user_id

    user_id = parse_user_id(user_id_raw)
    try:
        user = await _load_user(user_id)
    except Exception as exc:
        logger.error("document_generation_user_load_error", error=str(exc), user_id=str(user_id))
        return UnifiedToolOutput.failure(
            message="Error loading user preferences. Please try again.",
            error_code="TOOL_ERROR",
        )
    if not user:
        return UnifiedToolOutput.failure(message="User not found.", error_code="TOOL_ERROR")

    # --- 5. The dataset the document is built on, read before any writer is paid ---
    read = await _dataset_asked(user_id, source_dataset)
    if isinstance(read, UnifiedToolOutput):
        return read

    # --- 6. Generate via the service (LLM -> render -> attachment -> card) ---
    context = tool_runtime_context(runtime)
    assert context is not None  # The typed user identity was required above.
    # A plan may chain a step's whole result here: the writer reads text either way.
    material = source_text(source_data)
    try:
        result = await generate_document_for_user(
            user_id=user_id,
            conversation_id=context.source_conversation_id,
            delivery_runtime_id=context.delivery_runtime_id,
            doc_type=parsed_type,
            instructions=instructions,
            source_data=material,
            requested_filename=filename,
            language=normalize_language(user.language),
            timezone=user.timezone,
            config=runtime.config if runtime else None,
            preferences=await _preferences_of(user),
            data=_built_on(read),
        )
    except DocumentOutputTruncatedError as exc:
        # The model was cut at the slot's output budget: no card, no retry, and
        # a message the caller can act on rather than a bare refusal (ADR-275).
        logger.warning(
            "document_generation_too_long",
            doc_type=parsed_type.value,
            user_id=str(user_id),
            budget_tokens=exc.budget_tokens,
        )
        return UnifiedToolOutput.failure(
            message=(
                "The document exceeded the output budget of the document_generation "
                f"slot ({exc.budget_tokens} tokens). No document was produced. Ask for "
                "a shorter document, or split it into several documents."
            ),
            error_code="TOOL_ERROR",
        )
    except Exception as exc:
        logger.error(
            "document_generation_failed",
            error_type=type(exc).__name__,
            error=str(exc),
            doc_type=parsed_type.value,
            user_id=str(user_id),
        )
        return UnifiedToolOutput.failure(
            message=("Document generation failed. No document was produced."),
            error_code="TOOL_ERROR",
        )

    # --- 7. Honest success ---
    duration_ms = int((time.time() - start_time) * 1000)
    logger.info(
        "document_generation_tool_success",
        doc_type=result.doc_type,
        file_size=result.size_bytes,
        duration_ms=duration_ms,
        attachment_id=result.attachment_id,
    )
    return _success(result, read, handed_said(material, instructions=instructions))

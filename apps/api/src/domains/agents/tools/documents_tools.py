"""Documents tools — the user's RAG spaces as an active capability (P1, ADR-141).

The passive last-message injection (``response_context``) remains; this tool
gives the planner/ReAct first-class access: derived queries, iteration, and
cross-domain combination ("compare the PDF quote with Paul's email").
Read-only, no HITL, no OAuth — the spaces belong to the user. A search answers
passages; ``read_user_document_tool`` reads one document WHOLE, by stated windows
(owner request 2026-11-26: a summary built on excerpts claimed a PV ended where
the excerpts did).
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.domains.agents.constants import AGENT_DOCUMENT
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.registry.read_offset import READ_OFFSET_DESCRIPTION
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import read_tool, with_user_preferences
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.agents.tools.text_window import (
    read_window_budget,
    window_fields,
    window_message,
    window_of,
)
from src.domains.rag_spaces.document_text import DocumentTextRefusal, read_document_text

logger = structlog.get_logger(__name__)


@read_tool(name="search_user_documents", agent_name=AGENT_DOCUMENT)
@with_user_preferences
async def search_user_documents_tool(
    query: Annotated[
        str,
        "Semantic search query over the user's document spaces, in the "
        "user's language (their documents are stored as written).",
    ],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    max_results: Annotated[int, "Max document excerpts to return (1-10)"] = 5,
    user_timezone: Annotated[str, InjectedToolArg] = "UTC",
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Search the user's uploaded document spaces by meaning (hybrid RAG).

    Args:
        query: Semantic query (kept in the user's language).
        runtime: LangChain tool runtime.
        max_results: Excerpt cap (bounded 1-10).
        user_timezone: Injected user timezone (unused, preference contract).
        locale: Injected user language (unused, preference contract).

    Returns:
        UnifiedToolOutput with ``{documents: [...], count}`` — each passage
        carries its text whole, its space, its file, the ``document_id`` a whole
        read of that document takes (``read_user_document_tool``) and its score.
    """
    config = validate_runtime_config(runtime, "search_user_documents_tool")
    if isinstance(config, UnifiedToolOutput):
        return config

    if not getattr(settings, "rag_spaces_enabled", False):
        return UnifiedToolOutput.failure(
            message="document spaces are not enabled on this deployment",
            error_code="documents_not_configured",
        )

    from src.domains.rag_spaces.retrieval import retrieve_rag_context

    bounded = max(1, min(int(max_results), 10))
    rag_result = await retrieve_rag_context(
        user_id=UUID(config.user_id),
        query=query,
        limit=bounded,
    )

    # Each passage whole (a chunk is bounded by the chunker): a silent cut to 600 characters
    # took a third of every passage away (owner request 2026-11-26). The projection bounds the
    # whole result under the slot's budget and states any cut (ADR-286).
    documents = [
        {
            "content": chunk.content or "",
            "space": chunk.space_name,
            "filename": chunk.original_filename,
            "document_id": chunk.document_id,
            "score": round(float(chunk.score), 3),
        }
        for chunk in (rag_result.chunks if rag_result else [])
    ]

    logger.info(
        "user_documents_searched",
        user_id=config.user_id,
        count=len(documents),
    )
    return UnifiedToolOutput.data_success(
        message=f"{len(documents)} document excerpt(s) found",
        structured_data={"documents": documents, "count": len(documents)},
    )


#: What the model is told when a document cannot be read (technical English, ADR-256).
_REFUSALS: dict[DocumentTextRefusal, tuple[ToolErrorCode, str]] = {
    DocumentTextRefusal.NOT_FOUND: (
        ToolErrorCode.NOT_FOUND,
        "No document of the user's spaces has this id: take the document_id a "
        "search_user_documents_tool excerpt returned.",
    ),
    DocumentTextRefusal.NOT_READY: (
        ToolErrorCode.NOT_FOUND,
        "This document is still being indexed: its text cannot be read yet.",
    ),
}


@read_tool(name="read_user_document", agent_name=AGENT_DOCUMENT)
async def read_user_document_tool(
    document_id: Annotated[
        str, "The document to read whole: the document_id a search excerpt returned."
    ],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    offset: Annotated[int, READ_OFFSET_DESCRIPTION] = 0,
) -> UnifiedToolOutput:
    """Read one document of the user's spaces WHOLE, window after window.

    For a summary, a full answer or anything a few excerpts cannot settle: the
    search answers passages, this reads the document's whole text, in windows
    whose header says where the next one starts.

    Args:
        document_id: The document, as a search excerpt names it.
        runtime: LangChain tool runtime.
        offset: Where to start, in characters (a previous window's next_offset).

    Returns:
        UnifiedToolOutput with the document's file name, its space, a window of
        its text and where that window lies in the whole.
    """
    config = validate_runtime_config(runtime, "read_user_document_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    if not getattr(settings, "rag_spaces_enabled", False):
        return UnifiedToolOutput.failure(
            message="document spaces are not enabled on this deployment",
            error_code="documents_not_configured",
        )
    try:
        wanted = UUID(document_id.strip())
    except ValueError:
        code, message = _REFUSALS[DocumentTextRefusal.NOT_FOUND]
        return UnifiedToolOutput.failure(message=message, error_code=code.value)

    read = await read_document_text(UUID(config.user_id), wanted)
    if isinstance(read, DocumentTextRefusal):
        code, message = _REFUSALS[read]
        return UnifiedToolOutput.failure(message=message, error_code=code.value)

    window = window_of(read.text, max(0, offset), read_window_budget())
    logger.info(
        "user_document_read",
        user_id=config.user_id,
        chars=len(window.content),
        total_chars=window.total_chars,
        continues=window.next_offset is not None,
    )
    return UnifiedToolOutput.data_success(
        message=window_message(read.filename, window),
        structured_data={
            "document_id": read.document_id,
            "filename": read.filename,
            "space": read.space_name,
            "content": window.content,
            **window_fields(window),
        },
    )

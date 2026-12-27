"""Documents tools — the user's RAG spaces as an active capability (P1, ADR-141).

The passive last-message injection (``response_context``) remains; this tool
gives the planner/ReAct first-class access: derived queries, iteration, and
cross-domain combination ("compare the PDF quote with Paul's email").
Read-only, no HITL, no OAuth — the spaces belong to the user. Three reads:

- a search answers passages, and says what they cover (``search_user_documents_tool``);
- a listing answers documents: the exact content of a space, or every document ranked by a
  subject, each with its opening words (``list_user_documents_tool``, 2026-12-23: a request
  about EVERY document of a set was served five passages of four documents out of thirteen);
- a reader reads documents WHOLE, one or several as one text, by stated windows
  (``read_user_document_tool``, owner request 2026-11-26: a summary built on excerpts
  claimed a PV ended where the excerpts did).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Final
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.core.run_config import run_id_of
from src.domains.agents.constants import AGENT_DOCUMENT
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.documents.catalogue_manifests import (
    DOCUMENTS_PER_CALL,
    SEARCH_DOCUMENTS_DESCRIPTION,
    SEARCH_MAX_RESULTS_DESCRIPTION,
    SEARCH_QUERY_DESCRIPTION,
)
from src.domains.agents.documents.list_manifest import (
    LIST_DOCUMENTS_DESCRIPTION,
    LIST_LIMIT_DESCRIPTION,
    LIST_NAME_DESCRIPTION,
    LIST_OFFSET_DESCRIPTION,
    LIST_SPACE_DESCRIPTION,
    LIST_SUBJECT_DESCRIPTION,
)
from src.domains.agents.documents.read_manifest import (
    READ_DOCUMENT_IDS_DESCRIPTION,
    READ_DOCUMENTS_DESCRIPTION,
)
from src.domains.agents.registry.read_offset import READ_OFFSET_DESCRIPTION
from src.domains.agents.tools.asked_documents import asked_documents
from src.domains.agents.tools.decorators import read_tool, with_user_preferences
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.agents.tools.text_window import (
    read_window_budget,
    window_fields,
    window_message,
    window_of,
    windows_message,
)
from src.domains.rag_spaces.coverage import CoveredPassage, SearchCoverage
from src.domains.rag_spaces.document_listing import (
    DocumentFilter,
    DocumentPage,
    ListedDocument,
    list_documents,
    rank_documents,
)
from src.domains.rag_spaces.document_text import DocumentText, DocumentTextRefusal
from src.domains.rag_spaces.mail_provenance import MailProvenance

logger = structlog.get_logger(__name__)


def _message_fields(provenance: MailProvenance | None) -> dict[str, str]:
    """The message an excerpt of a mail thread belongs to: its instant, its sender."""
    if provenance is None:
        return {}
    fields = {"sent_at": provenance.sent_at.isoformat(timespec="minutes")}
    if provenance.sender is not None:
        fields["sender"] = provenance.sender
    return fields


def _place_fields(coverage: SearchCoverage | None, passage: CoveredPassage) -> dict[str, int]:
    """Where an excerpt lies in its document, when the search counted it."""
    place = coverage.place_of(passage) if coverage is not None else None
    return {} if place is None else {"part": place[0], "parts": place[1]}


def _coverage_fields(coverage: SearchCoverage | None) -> dict[str, Any]:
    """What a result covers of what matched and of what its spaces hold, as data.

    ``truncated`` is the marker a requested result reads (ADR-336): a search that left
    matching passages out does not satisfy a request for everything.
    """
    if coverage is None:
        return {}
    return {
        "matched": coverage.matched,
        "matched_at_least": coverage.more_may_match,
        "truncated": coverage.partial,
        "spaces": [
            {
                "space": space.name,
                "documents_shown": space.documents_shown,
                "documents": space.documents,
                "passages": space.passages,
            }
            for space in coverage.spaces
        ],
    }


@read_tool(name="search_user_documents", agent_name=AGENT_DOCUMENT)
@with_user_preferences
async def search_user_documents_tool(
    query: Annotated[str, SEARCH_QUERY_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    max_results: Annotated[int, SEARCH_MAX_RESULTS_DESCRIPTION] = 5,
    user_timezone: Annotated[str, InjectedToolArg] = "UTC",
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Search the user's document spaces by meaning (see ``SEARCH_DOCUMENTS_DESCRIPTION``).

    The excerpts are a SAMPLE found for a precise question, and the result says what it
    covers: how many passages matched, what each space it touches holds, and where each
    excerpt lies in its document.

    Args:
        query: Semantic query (kept in the user's language).
        runtime: LangChain tool runtime.
        max_results: Excerpt cap (bounded 1-10).
        user_timezone: Injected user timezone (unused, preference contract).
        locale: Injected user language (unused, preference contract).

    Returns:
        UnifiedToolOutput with ``{documents: [...], count, matched, matched_at_least,
        truncated, spaces}`` — each passage carries its text whole, its space, its file,
        the ``document_id`` a whole read of that document takes
        (``read_user_document_tool``), its score and its ``part`` of the ``parts`` of its
        document; ``matched`` is how many passages matched (a floor when
        ``matched_at_least``), ``truncated`` whether some are not shown, and ``spaces``
        what each space touched holds (``documents``, ``passages``) beside the
        ``documents_shown``.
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
        # What ONE tool result may hold, never the budget of the block a message is given
        # unasked: under that one the tool served 6 to 9 of the 10 excerpts asked, in
        # silence (measured 2026-12-23).
        max_context_tokens=read_window_budget(),
    )
    coverage = rag_result.coverage if rag_result else None

    # Each passage whole (a chunk is bounded by the chunker): a silent cut to 600 characters
    # took a third of every passage away (owner request 2026-11-26). The projection bounds the
    # whole result under the slot's budget and states any cut (ADR-286).
    # A passage of a followed mail thread also says which message it is, when and from
    # whom (ADR-262 amendment 2026-12-21); an excerpt of a file carries neither key.
    documents = [
        {
            "content": chunk.content or "",
            "space": chunk.space_name,
            "filename": chunk.original_filename,
            "document_id": chunk.document_id,
            "score": round(float(chunk.score), 3),
            **_place_fields(coverage, chunk),
            **_message_fields(chunk.provenance),
        }
        for chunk in (rag_result.chunks if rag_result else [])
    ]

    logger.info(
        "user_documents_searched",
        user_id=config.user_id,
        count=len(documents),
        matched=coverage.matched if coverage else None,
        truncated=coverage.partial if coverage else None,
    )
    # The header carries counts and what they mean; a space's name stays in the data.
    said = rag_result.coverage_statement(name_spaces=False) if rag_result else ""
    return UnifiedToolOutput.data_success(
        message=said or f"{len(documents)} document excerpt(s) found",
        structured_data={
            "documents": documents,
            "count": len(documents),
            **_coverage_fields(coverage),
        },
    )


search_user_documents_tool.description = SEARCH_DOCUMENTS_DESCRIPTION

#: The line of ours that announces a document inside a text of several.
_ANNOUNCE: Final = "=== {filename} (document_id {document_id}) ==="
#: What separates two documents of one text.
_BETWEEN: Final = "\n\n"


def _one_text(read: Sequence[DocumentText]) -> tuple[str, list[int]]:
    """Documents as ONE text, and where each starts in it.

    One document is its own text, untouched. Several follow one another, each announced
    by a line of ours naming it: a window that opens in the middle is still told apart
    by the starts.
    """
    if len(read) == 1:
        return read[0].text, [0]
    sections = [
        f"{_ANNOUNCE.format(filename=document.filename, document_id=document.document_id)}\n"
        f"{document.text}"
        for document in read
    ]
    starts, at = [], 0
    for section in sections:
        starts.append(at)
        at += len(section) + len(_BETWEEN)
    return _BETWEEN.join(sections), starts


def _documents_read(
    user_id: str,
    read: Sequence[DocumentText],
    refused: Mapping[str, DocumentTextRefusal],
    offset: int,
) -> UnifiedToolOutput:
    """A window of the documents read, where each lies in the text, and what was not read."""
    text, starts = _one_text(read)
    window = window_of(text, max(0, offset), read_window_budget())
    logger.info(
        "user_documents_read",
        user_id=user_id,
        documents=len(read),
        not_read=len(refused),
        chars=len(window.content),
        total_chars=window.total_chars,
        continues=window.next_offset is not None,
    )
    message = (
        window_message(read[0].filename, window)
        if len(read) == 1
        else windows_message(len(read), window)
    )
    data: dict[str, Any] = {
        "documents": [
            {
                "document_id": document.document_id,
                "filename": document.filename,
                "space": document.space_name,
                "start": start,
                "chars": len(document.text),
            }
            for document, start in zip(read, starts, strict=True)
        ],
        "content": window.content,
        **window_fields(window),
        # The marker a request for everything reads (ADR-336): the text goes on.
        "truncated": window.next_offset is not None,
    }
    if refused:
        message += (
            f" {len(refused)} of the {len(read) + len(refused)} documents asked could not "
            "be read (named in not_read)."
        )
        data["not_read"] = [
            {"document_id": given, "reason": str(refusal)} for given, refusal in refused.items()
        ]
    return UnifiedToolOutput.data_success(message=message, structured_data=data)


@read_tool(name="read_user_document", agent_name=AGENT_DOCUMENT)
async def read_user_document_tool(
    document_ids: Annotated[list[str], READ_DOCUMENT_IDS_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    offset: Annotated[int, READ_OFFSET_DESCRIPTION] = 0,
) -> UnifiedToolOutput:
    """Read documents of the user's spaces WHOLE (see ``READ_DOCUMENTS_DESCRIPTION``).

    Args:
        document_ids: The documents, as a listing or a search excerpt names them.
        runtime: LangChain tool runtime.
        offset: Where to start, in characters (a previous window's next_offset).

    Returns:
        UnifiedToolOutput with the documents read (where each starts in the text), a
        window of that text and where the window lies in the whole; ``not_read`` names
        what could not be read.
    """
    asked = await asked_documents(runtime, "read_user_document_tool", document_ids, done="read")
    if isinstance(asked, UnifiedToolOutput):
        return asked
    return _documents_read(asked.user_id, asked.read, asked.refused, offset)


read_user_document_tool.description = READ_DOCUMENTS_DESCRIPTION


def _words(given: str) -> str | None:
    """Words a model gave to narrow a listing; None for none."""
    return given.strip() or None


def _listed(document: ListedDocument) -> dict[str, Any]:
    """One document of a listing, as the model reads it."""
    listed: dict[str, Any] = {
        "document_id": str(document.document_id),
        "filename": document.filename,
        "space": document.space_name,
        "parts": document.parts,
        "opening": document.opening,
    }
    if document.relevance is not None:
        listed["relevance"] = document.relevance
    return listed


def _listing_message(page: DocumentPage, *, ranked: bool) -> str:
    """The header of a listing (technical English, ADR-256): counts and what they mean.

    A name stays in the data: a space's or a file's name is never the tool's own words.
    """
    if page.unknown_space:
        return (
            "No active space of the account has these words in its name: its "
            f"{len(page.active_spaces)} active space(s) are named in active_spaces."
        )
    said = f"{len(page.documents)} document(s) listed out of {page.total}"
    said += (
        ", most relevant to the subject first: a ranking, never a selection."
        if ranked
        else ": the exact list."
    )
    if page.next_offset is not None:
        said += f" The next page starts at offset={page.next_offset}."
    return said


@read_tool(name="list_user_documents", agent_name=AGENT_DOCUMENT)
async def list_user_documents_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    subject: Annotated[str, LIST_SUBJECT_DESCRIPTION] = "",
    space: Annotated[str, LIST_SPACE_DESCRIPTION] = "",
    name_contains: Annotated[str, LIST_NAME_DESCRIPTION] = "",
    limit: Annotated[int, LIST_LIMIT_DESCRIPTION] = DOCUMENTS_PER_CALL,
    offset: Annotated[int, LIST_OFFSET_DESCRIPTION] = 0,
) -> UnifiedToolOutput:
    """List documents of the user's spaces (see ``LIST_DOCUMENTS_DESCRIPTION``).

    Args:
        runtime: LangChain tool runtime.
        subject: What the documents are about; ranks every document when given.
        space: Words of a space's name.
        name_contains: Words a file's name must hold.
        limit: Page size, held to the bound the tool publishes.
        offset: Page start.

    Returns:
        UnifiedToolOutput with the page (``documents``, their ``document_ids``), the
        exact ``total`` and where the next page starts.
    """
    config = validate_runtime_config(runtime, "list_user_documents_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    if not getattr(settings, "rag_spaces_enabled", False):
        return UnifiedToolOutput.failure(
            message="document spaces are not enabled on this deployment",
            error_code="documents_not_configured",
        )
    owner = UUID(config.user_id)
    narrowed = DocumentFilter(space=_words(space), name_contains=_words(name_contains))
    # A page out of its bounds is brought back to them (ADR-184): it loses no document,
    # the total and next_offset say what is left.
    bounded = max(1, min(int(limit), DOCUMENTS_PER_CALL))
    start = max(0, int(offset))
    about = _words(subject)
    if about is None:
        page = await list_documents(owner, narrowed, limit=bounded, offset=start)
    else:
        page = await rank_documents(
            owner,
            about,
            narrowed,
            limit=bounded,
            offset=start,
            run_id=run_id_of(runtime.config) or None,
        )
    documents = [_listed(document) for document in page.documents]
    data: dict[str, Any] = {
        "documents": documents,
        "document_ids": [document["document_id"] for document in documents],
        "returned": len(documents),
        "total": page.total,
        "next_offset": page.next_offset,
        # The marker a request for everything reads (ADR-336): documents are left.
        "truncated": page.next_offset is not None,
    }
    if page.unknown_space:
        data["active_spaces"] = list(page.active_spaces)
    return UnifiedToolOutput.data_success(
        message=_listing_message(page, ranked=about is not None), structured_data=data
    )


list_user_documents_tool.description = LIST_DOCUMENTS_DESCRIPTION

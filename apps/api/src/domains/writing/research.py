"""Consult active private knowledge and, on request, human-authored public search."""

import asyncio
from dataclasses import dataclass
from uuid import UUID

from src.core.constants import (
    WRITING_ASSIST_SLOT,
    WRITING_MAX_SOURCES,
    WRITING_RESEARCH_EXCERPT_CHARS,
    WRITING_RESEARCH_TIMEOUT_SECONDS,
)
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from src.domains.tool_assists.door import AssistRun
from src.domains.tool_assists.selection_research import search_explicit_query
from src.domains.writing.assist_model import Evidence
from src.domains.writing.assist_schemas import AssistCommand
from src.domains.writing.review_schemas import SourceState, SourceStatus, WritingSource

#: The section the account's knowledge spaces are filed under (``writing_assist`` surface).
_KNOWLEDGE = "knowledge"


@dataclass(frozen=True)
class WritingEvidence:
    """The provider's excerpts and observed outcome of each requested read."""

    evidence: tuple[Evidence, ...]
    status: SourceStatus
    opened: tuple[str, ...]
    failed: tuple[str, ...]


async def _web(
    owner: UUID, language: str, command: AssistCommand
) -> tuple[SourceState, tuple[Evidence, ...], str | None]:
    """Search the web on request, and name the provider that was actually asked.

    The last value is what the consultation register reads: None when no search left — not
    requested, switched off, or refused before any provider was asked (none connected, a query
    no provider takes). Such a search is ``unavailable`` for the person and opened nothing, so
    no read is filed (ADR-263); only the provider the door was reading is a read, failed when
    it did not answer.
    """
    if not command.use_web:
        return "not_requested", (), None
    if not await is_capability_enabled(PlatformCapability.WEB_SEARCH):
        return "disabled", (), None
    run = AssistRun(
        user_id=owner, language=language, config={}, slot=WRITING_ASSIST_SLOT, sections=()
    )
    try:
        async with asyncio.timeout(WRITING_RESEARCH_TIMEOUT_SECONDS):
            found = await search_explicit_query(run, command.research_query.strip())
    except Exception:
        return "unavailable", (), next(iter(run.read_sections), None)
    evidence = tuple(
        Evidence(
            WritingSource(key=f"web{i}", title=item.title[:300], url=str(item.url)),
            item.excerpt[:WRITING_RESEARCH_EXCERPT_CHARS],
        )
        for i, item in enumerate(found.sources[: WRITING_MAX_SOURCES // 2], start=1)
        if item.excerpt and len(str(item.url)) <= 2048
    )
    return ("used" if evidence else "empty"), evidence, found.provider


async def _knowledge(
    owner: UUID, run_id: str, command: AssistCommand, passage: str, document_text: str
) -> tuple[SourceState, tuple[Evidence, ...], bool]:
    """Search the account's knowledge, and say whether a space was actually searched.

    The last value is what the consultation register reads: an account with no active space,
    or a request with nothing to search for, opened nothing — its status is ``empty`` for the
    person, and no read is filed (ADR-263: what was not opened records nothing).
    """
    legacy_scope = command.reference_spaces
    if legacy_scope == ():
        return "not_requested", (), False
    if not await is_capability_enabled(PlatformCapability.RAG_SPACES):
        return "disabled", (), False
    query = (
        command.instructions.strip()
        or passage[:WRITING_RESEARCH_EXCERPT_CHARS].strip()
        or document_text[:WRITING_RESEARCH_EXCERPT_CHARS].strip()
    )
    if not query:
        return "empty", (), False
    try:
        async with asyncio.timeout(WRITING_RESEARCH_TIMEOUT_SECONDS):
            found = await retrieve_rag_context(
                owner,
                query,
                only_space_ids=None if legacy_scope is None else frozenset(legacy_scope),
                limit=WRITING_MAX_SOURCES // 2,
                run_id=run_id,
                session_id=run_id,
            )
    except Exception:
        return "unavailable", (), True
    if found is None:
        # The retrieval answers None for an account with no active space: nothing was searched.
        return "empty", (), False
    evidence = tuple(
        Evidence(
            WritingSource(
                key=f"space{i}", title=f"{item.space_name} · {item.original_filename}"[:300]
            ),
            item.content[:WRITING_RESEARCH_EXCERPT_CHARS],
        )
        for i, item in enumerate(found.chunks, start=1)
        if item.content
    )
    return ("used" if evidence else "empty"), evidence, True


async def collect_writing_sources(
    owner: UUID,
    run_id: str,
    language: str,
    command: AssistCommand,
    *,
    passage: str = "",
    document_text: str = "",
) -> WritingEvidence:
    """Gather the available evidence and say which sources were opened, and which failed.

    ``opened`` and ``failed`` are what the runner files in the consultation register: a source
    that was asked and did not answer is ``failed``, one nobody opened is in neither.
    """
    web, web_sources, provider = await _web(owner, language, command)
    knowledge, knowledge_sources, searched = await _knowledge(
        owner, run_id, command, passage, document_text
    )
    reads: list[tuple[str, SourceState]] = []
    if provider is not None:
        reads.append((provider, web))
    if searched:
        reads.append((_KNOWLEDGE, knowledge))
    return WritingEvidence(
        web_sources + knowledge_sources,
        SourceStatus(web=web, knowledge=knowledge),
        tuple(name for name, _status in reads),
        tuple(name for name, status in reads if status == "unavailable"),
    )

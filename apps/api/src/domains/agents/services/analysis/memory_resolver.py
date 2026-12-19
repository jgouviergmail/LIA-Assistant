"""
Memory Resolver - Handles memory facts retrieval and reference resolution.

This service encapsulates memory-related operations extracted from QueryAnalyzerService:
1. Memory facts retrieval via semantic search (broad, for planner context)
2. Reference extraction via lightweight LLM (identifies what needs resolution)
3. Targeted memory search per reference (precise, parallel embeddings)
4. Memory reference resolution via MemoryReferenceResolutionService

Architecture (3-phase reference resolution):
    Phase 1: LLM nano extracts references ("my wife", "my son") from query
    Phase 2: Embed each reference separately → targeted memory search (parallel)
    Phase 3: LLM resolves references using targeted facts

    Phase 1 and broad memory retrieval run in parallel.
    Phase 2 searches run in parallel via asyncio.gather.
    The analyzer reads the broad facts alone, so the whole reference chain runs
    beside the analyzer call (latency lot 1): ``begin`` starts both tracks and
    hands back a ``PendingMemoryResolution`` its caller joins after the analyzer
    and always closes.

    This produces higher similarity scores than embedding the full query,
    allowing a higher search threshold and less noise.

Design Philosophy:
- SRP: Single responsibility for memory operations
- Composition: Used by QueryAnalyzerService as a component
- Fail-safe: Returns None on errors, doesn't crash the analysis pipeline
"""

import asyncio
from dataclasses import dataclass, field

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.core.config import settings as app_settings
from src.core.llm_config_helper import get_llm_config_for_agent, llm_call_timeout_seconds
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.services.analysis.jev_memory_presence import (
    choose_no_memory_references,
    compare_with_extraction,
)
from src.domains.agents.services.memory_reference_resolution_service import (
    ResolvedReferences,
)
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

logger = structlog.get_logger(__name__)


class _ReferenceList(OutputSchema):
    """Structured output schema for memory reference extraction."""

    references: list[str] = Field(
        default_factory=list,
        description="Personal/relational references needing resolution",
    )


@dataclass(frozen=True)
class MemoryResolution:
    """Outcome of the memory retrieval + reference resolution phase.

    Attributes:
        facts: Relevant memory facts from broad semantic search, or None on
            error / no results. Injected into the planner context.
        resolved: Resolved references (mappings like {"my brother": "Jean"}),
            or None when resolution was skipped or failed.
        references: Relational references extracted in Phase 1 exactly as they
            appear in the query (e.g. "my brother", "the neighbour"). Preserved even
            when resolution finds no memory fact: a non-empty list is
            deterministic evidence that the query references a person (or a
            personal place) and is consumed by semantic domain expansion.
    """

    facts: list[str] | None
    resolved: ResolvedReferences | None
    references: list[str] = field(default_factory=list)


class PendingMemoryResolution:
    """The memory phase of one analysis, running while the analyzer runs.

    It owns its two tasks: :meth:`close` cancels whatever was not consumed and
    waits for it. Its caller closes it on every exit, cancellation included, so
    no reference chain keeps spending model calls behind a turn that ended.
    """

    def __init__(
        self,
        facts: asyncio.Task[list[str] | None],
        chain: asyncio.Task[tuple[list[str], ResolvedReferences | None]],
    ) -> None:
        """Hold the two started tracks.

        Args:
            facts: The broad semantic retrieval.
            chain: The reference extraction, targeted search and resolution.
        """
        self._facts = facts
        self._chain = chain

    async def facts(self) -> list[str] | None:
        """The broad memory facts, the only memory input of the analyzer."""
        return await self._facts

    async def resolution(self) -> MemoryResolution:
        """Both tracks joined: the facts, the resolved and the extracted references."""
        facts = await self._facts
        references, resolved = await self._chain
        return MemoryResolution(facts=facts, resolved=resolved, references=references)

    async def close(self) -> None:
        """Cancel the tracks not yet consumed and wait for them."""
        running = [task for task in (self._facts, self._chain) if not task.done()]
        for task in running:
            task.cancel()
        if running:
            await asyncio.gather(*running, return_exceptions=True)


class MemoryResolver:
    """
    Resolves memory facts and references for query analysis.

    This service handles memory operations in two tracks:
    1. Broad retrieval: full query → semantic search → memory facts for planner
    2. Targeted resolution: extract references → per-reference search → resolve names
    """

    def begin(self, query: str, user_id: str, config: RunnableConfig) -> PendingMemoryResolution:
        """Start the broad retrieval and, beside it, the reference chain.

        Args:
            query: User's original query
            user_id: User ID for memory retrieval
            config: RunnableConfig for callback propagation

        Returns:
            The running phase; the caller joins it and must close it.
        """
        facts = asyncio.create_task(self._retrieve_memory_facts(query, user_id, config))
        chain = asyncio.create_task(self._reference_chain(query, user_id, config, facts))
        return PendingMemoryResolution(facts, chain)

    async def _reference_chain(
        self,
        query: str,
        user_id: str,
        config: RunnableConfig,
        broad_facts: asyncio.Task[list[str] | None],
    ) -> tuple[list[str], ResolvedReferences | None]:
        """Extract the references, then resolve them, targeted facts first.

        Args:
            query: User's original query
            user_id: User ID for memory retrieval
            config: RunnableConfig for callback propagation
            broad_facts: The broad retrieval, the fallback when targeted search finds nothing.

        Returns:
            The Phase 1 references (kept even when resolution yields nothing, as
            evidence for semantic domain expansion) and the resolution, if any.
        """
        references = await self._extract_references(query, config)
        if not references:
            # No reference → no resolution call (N-97): the extraction already
            # determined there is nothing to resolve.
            return references, None
        targeted_facts = await self._search_memories_targeted(references, user_id, config)
        if targeted_facts:
            return references, await self._resolve_memory_references(query, targeted_facts, config)
        memory_facts = await broad_facts
        if not memory_facts:
            return references, None
        logger.info(
            "memory_targeted_search_empty_falling_back_to_broad",
            references_count=len(references),
        )
        return references, await self._resolve_memory_references(query, memory_facts, config)

    async def _extract_references(
        self,
        query: str,
        config: RunnableConfig,
    ) -> list[str]:
        """
        Extract personal/relational references that need identity resolution.

        Uses a lightweight LLM call to identify references like "my wife",
        "my son", "the neighbour" in the query. Language-agnostic (LLM handles
        any language).

        Args:
            query: User's original query
            config: RunnableConfig for callback propagation

        Returns:
            List of reference strings as they appear in the query, or empty list.
        """
        if not query:
            return []

        try:
            absent, refused_absence = await choose_no_memory_references(query)
            if absent:
                return []
            prompt_template = load_prompt("memory_reference_extraction_prompt", version="v1")
            prompt_text = prompt_template.format(query=query)

            llm = get_llm("memory_reference_extraction")
            agent_config = get_llm_config_for_agent(app_settings, "memory_reference_extraction")
            enriched_config = enrich_config_with_node_metadata(
                config, "memory_reference_extraction"
            )

            result = await asyncio.wait_for(
                get_structured_output(
                    llm=llm,
                    messages=[HumanMessage(content=prompt_text)],
                    schema=_ReferenceList,
                    provider=agent_config.provider,
                    node_name="memory_reference_extraction",
                    config=enriched_config,
                ),
                timeout=llm_call_timeout_seconds("memory_reference_extraction"),
            )

            references = result.references if result else []
            compare_with_extraction(refused_absence, references)

            if references:
                logger.info(
                    "memory_references_extracted",
                    query_length=len(query),
                    count=len(references),
                )
            else:
                logger.debug(
                    "memory_no_references_detected",
                    query_preview=query[:80],
                )

            return references

        except TimeoutError:
            logger.warning(
                "memory_reference_extraction_timeout",
                query_length=len(query),
            )
            return []

        except Exception as e:
            logger.warning(
                "memory_reference_extraction_failed",
                query_length=len(query),
                error=str(e),
                error_type=type(e).__name__,
            )
            return []

    async def _search_memories_targeted(
        self,
        references: list[str],
        user_id: str,
        config: RunnableConfig,
    ) -> list[str] | None:
        """
        Search memories for each reference separately, in parallel.

        Each reference is embedded independently and searched with a higher
        threshold than the broad search, since the embedding is more focused.

        Args:
            references: List of reference terms to search for
            user_id: User ID
            config: RunnableConfig for callback propagation

        Returns:
            Deduplicated list of memory facts, or None if none found.
        """
        from src.core.config import settings
        from src.domains.agents.middleware.memory_injection import (
            get_memory_facts_for_query,
        )

        min_score = settings.memory_min_search_score

        async def search_one(ref: str) -> list[str]:
            try:
                facts = await get_memory_facts_for_query(
                    user_id=user_id,
                    query=ref,
                    limit=3,
                    min_score=min_score,
                )
                return facts or []
            except Exception as e:
                logger.warning(
                    "memory_targeted_search_failed",
                    reference_length=len(ref),
                    error_type=type(e).__name__,
                )
                return []

        # All reference searches in parallel
        results = await asyncio.gather(*[search_one(ref) for ref in references])

        # Deduplicate while preserving order
        seen: set[str] = set()
        merged: list[str] = []
        for facts in results:
            for fact in facts:
                if fact not in seen:
                    seen.add(fact)
                    merged.append(fact)

        if merged:
            logger.info(
                "memory_targeted_search_complete",
                references_count=len(references),
                facts_count=len(merged),
            )

        return merged if merged else None

    async def _retrieve_memory_facts(
        self,
        query: str,
        user_id: str,
        config: RunnableConfig,
    ) -> list[str] | None:
        """
        Retrieve relevant memory facts via broad semantic search.

        Uses the full query for embedding. Results are used for:
        1. Planner context injection (general memory awareness)
        2. Fallback for reference resolution if targeted search fails

        Args:
            query: User's query
            user_id: User ID
            config: RunnableConfig for callback propagation

        Returns:
            List of memory facts or None on error
        """
        from src.core.config import settings

        if not query:
            return None

        try:
            from src.domains.agents.middleware.memory_injection import (
                get_memory_facts_for_query,
            )

            memory_facts = await get_memory_facts_for_query(
                user_id=user_id,
                query=query,
                limit=settings.memory_max_results,
                min_score=settings.memory_min_search_score,
            )

            if memory_facts:
                logger.info(
                    "memory_facts_retrieved",
                    facts_count=len(memory_facts),
                )

            return memory_facts

        except Exception as e:
            logger.warning(
                "memory_facts_retrieval_failed",
                error=str(e),
            )
            return None

    async def _resolve_memory_references(
        self,
        query: str,
        memory_facts: list[str],
        config: RunnableConfig,
    ) -> ResolvedReferences | None:
        """
        Resolve personal references using dedicated MemoryReferenceResolutionService.

        Args:
            query: User's original query
            memory_facts: List of memory facts (from targeted or broad search)
            config: RunnableConfig for callback propagation

        Returns:
            ResolvedReferences with mappings, or None if resolution failed
        """
        from src.domains.agents.services.memory_reference_resolution_service import (
            get_memory_reference_resolution_service,
        )

        try:
            service = get_memory_reference_resolution_service()

            # Format memory facts as string for the service
            memory_facts_str = "\n".join(f"- {fact}" for fact in memory_facts)

            result = await service.resolve_pre_planner(
                query=query,
                memory_facts=memory_facts_str,
                config=config,
            )

            return result

        except Exception as e:
            logger.warning(
                "memory_reference_resolution_failed",
                query_length=len(query),
                error=str(e),
            )
            return None


# =============================================================================
# SINGLETON
# =============================================================================

_resolver: MemoryResolver | None = None


def get_memory_resolver() -> MemoryResolver:
    """Get singleton MemoryResolver instance."""
    global _resolver
    if _resolver is None:
        _resolver = MemoryResolver()
    return _resolver


def reset_memory_resolver() -> None:
    """Reset singleton (for testing)."""
    global _resolver
    _resolver = None


__all__ = [
    "MemoryResolution",
    "MemoryResolver",
    "PendingMemoryResolution",
    "get_memory_resolver",
    "reset_memory_resolver",
]

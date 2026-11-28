"""
Semantic Tool Selector - Phase 1 of LLM-Native Semantic Architecture.

Selects tools based on semantic similarity between user query and tool descriptions.
Uses embeddings to match queries to tools, replacing keyword-based routing.

Key Features:
- **Max-Pooling Strategy**: Each keyword embedded separately, MAX score used
  - Avoids dilution from averaging multiple keywords into one embedding
  - Query "get my last emails" matches exactly with that keyword → 0.85+
- **Double Threshold Strategy**:
  - Hard threshold (0.70): Direct tool injection
  - Soft threshold (0.60): Uncertainty zone with warning
- **Startup Caching**: Tool embeddings computed once at startup
- **Gemini Embeddings**: Uses gemini-embedding-001 (1536 dims) via GeminiRetrievalEmbeddings
  - Shared singleton with memory store and interest deduplication
  - Token tracking via Prometheus metrics
- **Zero Maintenance i18n**: No keyword lists to maintain per language

Architecture:
    User Query → embed_query() → MAX(cosine_similarity(query, keyword_i)) → sorted(score)
                                                ↓
    Score >= 0.70: Direct inject (high confidence)
    0.60 <= Score < 0.70: Inject with uncertainty flag
    Score < 0.60: Not selected

Max-Pooling vs Average-Pooling:
    Average (old): embed("kw1 | kw2 | kw3") → diluted vector → score ~0.60
    Max-Pool (new): MAX(sim(query, embed(kw1)), sim(query, embed(kw2)), ...) → score ~0.85

References:
    - INTELLIGENCE/PLAN_INITIAL.md: Architecture overview
    - INTELLIGENCE/NOTES_TECHNIQUES.md: Double threshold decision
"""

import asyncio
import hashlib
import re
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.services import tool_embeddings_cache as embeddings_cache
from src.domains.agents.services.tool_vectors import (
    Matrix,
    Vector,
    as_matrix,
    as_vector,
    cosine_rows,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_tool_selector import semantic_tool_selector_ready

logger = get_logger(__name__)


# =============================================================================
# CONFIGURATION CONSTANTS (defaults, can be overridden via settings)
# =============================================================================

# Legacy thresholds (kept for backwards compatibility, not used in selection)
DEFAULT_HARD_THRESHOLD = 0.70
DEFAULT_SOFT_THRESHOLD = 0.60
DEFAULT_MAX_TOOLS = 8

# Softmax Temperature Calibration (AFTER min-max stretching)
# Pipeline: raw scores → stretch to [0,1] → softmax with temperature
DEFAULT_SOFTMAX_TEMPERATURE = 0.1  # Strong discrimination with stretching
DEFAULT_CALIBRATED_PRIMARY_MIN = 0.15  # Min probability for primary tool

# Hybrid scoring configuration (CORRECTION 7)
DEFAULT_HYBRID_ALPHA = 0.6  # Description weight (keywords = 1 - alpha)
DEFAULT_HYBRID_MODE = "first_line"  # "first_line", "full", "truncate"


# =============================================================================
# PYDANTIC SCHEMAS
# =============================================================================


@dataclass
class ToolMatch:
    """A tool matched by semantic similarity."""

    tool_name: str
    tool_manifest: ToolManifest
    score: float  # Calibrated score (softmax-calibrated, probability-like)
    confidence: str = "low"  # "high", "medium", "low"
    # Calibrated threshold
    primary_min: float = DEFAULT_CALIBRATED_PRIMARY_MIN

    def __post_init__(self) -> None:
        # Confidence based on calibrated score
        if self.score >= 0.40:  # 40%+ probability = high confidence
            object.__setattr__(self, "confidence", "high")
        elif self.score >= 0.15:  # 15%+ probability = medium confidence
            object.__setattr__(self, "confidence", "medium")
        else:
            object.__setattr__(self, "confidence", "low")


@dataclass
class ToolSelectionResult:
    """Result of semantic tool selection."""

    selected_tools: list[ToolMatch] = field(default_factory=list)
    top_score: float = 0.0  # Calibrated top score (probability-like)
    has_uncertainty: bool = False
    all_scores: dict[str, float] = field(default_factory=dict)  # Calibrated scores

    @property
    def tool_names(self) -> list[str]:
        """Get list of selected tool names."""
        return [t.tool_name for t in self.selected_tools]

    @property
    def tools_with_scores(self) -> list[dict]:
        """Get tools with scores for debugging."""
        return [
            {
                "tool": t.tool_name,
                "score": round(t.score, 3),
                "confidence": t.confidence,
            }
            for t in self.selected_tools
        ]


# =============================================================================
# SEMANTIC TOOL SELECTOR
# =============================================================================


class SemanticToolSelector:
    """
    Selects tools based on semantic similarity with user queries.

    Uses embeddings to match queries to tool descriptions, enabling
    language-agnostic tool selection without keyword maintenance.

    Singleton pattern for startup caching of tool embeddings.

    Usage:
        # Get singleton instance
        selector = await get_tool_selector()

        # Select tools for query
        result = await selector.select_tools(
            query="find Jean's contacts",
            available_tools=registry.list_tool_manifests()
        )

        # Check results
        for tool in result.selected_tools:
            print(f"{tool.tool_name}: {tool.score:.2f} ({tool.confidence})")
    """

    _instance: SemanticToolSelector | None = None
    _lock: asyncio.Lock = asyncio.Lock()

    def __init__(self) -> None:
        """Initialize the selector (use get_tool_selector() instead)."""
        self._embeddings: Any | None = None
        # Max-pooling: one keyword vector per row of a float32 matrix per tool
        # (ADR-283 amendment 2026-10-12: as lists of Python floats the native
        # catalogue cost 78 MB per worker, as float32 arrays 10 MB).
        self._tool_keyword_embeddings: dict[str, Matrix] = {}
        self._embedding_dimensions: int = 0
        # Track which keywords belong to which tool (for debugging)
        self._tool_keywords: dict[str, list[str]] = {}
        self._tool_manifests: dict[str, ToolManifest] = {}
        self._initialized: bool = False
        # Max tools limit
        self._max_tools: int = DEFAULT_MAX_TOOLS
        # Softmax calibration parameters
        self._softmax_temperature: float = DEFAULT_SOFTMAX_TEMPERATURE
        self._calibrated_primary_min: float = DEFAULT_CALIBRATED_PRIMARY_MIN
        # Hybrid scoring (CORRECTION 7: Description + Keywords)
        self._tool_description_embeddings: dict[str, Vector] = {}
        self._hybrid_alpha: float = DEFAULT_HYBRID_ALPHA
        self._hybrid_mode: str = DEFAULT_HYBRID_MODE
        self._hybrid_enabled: bool = True

    @classmethod
    async def get_instance(cls) -> SemanticToolSelector:
        """Get or create the singleton instance."""
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    cls._instance = SemanticToolSelector()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Reset the singleton (tests, shutdown): no selector holds the embeddings any more."""
        cls._instance = None
        semantic_tool_selector_ready.set(0)

    def _extract_semantic_description(self, description: str) -> str:
        """Extract semantic-relevant portion of tool description for embedding.

        Strategy: First line contains the tool summary (by convention).
        Format: "**Tool: name** - Summary description."

        This avoids embedding technical details (MODES, PARAMETERS, etc.)
        that would dilute the semantic signal.

        Args:
            description: Full tool description string.

        Returns:
            First line (semantic summary) or full description if single line.
        """
        if not description:
            return ""

        # Split on first newline
        first_line = description.split("\n")[0].strip()

        # Remove markdown formatting for cleaner embedding
        # "**Tool: name** - Summary" → "Tool: name - Summary"
        clean_line = re.sub(r"\*\*([^*]+)\*\*", r"\1", first_line)

        return clean_line

    @staticmethod
    def _compute_content_hash(
        all_texts: list[str],
        text_metadata: list[tuple[str, str]],
        model_name: str,
    ) -> str:
        """Compute a deterministic SHA-256 hash of the embedding inputs.

        Used to detect whether tool descriptions/keywords have changed since
        the last startup, avoiding unnecessary Gemini API calls.

        Args:
            all_texts: All texts to embed (descriptions + keywords).
            text_metadata: Parallel list of (tool_name, text_type) tuples.
            model_name: Embedding model identifier (hash changes if model changes).

        Returns:
            Hex-encoded SHA-256 digest.
        """
        hasher = hashlib.sha256()
        hasher.update(model_name.encode())
        for text, (tool_name, text_type) in zip(all_texts, text_metadata, strict=True):
            hasher.update(f"{tool_name}|{text_type}|{text}".encode())
        return hasher.hexdigest()

    async def initialize(
        self,
        tool_manifests: list[ToolManifest],
        max_tools: int | None = None,
        softmax_temperature: float | None = None,
        calibrated_primary_min: float | None = None,
    ) -> None:
        """
        Initialize the selector with tool manifests.

        Computes and caches embeddings for all tool descriptions. Called at
        startup, and again by the background recovery when that attempt failed
        (``tool_selector_recovery``, ADR-163 amendment 2026-11-26).

        Args:
            tool_manifests: List of all available tool manifests
            max_tools: Optional override for max tools to return
            softmax_temperature: Temperature for softmax calibration
            calibrated_primary_min: Min calibrated score for primary tool
        """
        if self._initialized:
            logger.warning("semantic_tool_selector_already_initialized")
            return

        # Load from settings if not provided
        # Use defaults if settings not available
        with suppress(Exception):
            from src.core.config import get_settings

            settings = get_settings()
            if max_tools is None:
                max_tools = settings.semantic_tool_selector_max_tools
            if softmax_temperature is None:
                softmax_temperature = settings.v3_tool_softmax_temperature
            if calibrated_primary_min is None:
                calibrated_primary_min = settings.v3_tool_calibrated_primary_min
            # CORRECTION 7: Load hybrid scoring settings
            hybrid_alpha = getattr(settings, "v3_tool_selector_hybrid_alpha", None)
            if hybrid_alpha is not None:
                self._hybrid_alpha = hybrid_alpha
            hybrid_mode = getattr(settings, "v3_tool_selector_hybrid_mode", None)
            if hybrid_mode is not None:
                self._hybrid_mode = hybrid_mode
            hybrid_enabled = getattr(settings, "v3_tool_selector_hybrid_enabled", None)
            if hybrid_enabled is not None:
                self._hybrid_enabled = hybrid_enabled

        # Apply overrides
        if max_tools is not None:
            self._max_tools = max_tools
        if softmax_temperature is not None:
            self._softmax_temperature = softmax_temperature
        if calibrated_primary_min is not None:
            self._calibrated_primary_min = calibrated_primary_min

        # The embeddings model: the shared memory-embeddings singleton.
        from src.core.config import settings as app_settings
        from src.infrastructure.llm.memory_embeddings import get_memory_embeddings

        self._embeddings = get_memory_embeddings()
        # The cache is keyed on the model AND the width it is asked for: the same
        # model serves 384 or 1536 dimensions on request, and a cache written at
        # one width compared with queries at the other scored every tool 0 in
        # silence (measured on dev 2026-09-19: 163 dimension-mismatch warnings per
        # turn, the ranking blind, no error).
        from src.domains.agents.services.tool_embeddings_envelope import embedding_model_key

        self._embedding_model_name = embedding_model_key()
        self._embedding_dimensions = int(app_settings.memory_embedding_dimensions)

        # Collect ALL texts for batch embedding (descriptions + keywords)
        all_texts: list[str] = []
        text_metadata: list[tuple[str, str]] = []  # (tool_name, type)

        description_count = 0
        keyword_count = 0
        for manifest in tool_manifests:
            self._tool_manifests[manifest.name] = manifest

            # 1. Description embedding (PRIMARY - semantic context)
            if self._hybrid_enabled:
                desc_semantic = self._extract_semantic_description(manifest.description)
                if desc_semantic:
                    all_texts.append(desc_semantic)
                    text_metadata.append((manifest.name, "description"))
                    description_count += 1

            # 2. Keyword embeddings (REFINEMENT - disambiguation)
            # Keep [manifest.name] fallback: tools without keywords OR description
            # would be invisible to scoring otherwise (score=0 → never selected)
            keywords = manifest.semantic_keywords or [manifest.name]
            self._tool_keywords[manifest.name] = keywords
            keyword_count += len(keywords)
            for keyword in keywords:
                all_texts.append(keyword)
                text_metadata.append((manifest.name, "keyword"))

        logger.info(
            "semantic_tool_selector_initializing",
            tool_count=len(tool_manifests),
            description_count=description_count,
            keyword_count=keyword_count,
            total_embeddings=len(all_texts),
            model=self._embedding_model_name,
            max_tools=self._max_tools,
            softmax_temperature=self._softmax_temperature,
            calibrated_primary_min=self._calibrated_primary_min,
            hybrid_alpha=self._hybrid_alpha,
            hybrid_enabled=self._hybrid_enabled,
            strategy=(
                "hybrid-softmax-calibrated"
                if self._hybrid_enabled
                else "softmax-calibrated-max-pooling"
            ),
        )

        # DEBUG: Log email tool keywords (unified tool)
        if "get_emails_tool" in self._tool_keywords:
            kws = self._tool_keywords["get_emails_tool"]
            logger.debug(
                "debug_email_tool_keywords",
                tool_name="get_emails_tool",
                keyword_count=len(kws),
                keywords_preview=kws[:5],
            )

        # Compute or load embeddings (differential cache).
        cache_path = embeddings_cache.resolve_cache_path()

        content_hash = self._compute_content_hash(
            all_texts, text_metadata, self._embedding_model_name
        )

        try:
            # Either the cache, or the exclusive right to compute it. Without that
            # claim every worker missed together and embedded the same catalogue at
            # once, which the provider answered with a capacity 429 and which
            # killed two workers in production (ADR-163).
            cached_embeddings, claim = await embeddings_cache.load_or_claim(
                cache_path,
                content_hash,
                expected_count=len(all_texts),
                expected_dimension=self._embedding_dimensions,
            )

            if cached_embeddings is not None:
                all_embeddings = cached_embeddings
                logger.info(
                    "semantic_tool_selector_cache_hit",
                    cache_path=str(cache_path),
                    total_embeddings=len(all_embeddings),
                )
            else:
                logger.info(
                    "semantic_tool_selector_cache_miss",
                    cache_path=str(cache_path),
                    total_texts=len(all_texts),
                    claimed=claim is not None,
                )
                try:
                    all_embeddings = await self._embeddings.aembed_documents(all_texts)
                    embeddings_cache.save(cache_path, content_hash, all_embeddings)
                finally:
                    # Released even when the call raised: that is what turns four
                    # simultaneous attempts into a relay of single attempts.
                    if claim is not None:
                        embeddings_cache.release(claim)

            # Distribute embeddings by type, in their compact form: the lists the
            # cache or the embedder handed over die with this method.
            keyword_rows: dict[str, list[Any]] = {}
            for i, (tool_name, text_type) in enumerate(text_metadata):
                if text_type == "description":
                    self._tool_description_embeddings[tool_name] = as_vector(all_embeddings[i])
                else:  # keyword
                    keyword_rows.setdefault(tool_name, []).append(all_embeddings[i])
            for tool_name, rows in keyword_rows.items():
                self._tool_keyword_embeddings[tool_name] = as_matrix(rows)

            self._initialized = True
            semantic_tool_selector_ready.set(1)

            logger.info(
                "semantic_tool_selector_initialized",
                tool_count=len(tool_manifests),
                total_embeddings=len(all_embeddings),
                tools_with_descriptions=len(self._tool_description_embeddings),
                tools_with_keywords=len(self._tool_keyword_embeddings),
                from_cache=cached_embeddings is not None,
            )

        except Exception as e:
            logger.error(
                "semantic_tool_selector_initialization_failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

    def _description_score(
        self, name: str, query_embedding: Vector, extra_embeddings: dict[str, dict] | None
    ) -> float:
        """Cosine to the tool's description vector (hybrid mode), startup cache first."""
        from src.infrastructure.llm.local_embeddings import cosine_similarity

        if not self._hybrid_enabled:
            return 0.0
        vector = self._tool_description_embeddings.get(name)
        if vector is None and extra_embeddings and name in extra_embeddings:
            vector = extra_embeddings[name].get("description")
        if vector is None or len(vector) == 0:
            return 0.0
        return cosine_similarity(query_embedding, vector)

    def _keyword_score(
        self, name: str, query_embedding: Vector, extra_embeddings: dict[str, dict] | None
    ) -> tuple[float, str]:
        """Best cosine over the tool's keyword vectors, and which keyword won.

        A matrix (the startup cache, a compact envelope) is scored in one
        product; a list of vectors (a legacy envelope) row by row — the same
        numbers, the same « nothing above zero wins » rule.
        """
        from src.infrastructure.llm.local_embeddings import cosine_similarity

        if name in self._tool_keyword_embeddings:
            vectors = self._tool_keyword_embeddings[name]
            names = self._tool_keywords.get(name, [])
        elif extra_embeddings and name in extra_embeddings:
            vectors = extra_embeddings[name].get("keywords", [])
            names = extra_embeddings[name].get("keyword_names", [])
        else:
            return 0.0, ""
        if isinstance(vectors, np.ndarray):
            sims = cosine_rows(query_embedding, vectors)
            if sims.size == 0 or float(sims.max()) <= 0.0:
                return 0.0, ""
            i = int(sims.argmax())
            return float(sims[i]), (names[i] if i < len(names) else f"keyword_{i}")
        best, best_kw = 0.0, ""
        for i, vector in enumerate(vectors):
            sim = cosine_similarity(query_embedding, vector)
            if sim > best:
                best, best_kw = sim, (names[i] if i < len(names) else f"keyword_{i}")
        return best, best_kw

    def _query_vector(self, query_embedding: Any) -> Vector | None:
        """The query as a float32 vector, or None when its width is not the catalogue's.

        A query of another width scores every tool 0.0 whatever happens; it used
        to be said once per vector (163 warnings per turn, measured 2026-09-19).
        It is said ONCE here, with both widths, and no vector is compared.
        """
        query = as_vector(query_embedding)
        if self._embedding_dimensions and query.shape[0] != self._embedding_dimensions:
            logger.warning(
                "semantic_tool_selector_query_width_mismatch",
                query_width=int(query.shape[0]),
                catalogue_width=self._embedding_dimensions,
            )
            return None
        return query

    def _combined_score(self, desc_score: float, keyword_score: float) -> float:
        """The hybrid weighting when both exist; whichever exists otherwise; 0.0 when none."""
        if desc_score > 0 and keyword_score > 0:
            return self._hybrid_alpha * desc_score + (1 - self._hybrid_alpha) * keyword_score
        return desc_score or keyword_score

    def _hybrid_score(
        self,
        name: str,
        query_embedding: Vector,
        extra_embeddings: dict[str, dict] | None,
    ) -> tuple[float, dict[str, Any]]:
        """Raw hybrid score of ONE tool — the one formula both readers share.

        Description cosine (when hybrid scoring is on) weighted with the best
        keyword cosine; the startup caches first, the per-request embeddings
        (user MCP tools) as the fallback. A tool with no vector anywhere scores
        0.0 — never an error.

        Args:
            name: Tool (manifest) name.
            query_embedding: The query's vector.
            extra_embeddings: Per-request ``{name: {"description", "keywords",
                "keyword_names"}}`` vectors.

        Returns:
            ``(score, details)`` — the details feed the selection log.
        """
        desc_score = self._description_score(name, query_embedding, extra_embeddings)
        keyword_score, best_kw = self._keyword_score(name, query_embedding, extra_embeddings)
        final_score = self._combined_score(desc_score, keyword_score)
        mode = (
            "hybrid"
            if desc_score > 0 and keyword_score > 0
            else ("desc" if desc_score > 0 else "kw")
        )
        details = {
            "desc_score": round(desc_score, 3),
            "keyword_score": round(keyword_score, 3),
            "best_keyword": best_kw,
            "final_score": round(final_score, 3),
            "mode": mode,
        }
        return final_score, details

    async def embed_query(self, query: str) -> list[float]:
        """The query's vector — paid ONCE, then handed to every reader of a turn.

        Args:
            query: The text to embed (the router's English pivot).

        Returns:
            The embedding.

        Raises:
            RuntimeError: When the selector is not initialized.
        """
        if not self._initialized or not self._embeddings:
            raise RuntimeError("SemanticToolSelector not initialized. Call initialize() first.")
        result: list[float] = await self._embeddings.aembed_query(query)
        return result

    def rank_tools(
        self,
        query_embedding: list[float],
        manifests: Sequence[Any],
        extra_embeddings: dict[str, dict] | None = None,
    ) -> list[str]:
        """Every candidate by raw relevance, most relevant first — the GLOBAL order.

        Where :meth:`select_tools` answers « which few tools » for the planner's
        catalogue (calibrated, thresholded, capped), this answers « in what
        order » for a reader that binds many — the ReAct loop, whose cap used
        to cut in registration order. No calibration: the softmax is monotonic,
        so the order is the same and the raw scores compare across turns.
        Stable: tools no vector can score keep their input order, at the end.

        The candidates are the manifests AND every per-request vector whose
        name is not a manifest: an iterative user MCP server exposes one task
        manifest while its individual tools — the ones the ReAct loop binds —
        carry vectors and no manifest of their own. A vector exists to rank
        its tool; a name both places holds is ranked once.

        Args:
            query_embedding: The query's vector (:meth:`embed_query`).
            manifests: The candidates, in their declared order.
            extra_embeddings: Per-request vectors (user MCP tools), by tool name.

        Returns:
            Tool names, most relevant first.
        """
        names = [m.name for m in manifests]
        known = set(names)
        names.extend(name for name in (extra_embeddings or {}) if name not in known)
        query = self._query_vector(query_embedding)
        if query is None:
            return names
        scored = [
            (self._hybrid_score(name, query, extra_embeddings)[0], index, name)
            for index, name in enumerate(names)
        ]
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [name for _score, _index, name in scored]

    async def select_tools(
        self,
        query: str,
        available_tools: list[ToolManifest] | None = None,
        max_results: int | None = None,
        include_context_utilities: bool = True,
        extra_embeddings: dict[str, dict] | None = None,
        query_embedding: list[float] | None = None,
    ) -> ToolSelectionResult:
        """
        Select tools matching the user query.

        Selection is RELATIVE, not absolute: raw cosine scores are min-max
        stretched across the candidate set, softmaxed into a distribution, and
        cut at ``v3_tool_calibrated_primary_min``. A tool scoring below 0.40
        after calibration also raises ``has_uncertainty``.

        Args:
            query: User query to match
            available_tools: Optional filter to specific tools
            max_results: Maximum tools to return (default: from settings)
            include_context_utilities: If True, include utility tools when
                top score < 0.85 (prevents over-specificity)
            extra_embeddings: Per-request pre-computed embeddings (e.g., user MCP tools).
                Dict keyed by adapter tool name with "description" (vector) and
                "keywords" (list of vectors) sub-keys. Used as fallback when the
                tool is not found in the singleton's startup-computed caches.
            query_embedding: The query's vector when the caller already paid
                for it (:meth:`embed_query`); embedded here otherwise.

        Returns:
            ToolSelectionResult with matched tools and scores
        """
        if not self._initialized or not self._embeddings:
            raise RuntimeError("SemanticToolSelector not initialized. Call initialize() first.")

        # Use configured max_tools if not overridden
        max_results = max_results or self._max_tools

        # Embed the query — unless the caller hands the vector it already paid for.
        if query_embedding is None:
            query_embedding = await self._embeddings.aembed_query(query)
        query_vector = self._query_vector(query_embedding)

        # Determine which tools to compare against
        if available_tools:
            tool_names = [t.name for t in available_tools]
        else:
            tool_names = list(self._tool_keyword_embeddings.keys())

        # Calculate scores: HYBRID (desc+kw) if enabled, else KEYWORDS-ONLY (legacy)
        scores: dict[str, float] = {}
        scoring_details: dict[str, dict] = {}  # For debugging

        for name in tool_names:
            if query_vector is None:  # a query of another width: nothing to compare
                scores[name], scoring_details[name] = 0.0, {"final_score": 0.0, "mode": "none"}
                continue
            scores[name], scoring_details[name] = self._hybrid_score(
                name, query_vector, extra_embeddings
            )

        # Apply softmax calibration to amplify score differences
        calibrated_scores = self._apply_softmax_calibration(scores)

        # Sort by CALIBRATED score descending (for selection)
        sorted_tools = sorted(calibrated_scores.items(), key=lambda x: x[1], reverse=True)
        top_calibrated_score = sorted_tools[0][1] if sorted_tools else 0.0

        # Apply calibrated threshold filtering:
        # Only keep tools with calibrated_score > calibrated_primary_min (strictly greater)
        selected: list[ToolMatch] = []
        has_uncertainty = False

        for name, calibrated_score in sorted_tools[:max_results]:
            # Filter: only tools with score strictly > threshold
            if calibrated_score <= self._calibrated_primary_min:
                continue

            # Get manifest from cache or available_tools
            manifest = self._get_manifest(name, available_tools)
            if not manifest:
                # Dropping it is correct — a tool cannot be injected without its
                # contract — but it must not be invisible: the score stays in
                # `all_scores`, so `top_score` can point at a tool that was
                # never offered to the LLM, and the assistant then answers that
                # it cannot do something it scored highest on. Reachable when a
                # per-request embedding (user MCP) names a tool that neither the
                # offered list nor the startup cache knows.
                logger.warning(
                    "semantic_tool_selection_manifest_missing",
                    tool_name=name,
                    calibrated_score=round(calibrated_score, 3),
                    is_top_scorer=name == sorted_tools[0][0],
                    had_available_tools=available_tools is not None,
                )
                continue

            match = ToolMatch(
                tool_name=name,
                tool_manifest=manifest,
                score=calibrated_score,  # Use calibrated score
                primary_min=self._calibrated_primary_min,
            )
            selected.append(match)

            # Track uncertainty if calibrated score is low
            if calibrated_score < 0.40:  # Less than 40% probability = uncertainty
                has_uncertainty = True

        result = ToolSelectionResult(
            selected_tools=selected,
            top_score=top_calibrated_score,
            has_uncertainty=has_uncertainty,
            all_scores=calibrated_scores,  # Return calibrated scores
        )

        # Log selection with hybrid scoring info
        logger.info(
            "semantic_tool_selection_complete",
            query_length=len(query),
            selected_count=len(selected),
            top_calibrated_score=round(top_calibrated_score, 3),
            softmax_temperature=self._softmax_temperature,
            hybrid_alpha=self._hybrid_alpha,
            hybrid_enabled=self._hybrid_enabled,
            has_uncertainty=has_uncertainty,
            top_tools=[
                {
                    "tool": t.tool_name,
                    "score": round(t.score, 3),
                    "details": scoring_details.get(t.tool_name, {}),
                }
                for t in selected[:3]
            ],
            all_calibrated_top5=[
                (name, round(calibrated_scores.get(name, 0), 3)) for name, _ in sorted_tools[:5]
            ],
        )

        return result

    def _get_manifest(
        self, tool_name: str, available_tools: list[ToolManifest] | None = None
    ) -> ToolManifest | None:
        """
        Get manifest by name from available tools or cached manifests.

        Args:
            tool_name: Tool name to look up
            available_tools: Optional list to search first

        Returns:
            ToolManifest if found, None otherwise
        """
        # First check available_tools if provided
        if available_tools:
            for t in available_tools:
                if t.name == tool_name:
                    return t
        # Fallback to cached manifests
        return self._tool_manifests.get(tool_name)

    def _apply_softmax_calibration(
        self,
        raw_scores: dict[str, float],
        temperature: float | None = None,
    ) -> dict[str, float]:
        """
        Apply min-max stretching + softmax to calibrate raw cosine similarity scores.

        Two-stage calibration for maximum discrimination:
        1. Min-max stretching: [0.65, 0.70] → [0.0, 1.0] (amplifies relative differences)
        2. Softmax with temperature: [0.0, 1.0] → probability distribution

        Args:
            raw_scores: Dict of tool_name -> raw cosine similarity score
            temperature: Softmax temperature (lower = sharper). Uses instance default if None.

        Returns:
            Dict of tool_name -> calibrated probability-like score (sum to 1.0)
        """
        if not raw_scores:
            return {}

        if len(raw_scores) == 1:
            # Single tool = 100% probability
            return {list(raw_scores.keys())[0]: 1.0}

        temp = temperature if temperature is not None else self._softmax_temperature

        # Convert to numpy for stable computation
        tool_names = list(raw_scores.keys())
        scores_array = np.array([raw_scores[name] for name in tool_names])

        # STAGE 1: Min-Max Stretching
        min_score = np.min(scores_array)
        max_score = np.max(scores_array)
        score_range = max_score - min_score

        if score_range < 1e-6:
            # All scores identical - uniform distribution
            uniform_prob = 1.0 / len(tool_names)
            return dict.fromkeys(tool_names, uniform_prob)

        # Stretch to [0, 1] range
        stretched = (scores_array - min_score) / score_range

        # STAGE 2: Softmax with Temperature
        scaled = stretched / temp
        scaled_shifted = scaled - np.max(scaled)  # Prevent overflow
        exp_scores = np.exp(scaled_shifted)

        # Normalize to get probabilities
        softmax_scores = exp_scores / np.sum(exp_scores)

        return {name: float(softmax_scores[i]) for i, name in enumerate(tool_names)}

    def get_cached_tools(self) -> list[str]:
        """Get list of cached tool names."""
        return list(self._tool_keyword_embeddings.keys())

    def is_initialized(self) -> bool:
        """Check if selector is initialized."""
        return self._initialized


# =============================================================================
# SINGLETON ACCESSOR
# =============================================================================


async def get_tool_selector() -> SemanticToolSelector:
    """
    Get the singleton SemanticToolSelector instance.

    Returns:
        Initialized SemanticToolSelector instance

    Usage:
        selector = await get_tool_selector()
        result = await selector.select_tools(query, available_tools)
    """
    return await SemanticToolSelector.get_instance()


async def initialize_tool_selector(tool_manifests: list[ToolManifest]) -> SemanticToolSelector:
    """
    Initialize the tool selector with manifests.

    Should be called once at application startup.

    Args:
        tool_manifests: All available tool manifests

    Returns:
        Initialized SemanticToolSelector instance
    """
    selector = await get_tool_selector()
    await selector.initialize(tool_manifests)
    return selector


def reset_tool_selector() -> None:
    """Reset the singleton (for testing)."""
    SemanticToolSelector.reset_instance()


# =============================================================================
# USER MCP EMBEDDING COMPUTATION
# =============================================================================


async def compute_tool_embeddings(
    tool_metadata: list[dict[str, Any]],
    server_name: str,
) -> dict[str, dict[str, Any]]:
    """
    Compute E5 embeddings for MCP tool metadata (description + keywords).

    Called at MCP server registration (test_connection) to pre-compute embeddings
    that will be loaded at request time for semantic scoring.

    Reuses the SemanticToolSelector's loaded E5 model. Same pattern as
    SemanticToolSelector.initialize() for native tools:
    - Description: first line cleaned (via _extract_semantic_description logic)
    - Keywords: [server_name, tool_name, *description_words]

    Args:
        tool_metadata: List of {"name": str, "description": str, ...}
        server_name: Server name (used as keyword for domain signal)

    Returns:
        Dict keyed by raw MCP tool_name with "description" (vector) and
        "keywords" (list of vectors) sub-keys. Re-keyed to adapter names
        at request time (see user_context.py setup_user_mcp_tools).
    """
    selector = await get_tool_selector()
    if not selector._initialized or not selector._embeddings:
        logger.warning(
            "compute_tool_embeddings_skipped",
            reason="selector_not_initialized",
        )
        return {}

    embeddings_model = selector._embeddings
    result: dict[str, dict[str, Any]] = {}

    all_texts: list[str] = []
    text_metadata: list[tuple[str, str]] = []  # (tool_name, "description"|"keyword")
    keyword_map: dict[str, list[str]] = {}

    from src.domains.agents.services.tool_embeddings_envelope import tool_embedding_texts

    for tool in tool_metadata:
        name = tool.get("name", "")
        # The texts are composed ONCE (the envelope module), so a vector's
        # stored identity always names the texts it was computed from (M6).
        description_line, keywords = tool_embedding_texts(tool, server_name=server_name)
        if description_line:
            all_texts.append(description_line)
            text_metadata.append((name, "description"))
        keyword_map[name] = keywords
        for kw in keywords:
            all_texts.append(kw)
            text_metadata.append((name, "keyword"))

    if not all_texts:
        return {}

    # Batch embed (efficient — single model call for all texts)
    all_embeddings = await embeddings_model.aembed_documents(all_texts)

    # Distribute embeddings by tool and type
    for i, (tool_name, text_type) in enumerate(text_metadata):
        if tool_name not in result:
            result[tool_name] = {}
        if text_type == "description":
            result[tool_name]["description"] = all_embeddings[i]
        else:
            if "keywords" not in result[tool_name]:
                result[tool_name]["keywords"] = []
            result[tool_name]["keywords"].append(all_embeddings[i])

    # Add keyword names for debugging/traceability
    for tool_name, keywords in keyword_map.items():
        if tool_name in result:
            result[tool_name]["keyword_names"] = keywords

    logger.info(
        "tool_embeddings_computed",
        server_name=server_name,
        tool_count=len(tool_metadata),
        embedded_tools=len(result),
        total_vectors=len(all_embeddings),
    )

    return result


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "SemanticToolSelector",
    "ToolMatch",
    "ToolSelectionResult",
    "get_tool_selector",
    "initialize_tool_selector",
    "reset_tool_selector",
    "compute_tool_embeddings",
    "DEFAULT_MAX_TOOLS",
    "DEFAULT_SOFTMAX_TEMPERATURE",
    "DEFAULT_CALIBRATED_PRIMARY_MIN",
    "DEFAULT_HYBRID_ALPHA",
    "DEFAULT_HYBRID_MODE",
]

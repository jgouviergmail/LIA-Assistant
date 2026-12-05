"""
Gemini Retrieval Embeddings with automatic task_type and Prometheus tracking.

Wraps langchain_google_genai.GoogleGenerativeAIEmbeddings to:
- Automatically set task_type=RETRIEVAL_QUERY for embed_query
- Automatically set task_type=RETRIEVAL_DOCUMENT for embed_documents
- Track tokens consumed via Prometheus metrics
- Track costs via DB persistence (EmbeddingTrackingContext)

The task_type parameter is the key to good discrimination: it tells Gemini
to encode queries and documents in asymmetric but aligned spaces, so that
short queries like "ma femme" match relevant documents like
"Mon épouse s'appelle Léa Lemoine" with high scores, while unrelated
documents score low. This is equivalent to E5's "query:"/"passage:" prefixes.

Phase: v1.15.0 — Gemini embedding migration for multilingual retrieval
Created: 2026-04-02
"""

from __future__ import annotations

import random
import re
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from functools import partial
from typing import Any, TypeVar
from uuid import UUID

from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from src.core.config import settings
from src.core.constants import (
    CJK_SCRIPT_RANGES,
    EMBEDDING_PROVIDER_DELAY_JITTER_SECONDS,
    EMBEDDING_PROVIDER_DELAY_MARGIN_SECONDS,
)
from src.core.exceptions import MaxRetriesExceededError, UsageLimitExceededError
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur
from src.infrastructure.llm.embedding_batches import embedding_document_batches
from src.infrastructure.llm.embedding_context import embedding_owner
from src.infrastructure.llm.embedding_errors import (
    embedding_retry_reason,
    is_transient_embedding_error,
    provider_retry_delay_seconds,
)
from src.infrastructure.llm.embedding_patience import embeddings_may_wait
from src.infrastructure.llm.providers.adapter import configured_api_key, environment_key
from src.infrastructure.llm.tracked_embeddings import (
    EMBEDDING_FAILED,
    EMBEDDING_SUCCEEDED,
    embedding_api_calls_total,
    embedding_api_latency_seconds,
    embedding_call_outcomes_total,
    embedding_cost_total,
    embedding_provider_errors_total,
    embedding_shaper_outcomes_total,
    embedding_tokens_consumed_total,
)
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.series_at_zero import export_at_zero
from src.infrastructure.rate_limiting.slot_waiter import wait_for_slot
from src.infrastructure.utils.retry import retry_async

logger = get_logger(__name__)

#: The provider whose key an administrator enters in LLM Configuration — read first.
GEMINI_PROVIDER_ID = "gemini"
#: The generic Google key (Maps, photos…) a single-key setup reuses — the last resort.
GENERIC_GOOGLE_KEY_ENV = "GOOGLE_API_KEY"


def resolve_gemini_embedding_key() -> str:
    """The key the embeddings run on NOW — one resolution for every caller.

    Read at every call, never captured, so a key entered or replaced in the
    administration reaches memory recall, document search, journal search and
    interest matching without a restart. The order is the one every provider
    key follows, read by the same function (``providers/adapter.configured_api_key``):
    the Google Gemini key entered in LLM Configuration — where the guided
    installer stores the one it asks — then ``GOOGLE_GEMINI_API_KEY``; the
    embeddings add ``GOOGLE_API_KEY`` for a setup that keeps one Google key for
    everything. Five copies of this read stopped at the environment, so the key
    the installer and the administration hold never reached these features.

    Returns:
        The key, or ``""`` when none is configured.
    """
    return configured_api_key(GEMINI_PROVIDER_ID) or environment_key(GENERIC_GOOGLE_KEY_ENV) or ""


class _TransientEmbeddingError(Exception):
    """Marker used to tell :func:`retry_async` which failures to retry.

    The retry helper selects on exception TYPE, while the provider expresses
    itself as a status code buried in a wrapped exception, so the verdict of
    :func:`is_transient_embedding_error` needs a type to travel in.

    It is a marker, never a replacement: the original exception is chained with
    ``from``, so a caller with its own retry policy still reaches the provider's
    status code by walking ``__cause__``.
    """


def _shaper_key(model_name: str) -> str:
    """Shaper key for a model.

    The provider quota is enforced per BASE MODEL across the whole project, so
    the budget is global. Keyed per user, every user would get their own and
    the shaper would shape nothing.
    """
    return f"ratelimit:embeddings:{model_name}"


T = TypeVar("T")


def _jitter_seconds() -> float:
    """The spread added to a served delay, so one batch does not return as one."""
    return random.uniform(0.0, EMBEDDING_PROVIDER_DELAY_JITTER_SECONDS)


def _named_delay_budget(attempt: int, *, patient: bool) -> float:
    """The longest provider-named delay a caller serves before its next attempt.

    Everything is on somebody's turn unless it says otherwise, and serves no
    more than the wait it already makes: past that, the provider has said the
    retry cannot succeed. Declared bulk work serves up to its patience — and
    never LESS than everything else, so a patience switched off (0) leaves it
    exactly the ordinary retry.

    Args:
        attempt: Index of the attempt that just failed (0 for the first).
        patient: Whether the work declared it may wait (``patient_embeddings``).

    Returns:
        The budget in seconds.
    """
    ordinary = float(settings.embedding_retry_backoff_factor**attempt)
    if patient:
        return max(settings.embedding_patient_retry_max_wait_seconds, ordinary)
    return ordinary


def _exact_str(text: str) -> str:
    """Return ``text`` as an EXACT ``str`` — a subclass instance is copied down.

    The SDK loses the text of a ``str`` SUBCLASS: google-genai validates
    ``contents`` through a pydantic union in which ``Content``
    (``from_attributes=True``) precedes ``str``, and a subclass instance is
    accepted as an attribute-less object — an EMPTY ``Content``. Measured in
    production on 2026-09-05: ``"content": {}`` on the wire and ``500 INTERNAL``
    back, on every RAG query of every turn, identical on google-genai 1.67.0 and
    2.10.0 under pydantic 2.13.4. ``HumanMessage.text`` IS such a subclass
    (langchain-core's ``TextAccessor``), and the memory path only survived
    because slicing (``message[:N]``) happens to yield a plain ``str``.

    Normalising here, at the single funnel every Gemini embedding goes through,
    means no caller can reintroduce the defect by forgetting to slice. An exact
    ``str`` is returned as the same object: the nominal path costs nothing.

    Args:
        text: Any ``str`` instance, subclass or not.

    Returns:
        The same object when it is exactly a ``str``, else a plain ``str`` copy.
    """
    return text if type(text) is str else str(text)


def _exact_strs(texts: list[str]) -> list[str]:
    """Apply :func:`_exact_str` to a batch (see there for why it exists)."""
    return [_exact_str(text) for text in texts]


#: Reason label when the classifier finds nothing transient: the provider said
#: the failure is final (a malformed input, an invalid key).
_PERMANENT_REASON = "permanent"


def _count_provider_error(model_name: str, exc: BaseException) -> None:
    """Count one refused attempt under the reason the retry classified it with.

    One classification, two readers: what decides whether to retry is exactly
    what the metric publishes, so a dashboard and a diagnosis can never disagree
    with the retry about what the provider said.
    """
    embedding_api_calls_total.labels(model=model_name, status="error").inc()
    embedding_provider_errors_total.labels(
        model=model_name, reason=embedding_retry_reason(exc) or _PERMANENT_REASON
    ).inc()


# Characters belonging to a space-less script, counted one token each.
_CJK_CHAR = re.compile(f"[{CJK_SCRIPT_RANGES}]")

# Characters per token for space-separated scripts. Measured against the real
# Gemini tokenizer over fr/en/de/es/it corpora (2026-08-22): 4 lands within a few
# percent, so this half of the estimate is unchanged.
_CHARS_PER_TOKEN = 4


def _estimate_tokens(texts: list[str]) -> int:
    """Estimate the Gemini token count of a batch, script by script.

    Space-less scripts (zh, ja, ko) tokenize at roughly one token per character,
    space-separated ones at roughly one per four. Applying the 4-character rule
    to Chinese under-counted it by 41-57%, and the whole multilingual corpus by
    15%; splitting the two brings the aggregate to +1% (measured 2026-08-22 over
    36 chunks across the 6 supported languages, ADR-242).

    Args:
        texts: List of text strings to estimate.

    Returns:
        Estimated total token count.
    """
    total = 0
    for text in texts:
        cjk = len(_CJK_CHAR.findall(text))
        total += cjk + (len(text) - cjk) // _CHARS_PER_TOKEN + 1
    return total


def _embedding_cost_usd(model_name: str, token_count: int) -> float:
    """Price a batch from the administered tariff table.

    An embedding model's price is configured in ``llm_model_pricing`` like every
    other model's, and the persisted billing has always read it from there.
    Metrics and logs used a frozen 0.15/1M constant instead, which lied the
    moment the configured model or the tariff changed.

    Args:
        model_name: Model id as keyed in the pricing table (no ``models/``).
        token_count: Input tokens consumed (embeddings produce no output).

    Returns:
        Cost in USD, or 0.0 when no price is cached — observability must never
        be the reason an embedding call fails.
    """
    try:
        # An embedding has no prompt cache: the explicit zero is the decision.
        cost_usd, _cost_eur = get_cached_cost_usd_eur(
            model_name, token_count, 0, cache_write_tokens=0
        )
    except Exception as e:  # pragma: no cover - defensive; the cache is in-memory
        logger.debug("embedding_pricing_unavailable", model=model_name, error=str(e))
        return 0.0
    return float(cost_usd)


def billed_embedding_usage(model_name: str, texts: list[str]) -> tuple[int, float]:
    """The tokens and the EUR cost of embedding ``texts``, as this client bills them.

    ONE reading of « what did this embedding cost »: a caller that records the
    figure next to what it embedded (a knowledge-space document, hence a kept
    answer) must state what the ledger was charged, never a second estimate.
    The ingestion used to count with OpenAI's tokenizer and price from a frozen
    OpenAI table whose fallback is 0.02 USD per million tokens — so every
    Gemini-embedded document showed about a seventh of its tariff (measured
    2026-10-03 on dev: 352 tokens shown at 0.000006 EUR).

    Args:
        model_name: Model id as keyed in the pricing table (no ``models/``) —
            ``GeminiRetrievalEmbeddings.model_name``.
        texts: Exactly the texts handed to the embedder.

    Returns:
        ``(tokens, cost_eur)`` — the cost 0.0 when no price is cached, like the
        ledger's own reading.
    """
    token_count = _estimate_tokens(texts)
    try:
        # An embedding has no prompt cache: the explicit zero is the decision.
        _cost_usd, cost_eur = get_cached_cost_usd_eur(
            model_name, token_count, 0, cache_write_tokens=0
        )
    except Exception as e:  # pragma: no cover - defensive; the cache is in-memory
        logger.debug("embedding_pricing_unavailable", model=model_name, error=str(e))
        return token_count, 0.0
    return token_count, float(cost_eur)


class GeminiRetrievalEmbeddings(Embeddings):
    """Gemini embeddings with automatic RETRIEVAL task types and tracking.

    Delegates to GoogleGenerativeAIEmbeddings, injecting:
    - task_type="RETRIEVAL_QUERY" on embed_query / aembed_query
    - task_type="RETRIEVAL_DOCUMENT" on embed_documents / aembed_documents
    - Prometheus metrics for tokens, calls, latency, cost
    - DB cost persistence via EmbeddingTrackingContext

    Drop-in replacement for TrackedOpenAIEmbeddings — same interface.

    Attributes:
        model_name: Short model ID for metrics/pricing (e.g., "gemini-embedding-001").
        output_dimensionality: Output vector dimensions (768, 1536, or 3072).
    """

    def __init__(
        self,
        model: str = "models/gemini-embedding-001",
        google_api_key: str | None = None,
        output_dimensionality: int = 1536,
        *,
        key_resolver: Callable[[], str] | None = None,
    ) -> None:
        """Initialize Gemini embedding wrapper.

        Args:
            model: Gemini model ID (e.g., "models/gemini-embedding-001").
            google_api_key: A fixed Google API key with the Generative Language
                API enabled; ignored when ``key_resolver`` is given.
            output_dimensionality: Output dimensions (768, 1536, or 3072).
            key_resolver: Where the key in force is read at every call
                (``resolve_gemini_embedding_key``). The client follows it: built
                at the first call, rebuilt when the key changes — a key entered
                in the administration needs no restart.
        """
        # Strip "models/" prefix for metrics and pricing DB lookup
        # (pricing table uses "gemini-embedding-001", not "models/gemini-embedding-001")
        self.model_name = model.removeprefix("models/")
        # Only this object knows the model it labels with: its outcome series exist
        # from the moment it can be called, so EmbeddingOperationsFailing reads the
        # first give-up, the boot's included (ADR-119).
        export_at_zero(
            embedding_call_outcomes_total,
            model=(self.model_name,),
            outcome=(EMBEDDING_SUCCEEDED, EMBEDDING_FAILED),
        )
        self.output_dimensionality = output_dimensionality
        self._model = model
        self._key_resolver = key_resolver
        self._client_key: str | None = None
        self._client: GoogleGenerativeAIEmbeddings | None = None
        if key_resolver is None:
            self._client = GoogleGenerativeAIEmbeddings(
                model=model,
                google_api_key=google_api_key,
            )

    def _client_for_call(self) -> GoogleGenerativeAIEmbeddings:
        """The client for the key in force now, resolved BEFORE the tracked call.

        A missing key raises here — the client refuses to exist without one —
        and no embedding metric moves: an installation without a key is a
        configuration state, not a provider failure rate the self-check would
        report as an incident.

        Returns:
            The client to call.
        """
        client = self._client
        if self._key_resolver is not None:
            key = self._key_resolver()
            if client is None or key != self._client_key:
                # The client a key change replaces is dropped, not closed: a call
                # in flight may still hold it. The chat models replaced on a key
                # change are dropped the same way (`clear_llm_instance_cache`);
                # a key changes when an administrator acts, rarely.
                client = GoogleGenerativeAIEmbeddings(model=self._model, google_api_key=key)
                self._client, self._client_key = client, key
        if client is None:
            raise RuntimeError("gemini_embedding_client_unavailable")
        return client

    # =========================================================================
    # Sync interface
    # =========================================================================
    # Deliberately NOT shaped and NOT retried, unlike its async twin. No caller
    # in this repository uses it — the house rule is `aembed_*`, never `embed_*`
    # — and the shaper is an `await`. It exists to satisfy the LangChain
    # `Embeddings` contract. Wiring resilience into a path nobody calls would be
    # code with no way to fail visibly.

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed documents with task_type=RETRIEVAL_DOCUMENT.

        Args:
            texts: List of document texts to embed.

        Returns:
            List of embedding vectors.
        """
        texts = _exact_strs(texts)
        client = self._client_for_call()
        return self._tracked_call(
            lambda: client.embed_documents(
                texts,
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=self.output_dimensionality,
            ),
            texts=texts,
            operation="embed_documents",
        )

    def embed_query(self, text: str) -> list[float]:
        """Embed query with task_type=RETRIEVAL_QUERY.

        Args:
            text: Query text to embed.

        Returns:
            Embedding vector.
        """
        text = _exact_str(text)
        client = self._client_for_call()
        return self._tracked_call(
            lambda: client.embed_query(
                text,
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=self.output_dimensionality,
            ),
            texts=[text],
            operation="embed_query",
        )

    # =========================================================================
    # Async interface
    # =========================================================================

    async def aembed_documents(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Async embed documents with task_type=RETRIEVAL_DOCUMENT.

        Args:
            texts: List of document texts to embed.
            **kwargs: Additional keyword arguments (ignored).

        Returns:
            List of embedding vectors.
        """
        texts = _exact_strs(texts)
        client = self._client_for_call()
        vectors: list[list[float]] = []
        for batch in embedding_document_batches(texts):
            vectors.extend(
                await self._async_tracked_call(
                    partial(
                        client.aembed_documents,
                        batch,
                        task_type="RETRIEVAL_DOCUMENT",
                        output_dimensionality=self.output_dimensionality,
                    ),
                    texts=batch,
                    operation="embed_documents",
                )
            )
        return vectors

    async def aembed_query(self, text: str, **kwargs: Any) -> list[float]:
        """Async embed query with task_type=RETRIEVAL_QUERY.

        Args:
            text: Query text to embed.
            **kwargs: Additional keyword arguments (ignored).

        Returns:
            Embedding vector.
        """
        text = _exact_str(text)
        client = self._client_for_call()
        return await self._async_tracked_call(
            lambda: client.aembed_query(
                text,
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=self.output_dimensionality,
            ),
            texts=[text],
            operation="embed_query",
        )

    # =========================================================================
    # Tracking helpers
    # =========================================================================

    def _tracked_call(
        self,
        fn: Callable[[], T],
        texts: list[str],
        operation: str,
    ) -> T:
        """Execute sync embedding call with Prometheus tracking and DB persistence.

        Note: DB persistence uses fire-and-forget since we're in a sync context.
        If no event loop is running, DB persistence is skipped gracefully.

        Args:
            fn: Callable that performs the embedding API call.
            texts: Input texts (for token estimation).
            operation: Operation type ("embed_documents" or "embed_query").

        Returns:
            Embedding result from fn().
        """
        token_count = _estimate_tokens(texts)
        start = time.time()
        try:
            result = fn()
            latency = time.time() - start
            cost_usd = self._emit_metrics(token_count, latency, operation, "success")

            # Best-effort DB persistence from sync context
            self._persist_cost_sync(token_count, cost_usd, operation, latency)

            return result
        except Exception as e:
            _count_provider_error(self.model_name, e)
            logger.error("gemini_embedding_failed", model=self.model_name, error=str(e))
            raise

    async def _attempt(
        self,
        factory: Callable[[], Awaitable[T]],
        token_count: int,
        operation: str,
        user_id: str | UUID | None = None,
    ) -> T:
        """One provider call, tracked and billed. Raises so the retry can act.

        A transient failure is re-raised as :class:`_TransientEmbeddingError`
        chaining the original, because the retry helper selects on exception
        TYPE while the provider's verdict is a status code inside a wrapper.
        """
        # Each ATTEMPT asks, not each operation: a retry is another call on a
        # provider that just refused one, and letting retries bypass the shaper
        # would add load exactly where it is already saturated.
        outcome = await wait_for_slot(
            _shaper_key(self.model_name),
            settings.embedding_rate_limit_max_calls,
            settings.embedding_rate_limit_window_seconds,
            timeout_seconds=settings.embedding_rate_limit_wait_seconds,
        )
        # Counted, never acted on: whatever the shaper answered, the call goes
        # through. The counter is what tells an operator the budget has become
        # too small for the number of users — the one question this setting
        # cannot answer on its own.
        embedding_shaper_outcomes_total.labels(model=self.model_name, outcome=outcome.value).inc()

        # Admission belongs to the HTTP request, including a retry or an SDK
        # sub-batch. Refusal is not a provider failure and must never be retried.
        await enforce_usage_limit(
            user_id if user_id is not None else embedding_owner(), layer="embedding"
        )

        # Timed AFTER the wait: `embedding_api_latency_seconds` answers "how slow
        # is the provider", and folding our own queueing into it would make the
        # shaper look like provider latency the day it starts working.
        start = time.time()
        try:
            result = await factory()
        except Exception as e:
            _count_provider_error(self.model_name, e)
            logger.error(
                "gemini_embedding_failed", model=self.model_name, error_type=type(e).__name__
            )
            logger.debug("gemini_embedding_failure_details", exc_info=e)
            if is_transient_embedding_error(e):
                raise _TransientEmbeddingError(str(e)) from e
            raise

        latency = time.time() - start
        cost_usd = self._emit_metrics(token_count, latency, operation, "success")

        # Persist to DB for user billing
        from src.infrastructure.llm.embedding_context import persist_embedding_tokens

        await persist_embedding_tokens(
            model_name=self.model_name,
            provider="google",
            token_count=token_count,
            cost_usd=cost_usd,
            operation=operation,
            duration_ms=latency * 1000,
            started_at=start,
        )
        return result

    async def _async_tracked_call(
        self,
        factory: Callable[[], Awaitable[T]],
        texts: list[str],
        operation: str,
    ) -> T:
        """Shape, call, retry — the single funnel every async embedding takes.

        Takes a FACTORY rather than an awaitable, and that is the change that
        made the rest possible: a coroutine can be awaited exactly once, so a
        seam holding ``client.aembed_query(...)`` cannot retry it — the second
        await raises instead of calling again.

        Order matters. Every attempt asks the shaper first — a retry is another
        call on a provider that just refused one — and the retry wraps the whole
        thing so what the shaper did not prevent is still recovered. Neither may
        block the caller forever: the wait is bounded and expires OPEN, and only
        transient failures are retried.

        A quota refusal names its own delay (``provider_retry_delay_seconds``).
        Work that declared itself patient serves it, plus a margin, up to its
        patience. Everything else never waits for a quota: a named delay longer
        than the wait it already makes ends the operation at once, since the
        provider has said the retry cannot succeed (ADR-254 amendment
        2026-11-10).

        Args:
            factory: Builds a fresh awaitable for the provider call.
            texts: Input texts (for token estimation).
            operation: "embed_documents" or "embed_query".

        Returns:
            The embedding result.

        Raises:
            MaxRetriesExceededError: Every attempt hit a transient failure, or
                the provider named a delay this caller does not serve.
            Exception: A non-transient provider error, unchanged.
        """
        token_count = _estimate_tokens(texts)
        # Read once, where the operation starts: the declaration belongs to the
        # work that opened it, whichever task ends up awaiting the provider.
        patient = embeddings_may_wait()
        operation_name = f"embedding_{operation}"
        attempts = 0

        async def attempt() -> T:
            nonlocal attempts
            attempts += 1
            return await self._attempt(factory, token_count, operation)

        def worth_another_attempt(refusal: Exception) -> bool:
            """Not when the provider named a delay this caller does not serve."""
            named = provider_retry_delay_seconds(refusal)
            return named is None or named <= _named_delay_budget(attempts - 1, patient=patient)

        def named_wait(refusal: Exception, _attempt: int) -> float | None:
            """The provider's delay for declared bulk work; else the ordinary backoff."""
            named = provider_retry_delay_seconds(refusal)
            if named is None or not patient:
                return None
            return named + EMBEDDING_PROVIDER_DELAY_MARGIN_SECONDS + _jitter_seconds()

        try:
            result = await retry_async(
                attempt,
                max_retries=settings.embedding_retry_max_attempts,
                backoff_factor=settings.embedding_retry_backoff_factor,
                retryable_exceptions=(_TransientEmbeddingError,),
                retry_if=worth_another_attempt,
                delay_for=named_wait,
                operation_name=operation_name,
            )
        except _TransientEmbeddingError as refused:
            # The provider named a delay this caller does not serve, so the
            # retry was lost before it was sent. The caller gets the failure an
            # exhausted retry gives — same type, same cause chain for whoever
            # classifies on it — without the wait and without a second refusal.
            embedding_call_outcomes_total.labels(
                model=self.model_name, outcome=EMBEDDING_FAILED
            ).inc()
            logger.warning(
                "embedding_retry_not_attempted",
                model=self.model_name,
                operation=operation_name,
                provider_delay_seconds=provider_retry_delay_seconds(refused),
                patient=patient,
            )
            raise MaxRetriesExceededError(
                operation=operation_name, max_retries=attempts, last_error=refused
            ) from refused
        except UsageLimitExceededError:
            # No provider request ran: a budget pause is not a failed call.
            raise
        except Exception:
            embedding_call_outcomes_total.labels(
                model=self.model_name, outcome=EMBEDDING_FAILED
            ).inc()
            raise

        embedding_call_outcomes_total.labels(
            model=self.model_name, outcome=EMBEDDING_SUCCEEDED
        ).inc()
        return result

    def _persist_cost_sync(
        self,
        token_count: int,
        cost_usd: float,
        operation: str,
        latency: float,
    ) -> None:
        """Best-effort DB cost persistence from sync context.

        Attempts to schedule the async persist_embedding_tokens via the
        running event loop. Silently skips if no event loop is available
        (e.g., in CLI scripts where Prometheus metrics are sufficient).

        Args:
            token_count: Number of tokens consumed.
            cost_usd: Cost already priced by :meth:`_emit_metrics` for this batch.
            operation: Operation type.
            latency: API call latency in seconds.
        """
        import asyncio

        # No event loop running (CLI context) — Prometheus metrics are sufficient.
        # The loop check comes FIRST: building the coroutine before it would
        # leave one un-awaited on the CLI path.
        with suppress(RuntimeError):
            asyncio.get_running_loop()
            from src.infrastructure.async_utils import safe_fire_and_forget
            from src.infrastructure.llm.embedding_context import persist_embedding_tokens

            # Not a raw `create_task`: asyncio holds tasks WEAKLY, so one whose
            # only reference is the loop can be collected mid-write and the cost
            # row is simply lost. `safe_fire_and_forget` is the module this
            # codebase keeps for exactly that.
            safe_fire_and_forget(
                persist_embedding_tokens(
                    model_name=self.model_name,
                    provider="google",
                    token_count=token_count,
                    cost_usd=cost_usd,
                    operation=operation,
                    duration_ms=latency * 1000,
                ),
                name="gemini_embedding_cost",
            )

    def _emit_metrics(
        self,
        token_count: int,
        latency: float,
        operation: str,
        status: str,
    ) -> float:
        """Emit Prometheus metrics for one embedding operation.

        Args:
            token_count: Estimated tokens consumed.
            latency: API call latency in seconds.
            operation: Operation type ("embed_documents" or "embed_query").
            status: Call status ("success" or "error").

        Returns:
            The cost in USD this batch was priced at, so the caller can reuse it
            for persistence instead of pricing the same batch a second time.
        """
        embedding_tokens_consumed_total.labels(model=self.model_name, operation=operation).inc(
            token_count
        )
        embedding_api_calls_total.labels(model=self.model_name, status=status).inc()
        embedding_api_latency_seconds.labels(model=self.model_name).observe(latency)

        cost_usd = _embedding_cost_usd(self.model_name, token_count)
        embedding_cost_total.labels(model=self.model_name, currency="USD").inc(cost_usd)

        logger.debug(
            "gemini_embedding_tracked",
            model=self.model_name,
            operation=operation,
            token_count=token_count,
            latency_seconds=round(latency, 3),
            cost_usd=round(cost_usd, 6),
        )
        return cost_usd

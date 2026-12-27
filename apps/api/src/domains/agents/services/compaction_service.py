"""
CompactionService: Intelligent conversation history summarization.

Replaces old messages with a concise LLM-generated summary preserving
critical identifiers (UUIDs, URLs, IDs). Triggered when conversation
token count exceeds a dynamic threshold derived from the response model's
context window.

Architecture:
- should_compact(): Fast-path check (message count, then token count)
- is_safe_to_compact(): Verify no HITL state would be corrupted
- compute_effective_threshold(): Dynamic threshold from response model context window
- compact(): LLM summarization with chunking for large histories

Phase: F4 — Intelligent Context Compaction
Created: 2026-03-16
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from typing import TYPE_CHECKING, Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    stop_after_attempt,
    wait_exponential,
)

from src.core.config import settings
from src.core.constants import (
    COMPACTION_EXTERNAL_PROVENANCE_BANNER,
    COMPACTION_PERSON_WORDS_KEY,
    COMPACTION_SUMMARY_MARKER,
    COMPACTION_TOOL_OUTPUT_TRUNCATE_CHARS_DEFAULT,
    EXTERNAL_CONTENT_CLOSE_TAG,
    EXTERNAL_CONTENT_OPEN_TAG,
)
from src.core.i18n import get_language_name
from src.core.llm_config_helper import (
    get_effective_context_window_for_slot,
    llm_call_timeout_seconds,
    run_bound_seconds,
)
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.context.runtime_context import runtime_owner_identity
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.services.token_counter_service import (
    TokenCounterService,
    get_token_counter,
)
from src.infrastructure.llm.answer_text import NoFinishedAnswer, required_answer
from src.infrastructure.llm.client_retries import caller_may_relaunch
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.llm.message_view import (
    content_for_model,
    stamped_now,
    written_at,
    written_prefix,
)
from src.infrastructure.llm.usage_metadata import tokens_from_response
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_compaction import (
    compaction_chunk_timeouts_total,
    compaction_cost_tokens_total,
    compaction_duration_seconds,
    compaction_errors_total,
    compaction_executions_total,
    compaction_global_timeouts_total,
    compaction_skipped_total,
    compaction_tokens_saved,
    compaction_total_duration_seconds,
)
from src.infrastructure.owner_identity import owner_identity_block

if TYPE_CHECKING:
    from src.domains.agents.models import MessagesState

logger = get_logger(__name__)

# Regex pattern to extract identifiers worth preserving in summaries
_IDENTIFIER_PATTERN = re.compile(
    r"(?:"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"  # UUID
    r"|https?://[^\s<>\"']+"  # URL (a quote or a bracket ends it)
    r"|people/c\d+"  # Google People resource name
    r"|tool_call_\w+"  # Tool call ID
    r"|run-[\w-]+"  # Run ID
    r"|mem_\w+"  # Memory ID
    r"|msg-[\w-]+"  # Message ID
    # Email address. The local part is bounded (RFC 5321: 64): unbounded, a
    # long run of word characters with no ``@`` was re-read from every start
    # position — 40 000 of them took 3.7 s inside the turn (ADR-326).
    r"|[\w.+-]{1,64}@[\w-]+\.[\w.]+" r")",
    re.IGNORECASE,
)
#: Sentence punctuation the pattern swallows after an identifier.
_TRAILING_PUNCTUATION = ".,;:!?"
_CLOSING_PAIRS = {")": "(", "]": "["}


def _global_bound_seconds() -> float:
    """The whole compaction's bound: it never ends before one whole call may."""
    return run_bound_seconds(settings.compaction_global_timeout_seconds, "compaction")


def _identifiers_in(text: str) -> list[str]:
    """Every identifier of ``text``, without the punctuation written after it.

    « Write to a@b.com. » yields ``a@b.com``: with the dot, the identifier
    matched nothing a summary wrote, and came back as dropped (measured on dev
    with a real model, point 10). A closing bracket goes only when unpaired, so
    a Wikipedia URL keeps the one it owns.

    Args:
        text: A message's text as the model reads it.

    Returns:
        The identifiers, in order of appearance.
    """
    found = []
    for identifier in _IDENTIFIER_PATTERN.findall(text):
        # Count once: recounting and copying the entire URL for every trailing
        # bracket made third-party text quadratic on the synchronous turn path.
        excess = {
            closing: identifier.count(closing) - identifier.count(opening)
            for closing, opening in _CLOSING_PAIRS.items()
        }
        end = len(identifier)
        while end:
            last = identifier[end - 1]
            unpaired = excess.get(last, 0) > 0
            if last not in _TRAILING_PUNCTUATION and not unpaired:
                break
            if unpaired:
                excess[last] -= 1
            end -= 1
        if end:
            found.append(identifier[:end])
    return found


# One ``<external_content ...> ... </external_content>`` span, as produced by
# ``wrap_external_content`` (ADR-167). Escaped occurrences inside the content
# are ``&lt;external_content`` and cannot match. No capture group on purpose:
# ``findall`` must return the full spans.
_EXTERNAL_SPAN_PATTERN = re.compile(
    re.escape(EXTERNAL_CONTENT_OPEN_TAG) + r"[^>]*>.*?" + re.escape(EXTERNAL_CONTENT_CLOSE_TAG),
    re.DOTALL,
)


def _identifier_lines() -> dict[str, str]:
    """The one-line scaffolds a compaction writes, read from the store (cached)."""
    return dict(parse_prompt_sections(read_prompt_file("compaction_identifier_lines"), 2))


def _listed(identifiers: list[str]) -> str:
    """The identifiers a line names, bounded by ``compaction_identifiers_reinsert_max``."""
    return ", ".join(identifiers[: settings.compaction_identifiers_reinsert_max])


CompactionStrategy = Literal[
    "single_chunk",
    "multi_chunk",
    "single_chunk_with_merge",
    "truncation",
    "noop",
]


def compactable_messages(messages: list[BaseMessage], preserve_recent_n: int) -> list[BaseMessage]:
    """The messages a compaction summarises: every non-system one before the kept tail.

    The tail keeps at least ``preserve_recent_n`` messages and begins on the person's
    message of the exchange it would otherwise cut (lot 16): cut after the person's
    request and before LIA's answer, the summary read the request as unanswered and
    the next model read an answer without its question (measured 2026-11-15). One
    rule for the summary, the messages the node removes, the truncation fallback and
    the replay of a turn the model's window refused (lot 15).

    Args:
        messages: The conversation.
        preserve_recent_n: How many recent non-system messages stay intact, at least.

    Returns:
        The messages to summarise, oldest first; empty when the tail keeps them all,
        when no tail is kept at all, or when no person's message can begin one.
    """
    non_system = [m for m in messages if not isinstance(m, SystemMessage)]
    if preserve_recent_n < 1 or len(non_system) <= preserve_recent_n:
        return []
    cut = len(non_system) - preserve_recent_n
    while cut > 0 and not isinstance(non_system[cut], HumanMessage):
        cut -= 1
    return non_system[:cut]


#: One quote of the person: the instant they wrote it, and the words.
PersonWords = dict[str, str]


def person_words(messages: list[BaseMessage]) -> list[PersonWords]:
    """What the person wrote among these messages, oldest first.

    The person's words are the human messages stamped with when they were written
    (ADR-381); a scaffold the node writes as a human message carries no stamp and is
    not theirs.

    Args:
        messages: The messages a compaction replaces.

    Returns:
        One quote per message: ``written_at`` (ISO 8601) and ``text``.
    """
    quotes: list[PersonWords] = []
    for message in messages:
        moment = written_at(message) if isinstance(message, HumanMessage) else None
        if moment is not None:
            quotes.append({"written_at": moment.isoformat(), "text": content_for_model(message)})
    return quotes


def _carried_words(messages: list[BaseMessage]) -> list[PersonWords]:
    """The quotes earlier compaction summaries carry, oldest first."""
    carried: list[PersonWords] = []
    for message in messages:
        if not isinstance(message, SystemMessage):
            continue
        for quote in message.additional_kwargs.get(COMPACTION_PERSON_WORDS_KEY) or []:
            if isinstance(quote, dict) and {"written_at", "text"} <= quote.keys():
                carried.append({"written_at": str(quote["written_at"]), "text": str(quote["text"])})
    return carried


def _quote_line(quote: PersonWords, zone: tzinfo) -> str:
    """One quote as the model reads it: its stamp in the person's zone, the words as written."""
    stamped = stamped_now(HumanMessage(""), datetime.fromisoformat(quote["written_at"]))
    return f"- {written_prefix(stamped, zone)}{quote['text']}".replace("\n", "\n  ")


def _called(message: BaseMessage) -> str:
    """The calls a message makes, told one way whatever shape its provider gave them.

    Some providers repeat them in the content and some do not; LangChain names them all here.
    """
    if not isinstance(message, AIMessage) or not message.tool_calls:
        return ""
    calls = [
        {"name": call["name"], "args": call["args"], "id": call["id"]}
        for call in message.tool_calls
    ]
    return _bounded(json.dumps(calls, ensure_ascii=False, default=str), "tool call")


def _bounded(text: str, what: str) -> str:
    """A tool's call or result within the budget of a compaction, its cut stated."""
    if len(text) <= COMPACTION_TOOL_OUTPUT_TRUNCATE_CHARS_DEFAULT:
        return text
    kept = text[:COMPACTION_TOOL_OUTPUT_TRUNCATE_CHARS_DEFAULT]
    return f"{kept}\n[... truncated {what} ...]"


def _without_quotes(summary: str) -> str:
    """A summary without the person's words quoted under it: what a merge is given."""
    return summary.split("\n\n" + _identifier_lines()["person_words"], 1)[0]


@dataclass
class CompactionResult:
    """Result of a compaction operation."""

    summary: str
    tokens_before: int
    tokens_after: int
    tokens_saved: int
    identifiers_preserved: list[str]
    strategy: CompactionStrategy
    cost_prompt_tokens: int = 0
    cost_completion_tokens: int = 0
    chunks_used: int = 1
    duration_seconds: float = 0.0
    # v2 (2026-05): True iff the LLM merge step actually consolidated previous
    # "compaction #N" SystemMessages into the new summary. The node uses this
    # to decide whether to remove the prior summaries from state. False on
    # truncation fallback so prior summaries are preserved (no regression vs v1).
    consolidated_previous_summaries: bool = False
    # Lot B (2026-09): True when any compacted message carried third-party text
    # (ADR-167 ``<external_content>`` wrapper), or when a consolidated prior
    # summary already carried the provenance banner. The node uses this to make
    # the new summary INHERIT the taint — without it, compaction launders
    # attacker-authored claims into a clean SystemMessage. Computed on BOTH
    # branches (LLM summary and truncation fallback).
    contains_external_content: bool = False
    # Lot 16 (2026-11): the person's own words quoted under the summary, oldest
    # first. The node carries them on the summary message, so a later compaction
    # keeps them without a model merging them again.
    person_words: list[PersonWords] = field(default_factory=list)


@dataclass
class SafetyCheckResult:
    """Result of is_safe_to_compact() check."""

    safe: bool
    reason: str = ""


class CompactionService:
    """
    Service for intelligent conversation history compaction.

    Uses a cheap LLM (GPT-4.1-nano by default) to summarize old messages,
    preserving critical identifiers. The compaction threshold is dynamically
    derived from the response model's context window.
    """

    def __init__(
        self,
        token_counter: TokenCounterService | None = None,
    ) -> None:
        self._token_counter = token_counter or get_token_counter(settings)

    def compute_effective_threshold(self) -> int:
        """
        Compute the effective compaction threshold.

        Priority:
        1. Absolute override (compaction_token_threshold > 0) → use it directly
        2. Dynamic ratio: response model context_window * compaction_threshold_ratio
        """
        if settings.compaction_token_threshold > 0:
            return settings.compaction_token_threshold

        # The window THIS slot works with (ADR-278): its own override when an
        # operator set one, else what the model declares — DB-backed catalogue
        # first, hand-maintained table as safety net.
        context_window = get_effective_context_window_for_slot("response")
        effective = int(context_window * settings.compaction_threshold_ratio)

        logger.debug(
            "compaction_threshold_computed",
            context_window=context_window,
            ratio=settings.compaction_threshold_ratio,
            effective_threshold=effective,
        )
        return effective

    def should_compact(self, messages: list[BaseMessage]) -> bool:
        """
        Check if compaction should be triggered.

        Priority (2026-05 fix):
        1. Disabled → skip immediately.
        2. Count tokens. If above threshold → compact, regardless of how many
           messages there are. A conversation can have only 13–17 messages but
           one of them is a 6 K-token AIMessage with embedded data — the token
           count is the real signal.
        3. Otherwise, apply the `compaction_min_messages` fast-path: under the
           floor the cost-benefit ratio is bad (few short messages don't
           benefit from summarization).
        """
        if not settings.compaction_enabled:
            compaction_skipped_total.labels(reason="disabled").inc()
            return False

        # Count tokens up-front so a small-but-token-heavy conversation still
        # triggers compaction. Tiktoken is cheap relative to the LLM round-trip
        # we are deciding about.
        token_count = self._token_counter.count_messages_tokens(messages)
        threshold = self.compute_effective_threshold()

        if token_count >= threshold:
            logger.info(
                "compaction_threshold_exceeded",
                token_count=token_count,
                threshold=threshold,
                message_count=len(messages),
            )
            return True

        # Below threshold: apply the message-count fast-path.
        if len(messages) < settings.compaction_min_messages:
            compaction_skipped_total.labels(reason="too_few_messages").inc()
            return False

        compaction_skipped_total.labels(reason="below_threshold").inc()
        logger.debug(
            "compaction_below_threshold",
            token_count=token_count,
            threshold=threshold,
            message_count=len(messages),
        )
        return False

    @staticmethod
    def pending_question(state: Mapping[str, Any]) -> str | None:
        """The HITL question a compaction would corrupt, named as its skip reason.

        1. pending_draft_critique → mid-draft review, compaction would lose draft context
        2. pending_tool_confirmation → tool approval pending, context needed

        Args:
            state: The graph state, or the state a turn starts from.

        Returns:
            The reason, or None when no question is pending.
        """
        if state.get("pending_draft_critique"):
            return "hitl_pending_draft"
        if state.get("pending_tool_confirmation"):
            return "hitl_pending_tool_confirmation"
        return None

    def _quoted(self, quotes: list[PersonWords], zone: tzinfo) -> tuple[list[PersonWords], str]:
        """The quotes the budget keeps, the most recent first, and the block they read as.

        Args:
            quotes: Every quote, oldest first.
            zone: The person's display zone, for each quote's stamp.

        Returns:
            The quotes kept, oldest first, and their block (the header, one line per
            quote, then how many earlier ones it leaves out); empty when the budget is
            ``0`` or there is nothing to quote.
        """
        budget = settings.compaction_person_words_max_tokens if quotes else 0
        if budget <= 0:
            return [], ""
        kept: list[tuple[PersonWords, str]] = []
        used = 0
        for quote in reversed(quotes):
            line = _quote_line(quote, zone)
            cost = self._token_counter.count_tokens(line)
            if used + cost <= budget:
                kept.append((quote, line))
                used += cost
        kept.reverse()
        lines = _identifier_lines()
        block = [lines["person_words"], *(line for _quote, line in kept)] if kept else []
        if cut := len(quotes) - len(kept):
            block.append(lines["person_words_cut"].format(count=cut))
        return [quote for quote, _line in kept], "\n".join(block)

    def is_safe_to_compact(self, state: MessagesState) -> SafetyCheckResult:
        """Verify no HITL state would be corrupted by compaction (``pending_question``)."""
        reason = self.pending_question(state)
        if reason is not None:
            compaction_skipped_total.labels(reason=reason).inc()
            return SafetyCheckResult(safe=False, reason=reason)
        return SafetyCheckResult(safe=True)

    def _extract_identifiers(self, messages: list[BaseMessage]) -> list[str]:
        """Extract unique identifiers from messages for preservation tracking."""
        identifiers: set[str] = set()
        for msg in messages:
            content = content_for_model(msg)
            identifiers.update(_identifiers_in(content))
        return sorted(identifiers)

    @staticmethod
    def _carries_external_content(messages: list[BaseMessage]) -> bool:
        """True when any message's text carries the ADR-167 external wrapper.

        The wrapper travels INSIDE message content (``ReactToolWrapper`` and
        the direct-return web tools both emit it), so a plain substring check
        on the open tag is exact: escaped occurrences are ``&lt;`` and cannot
        match.

        Args:
            messages: Messages about to be compacted or dropped.

        Returns:
            True when at least one message contains third-party text.
        """
        return any(EXTERNAL_CONTENT_OPEN_TAG in content_for_model(msg) for msg in messages)

    def _extract_identifiers_by_provenance(
        self, messages: list[BaseMessage]
    ) -> tuple[list[str], list[str]]:
        """Split extracted identifiers by who authored the text they came from.

        Identifiers found inside ``<external_content>`` spans were written by a
        third party (an attacker can place an arbitrary URL or address in an
        email body); presenting them as plain "key identifiers" of the
        conversation would launder them. An identifier appearing in BOTH kinds
        of text resolves to trusted — it was independently present in user/LIA
        authored content.

        Fail-closed corollary: an open tag with no matching close taints the
        whole message (same doctrine as ``data_registry.trust.is_external``).

        Args:
            messages: Messages the fallback is about to drop.

        Returns:
            ``(trusted, external_only)`` — both sorted, disjoint.
        """
        trusted: set[str] = set()
        external: set[str] = set()
        for msg in messages:
            content = content_for_model(msg)
            if EXTERNAL_CONTENT_OPEN_TAG not in content:
                trusted.update(_identifiers_in(content))
                continue
            spans = _EXTERNAL_SPAN_PATTERN.findall(content)
            if not spans:
                external.update(_identifiers_in(content))
                continue
            for span in spans:
                external.update(_identifiers_in(span))
            trusted.update(_identifiers_in(_EXTERNAL_SPAN_PATTERN.sub("", content)))
        return sorted(trusted), sorted(external - trusted)

    def _split_into_chunks(
        self,
        messages: list[BaseMessage],
        max_tokens_per_chunk: int,
    ) -> list[list[BaseMessage]]:
        """
        Split messages into chunks respecting max_tokens_per_chunk.

        Never splits a single message across chunks. If a single message
        exceeds the limit, it gets its own chunk.
        """
        chunks: list[list[BaseMessage]] = []
        current_chunk: list[BaseMessage] = []
        current_tokens = 0

        for msg in messages:
            msg_tokens = self._token_counter.count_message_tokens(msg)

            if current_chunk and (current_tokens + msg_tokens) > max_tokens_per_chunk:
                chunks.append(current_chunk)
                current_chunk = []
                current_tokens = 0

            current_chunk.append(msg)
            current_tokens += msg_tokens

        if current_chunk:
            chunks.append(current_chunk)

        return chunks

    def _format_messages_for_summary(self, messages: list[BaseMessage], *, zone: tzinfo) -> str:
        """Format messages as text for the compaction LLM prompt.

        What a message said is read as every model reads it (`content_for_model`),
        then what it called. The rest of a list-shaped content is no part of the
        conversation: the signature of a reasoning, a provider's own tool traffic
        (measured 2026-12-22: four fifths of what those messages sent here).

        Each message that carries the moment it was written starts with it, in the
        person's zone (lot 17): the summary replaces these messages, and its prompt
        turns a relative date into an absolute one from exactly that moment.
        """
        lines: list[str] = []
        for msg in messages:
            role = msg.type  # human / ai / system / tool
            said = content_for_model(msg)
            if role == "tool":
                said = _bounded(said, "tool output")
            content = "\n".join(part for part in (said, _called(msg)) if part)
            lines.append(f"[{role}] {written_prefix(msg, zone)}{content}")
        return "\n\n".join(lines)

    async def _summarize_chunk(
        self,
        llm: BaseChatModel,
        chunk_text: str,
        language: str,
        config: RunnableConfig,
    ) -> tuple[str, int, int]:
        """
        Summarize a single chunk of messages.

        Wraps the LLM call with `asyncio.wait_for` (per-chunk timeout) and a
        `tenacity` retry loop with exponential backoff that sends a call again only
        when `caller_may_relaunch` allows it: never once it may have reached the
        provider (a timed-out summary may be running and billed — Q3 of 2026-10-28),
        never on a client that owns its retries. Settings
        the compaction slot's timeout, `compaction_max_retries`, and
        `compaction_retry_backoff_base_seconds` control these.

        Returns:
            Tuple of (summary, prompt_tokens, completion_tokens)

        Raises:
            TimeoutError: if the attempt exceeds the per-chunk timeout (never sent again).
            NoFinishedAnswer: the summary was declined, cut or empty. It replaces the
                messages it covers, and a merge the summaries before it: what it lacks
                would be lost for good.
            Exception: whatever the call raised once no relaunch is allowed.
        """
        system_prompt = load_prompt("compaction_prompt")
        # Who wrote what keeps its side in the summary (ADR-412).
        if told := owner_identity_block(runtime_owner_identity()):
            system_prompt = f"{system_prompt}\n\n{told}"

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(
                content=(
                    f"Summarize the following conversation excerpt. "
                    f"Write the summary in: {get_language_name(language)}.\n\n"
                    f"---\n{chunk_text}\n---"
                )
            ),
        ]

        enriched_config = enrich_config_with_node_metadata(config, "compaction")

        def relaunchable(state: RetryCallState) -> bool:
            error = state.outcome.exception() if state.outcome is not None else None
            return error is not None and caller_may_relaunch(llm, error, state.attempt_number - 1)

        response = None
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(settings.compaction_max_retries),
            wait=wait_exponential(
                multiplier=settings.compaction_retry_backoff_base_seconds,
                # min must be aligned with the multiplier so the first retry
                # actually waits one base unit instead of clamping to 0
                # (tenacity issue #175). Without this, the three retries can
                # fire back-to-back and exhaust the global timeout faster than
                # the exponential backoff would otherwise allow.
                min=settings.compaction_retry_backoff_base_seconds,
                max=30,
            ),
            retry=relaunchable,
            reraise=True,
        ):
            with attempt:
                attempt_number = attempt.retry_state.attempt_number
                if attempt_number > 1:
                    logger.info(
                        "compaction_chunk_retry",
                        attempt=attempt_number,
                        max_attempts=settings.compaction_max_retries,
                    )
                try:
                    response = await asyncio.wait_for(
                        llm.ainvoke(messages, config=enriched_config),
                        timeout=llm_call_timeout_seconds("compaction"),
                    )
                except TimeoutError:
                    logger.warning(
                        "compaction_chunk_timeout",
                        timeout_seconds=llm_call_timeout_seconds("compaction"),
                        attempt=attempt_number,
                    )
                    compaction_chunk_timeouts_total.inc()
                    raise

        # Defensive: if AsyncRetrying yielded zero attempts (impossible with
        # stop_after_attempt(>=1)), guard against an unset response.
        if response is None:  # pragma: no cover
            raise RuntimeError("compaction chunk retry loop produced no response")

        # The ONE usage reader (CLAUDE.md): the metadata is a mapping, and an
        # attribute read on it returned 0 for every real call.
        tokens = tokens_from_response(response)
        summary = required_answer(response)
        return summary, tokens.prompt + tokens.cached, tokens.completion

    async def compact(
        self,
        messages: list[BaseMessage],
        preserve_recent_n: int,
        language: str,
        config: RunnableConfig | None = None,
        *,
        zone: tzinfo,
    ) -> CompactionResult:
        """
        Compact old messages into a summary, with v2 hardening.

        Wraps `_compact_impl_llm()` in `asyncio.wait_for(global_timeout)`. On
        timeout or any other failure, falls back to `_truncation_fallback()`
        which returns a deterministic, LLM-less result. The fallback notice
        is user-readable and explicit about the cause, replacing the silent
        `descriptive_fallback` of v1.

        Args:
            messages: Full message list from state.
            preserve_recent_n: Number of recent messages to keep intact.
            language: Language for the summary (from state.user_language).
            config: RunnableConfig for LLM invocation (token tracking propagation).
            zone: The person's display zone, in which each message's moment is
                written for the summarizer (lot 17).

        Returns:
            CompactionResult with summary, strategy, and metrics. `strategy` is
            one of: `noop`, `single_chunk`, `multi_chunk`, `truncation`.
        """
        try:
            return await asyncio.wait_for(
                self._compact_impl_llm(messages, preserve_recent_n, language, config, zone=zone),
                timeout=_global_bound_seconds(),
            )
        except TimeoutError:
            logger.error(
                "compaction_global_timeout_fallback_to_truncation",
                global_timeout_seconds=_global_bound_seconds(),
                message_count=len(messages),
            )
            compaction_global_timeouts_total.inc()
            return self._truncation_fallback(
                messages, preserve_recent_n, reason="global_timeout", zone=zone
            )
        except NoFinishedAnswer as refused:
            # Logged and counted where the call was made: an answer, not a crash.
            return self._truncation_fallback(
                messages, preserve_recent_n, reason=str(refused), zone=zone
            )
        except Exception as e:
            logger.exception(
                "compaction_unexpected_failure_fallback_to_truncation",
                error_type=type(e).__name__,
            )
            compaction_errors_total.labels(error_type="unexpected").inc()
            return self._truncation_fallback(
                messages, preserve_recent_n, reason=f"unexpected:{type(e).__name__}", zone=zone
            )

    async def _compact_impl_llm(
        self,
        messages: list[BaseMessage],
        preserve_recent_n: int,
        language: str,
        config: RunnableConfig | None = None,
        *,
        zone: tzinfo,
    ) -> CompactionResult:
        """
        Inner LLM-based compaction. Wrapped by `compact()` with a global timeout.

        On any LLM failure inside the chunk/merge loop (`ConnectionError`,
        `TimeoutError`, or anything else), re-raises so the outer `compact()`
        can route through `_truncation_fallback`. The legacy `descriptive_fallback`
        branch is removed: v2 always either returns a real LLM summary or
        an explicit truncation notice.
        """
        start_time = time.monotonic()

        to_compact = compactable_messages(messages, preserve_recent_n)
        if not to_compact:
            return CompactionResult(
                summary="",
                tokens_before=0,
                tokens_after=0,
                tokens_saved=0,
                identifiers_preserved=[],
                strategy="noop",
            )

        # v2 (Task 1.5): collect previous "compaction #N" SystemMessages so they
        # get folded into the merge step. This prevents the linear accumulation
        # of prior summaries observed in v1. They are NOT removed unless the
        # merge actually succeeds (see consolidated_previous_summaries flag).
        previous_summaries: list[str] = []
        if settings.compaction_include_previous_summaries:
            for m in messages:
                content = m.content if isinstance(m, SystemMessage) else None
                if isinstance(content, str) and content.startswith(COMPACTION_SUMMARY_MARKER):
                    previous_summaries.append(content)

        tokens_before = self._token_counter.count_messages_tokens(to_compact)
        identifiers = self._extract_identifiers(to_compact)
        contains_external = self._carries_external_content(to_compact)

        llm = get_llm("compaction")

        chunks = self._split_into_chunks(to_compact, settings.compaction_chunk_max_tokens)
        strategy: CompactionStrategy = "single_chunk" if len(chunks) == 1 else "multi_chunk"

        total_prompt_tokens = 0
        total_completion_tokens = 0
        summaries: list[str] = []

        try:
            for chunk in chunks:
                chunk_text = self._format_messages_for_summary(chunk, zone=zone)
                summary, pt, ct = await self._summarize_chunk(
                    llm, chunk_text, language, config or {}
                )
                summaries.append(summary)
                total_prompt_tokens += pt
                total_completion_tokens += ct

            # Prepend any previous compaction summaries so they participate in
            # the merge step (recursive consolidation). When there is no merge
            # to run (single chunk + no priors), the new summary stands alone
            # and the priors remain in state — no information is lost.
            #
            # The strategy label is tagged `single_chunk_with_merge` (not
            # `multi_chunk`) when the current run only produced one chunk but
            # we still merge with priors. Otherwise Grafana sees an artificial
            # multi_chunk inflation that does not reflect the LLM workload.
            if previous_summaries:
                # Without the person's words quoted under them: those are carried
                # as written below, never re-summarised by the merge (lot 16).
                summaries = [_without_quotes(s) for s in previous_summaries] + summaries
                if strategy == "single_chunk":
                    strategy = "single_chunk_with_merge"

            consolidated_previous = False
            if len(summaries) > 1:
                merge_text = "\n\n---\n\n".join(
                    f"[Part {i + 1}]\n{s}" for i, s in enumerate(summaries)
                )
                final_summary, pt, ct = await self._summarize_chunk(
                    llm,
                    f"Merge the following partial summaries into a single coherent summary:\n\n"
                    f"{merge_text}",
                    language,
                    config or {},
                )
                total_prompt_tokens += pt
                total_completion_tokens += ct
                consolidated_previous = bool(previous_summaries)
                # A consolidated prior summary that already carried the
                # provenance banner keeps propagating the taint: the SECOND
                # compaction must not launder what the first one flagged.
                if consolidated_previous and any(
                    COMPACTION_EXTERNAL_PROVENANCE_BANNER in s for s in previous_summaries
                ):
                    contains_external = True
            else:
                final_summary = summaries[0] if summaries else ""

        except Exception as e:
            # v2: re-raise so the outer compact() applies _truncation_fallback.
            # The legacy descriptive_fallback branch is removed — explicit
            # truncation with a user-readable notice replaces the silent stub.
            logger.warning(
                "compaction_llm_failed",
                error=str(e),
                error_type=type(e).__name__,
                message_count=len(to_compact),
            )
            compaction_errors_total.labels(error_type="llm_failure").inc()
            raise

        final_summary = self._with_dropped_identifiers(
            final_summary, to_compact, previous_summaries if consolidated_previous else []
        )
        # The person's own words, quoted as written under it (lot 16): those the
        # consolidated summaries carried, then those of the messages it replaces.
        carried = _carried_words(messages) if consolidated_previous else []
        quoted, quotes_block = self._quoted([*carried, *person_words(to_compact)], zone)
        if quotes_block:
            final_summary = f"{final_summary}\n\n{quotes_block}"
        duration = time.monotonic() - start_time
        tokens_after = self._token_counter.count_tokens(final_summary)
        tokens_saved = tokens_before - tokens_after

        compaction_executions_total.labels(strategy=strategy).inc()
        compaction_tokens_saved.observe(max(0, tokens_saved))
        compaction_duration_seconds.observe(duration)
        compaction_total_duration_seconds.observe(duration)
        compaction_cost_tokens_total.labels(token_type="prompt").inc(total_prompt_tokens)
        compaction_cost_tokens_total.labels(token_type="completion").inc(total_completion_tokens)

        logger.info(
            "compaction_completed",
            strategy=strategy,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            tokens_saved=tokens_saved,
            identifiers_count=len(identifiers),
            person_words_quoted=len(quoted),
            chunks_used=len(chunks),
            cost_prompt=total_prompt_tokens,
            cost_completion=total_completion_tokens,
            duration_seconds=round(duration, 2),
        )

        return CompactionResult(
            summary=final_summary,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            tokens_saved=tokens_saved,
            identifiers_preserved=identifiers,
            strategy=strategy,
            cost_prompt_tokens=total_prompt_tokens,
            cost_completion_tokens=total_completion_tokens,
            chunks_used=len(chunks),
            duration_seconds=duration,
            consolidated_previous_summaries=consolidated_previous,
            contains_external_content=contains_external,
            person_words=quoted,
        )

    def _with_dropped_identifiers(
        self, summary: str, compacted: list[BaseMessage], merged_summaries: list[str]
    ) -> str:
        """Write back under the summary every identifier it dropped (point 10).

        The model is asked to keep identifiers and nothing checked that it did:
        one it dropped left the conversation for good, while
        ``identifiers_preserved`` still listed it. A prior summary merged into
        this one is removed with the messages, so its identifiers are checked
        too — as third-party ones when it carried the provenance banner (fail
        closed: its trusted and untrusted lines are no longer told apart).

        Args:
            summary: The summary the model wrote.
            compacted: The messages the summary replaces.
            merged_summaries: Prior summaries folded into it, removed with them.

        Returns:
            The summary, followed by at most two lines naming what it dropped —
            the trusted ones, then those seen only inside third-party content.
        """
        trusted, external = self._extract_identifiers_by_provenance(compacted)
        trusted_set, external_set = set(trusted), set(external)
        for prior in merged_summaries:
            found = set(_identifiers_in(prior))
            if COMPACTION_EXTERNAL_PROVENANCE_BANNER in prior:
                external_set |= found
            else:
                trusted_set |= found
        lines = _identifier_lines()
        added = [
            lines[key].format(identifiers=named)
            for key, dropped in (("kept", trusted_set), ("external", external_set - trusted_set))
            if (named := _listed(sorted(i for i in dropped if i not in summary)))
        ]
        return f"{summary}\n\n" + "\n".join(added) if added else summary

    def _truncation_fallback(
        self,
        messages: list[BaseMessage],
        preserve_recent_n: int,
        reason: str,
        *,
        zone: tzinfo,
    ) -> CompactionResult:
        """
        Deterministic LLM-less fallback used when `_compact_impl_llm` fails or
        exceeds the global budget. Produces a user-readable SystemMessage that
        explains the truncation, preserves key identifiers, and is safe to
        feed back into the conversation. Sets `consolidated_previous_summaries=False`
        so the node leaves any prior "compaction #N" summaries in place.
        """
        to_drop = compactable_messages(messages, preserve_recent_n)
        # Split by provenance: an identifier harvested from inside an
        # ``<external_content>`` span (an email body, a fetched page) is
        # attacker-writable and must not be presented as a plain key
        # identifier of the conversation (Lot B, 2026-09).
        trusted_ids, external_ids = self._extract_identifiers_by_provenance(to_drop)
        identifiers = sorted({*trusted_ids, *external_ids})
        contains_external = self._carries_external_content(to_drop)
        tokens_before = self._token_counter.count_messages_tokens(to_drop)
        lines = _identifier_lines()
        notice = lines["truncated"].format(
            count=len(to_drop), reason=reason, identifiers=_listed(trusted_ids)
        )
        if untrusted := _listed(external_ids):
            notice += "\n" + lines["external"].format(identifiers=untrusted)
        # No summary was written, the person's words still are not lost (lot 16):
        # measured, the notice alone kept none of them. The prior summaries stay in
        # place with their own quotes, so only the dropped messages are quoted here.
        quoted, quotes_block = self._quoted(person_words(to_drop), zone)
        if quotes_block:
            notice += "\n\n" + quotes_block
        tokens_after = self._token_counter.count_tokens(notice)
        compaction_executions_total.labels(strategy="truncation").inc()
        compaction_total_duration_seconds.observe(0.0)
        return CompactionResult(
            summary=notice,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            tokens_saved=max(0, tokens_before - tokens_after),
            identifiers_preserved=identifiers,
            strategy="truncation",
            chunks_used=0,
            duration_seconds=0.0,
            consolidated_previous_summaries=False,
            contains_external_content=contains_external,
            person_words=quoted,
        )

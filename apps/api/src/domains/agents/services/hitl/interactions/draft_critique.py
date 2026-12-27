"""
Draft Critique Interaction - HITL streaming for draft review before execution.

This module implements HitlInteractionProtocol for draft_critique type.
It provides true LLM streaming for draft review questions when users create
drafts (emails, events, contacts) that require confirmation before execution.

Features:
    - True LLM token streaming via astream()
    - Fallback to static question on error
    - Multi-language support (fr, en, es, de, it, zh-CN) via i18n_hitl
    - Draft type awareness (email, event, contact)
    - Data Registry integration: registry_ids for draft card rendering
    - Three action options: confirm, edit, cancel

Data Registry LOT 4.3 Integration:
    Draft critique is the final piece of the Command API flow:
    1. Tool creates draft via DraftService.create_*_draft()
    2. Draft stored in registry with type=DRAFT
    3. LIAToolNode detects requires_confirmation=True
    4. DraftCritiqueInteraction generates review question
    5. User chooses: confirm → execute, edit → replan, cancel → abort

Architecture:
    LIAToolNode detects draft → triggers __interrupt__
    → StreamingService creates DraftCritiqueInteraction via Registry
    → Streams review question with draft options
    → User response → the HITL dispatch, then the draft executor
      (``services/draft_executor.py``) for a confirmation

References:
    - protocols.py: HitlInteractionProtocol definition
    - registry.py: Registration decorator
    - lars/command_api.py: Draft creation and processing
    - lars/models/commands.py: Draft, DraftType, DraftAction
    - Data Registry LOT 4: HITL Integration docs

Created: 2025-11-26
Data Registry LOT 4.3: Draft/Critique Flow
Updated: 2025-12-06 (i18n centralization - 6 languages support)
"""

import json
import re
import time
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING, Any

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.field_names import (
    FIELD_CONTENT,
    FIELD_CONVERSATION_ID,
    FIELD_STANDING_OFFER,
)
from src.core.i18n import get_language_name
from src.core.i18n_drafts import (
    format_hitl_item_preview,
    get_draft_preview_labels,
    label_separator,
)
from src.core.i18n_hitl import HitlMessages, HitlMessageType
from src.core.text_clip import one_line, spell_unseen
from src.core.time_utils import format_value_if_datetime_string
from src.domains.agents.application.cards.door import lot_warnings
from src.domains.agents.drafts.card_html import card_surface
from src.domains.agents.drafts.display import get_draft_display_config
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.prompts import format_with_current_datetime
from src.domains.shared.markdown_literal import markdown_data_literal
from src.infrastructure.llm.answer_text import streamed_answer
from src.infrastructure.observability.logging import get_logger

from ..action_requests import draft_card_controls
from ..draft_modifier import is_editable
from ..protocols import HitlInteractionType
from ..registry import HitlInteractionRegistry
from .text_tokens import fallback_tokens, text_tokens

if TYPE_CHECKING:
    from ..question_generator import HitlQuestionGenerator

logger = get_logger(__name__)

#: Between the card and the question: a thematic break, with the blank lines
#: that make it one. Glued to a line, `---` is three characters (capture 1).
CARD_SEPARATOR = "\n\n---\n\n"

#: A line that IS a Markdown rule — three or more of one mark, nothing else.
_THEMATIC_BREAK_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")


def _card_prefix(
    draft_type: str, draft_content: dict[str, Any], user_language: str, user_timezone: str
) -> str:
    """The card the person reads, rendered here rather than by the model.

    Best-effort by contract: a draft type the renderer does not know yields
    no card and no rule, and the model's question streams alone — the failure
    is logged, never a crash before the question.

    Args:
        draft_type: The draft's type, as the interrupt names it.
        draft_content: The draft's content dict.
        user_language: The reader's language.
        user_timezone: The reader's zone, for the dates.

    Returns:
        The card followed by :data:`CARD_SEPARATOR`, or an empty string.
    """
    try:
        draft = Draft(type=DraftType(draft_type), content=dict(draft_content or {}))
        card = render_confirmation_card(draft, user_language, user_timezone, surface=card_surface())
    except (ValueError, TypeError, KeyError, AttributeError) as card_error:
        logger.warning(
            "draft_critique_card_unavailable",
            draft_type=draft_type,
            error=f"{type(card_error).__name__}: {card_error}",
        )
        return ""
    return f"{card}{CARD_SEPARATOR}" if card else ""


async def _with_markdown_hard_breaks(
    stream: AsyncGenerator[str],
) -> AsyncGenerator[str]:
    """Convert single newlines of a token stream into explicit ``<br/>`` breaks.

    The critique question is rendered as markdown, where a bare ``\\n`` is a
    SOFT wrap — consecutive field lines end up glued on one line. Paragraph
    breaks (``\\n\\n`` runs) are preserved, and a line already ending with a
    ``<br>``/``<br/>`` tag is not doubled. Stream-safe: a trailing newline run
    is held back until the following chunk resolves whether it is a single
    break or a paragraph.
    """
    pending = ""
    # Tail of the text emitted so far: the already-a-break guard must also see
    # a "<br>" whose newline arrived in the NEXT chunk (token streams split
    # anywhere), not just the current segment.
    emitted_tail = ""
    async for chunk in stream:
        if not chunk:
            continue
        pending += chunk
        while True:
            i = pending.find("\n")
            if i == -1:
                yield pending
                emitted_tail = (emitted_tail + pending)[-8:]
                pending = ""
                break
            j = i
            while j < len(pending) and pending[j] == "\n":
                j += 1
            if j == len(pending):
                # Newline run touches the buffer end — unresolved, wait for more.
                if i > 0:
                    yield pending[:i]
                    emitted_tail = (emitted_tail + pending[:i])[-8:]
                    pending = pending[i:]
                break
            head, run = pending[:i], j - i
            already_break = (emitted_tail + head).rstrip().endswith(("<br>", "<br/>"))
            # A rule stays a rule: `---<br/>` is no longer a thematic break.
            is_rule = bool(_THEMATIC_BREAK_RE.match(head))
            out = head + (
                "<br/>\n" if run == 1 and not already_break and not is_rule else "\n" * run
            )
            yield out
            emitted_tail = (emitted_tail + out)[-8:]
            pending = pending[j:]
    if pending:
        # Trailing text (possibly ending in newlines) — emit verbatim.
        yield pending


def _said_above(context: dict[str, Any]) -> str:
    """What the last edit could not do, a paragraph above what it left (ADR-132); or nothing."""
    notice = context.get("edit_notice")
    return f"{notice}\n\n" if notice else ""


def _sequence_summary(context: dict[str, Any], user_language: str, user_timezone: str) -> list[str]:
    """The lines read before the first card of a sequence, or none.

    Args:
        context: The interrupt's action request.
        user_language: The person's language.
        user_timezone: Their IANA timezone for the dates a row may carry.

    Returns:
        The title, one row per draft (its own type's wording), and a blank
        line — empty when the request carries no sequence to summarise.
    """
    drafts = context.get("sequence_drafts")
    if not isinstance(drafts, list) or len(drafts) < 2:
        return []
    lines = [HitlMessages.get_draft_sequence_summary(len(drafts), user_language)]
    for draft in drafts:
        if not isinstance(draft, dict):
            continue
        row = format_hitl_item_preview(
            draft_type=str(draft.get("draft_type", "")),
            content=draft.get("draft_content") or {},
            language=user_language,
            user_timezone=user_timezone,
        )
        if row:
            lines.append(f"- {row}")
    lines.append("")
    return lines


def _warned_above(drafts: list[dict[str, Any]], user_language: str, user_timezone: str) -> str:
    """What the cards of a lot warn of, a paragraph each, above its question; or nothing."""
    contents = [draft.get("draft_content") for draft in drafts]
    warned = lot_warnings(contents, user_language, user_timezone)
    return "".join(f"⚠️ {said}\n\n" for said in warned)


@HitlInteractionRegistry.register(HitlInteractionType.DRAFT_CRITIQUE)
class DraftCritiqueInteraction:
    """
    HITL interaction implementation for draft review before execution.

    Generates contextual review questions for drafts (emails, events, contacts)
    using LLM streaming. Presents three options: confirm, edit, cancel.

    This is the HITL integration point for the Draft Service.
    When a tool creates a draft via DraftService, the LIAToolNode detects
    requires_confirmation=True and triggers this interaction.

    Attributes:
        question_generator: HitlQuestionGenerator instance for LLM calls

    Example:
        >>> generator = HitlQuestionGenerator()
        >>> interaction = DraftCritiqueInteraction(question_generator=generator)
        >>> async for token in interaction.generate_question_stream(
        ...     context={
        ...         "draft_type": "email",
        ...         "draft_content": {"to": "jean@example.com", "subject": "RDV"},
        ...         "draft_id": "draft_abc123",
        ...     },
        ...     user_language="fr",
        ... ):
        ...     print(token, end="", flush=True)

    See Also:
        - HitlInteractionProtocol: Contract this class implements
        - DraftService: Creates drafts requiring confirmation
        - LIAToolNode: Triggers interrupt for drafts
    """

    def __init__(self, question_generator: HitlQuestionGenerator) -> None:
        """
        Initialize DraftCritiqueInteraction.

        Args:
            question_generator: HitlQuestionGenerator instance for LLM calls
        """
        self._question_generator = question_generator

    @property
    def interaction_type(self) -> HitlInteractionType:
        """Get the interaction type."""
        return HitlInteractionType.DRAFT_CRITIQUE

    async def generate_question_stream(
        self,
        context: dict[str, Any],
        user_language: str,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
        tracker: Any | None = None,
    ) -> AsyncGenerator[str]:
        """
        Generate draft review question via LLM streaming.

        Extracts draft_type, draft_content, and draft_id from context,
        then streams the review question token by token.

        Args:
            context: Interrupt context with:
                - draft_type: Type of draft (email, event, contact)
                - draft_content: Draft content dict
                - draft_id: Unique draft ID
            user_language: Language code (fr, en, es, de, it, zh-CN)
            user_timezone: User's IANA timezone for datetime context
            tracker: Optional TokenTrackingCallback

        Yields:
            str: Individual tokens from LLM

        Raises:
            Exception: If LLM streaming fails (caught by caller)

        Performance:
            - TTFT target: < 400ms
            - Total duration: 1-2 seconds
        """
        # Import metrics locally to avoid circular imports
        from src.infrastructure.observability.metrics_agents import (
            hitl_question_tokens_per_second,
            hitl_question_ttft_seconds,
            hitl_streaming_fallback_total,
            registry_draft_critique_questions_total,
        )

        # Extract data from context
        draft_type = context.get("draft_type", "unknown")
        draft_content = context.get("draft_content", {})
        draft_id = context.get("draft_id", "unknown")
        batch_total = context.get("batch_total", 1)  # >1 if part of FOR_EACH batch
        batch_drafts = context.get("batch_drafts", [])  # All draft contents for batch
        # Clarify follow-up (replay-safe EDIT loop): a previous "clarify"
        # decision persisted its question — surface IT instead of the generic
        # critique question, so the user knows what to specify.
        clarification_question = context.get("clarification_question")

        # Track metric
        registry_draft_critique_questions_total.labels(draft_type=draft_type).inc()

        # ADR-288: one of several independent drafts — its position opens the
        # question, above the card, whatever path renders the rest. Before the
        # FIRST one, the person reads what the turn prepared (ADR-289): every
        # draft of the sequence, each named by its own type — the overview a
        # grouped question used to give, without its single confirmation.
        sequence_total = int(context.get("sequence_total") or 1)
        if sequence_total > 1:
            for line in _sequence_summary(context, user_language, user_timezone):
                yield line + "\n"
            position = HitlMessages.get_draft_sequence_position(
                int(context.get("sequence_index") or 1), sequence_total, user_language
            )
            yield position + "\n"
            yield "\n"

        logger.info(
            "draft_critique_question_streaming_started",
            draft_type=draft_type,
            draft_id=draft_id,
            content_keys=list(draft_content.keys()),
            user_language=user_language,
            batch_total=batch_total,
            has_clarification_question=bool(clarification_question),
        )

        # Clarify path: stream the persisted clarification question verbatim
        # (static — no LLM call; the draft card itself is re-rendered via
        # registry_ids alongside this question).
        if clarification_question:
            start_time = time.time()
            for i, token in enumerate(text_tokens(str(clarification_question))):
                if i == 0:
                    ttft = time.time() - start_time
                    hitl_question_ttft_seconds.labels(type="draft_critique").observe(ttft)
                yield token
            logger.info(
                "draft_critique_clarification_question_streamed",
                draft_id=draft_id,
                question_length=len(clarification_question),
            )
            return

        # Batch path: generate static confirmation listing ALL items (no LLM needed)
        if batch_total > 1 and batch_drafts:
            start_time = time.time()
            batch_message = _said_above(context) + self._generate_batch_critique(
                draft_type=draft_type,
                batch_drafts=batch_drafts,
                batch_total=batch_total,
                user_language=user_language,
                user_timezone=user_timezone,
            )
            # Stream token by token, its lines and no-break spaces kept
            for token_index, token in enumerate(text_tokens(batch_message)):
                if token_index == 0:
                    ttft = time.time() - start_time
                    hitl_question_ttft_seconds.labels(type="draft_critique").observe(ttft)
                yield token
            logger.info(
                "draft_critique_batch_question_generated",
                draft_id=draft_id,
                batch_total=batch_total,
                duration_ms=int((time.time() - start_time) * 1000),
            )
            return

        # Otherwise, generate via LLM — under the card, which the renderer
        # writes and streams first (lot 14): the model is asked for the
        # question alone, so the fields have one shape whatever it answers.
        card = _card_prefix(draft_type, draft_content, user_language, user_timezone)
        prefix = _said_above(context) + card
        # The prefix ends on the separator's own newlines, so re-adding one per
        # line reproduces it EXACTLY once the split's empty tail is dropped.
        for line in prefix.split("\n")[:-1]:
            yield line + "\n"

        start_time = time.time()
        first_token_received = False
        token_count = 0

        try:
            llm_stream = self._generate_critique_via_llm(
                draft_type=draft_type,
                draft_content=draft_content,
                user_language=user_language,
                user_timezone=user_timezone,
                batch_total=batch_total,
                tracker=tracker,
            )
            # Deterministic layout: the renderer soft-wraps single newlines
            # (fields glued on one line) and the LLM does not reliably emit the
            # template's <br> tags — normalize in-stream instead of trusting it.
            async for token in _with_markdown_hard_breaks(llm_stream):
                # Track TTFT on first token
                if not first_token_received:
                    ttft = time.time() - start_time
                    hitl_question_ttft_seconds.labels(type="draft_critique").observe(ttft)
                    first_token_received = True
                    logger.debug(
                        "draft_critique_question_first_token",
                        ttft_seconds=ttft,
                        draft_id=draft_id,
                    )

                token_count += 1
                yield token

            # Track completion metrics
            total_duration = time.time() - start_time
            if total_duration > 0:
                tokens_per_second = token_count / total_duration
                hitl_question_tokens_per_second.labels(type="draft_critique").observe(
                    tokens_per_second
                )

            logger.info(
                "draft_critique_question_streaming_complete",
                draft_id=draft_id,
                draft_type=draft_type,
                token_count=token_count,
                duration_seconds=total_duration,
            )

        except Exception as e:
            hitl_streaming_fallback_total.labels(
                type="draft_critique", error_type=type(e).__name__
            ).inc()
            logger.warning(
                "draft_critique_llm_failed_using_fallback",
                draft_id=draft_id,
                error=str(e),
            )
            # The card is already out — it streamed before the model was
            # asked — so only the QUESTION follows, word by word.
            fallback = self._fallback_question(draft_type, user_language, draft_content)
            for token in fallback_tokens(fallback, after_words=token_count > 0):
                yield token

    async def _generate_critique_via_llm(
        self,
        draft_type: str,
        draft_content: dict[str, Any],
        user_language: str,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
        batch_total: int = 1,
        tracker: Any | None = None,
    ) -> AsyncGenerator[str]:
        """
        Generate critique question via LLM streaming.

        Args:
            draft_type: Type of draft
            draft_content: Draft content dict
            user_language: Language code
            user_timezone: User's IANA timezone for date conversion
            batch_total: Total items in batch (>1 means FOR_EACH batch)
            tracker: Optional callback tracker

        Yields:
            str: Tokens from LLM

        Raises:
            NoFinishedAnswer: The model asked nothing, or its question was not finished.
        """
        # Build prompt for LLM
        prompt = self._build_critique_prompt(
            draft_type,
            draft_content,
            user_language,
            user_timezone=user_timezone,
            batch_total=batch_total,
        )

        # Use question generator's LLM
        from src.infrastructure.llm.instrumentation import create_instrumented_config
        from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata

        config = create_instrumented_config(
            llm_type="hitl_question_generator",
            tags=["hitl", "draft_critique", "lars"],
            metadata={
                "draft_type": draft_type,
                "user_language": user_language,
                "content_keys": list(draft_content.keys()),
            },
        )

        # Merge tracker if provided
        if tracker:
            from langchain_core.callbacks.base import BaseCallbackHandler

            if isinstance(tracker, BaseCallbackHandler):
                existing_callbacks = config.get("callbacks", [])
                config["callbacks"] = existing_callbacks + [tracker]

        config = enrich_config_with_node_metadata(config, "hitl_draft_critique")

        async for words in streamed_answer(
            self._question_generator.tool_question_llm.astream(prompt, config=config)
        ):
            yield words

    def _build_critique_prompt(
        self,
        draft_type: str,
        draft_content: dict[str, Any],
        user_language: str,
        personality_instruction: str | None = None,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
        batch_total: int = 1,
    ) -> list[dict[str, str]]:
        """
        Build prompt for draft critique question generation.

        Args:
            draft_type: Type of draft (email, event, contact)
            draft_content: Draft content dict
            user_language: Target language
            personality_instruction: Optional LLM personality instruction
            user_timezone: User's IANA timezone for date conversion
            batch_total: Total items in batch (>1 means FOR_EACH batch)

        Returns:
            List of message dicts for LLM invocation
        """
        from src.domains.agents.prompts import load_prompt

        # The default personality is the versioned prompt itself; the output
        # language is the prompt's own ``user_language`` line.
        default_personality = load_prompt("default_personality_prompt").strip()

        # Load critique prompt
        try:
            system_prompt = format_with_current_datetime(
                load_prompt("hitl_draft_critique_prompt", version="v1"),
                user_timezone=user_timezone,
                user_language=user_language,
            )
        except Exception:
            # Fallback to inline prompt if file not found
            system_prompt = self._get_inline_system_prompt()

        # Inject user_language and personality into system prompt
        system_prompt = system_prompt.replace(
            "{user_language}", get_language_name(user_language)
        ).replace("{personnalite}", personality_instruction or default_personality)

        # Pre-convert datetime values to user's local timezone for display
        # This ensures the LLM receives human-readable local dates instead of raw UTC
        display_content = self._preconvert_dates_for_display(
            draft_content, user_timezone, user_language
        )

        # Serialize content for LLM
        content_json = json.dumps(display_content, indent=2, ensure_ascii=False)

        # Batch context: tell the LLM this action applies to N items total
        batch_context = ""
        if batch_total > 1:
            batch_context = f"\nBatchTotal: {batch_total} (this action will apply to {batch_total} items total — mention this in the confirmation question)"

        user = f"""DraftType: {draft_type}
Content: {content_json}{batch_context}

Generate the review question:"""

        return [
            {"role": "system", FIELD_CONTENT: system_prompt},
            {"role": "user", FIELD_CONTENT: user},
        ]

    def _get_inline_system_prompt(self) -> str:
        """Get inline system prompt as fallback from external file."""
        from src.domains.agents.prompts import load_prompt

        return load_prompt("hitl_draft_critique_fallback_prompt")

    def _generate_fallback_critique(
        self,
        draft_type: str,
        draft_content: dict[str, Any],
        user_language: str,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    ) -> str:
        """The critique shown when the LLM produced nothing.

        The SAME card the streaming path opens with, then a localized question:
        the deletion question under its irreversibility warning for a
        destructive draft, the generic critique sentence for the others. It
        replaced a per-type ladder kept in step with a third copy of the card
        vocabulary — a card read from the renderer's dispatch table, asserted
        complete at boot, cannot forget a type the way that ladder once forgot
        ``label_delete``.

        Args:
            draft_type: The draft's type.
            draft_content: The draft's content.
            user_language: The reader's language.
            user_timezone: The reader's zone, for the dates.

        Returns:
            Markdown: card, rule, question.
        """
        card = _card_prefix(draft_type, draft_content, user_language, user_timezone)
        return f"{card}{self._fallback_question(draft_type, user_language, draft_content)}"

    @staticmethod
    def _fallback_question(
        draft_type: str, user_language: str, draft_content: dict[str, Any] | None = None
    ) -> str:
        """The question asked when the model produced none.

        Args:
            draft_type: The draft's type — a destructive one is asked about
                under its irreversibility warning.
            user_language: The reader's language.
            draft_content: The draft's content, when the caller holds it: a card that
                shows nothing editable is not asked « confirm, edit or cancel ».

        Returns:
            One localized question, Markdown-safe.
        """
        # A draft whose answer is no « confirm, edit or cancel » states its own question
        # (a page the person takes themself, ADR-403): the generic sentence would be false.
        own = get_draft_preview_labels(user_language).get(f"{draft_type}_question")
        if own:
            return own
        config = get_draft_display_config(draft_type)
        if config is not None and config.verb_past_key == "deleted":
            ui = HitlMessages.get_destructive_confirm_translations(user_language)
            return f"⚠️ {ui['default_warning']}\n\n{ui['confirm_question']}"
        if not is_editable(draft_type, draft_content):
            # Nothing of it is editable: « confirm, edit or cancel » would promise an edit.
            return HitlMessages.get_fallback(HitlMessageType.TOOL_CONFIRMATION, user_language)
        return HitlMessages.get_fallback(HitlMessageType.DRAFT_CRITIQUE, user_language)

    def _generate_batch_critique(
        self,
        draft_type: str,
        batch_drafts: list[dict[str, Any]],
        batch_total: int,
        user_language: str,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    ) -> str:
        """
        Generate static batch confirmation message listing all items.

        Used when FOR_EACH produces multiple drafts. Shows each item with
        its key details in a bullet list, with a batch-level confirmation question.
        No LLM needed — deterministic, fast, and predictable.

        Args:
            draft_type: Type of all drafts in batch (e.g., "email_delete")
            batch_drafts: List of all draft dicts (model_dump of PendingDraftInfo)
            batch_total: Total number of items
            user_language: Language code for localization
            user_timezone: User's IANA timezone for date formatting

        Returns:
            Formatted batch confirmation message
        """

        # Destructive (delete) batches keep the irreversible-delete warning and
        # the "confirm deletion?" question. Non-destructive batches (send /
        # create / update / reply / forward) MUST NOT inherit that deletion
        # wording — the draft display registry (ADR-085) is the single source of
        # truth for a draft type's mutation nature (verb_past_key == "deleted").
        cfg = get_draft_display_config(draft_type)
        is_destructive = cfg is not None and cfg.verb_past_key == "deleted"

        destructive_ui = HitlMessages.get_destructive_confirm_translations(user_language)
        specific_title = HitlMessages.get_destructive_confirm_title(draft_type, user_language)

        # Header with action-specific title (e.g., "Confirmation d'envoi").
        header = f"⚠️ **{specific_title}**\n\n"

        # Build item list — unified rendering via the draft display registry
        # (ADR-085). Send-type rows include the recipient:
        # "{emoji} {Noun}[ {connector} {recipient}]{separator}{label}[ - {date}]".
        # The header and every row take the reader's punctuation (label_separator).
        separator = label_separator(user_language).rstrip()
        items_section = f"**{destructive_ui['affected_items']}{separator}**\n"
        for draft_data in batch_drafts:
            content = draft_data.get("draft_content", {})
            row = format_hitl_item_preview(
                draft_type=draft_type,
                content=content,
                language=user_language,
                user_timezone=user_timezone,
            )
            if row is None:
                # Defensive fallback for unknown draft types. Startup assertion
                # (assert_registry_completeness) makes this unreachable for
                # registered DraftType values, but the chain mirrors the field
                # priority of the legacy renderer to preserve behavior if the
                # invariant is ever broken at runtime.
                emoji = HitlMessages.get_draft_emoji(draft_type)
                label = (
                    content.get("subject")
                    or content.get("summary")
                    or content.get("title")
                    or content.get("name")
                    or content.get("content")
                    or content.get("label_name")
                    or "?"
                )
                # The draft's own data, on a Markdown row: drawn as itself.
                shown = markdown_data_literal(spell_unseen(one_line(str(label))))
                row = f"{emoji} {shown or '?'}".strip()
            items_section += f"- {row}\n"

        items_section += "\n"

        # Warning + question — action-appropriate. Deletes get the strong
        # irreversible warning + the deletion question; other mutations get what
        # their own cards warn of (an operation of LIA declares it), NO
        # irreversible-delete warning and the neutral FOR_EACH confirmation
        # question (localized, consistent with the pipeline FOR_EACH
        # send/create/update flow).
        if is_destructive:
            warning = f"⚠️ {destructive_ui['default_warning']}\n\n"
            question = f"**{destructive_ui['confirm_question']}**"
        else:
            for_each_ui = HitlMessages.get_for_each_confirm_translations(user_language)
            warning = _warned_above(batch_drafts, user_language, user_timezone)
            question = f"**{for_each_ui['confirm_question']}**"

        return header + items_section + warning + question

    @staticmethod
    def _preconvert_dates_for_display(
        draft_content: dict[str, Any],
        user_timezone: str,
        user_language: str,
    ) -> dict[str, Any]:
        """
        Pre-convert datetime values in draft_content for human display.

        Recursively walks the draft_content dict and converts any datetime
        string (ISO 8601 or RFC 2822) to the user's local timezone format.
        This ensures the LLM receives human-readable local dates instead of
        raw UTC strings.

        Args:
            draft_content: Draft content dict (not modified in-place)
            user_timezone: User's IANA timezone (e.g., "Europe/Paris")
            user_language: User's locale for formatting (e.g., "fr")

        Returns:
            New dict with datetime values converted to display format
        """
        # Fields known to contain datetime values across draft types
        datetime_fields = {
            "date",  # email Date header (RFC 2822)
            "start_datetime",  # event start
            "end_datetime",  # event end
            "due",  # task due date
            "start",  # event start (alternative key)
            "end",  # event end (alternative key)
            "created",  # creation date
            "updated",  # update date
            "completed",  # task completion date
            "dateTime",  # Google Calendar API format
        }

        def _convert_value(key: str, value: Any) -> Any:
            if isinstance(value, str) and key in datetime_fields:
                converted = format_value_if_datetime_string(
                    value,
                    user_timezone=user_timezone,
                    locale=user_language,
                    include_time=True,
                    include_day_name=True,
                )
                return converted
            elif isinstance(value, dict):
                return {k: _convert_value(k, v) for k, v in value.items()}
            elif isinstance(value, list):
                return [
                    (
                        {k: _convert_value(k, v) for k, v in item.items()}
                        if isinstance(item, dict)
                        else item
                    )
                    for item in value
                ]
            return value

        from src.core.card_composition import preserve_composition_binding

        return {
            k: _convert_value(k, v)
            for k, v in preserve_composition_binding({}, draft_content).items()
        }

    def build_metadata_chunk(
        self,
        context: dict[str, Any],
        message_id: str,
        conversation_id: str,
        registry_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Build metadata for the initial HITL chunk.

        Creates metadata dict with draft critique specific fields.

        Data Registry LOT 4.3 Integration:
            The registry_ids should include the draft_id so frontend
            can render the draft card alongside the critique question.
            Frontend displays <LARSCard> for the draft with edit capability.

        Args:
            context: Interrupt context with draft_type, draft_content, draft_id
            message_id: Unique message ID
            conversation_id: Conversation UUID string
            registry_ids: data registry IDs (should include draft_id)

        Returns:
            Metadata dict for hitl_interrupt_metadata chunk with:
                - action_requests: Draft critique action with options
                - registry_ids: Registry IDs (including draft)
                - draft_type: Type of draft
                - draft_id: Draft identifier
                - available_actions: List of valid actions
        """
        draft_type = context.get("draft_type", "unknown")
        draft_content = context.get("draft_content", {})
        draft_id = context.get("draft_id", "unknown")

        # Data Registry LOT 4.3: Extract registry_ids from context if not explicitly provided
        # Should include the draft itself for rendering
        if registry_ids is None:
            registry_ids = context.get("registry_ids", [])

        # Ensure draft_id is in registry_ids
        if draft_id and draft_id not in registry_ids:
            registry_ids = [draft_id] + list(registry_ids)

        # Build action_requests in expected format
        # Include available actions for frontend button rendering, and — for a draft
        # shown alone — what « Confirm and stop asking » would grant (ADR-418).
        available_actions, offer = draft_card_controls(
            draft_type, draft_content, alone=context.get("batch_total", 1) <= 1
        )

        action_request: dict[str, Any] = {
            "type": "draft_critique",
            "draft_type": draft_type,
            "draft_id": draft_id,
            "draft_content": draft_content,
            "available_actions": available_actions,
            # Data Registry LOT 4: Include registry_ids in action_request
            "registry_ids": registry_ids,
            # ADR-276 lot 7: a ticket run READS this chunk to carry the draft to
            # the person. The tool that built it names the replay, and a BATCH
            # is one identity — approving the first of three must never run
            # the other two unseen.
            "tool_name": context.get("tool_name"),
        }
        if context.get("batch_total", 1) > 1:
            action_request["batch_total"] = context.get("batch_total")
            action_request["batch_drafts"] = context.get("batch_drafts", [])
        if offer is not None:
            action_request[FIELD_STANDING_OFFER] = offer
        action_requests = [action_request]

        return {
            "message_id": message_id,
            FIELD_CONVERSATION_ID: conversation_id,
            "action_requests": action_requests,
            "count": 1,
            "is_plan_approval": False,
            # Draft-specific metadata
            "draft_type": draft_type,
            "draft_id": draft_id,
            "available_actions": [a["action"] for a in available_actions],
            # Data Registry LOT 4: Registry IDs at top level for easy access
            "registry_ids": registry_ids,
            "has_registry_items": len(registry_ids) > 0,
        }

    def get_fallback_question(self, user_language: str) -> str:
        """
        Get fallback question for error scenarios.

        Returns a static, pre-defined question when LLM streaming fails.

        Args:
            user_language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Static fallback question string
        """
        return HitlMessages.get_fallback(HitlMessageType.DRAFT_CRITIQUE, user_language)

"""One typed model call within the editor's version, window, and price envelope."""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from typing import Literal, NoReturn, get_args

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langsmith import tracing_context

from src.core.config import settings
from src.core.constants import (
    WRITING_ASSIST_ENVELOPE_MARGIN_TOKENS,
    WRITING_ASSIST_EXCERPT_CHARS_PER_TOKEN,
    WRITING_ASSIST_PASSAGE_MARGIN_TOKENS,
    WRITING_ASSIST_SHORTENED_PASSAGE_SHARE,
    WRITING_ASSIST_SLOT,
    WRITING_MAX_SOURCES,
    WRITING_MICROS_PER_EUR,
    WRITING_WORD_MAX_BLOCKS,
    WRITING_WORD_MAX_PARAGRAPH_CHARS,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import (
    get_llm_config_for_agent,
    llm_call_timeout_seconds,
    resolve_context_window_for_slot,
)
from src.core.llm_utils import resolve_priced_name
from src.core.prompt_store import parse_prompt_sections
from src.core.token_budget import count_external_tokens
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.writing.assist_jobs import WritingDispatch
from src.domains.writing.assist_schemas import (
    NOTE_OPERATIONS,
    ModelProposal,
    ModelReview,
    ModelSummary,
    WordPassageProposal,
    WritingOperation,
)
from src.domains.writing.errors import refuse
from src.domains.writing.proposal_word import WordPassage
from src.domains.writing.review_schemas import ProposedEdit, WritingSource
from src.domains.writing.review_scope import anchor_span
from src.domains.writing.word_passage import model_passage, normalize_edits
from src.infrastructure.cache.pricing_cache import (
    PricingCacheData,
    capture_pricing_snapshot,
    get_cached_cost_usd_eur,
)
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.startup.errors import StartupCompletenessError


def _load_operation_guidance() -> dict[str, str]:
    """Load one unambiguous editorial rule for every offered operation.

    Returns:
        The complete operation-to-guidance registry.

    Raises:
        StartupCompletenessError: If any operation is missing, unknown, duplicated or empty.
    """
    rows = parse_prompt_sections(load_prompt("writing_operation_lines"), 2)
    guidance = dict(rows)
    if (
        len(rows) != len(guidance)
        or set(guidance) != set(get_args(WritingOperation))
        or not all(guidance.values())
    ):
        raise StartupCompletenessError(
            "Writing editorial prompts must cover every operation exactly"
        )
    return guidance


_OPERATION_GUIDANCE = _load_operation_guidance()
_ASSIST_LINES = dict(parse_prompt_sections(load_prompt("writing_assist_lines"), 2))


def _note_bound() -> str:
    """The review note's bound, stated only when the operator sets one (zero is unlimited)."""
    if not settings.writing_max_review_note_chars:
        return ""
    return _ASSIST_LINES["note_bound"].format(
        review_note_max_chars=settings.writing_max_review_note_chars
    )


@dataclass(frozen=True)
class WritingModel:
    """The price, policy, and context window are frozen at admission."""

    config: LLMAgentConfig
    pricing: PricingCacheData
    input_limit: int
    reserved_micros: int

    def timeout_seconds(self) -> float:
        """Resolve the call bound from this run's frozen slot configuration."""
        return llm_call_timeout_seconds(WRITING_ASSIST_SLOT, snapshot=self.config)


@dataclass(frozen=True)
class Evidence:
    """Source metadata stays separate from the excerpt the model reads."""

    source: WritingSource
    excerpt: str


def model_for_writing() -> WritingModel:
    """Reject an unpriced model before reserving any run that can call it."""
    config = get_llm_config_for_agent(settings, WRITING_ASSIST_SLOT)
    input_ceiling, framing = config.writing_input_tokens, config.writing_framing_tokens
    if input_ceiling is None or framing is None:
        refuse("writing_assist_context", 503)
    window = resolve_context_window_for_slot(WRITING_ASSIST_SLOT, snapshot=config).tokens
    limit = min(input_ceiling, window - config.max_tokens - framing)
    if limit <= 0:
        refuse("writing_assist_context", 503)
    pricing = capture_pricing_snapshot()
    name = resolve_priced_name(config.model, pricing.models.__contains__)
    if (
        name is None
        or pricing.models[name].pricing_unit != "per_1m_tokens"
        or pricing.usd_eur_rate <= 0
    ):
        refuse("writing_assist_pricing", 503)
    _, eur = get_cached_cost_usd_eur(
        config.model,
        limit + framing,
        config.max_tokens,
        cache_write_tokens=limit + framing,
        snapshot=pricing,
    )
    return WritingModel(
        config,
        pricing,
        limit,
        ceil(eur * WRITING_MICROS_PER_EUR),
    )


def _window(size: int, start: int, end: int, span: int) -> tuple[int, int]:
    """Place ``span`` characters around an anchor, sliding inside the text before shrinking.

    Args:
        size: Length of the text.
        start: First character of the anchor.
        end: First character after the anchor.
        span: Characters the window may hold, at most ``size``.

    Returns:
        The window's bounds. The anchor sits in its middle unless a border of the text is
        closer; a selection longer than the window is centred on where it begins.
    """
    if end - start > span:
        end = start
    left = max(0, start - (span - (end - start)) // 2)
    right = min(size, left + span)
    return max(0, right - span), right


def _limited_excerpt(value: str, limit: int, start: int = 0, end: int = 0) -> str:
    """Keep a bounded literal excerpt with a conservative fallback for every script.

    Args:
        value: Text to read from.
        limit: Tokens the excerpt may hold.
        start: First character of the anchor the excerpt surrounds; the head by default.
        end: First character after that anchor.

    Returns:
        A contiguous slice of ``value`` within ``limit`` tokens: its head, or the words on
        both sides of the anchor.
    """
    if limit <= 0:
        return ""
    span = min(len(value), limit * WRITING_ASSIST_EXCERPT_CHARS_PER_TOKEN)
    left, right = _window(len(value), start, end, span)
    while right > left and count_external_tokens(value[left:right]) > limit:
        span //= 2
        left, right = _window(len(value), start, end, span)
    return value[left:right]


def _read_only(call: WritingDispatch) -> bool:
    return call.scope_protected or call.command.operation in NOTE_OPERATIONS


def needs_word_passage(call: WritingDispatch) -> bool:
    """Whether the request edits a Word document.

    Its passage is then read paragraph by paragraph and answered with paragraph edits,
    whatever its scope: one paragraph, a selection across paragraphs or the whole document.
    """
    return call.snapshot.document.format == "docx" and not _read_only(call)


def _reply_schema(call: WritingDispatch, word: WordPassage | None) -> type[ModelReview]:
    if call.command.operation == "summarize":
        return ModelSummary
    return WordPassageProposal if word is not None else ModelProposal


def _response_mode(call: WritingDispatch) -> Literal["summary", "review", "edit"]:
    if call.command.operation == "summarize":
        return "summary"
    return "review" if _read_only(call) else "edit"


def _refuse_passage_size(call: WritingDispatch) -> NoReturn:
    code = (
        "writing_summary_too_long"
        if call.command.operation == "summarize"
        else "writing_selection_too_long"
    )
    refuse(code, 413)


def _bounded_passage(
    call: WritingDispatch, limit: int, word: WordPassage | None
) -> tuple[str | list[dict[str, object]], int, bool]:
    if word is not None:
        # An edit is written on the whole passage: it is never shortened.
        paragraphs = model_passage(word.paragraphs)
        size = count_external_tokens(json.dumps(paragraphs, ensure_ascii=False))
        if size > limit:
            _refuse_passage_size(call)
        return paragraphs, size, False
    source = call.anchor.before
    size = count_external_tokens(source)
    if size <= limit:
        return source, size, False
    if call.command.operation == "summarize" or not _read_only(call):
        _refuse_passage_size(call)
    numerator, denominator = WRITING_ASSIST_SHORTENED_PASSAGE_SHARE
    excerpt = _limited_excerpt(source, limit * numerator // denominator)
    return excerpt, count_external_tokens(excerpt), excerpt != source


def _system_prompt(call: WritingDispatch) -> str:
    return load_prompt("writing_assist_prompt").format(
        operation_guidance=_OPERATION_GUIDANCE[call.command.operation],
        note_bound=_note_bound(),
        sources_max=WRITING_MAX_SOURCES,
        paragraph_max_chars=WRITING_WORD_MAX_PARAGRAPH_CHARS,
        edit_paragraphs_max=WRITING_WORD_MAX_BLOCKS,
    )


def _passage_limit(model: WritingModel, framing: int) -> int:
    return max(0, model.input_limit - framing - WRITING_ASSIST_PASSAGE_MARGIN_TOKENS)


def require_passage_fits(
    call: WritingDispatch, model: WritingModel, word: WordPassage | None = None
) -> None:
    """Refuse, before any source is collected or paid for, a passage the model cannot be given.

    The same bound ``messages_for_writing`` applies: an edit or a summary is written on the
    whole passage, a reading may be shortened.

    Raises:
        BaseAPIException: 413 ``writing_selection_too_long`` or ``writing_summary_too_long``.
    """
    framing = count_external_tokens(_system_prompt(call) + call.command.instructions)
    _bounded_passage(call, _passage_limit(model, framing), word)


def messages_for_writing(
    call: WritingDispatch,
    model: WritingModel,
    language: str,
    evidence: tuple[Evidence, ...],
    word: WordPassage | None = None,
) -> tuple[list[BaseMessage], bool, tuple[Evidence, ...]]:
    """Bound prompt text and actual evidence by the advertised slot's context window.

    Args:
        call: The admitted request.
        model: The frozen slot configuration.
        language: Interface language of the person.
        evidence: Supplementary sources collected for the request.
        word: The Word passage of an edit (``needs_word_passage``), read as paragraphs.

    Returns:
        The messages, whether anything was shortened, and the evidence admitted.
    """
    system = _system_prompt(call)
    framing = count_external_tokens(system + call.command.instructions)
    passage, passage_tokens, shortened = _bounded_passage(
        call, _passage_limit(model, framing), word
    )
    remaining = max(
        0, model.input_limit - framing - passage_tokens - WRITING_ASSIST_ENVELOPE_MARGIN_TOKENS
    )
    budget_per_reference = remaining // max(2 * len(evidence), 1)
    admitted = tuple(
        Evidence(item.source, excerpt)
        for item in evidence
        if (excerpt := _limited_excerpt(item.excerpt, budget_per_reference))
    )
    contextual = shortened or call.anchor.before != call.snapshot.text
    # The context budget goes to the words around the anchor, wherever it sits in the text.
    context = (
        _limited_excerpt(
            call.snapshot.text,
            remaining // 2,
            *anchor_span(call.snapshot.to_content(), call.anchor),
        )
        if contextual
        else ""
    )
    context_partial = contextual and context != call.snapshot.text
    evidence_partial = admitted != evidence
    partial = shortened or context_partial or evidence_partial
    request: dict[str, object] = {
        "operation": call.command.operation,
        "response_mode": _response_mode(call),
        "instructions": call.command.instructions,
        "interface_language": language,
        "format": call.snapshot.document.format,
    }
    # A Word passage carries its own boundaries, paragraph by paragraph.
    if word is None:
        request["scope"] = call.anchor.model_dump(exclude={"before"})
    else:
        request["paragraph_room"] = word.room
    data = json.dumps(
        {
            **request,
            "passage": passage,
            "context": context,
            "partial": partial,
            "passage_partial": shortened,
            "context_partial": context_partial,
            "evidence_partial": evidence_partial,
            "protected_scope": call.scope_protected,
            "evidence": [{"key": item.source.key, "excerpt": item.excerpt} for item in admitted],
        },
        ensure_ascii=False,
    )
    if count_external_tokens(system) + count_external_tokens(data) > model.input_limit:
        _refuse_passage_size(call)
    return [SystemMessage(content=system), HumanMessage(content=data)], partial, admitted


async def generate_writing_proposal(
    call: WritingDispatch,
    model: WritingModel,
    language: str,
    evidence: tuple[Evidence, ...],
    callback: TokenTrackingCallback,
    word: WordPassage | None = None,
) -> ProposedEdit:
    """Use the common provider funnel to propose a value, with no model-side tools.

    A Word edit's answer is normalized against its passage (``normalize_edits``): what is
    mechanically repairable is repaired, an edit that would need an invented intent refused.
    """
    messages, partial, admitted = await asyncio.to_thread(
        messages_for_writing, call, model, language, evidence, word
    )
    with tracing_context(enabled=False):
        async with single_async_attempt(
            get_llm(WRITING_ASSIST_SLOT, config_override=model.config)
        ) as llm:
            async with asyncio.timeout(model.timeout_seconds()):
                reply = await get_structured_output(
                    llm,
                    messages,
                    _reply_schema(call, word),
                    str(model.config.provider),
                    node_name=WRITING_ASSIST_SLOT,
                    config={"callbacks": [callback], "metadata": {"llm_type": WRITING_ASSIST_SLOT}},
                    user_id=call.owner,
                )
    allowed = frozenset(reply.citation_keys)
    if call.scope_protected and not reply.note.strip():
        refuse("writing_protected_phrase")
    word_edits = (
        normalize_edits(word.paragraphs, reply.edits)
        if word is not None and isinstance(reply, WordPassageProposal)
        else ()
    )
    return ProposedEdit(
        replacement=(
            reply.replacement if isinstance(reply, ModelProposal) and not _read_only(call) else None
        ),
        word_edits=word_edits,
        revised_at=datetime.now(UTC) if word_edits else None,
        note=reply.note,
        partial=partial,
        sources=tuple(item.source for item in admitted if item.source.key in allowed),
    )

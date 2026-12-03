"""Admit every source character before asking a model; context and output room are independent."""

import hashlib
import json
from collections.abc import Sequence

from src.core.config import settings
from src.core.constants import (
    NEWS_TRANSLATION_CHUNK_MAX_CHARS,
    NEWS_TRANSLATION_FRAMING_TOKENS,
    NEWS_TRANSLATION_OUTPUT_EXPANSION,
    SUPPORTED_LANGUAGES,
)
from src.core.external_content import wrap_external_content
from src.core.i18n import get_language_name
from src.core.llm_agent_config import LLMAgentConfig
from src.core.prompt_store import read_prompt_file
from src.core.token_budget import count_external_tokens
from src.domains.news.job_state import NewsCallPlan, NewsUnit
from src.domains.news.translation.boundaries import complete_boundary
from src.domains.news.translation.schemas import (
    TranslatedUnit,
    TranslationSpan,
    TranslationUnitSpec,
)
from src.infrastructure.web_content.html import NewsBlock


def _unit(spans: tuple[TranslationSpan, ...], language: str) -> NewsUnit:
    system = read_prompt_file("news_translation_prompt").format(
        language=language, language_name=get_language_name(language)
    )
    spec = TranslationUnitSpec(language=language, spans=spans)
    payload = json.dumps([{"id": span.id, "text": span.text} for span in spans], ensure_ascii=False)
    user = wrap_external_content(payload, "news_evidence", "news")
    schema = json.dumps(TranslatedUnit.model_json_schema(), ensure_ascii=False)
    # UTF-8 bytes conservatively bound an unknown provider tokenizer: they decide whether the
    # request fits its window. The native reading sizes its hold; actual provider usage
    # alone reaches the billing ledger.
    text = system + user + schema
    reading = count_external_tokens(text)
    return NewsUnit(
        system=system,
        user=user,
        input_tokens=max(reading, len(text.encode("utf-8"))) + NEWS_TRANSLATION_FRAMING_TOKENS,
        reading_tokens=reading + NEWS_TRANSLATION_FRAMING_TOKENS,
        translation=spec,
    )


def _fits(unit: NewsUnit, config: LLMAgentConfig, context_tokens: int) -> bool:
    spec = unit.translation
    assert spec is not None
    output = NEWS_TRANSLATION_FRAMING_TOKENS + sum(
        len(span.text.encode("utf-8")) * NEWS_TRANSLATION_OUTPUT_EXPANSION + len(span.id)
        for span in spec.spans
    )
    return output <= config.max_tokens and unit.input_tokens + config.max_tokens <= context_tokens


def _span(block: NewsBlock, offset: int, length: int) -> TranslationSpan:
    return TranslationSpan(
        id=hashlib.sha256(f"{block.id}:{offset}".encode()).hexdigest(),
        block_id=block.id,
        kind=block.kind,
        offset=offset,
        text=block.text[offset : offset + length],
    )


def _next_span(
    block: NewsBlock, offset: int, language: str, config: LLMAgentConfig, context_tokens: int
) -> TranslationSpan:
    low, high = 0, min(len(block.text) - offset, NEWS_TRANSLATION_CHUNK_MAX_CHARS)
    while low < high:
        middle = (low + high + 1) // 2
        candidate = _unit((_span(block, offset, middle),), language)
        if _fits(candidate, config, context_tokens):
            low = middle
        else:
            high = middle - 1
    length = complete_boundary(block.text[offset:], low) if low else 0
    if not length:
        raise ValueError("news_translation_window")
    return _span(block, offset, length)


def plan_translation(
    blocks: Sequence[NewsBlock], *, language: str, config: LLMAgentConfig, context_tokens: int
) -> NewsCallPlan:
    """Prepare the whole operation or refuse it, without a model or network call.

    Args:
        blocks: Ordered plain source blocks, with unique immutable identifiers.
        language: Explicit normalized target of the blocks requiring translation.
        config: Winning native slot configuration snapshot.
        context_tokens: The effective window of that same slot snapshot.

    Returns:
        Fully measured units covering every original character exactly once.

    Raises:
        ValueError: Invalid evidence, unsupported target, or a plan that cannot fit.
    """
    if language not in SUPPORTED_LANGUAGES or not blocks:
        raise ValueError("news_translation_evidence")
    if len({block.id for block in blocks}) != len(blocks):
        raise ValueError("news_translation_duplicate_source")
    units: list[NewsUnit] = []
    pending: tuple[TranslationSpan, ...] = ()
    for block in blocks:
        offset = 0
        while offset < len(block.text):
            span = _next_span(block, offset, language, config, context_tokens)
            candidate = _unit((*pending, span), language)
            if pending and not _fits(candidate, config, context_tokens):
                units.append(_unit(pending, language))
                pending = ()
            pending = (*pending, span)
            offset += len(span.text)
            if len(units) >= settings.news_calls_max:
                raise ValueError("news_translation_plan_too_large")
    if not pending:
        raise ValueError("news_translation_evidence")
    return NewsCallPlan(config=config, units=(*units, _unit(pending, language)))

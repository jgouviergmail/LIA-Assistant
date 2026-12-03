"""One complete evidence set per native call; oversized work is refused before reservation."""

import json
from typing import Literal

from src.core.constants import (
    NEWS_AI_ANSWER_MAX_BYTES,
    NEWS_AI_EVIDENCE_MAX_BYTES,
    NEWS_AI_FRAMING_TOKENS,
    NEWS_AI_INSIGHTS_MAX,
    NEWS_AI_MATCHES_MAX,
    NEWS_AI_POINT_MAX_CHARS,
    NEWS_AI_POINTS_MAX,
    NEWS_AI_QUOTE_MAX_CHARS,
    NEWS_AI_QUOTES_PER_POINT_MAX,
    NEWS_AI_SELECTION_MAX,
    NEWS_AI_TITLE_MAX_CHARS,
    NEWS_ARTICLE_SLOT,
    NEWS_CURATOR_SLOT,
)
from src.core.external_content import wrap_external_content
from src.core.i18n import get_language_name
from src.core.llm_agent_config import LLMAgentConfig
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.token_budget import count_external_tokens
from src.domains.news.ai.schemas import (
    FACT_ASSISTS,
    NewsAIAnswer,
    NewsAssistKind,
    NewsAssistSnapshot,
)
from src.domains.news.factcheck.prompts import render_claims_prompt, render_fact_check_prompt
from src.domains.news.job_state import NewsCallPlan, NewsUnit

AUTOMATIC_ASSISTS = (NewsAssistKind.DIGEST, NewsAssistKind.CLASSIFY, NewsAssistKind.GROUP)


def _read_forms() -> dict[str, str]:
    """What each act writes, one form per act; an act left without its form stops the import.

    Returns:
        The form of every act of `NewsAssistKind`, by its value.

    Raises:
        RuntimeError: The lines file and the acts disagree: a prompt would be sent without
            its instruction, or a line would be read by nobody.
    """
    forms = dict(parse_prompt_sections(read_prompt_file("news_assist_forms"), 2))
    # The two acts of a fact-check have prompts of their own (`factcheck/prompts.py`).
    acts = {kind.value for kind in NewsAssistKind if kind not in FACT_ASSISTS}
    if set(forms) != acts:
        raise RuntimeError(f"news_assist_forms_incomplete:{sorted(acts ^ set(forms))}")
    return forms


#: An act's prompt carries its own form alone: the others are neither read nor paid for.
_FORMS = _read_forms()


def assist_slot(action: NewsAssistKind) -> Literal["news_article", "news_curator"]:
    """All feed assistance shares the curator slot; article acts share their own slot."""
    return NEWS_CURATOR_SLOT if action in AUTOMATIC_ASSISTS else NEWS_ARTICLE_SLOT


def plan_assist(
    snapshot: NewsAssistSnapshot, *, config: LLMAgentConfig, context_tokens: int
) -> NewsCallPlan:
    """Measure the whole prompt and schema with conservative provider-independent framing.

    Args:
        snapshot: Authorized localized evidence and exactly the requested personal inputs.
        config: Frozen effective native slot configuration.
        context_tokens: Window resolved for that same slot and configuration.

    Returns:
        One complete measured unit, ready for the native News financial admission.

    Raises:
        ValueError: Evidence or request cannot fit its published bound; nothing was sent.
    """
    if len(snapshot.model_dump_json().encode()) > NEWS_AI_EVIDENCE_MAX_BYTES:
        raise ValueError("news_ai_evidence_too_large")
    if snapshot.action in FACT_ASSISTS:
        render = (
            render_claims_prompt
            if snapshot.action == NewsAssistKind.CLAIMS
            else render_fact_check_prompt
        )
        system, words, schema = render(snapshot)
        return _one_unit(snapshot, system, words, schema, config, context_tokens)
    schema = json.dumps(NewsAIAnswer.model_json_schema(), ensure_ascii=False)
    system = read_prompt_file("news_assist_prompt").format(
        language=snapshot.evidence.language,
        language_name=get_language_name(snapshot.evidence.language),
        action=snapshot.action.value,
        form=_FORMS[snapshot.action.value],
        answer_schema=schema,
        answer_max_bytes=NEWS_AI_ANSWER_MAX_BYTES,
        news_ai_points_max=NEWS_AI_POINTS_MAX,
        news_ai_point_chars=NEWS_AI_POINT_MAX_CHARS,
        news_ai_quotes_per_point=NEWS_AI_QUOTES_PER_POINT_MAX,
        news_ai_quote_chars=NEWS_AI_QUOTE_MAX_CHARS,
        news_ai_selection_max=NEWS_AI_SELECTION_MAX,
        news_ai_title_chars=NEWS_AI_TITLE_MAX_CHARS,
        news_ai_matches_max=NEWS_AI_MATCHES_MAX,
        news_ai_insights_max=NEWS_AI_INSIGHTS_MAX,
    )
    # Private persistent identities grant authority in Python, never in the prompt; what a
    # screen alone reads (an illustration's presence, a page's address) is no evidence.
    payload = snapshot.model_dump(
        mode="json",
        exclude={
            "preferences_version": True,
            "topics_version": True,
            "evidence": {"documents": {"__all__": {"ref", "subscription_id", "has_image", "site"}}},
            "web": {"sources": {"__all__": {"url"}}},
        },
    )
    words = json.dumps(payload, ensure_ascii=False)
    return _one_unit(snapshot, system, words, schema, config, context_tokens)


def _one_unit(
    snapshot: NewsAssistSnapshot,
    system: str,
    words: str,
    schema: str,
    config: LLMAgentConfig,
    context_tokens: int,
) -> NewsCallPlan:
    """Seal an act's one request: its instruction, its untrusted words, its measured size.

    Args:
        snapshot: The act's immutable inputs, frozen with the plan.
        system: The rendered instruction.
        words: The JSON payload the act reads: data, wrapped as external content here.
        schema: The answer schema, counted with the request.
        config: Frozen effective native slot configuration.
        context_tokens: Window resolved for that same slot and configuration.

    Returns:
        The single-unit plan.

    Raises:
        ValueError: The request and its answer do not fit the window; nothing was sent.
    """
    user = wrap_external_content(words, "news_evidence", "news")
    text = system + user + schema
    # Bytes bound an unknown tokenizer for the window; the native reading sizes the hold.
    reading = count_external_tokens(text)
    tokens = max(reading, len(text.encode())) + NEWS_AI_FRAMING_TOKENS
    if tokens + config.max_tokens > context_tokens:
        raise ValueError("news_ai_window")
    return NewsCallPlan(
        config=config,
        units=(
            NewsUnit(
                system=system,
                user=user,
                input_tokens=tokens,
                reading_tokens=reading + NEWS_AI_FRAMING_TOKENS,
                assist=snapshot,
            ),
        ),
    )

"""Render the two prompts of a fact-check: what each act is told, and the words it reads.

The instructions are versioned files; every bound they state is the constant the answer's
schema is held to (ADR-284). The referential and the reflexes are rendered from the registry,
in technical English: they are static, so they sit in the system message, before the
article's words.

What a model reads of the evidence is chosen here. The first act reads the article. The
second reads the claims and the passages found for them, never the article again nor any
address: a verdict rests on the supplied passages alone.
"""

import json
from typing import Any

from src.core.constants import (
    NEWS_AI_QUOTE_MAX_CHARS,
    NEWS_FACT_CLAIMS_CHECKED_MAX,
    NEWS_FACT_CLAIMS_LISTED_MAX,
    NEWS_FACT_DOMAINS_PER_CLAIM_MAX,
    NEWS_FACT_EVIDENCE_PER_CLAIM_MAX,
    NEWS_FACT_FIELD_MAX_CHARS,
    NEWS_FACT_QUERIES_PER_CLAIM_MAX,
    NEWS_FACT_QUERY_MAX_CHARS,
    NEWS_FACT_SIGNAL_WHY_MAX_CHARS,
    NEWS_FACT_SIGNALS_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MIN,
    NEWS_FACT_STATEMENT_MAX_CHARS,
    NEWS_FACT_TEXT_MAX_CHARS,
    NEWS_FACT_VALUE_MAX_CHARS,
)
from src.core.i18n import get_language_name
from src.core.prompt_store import read_prompt_file
from src.domains.news.ai.schemas import NewsAssistSnapshot
from src.domains.news.factcheck.registry import FACT_REFLEXES, FACT_SOURCES
from src.domains.news.factcheck.schemas import NewsClaimsAnswer, NewsFactCheckAnswer


def _sources_lines() -> str:
    """The referential as the model reads it, in the registry's order."""
    return "\n".join(
        f"- {source.key}: {source.name} [{source.nature.value}] ({source.domain.value}). "
        f"{source.usage}"
        for source in FACT_SOURCES.values()
    )


def _reflexes_lines() -> str:
    return "\n".join(f"- {domain.value}: {text}" for domain, text in FACT_REFLEXES.items())


def _article(snapshot: NewsAssistSnapshot, *, with_words: bool) -> dict[str, Any]:
    """The article as a model reads it: its attribution, and its blocks for the first act."""
    article = snapshot.evidence.documents[0]
    shown: dict[str, Any] = {
        "title": article.title,
        "publisher": article.source_label,
        "published_at": article.published_at.isoformat() if article.published_at else None,
    }
    if with_words:
        shown["scope"] = article.scope
        shown["blocks"] = [
            {"id": block.id, "kind": block.kind, "text": block.text} for block in article.blocks
        ]
        if article.marks:
            shown["marks"] = [
                {"block": mark.block_id, "original": mark.original} for mark in article.marks
            ]
    return shown


def render_claims_prompt(snapshot: NewsAssistSnapshot) -> tuple[str, str, str]:
    """The first act: list the article's testable claims.

    Args:
        snapshot: The act's evidence: one article, read in full.

    Returns:
        The system instruction, the article's words as a JSON payload, and the answer schema.
    """
    schema = json.dumps(NewsClaimsAnswer.model_json_schema(), ensure_ascii=False)
    system = read_prompt_file("news_factcheck_claims_prompt").format(
        language=snapshot.evidence.language,
        language_name=get_language_name(snapshot.evidence.language),
        sources=_sources_lines(),
        sources_min=NEWS_FACT_SOURCES_PER_CLAIM_MIN,
        sources_max=NEWS_FACT_SOURCES_PER_CLAIM_MAX,
        claims_listed_max=NEWS_FACT_CLAIMS_LISTED_MAX,
        statement_chars=NEWS_FACT_STATEMENT_MAX_CHARS,
        quote_chars=NEWS_AI_QUOTE_MAX_CHARS,
        domains_per_claim=NEWS_FACT_DOMAINS_PER_CLAIM_MAX,
        queries_per_claim=NEWS_FACT_QUERIES_PER_CLAIM_MAX,
        query_chars=NEWS_FACT_QUERY_MAX_CHARS,
        signals_max=NEWS_FACT_SIGNALS_MAX,
        signal_why_chars=NEWS_FACT_SIGNAL_WHY_MAX_CHARS,
        answer_schema=schema,
    )
    payload = {"article": _article(snapshot, with_words=True)}
    return system, json.dumps(payload, ensure_ascii=False), schema


def render_fact_check_prompt(snapshot: NewsAssistSnapshot) -> tuple[str, str, str]:
    """The second act: a verdict per claim, from the passages the research returned.

    Args:
        snapshot: The act's inputs: the article's attribution, the claims and the research.

    Returns:
        The system instruction, the claims and their documents as a JSON payload, and the
        answer schema.

    Raises:
        ValueError: The snapshot carries no fact-check inputs.
    """
    if snapshot.fact is None:
        raise ValueError("news_ai_fact_inputs")
    schema = json.dumps(NewsFactCheckAnswer.model_json_schema(), ensure_ascii=False)
    system = read_prompt_file("news_factcheck_verdicts_prompt").format(
        language=snapshot.evidence.language,
        language_name=get_language_name(snapshot.evidence.language),
        reflexes=_reflexes_lines(),
        verdicts_max=NEWS_FACT_CLAIMS_CHECKED_MAX,
        evidence_per_claim=NEWS_FACT_EVIDENCE_PER_CLAIM_MAX,
        quote_chars=NEWS_AI_QUOTE_MAX_CHARS,
        field_chars=NEWS_FACT_FIELD_MAX_CHARS,
        value_chars=NEWS_FACT_VALUE_MAX_CHARS,
        text_chars=NEWS_FACT_TEXT_MAX_CHARS,
        answer_schema=schema,
    )
    # A claim taken from a block whose figure is in doubt is judged on the publisher's words.
    words = {mark.block_id: mark.original for mark in snapshot.evidence.documents[0].marks}
    payload = {
        "article": _article(snapshot, with_words=False),
        "claims": [
            {
                "id": claim.id,
                "statement": claim.statement,
                "kind": claim.kind,
                "article_words": claim.quote,
                "domains": [domain.value for domain in claim.domains],
                **({"publisher_words": words[claim.block]} if claim.block in words else {}),
            }
            for claim in snapshot.fact.claims
        ],
        "documents": [
            {
                "id": document.id,
                "searched_for_claim": document.claim,
                "source": FACT_SOURCES[document.source].name,
                "nature": FACT_SOURCES[document.source].nature.value,
                "title": document.title,
                "read": document.read,
                "blocks": [{"id": block.id, "text": block.text} for block in document.blocks],
            }
            for document in snapshot.fact.research.documents
        ],
    }
    return system, json.dumps(payload, ensure_ascii=False), schema

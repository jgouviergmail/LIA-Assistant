"""Explicit topic evidence, with deterministic source and exclusion boundaries."""

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data
from src.domains.news.ai.schemas import NewsEvidence, NewsEvidenceArticle, NewsSubject
from src.domains.news.models import NewsTopic
from src.domains.news.schemas import NewsTopicRules
from src.domains.news.search import news_search_text
from src.domains.news.topic_terms import term_matches


def _eligible(article: NewsEvidenceArticle, rules: NewsTopicRules) -> bool:
    if rules.subscription_ids and article.subscription_id not in rules.subscription_ids:
        return False
    text = news_search_text(" ".join(block.text for block in article.blocks))
    # The feed's own rule: an exclusion matches where a word starts, never inside one.
    return not any(term_matches(term, text) for term in rules.exclude)


async def read_subjects(
    db: AsyncSession, owner: UUID, evidence: NewsEvidence
) -> tuple[tuple[NewsSubject, ...], str]:
    """One query reads all configured rules, including disabled ones in the version fingerprint."""
    rows = (
        await db.scalars(select(NewsTopic).where(NewsTopic.user_id == owner).order_by(NewsTopic.id))
    ).all()
    subjects: list[NewsSubject] = []
    for row in rows:
        rules = NewsTopicRules.model_validate_json(decrypt_data(row.content_encrypted))
        if rules.enabled:
            subjects.append(
                NewsSubject(
                    id=row.id,
                    label=rules.label,
                    terms=rules.include,
                    excluded_terms=rules.exclude,
                    eligible_articles=tuple(
                        article.id for article in evidence.documents if _eligible(article, rules)
                    ),
                )
            )
    version = hashlib.sha256(
        ";".join(f"{row.id}:{row.version}" for row in rows).encode()
    ).hexdigest()
    return tuple(subjects), version

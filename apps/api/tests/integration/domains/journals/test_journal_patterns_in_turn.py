"""A turn reads the journal's patterns whatever it asks (J4, ADR-088 amendment 2026-12-10).

The relevant directives come by similarity to the person's message, at most the account's
count of results; the patterns (L2) — what the journal concluded across many rules — are
always present, first, beside them, never in their place. A pattern the journal does not
trust (low confidence, a contradiction) is not read, and a caller that excludes L2 reads
none. Proven on PostgreSQL, no provider called.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.journals import context_builder
from src.domains.journals.models import JournalEntry
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: The person's message, as one direction; a rule along it is relevant, one across it is not.
ALONG = [1.0] + [0.0] * 1535
ACROSS = [0.0, 1.0] + [0.0] * 1534


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """No provider, no operator store: the shared vector is the journal's own."""
    provider = SimpleNamespace(aembed_query=AsyncMock(side_effect=AssertionError("paid provider")))
    monkeypatch.setattr(settings, "journals_enabled", True)
    monkeypatch.setattr(settings, "journal_context_recent_entries", 0)
    monkeypatch.setattr(settings, "memory_embedding_model", "models/gemini-embedding-001")
    monkeypatch.setattr(settings, "journal_embedding_model", "models/gemini-embedding-001")
    monkeypatch.setattr(settings, "memory_embedding_dimensions", 1536)
    monkeypatch.setattr(settings, "journal_embedding_dimensions", 1536)
    monkeypatch.setattr(context_builder, "is_capability_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(context_builder, "effective_threshold", AsyncMock(return_value=0.63))
    monkeypatch.setattr(context_builder, "observe_score", AsyncMock())
    monkeypatch.setattr(context_builder, "track_injected_entries", Mock())
    monkeypatch.setattr("src.domains.journals.embedding.get_journal_embeddings", lambda: provider)
    return provider


async def _owner(db: AsyncSession, **overrides: object) -> User:
    user = User(
        email=f"journal-patterns-{uuid4().hex[:8]}@example.test",
        hashed_password="x",
        journals_enabled=True,
        is_active=True,
        **overrides,
    )
    db.add(user)
    await db.flush()
    return user


def _note(
    user: User,
    title: str,
    *,
    level: str,
    embedding: list[float],
    confidence: str = "medium",
    contradictions: int = 0,
) -> JournalEntry:
    content = f"WHEN {title.lower()} -> DO act accordingly BECAUSE observed."
    return JournalEntry(
        id=uuid4(),
        user_id=user.id,
        theme="user_observations",
        title=title,
        content=content,
        char_count=len(content),
        source="conversation",
        status="active",
        level=level,
        confidence=confidence,
        embedding=embedding,
        evidence_count=0,
        contradiction_count=contradictions,
    )


async def _context(
    db: AsyncSession, user: User, *, exclude_levels: list[str] | None = None
) -> tuple[str, list[str]]:
    text, _debug, injected = await context_builder.build_journal_context(
        user.id, "the person's message", db, query_embedding=ALONG, exclude_levels=exclude_levels
    )
    return text or "", injected


async def test_a_pattern_is_read_whatever_the_message_and_beside_the_relevant_rules(
    async_session: AsyncSession,
) -> None:
    user = await _owner(async_session)
    pattern = _note(user, "Across planning and reports", level="L2", embedding=ACROSS)
    rules = [
        _note(user, f"Relevant rule {index}", level="L1", embedding=ALONG) for index in range(6)
    ]
    async_session.add_all([pattern, *rules])
    await async_session.flush()

    text, injected = await _context(async_session, user)

    # The pattern is first, though nothing in the message resembles it.
    assert injected[0] == str(pattern.id)
    assert "[pattern |" in text and text.index("Across planning") < text.index("Relevant rule")
    # It takes no place of the relevant rules: the account's count of results stays theirs.
    relevant = [identifier for identifier in injected if identifier != str(pattern.id)]
    assert len(relevant) == settings.journal_context_max_results


async def test_a_pattern_the_journal_does_not_trust_is_not_read(
    async_session: AsyncSession,
) -> None:
    user = await _owner(async_session)
    doubted = _note(user, "Doubted pattern", level="L2", embedding=ACROSS, confidence="low")
    contradicted = _note(
        user, "Contradicted pattern", level="L2", embedding=ACROSS, contradictions=1
    )
    async_session.add_all(
        [doubted, contradicted, _note(user, "A rule", level="L1", embedding=ALONG)]
    )
    await async_session.flush()

    text, injected = await _context(async_session, user)

    assert str(doubted.id) not in injected and str(contradicted.id) not in injected
    assert "[pattern |" not in text


async def test_the_most_trusted_pattern_is_read_first(async_session: AsyncSession) -> None:
    """When the budget or the cap cuts, the pattern the journal trusts most stays."""
    user = await _owner(async_session)
    trusted = _note(
        user, "Across trusted contexts", level="L2", embedding=ACROSS, confidence="high"
    )
    async_session.add(trusted)
    await async_session.flush()
    newer = _note(user, "Across newer contexts", level="L2", embedding=ACROSS)
    async_session.add(newer)
    await async_session.flush()

    _text, injected = await _context(async_session, user)

    assert injected[:2] == [str(trusted.id), str(newer.id)]


async def test_a_reader_that_excludes_patterns_reads_none(async_session: AsyncSession) -> None:
    user = await _owner(async_session)
    pattern = _note(user, "Across planning and reports", level="L2", embedding=ACROSS)
    async_session.add_all([pattern, _note(user, "A rule", level="L1", embedding=ALONG)])
    await async_session.flush()

    _text, injected = await _context(async_session, user, exclude_levels=["L0", "L2", "L3"])

    assert str(pattern.id) not in injected


async def test_a_relevant_pattern_is_read_once(async_session: AsyncSession) -> None:
    user = await _owner(async_session)
    pattern = _note(user, "Across planning and reports", level="L2", embedding=ALONG)
    async_session.add(pattern)
    await async_session.flush()

    text, injected = await _context(async_session, user)

    assert injected == [str(pattern.id)]
    assert text.count("Across planning and reports") == 1


async def test_the_patterns_are_given_the_budget_first(async_session: AsyncSession) -> None:
    """A budget too small for everything keeps what the journal concluded."""
    user = await _owner(async_session)
    pattern = _note(user, "Across planning and reports", level="L2", embedding=ACROSS)
    rule = _note(user, "A relevant rule", level="L1", embedding=ALONG)
    async_session.add_all([pattern, rule])
    await async_session.flush()
    whole, _ = await _context(async_session, user)
    pattern_line = next(line for line in whole.splitlines() if "Across planning" in line)
    rule_line = next(line for line in whole.splitlines() if "A relevant rule" in line)
    # Room for the header and the pattern, not for the rule as well.
    user.journal_context_max_chars = len(whole) - len(rule_line)
    await async_session.flush()

    text, injected = await _context(async_session, user)

    assert pattern_line in text and str(UUID(injected[0])) == str(pattern.id)
    assert str(rule.id) not in injected

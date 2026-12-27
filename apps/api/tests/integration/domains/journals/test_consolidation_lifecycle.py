"""Consolidation lifecycle against PostgreSQL: cooldown stamp, gauges, eligibility.

Covers the ADR-159 review findings that only a real database can pin:

- the cooldown stamp is written on EVERY completed run, including the very
  common one that decides there is nothing to maintain. Skipping it left the
  user permanently eligible and the consolidation LLM re-ran at every scheduler
  tick, forever;
- the portrait-age gauge and the scheduler's eligibility query share ONE
  predicate, so the gauge can never report a staleness the scheduler will not
  act on;
- the effectiveness gauges publish a value for every theme, including the
  absent ones — a theme with no series reads as "no data", a theme at 0 reads
  as "unreachable", and only the second is alertable.

The consolidation LLM is faked: these tests are about persistence and metrics,
not about what the model answers.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.journals import (
    consolidation_lifecycle,
    consolidation_service,
    consolidation_settlement,
    maintenance_actions,
)
from src.domains.journals.models import JournalEntry, JournalTheme
from src.domains.journals.repository import (
    JournalEntryRepository,
    consolidation_eligible_user_conditions,
)
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _offline_consolidation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep provider work offline while exercising the real SQL settlement."""

    def offline_llm(slot: str) -> SimpleNamespace:
        assert slot == "journal_consolidation"
        config = consolidation_service.get_llm_config_for_agent(
            consolidation_service.settings, slot
        )
        return SimpleNamespace(model_name=config.model)

    monkeypatch.setattr(consolidation_service, "get_llm", offline_llm)
    monkeypatch.setattr(consolidation_service.settings, "journals_enabled", True)
    monkeypatch.setattr(
        consolidation_lifecycle, "is_capability_enabled", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        maintenance_actions, "prepare_embeddings", AsyncMock(return_value=(None, None))
    )


@pytest.fixture
def _redirect_db_context(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """Route ``get_db_context()`` to the test session.

    The consolidation service opens its OWN sessions, on purpose: it runs
    detached from any request. That makes it invisible to the per-test
    transaction, so a naive test asserts on a row the service never saw.

    Patch both source spellings and the lifecycle/source modules that bind the
    function at import time. Each sequential phase must see the fixture's rows,
    including source gates before the lease's first commit.
    """
    from src.domains.habits import portrait_source as habits_source
    from src.domains.interests import portrait_source as interests_source
    from src.domains.memories import portrait_source as memories_source
    from src.domains.relations.debrief import portrait_source as debriefs_source
    from src.infrastructure import database
    from src.infrastructure.database import session as database_session

    @asynccontextmanager
    async def _fake_ctx() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(database, "get_db_context", _fake_ctx)
    monkeypatch.setattr(database_session, "get_db_context", _fake_ctx)
    monkeypatch.setattr("src.domains.journals.conversation_sources.get_db_context", _fake_ctx)
    for module in (
        consolidation_lifecycle,
        consolidation_settlement,
        habits_source,
        interests_source,
        memories_source,
        debriefs_source,
    ):
        monkeypatch.setattr(module, "get_db_context", _fake_ctx)


async def _make_user(session: AsyncSession, **overrides: Any) -> User:
    """Insert a consolidation-eligible user, overridable field by field."""
    fields: dict[str, Any] = {
        "email": f"conso-{uuid.uuid4().hex[:8]}@example.com",
        "hashed_password": "x",
        "is_active": True,
        "journals_enabled": True,
        "journal_consolidation_enabled": True,
    }
    fields.update(overrides)
    user = User(**fields)
    session.add(user)
    await session.flush()
    return user


def _fake_llm(
    actions: list[dict[str, Any]] | None = None,
    portrait_claims: list[dict[str, Any]] | None = None,
) -> Any:
    """Build a stand-in for ``invoke_with_instrumentation``.

    The payload is serialised with ``json.dumps`` rather than interpolated:
    the consolidation answer is a JSON object whose braces would otherwise
    fight with any templating, and a test that silently produced invalid JSON
    would assert on the parser's empty fallback instead of on the service.
    """
    payload = json.dumps(
        {
            "actions": actions or [],
            "portrait_claims": portrait_claims,
        }
    )

    async def _call(**kwargs: Any) -> AIMessage:
        return AIMessage(content=payload)

    return _call


async def _make_conversation(session: AsyncSession, user: User) -> Conversation:
    """Insert the person's one conversation."""
    conversation = Conversation(user_id=user.id, title="c")
    session.add(conversation)
    await session.flush()
    return conversation


async def _make_message(
    session: AsyncSession,
    conversation: Conversation,
    *,
    role: str,
    content: str,
    at: datetime,
    hidden: bool = False,
) -> ConversationMessage:
    """Insert one row the way the repository writes it: `user` or `assistant`,
    hidden when it belongs to a run LIA ran alone (ADR-276)."""
    row = ConversationMessage(
        conversation_id=conversation.id, role=role, content=content, created_at=at, hidden=hidden
    )
    session.add(row)
    await session.flush()
    return row


async def _make_entry(session: AsyncSession, user: User, theme: str) -> JournalEntry:
    """Insert one active journal entry with the given theme."""
    entry = JournalEntry(
        user_id=user.id,
        theme=theme,
        title=f"t-{theme}",
        content="c",
        mood="reflective",
        status="active",
        source="conversation",
        char_count=1,
        level="L1",
    )
    session.add(entry)
    await session.flush()
    return entry


class TestPortraitSources:
    """The portrait reads nine records, and says which (2026-09-16 part B, ADR-343)."""

    async def test_the_prompt_carries_the_sections_and_the_portrait_its_provenance(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.journals.portrait_sources import PortraitSourceBundle

        user = await _make_user(
            async_session, journal_last_consolidated_at=None, timezone="Pacific/Auckland"
        )
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        bundle = PortraitSourceBundle(
            sections={
                "memories": (
                    "## LONG-TERM MEMORIES (2 of 2)\n"
                    "- [personal] [NEUTRE] Prefers comparing options before deciding (2026-09-01)"
                    "\n- [personal] [NEUTRE] Asks for concise responses (2026-09-02)"
                ),
                "interests": "",
                "habits": "## LEARNED HABITS\n- Usual activity: weekdays 08:00-10:00",
                "relation_debriefs": "",
            },
            provenance={
                "version": 1,
                "journal_entries": 1,
                "sources": {
                    "memories": {"status": "used", "used": 2, "total": 2},
                    "interests": {"status": "empty", "used": 0, "total": 0},
                    "habits": {"status": "used", "used": 1, "total": 1},
                    "relation_debriefs": {"status": "disabled", "used": 0, "total": 0},
                },
            },
        )

        async def _sections(*args: Any, **kwargs: Any) -> PortraitSourceBundle:
            return bundle

        monkeypatch.setattr(consolidation_service, "build_portrait_source_sections", _sections)
        prompts: list[str] = []
        claims = [
            {
                "facet": "posture",
                "text": (
                    "Je comprends que tu privilégies une décision éclairée par les alternatives. "
                    "Je dois donc rendre les options faciles à comparer dans nos échanges."
                ),
                "supports": [
                    {
                        "source": "memories",
                        "quote": (
                            "- [personal] [NEUTRE] Prefers comparing options before deciding "
                            "(2026-09-01)"
                        ),
                    }
                ],
                "placement": "brief",
            },
            {
                "facet": "context",
                "text": "Ton activité se concentre généralement en début de matinée les jours travaillés.",
                "supports": [
                    {"source": "habits", "quote": "- Usual activity: weekdays 08:00-10:00"}
                ],
                "placement": "full",
            },
        ]
        fake = _fake_llm(portrait_claims=claims)

        async def _capture(**kwargs: Any) -> AIMessage:
            prompts.append(str(kwargs["messages"]))
            return await fake(**kwargs)

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _capture)

        await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        assert len(prompts) == 1  # one generation; no semantic review any more
        assert "## LONG-TERM MEMORIES (2 of 2)" in prompts[0]
        assert "## LEARNED HABITS" in prompts[0]
        # Its present, on the clock that stamps the exchange it reads (ADR-381).
        assert "(Pacific/Auckland)" in prompts[0]
        assert "## INTERESTS" not in prompts[0] and "## RELATIONSHIP DEBRIEFS" not in prompts[0]
        await async_session.refresh(user)
        # Each format is written from its own claims: the `full` one, the `brief` one.
        assert user.journal_portrait_full == claims[1]["text"]
        assert user.journal_portrait_brief == claims[0]["text"]
        assert "[personal]" not in user.journal_portrait_full
        assert "08:00" not in user.journal_portrait_full
        assert user.journal_portrait_sources is not None
        for key, value in bundle.provenance.items():
            assert user.journal_portrait_sources[key] == value
        assert user.journal_portrait_sources["journal_revision"] == user.journal_revision
        assert user.journal_portrait_sources["claims"] == claims
        from src.domains.journals.source_state import portrait_source_state

        assert user.journal_portrait_sources["source_state"] == await portrait_source_state(
            async_session, user
        )

    async def test_no_portrait_keeps_unverifiable_previous_words_stale(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.journals.portrait_sources import PortraitSourceBundle

        previous = {"version": 1, "journal_entries": 3, "sources": {}}
        user = await _make_user(
            async_session,
            journal_last_consolidated_at=None,
            journal_portrait_full="Ancien portrait.",
            journal_portrait_sources=previous,
        )
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)

        async def _sections(*args: Any, **kwargs: Any) -> PortraitSourceBundle:
            return PortraitSourceBundle(
                sections=dict.fromkeys(
                    ("memories", "interests", "habits", "relation_debriefs"), ""
                ),
                provenance={"version": 1, "journal_entries": 1, "sources": {}},
            )

        monkeypatch.setattr(consolidation_service, "build_portrait_source_sections", _sections)
        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())

        await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        await async_session.refresh(user)
        # The unverifiable words STAY (served stale) under their own provenance: it
        # keeps no revision, so they read as stale, and the follow-up is pending.
        from src.domains.journals.lifecycle import portrait_is_current

        assert user.journal_portrait_full == "Ancien portrait."
        assert user.journal_portrait_sources == {**previous, "portrait_pending": True}
        assert await portrait_is_current(async_session, user) is False

    async def test_no_portrait_preserves_already_current_words_and_their_provenance(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.journals.source_state import portrait_source_state

        user = await _make_user(async_session)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        compiled_at = datetime.now(UTC)
        previous = {
            "version": 1,
            "journal_entries": 1,
            "sources": {},
            "journal_revision": user.journal_revision,
            "source_state": await portrait_source_state(async_session, user),
            "portrait_pending": False,
            "claims": [
                {
                    "facet": "interaction",
                    "text": "Une synthèse déjà approuvée.",
                    "supports": [{"source": f"journal:{entry.id}", "quote": entry.content}],
                    "placement": "brief",
                }
            ],
        }
        user.journal_portrait_full = user.journal_portrait_brief = "Une synthèse déjà approuvée."
        user.journal_portrait_compiled_at = compiled_at
        user.journal_portrait_sources = previous
        await async_session.flush()
        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())

        applied = await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        assert applied == 0
        await async_session.refresh(user)
        assert user.journal_portrait_full == "Une synthèse déjà approuvée."
        assert user.journal_portrait_brief == "Une synthèse déjà approuvée."
        assert user.journal_portrait_compiled_at == compiled_at
        assert user.journal_portrait_sources == previous


class TestPortraitFollowUp:
    """Maintenance nominates one paced synthesis pass without self-citation or churn."""

    async def test_actual_mutation_needs_follow_up_then_stable_portrait_consumes_it(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        user = await _make_user(async_session)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        corrected = "WHEN deleting email -> DO verify the selected identifiers before deletion."
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(
                actions=[{"action": "update", "entry_id": str(entry.id), "content": corrected}]
            ),
        )

        arguments = {
            "user_id": user.id,
            "personality_instruction": None,
            "personality_code": None,
            "user_language": "fr",
            "manual": True,
        }
        assert await consolidation_service.consolidate_journals_for_user(**arguments) == 1
        await async_session.refresh(user)
        await async_session.refresh(entry)
        assert entry.content == corrected
        assert user.journal_consolidated_revision == user.journal_revision
        assert user.journal_portrait_sources["portrait_pending"] is True
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is True

        claims = [
            {
                "facet": "interaction",
                "text": (
                    "Pour les suppressions de courriels, je dois vérifier précisément "
                    "la sélection concernée avant de passer à l’action."
                ),
                "supports": [{"source": f"journal:{entry.id}", "quote": corrected}],
                "placement": "full",
            }
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(portrait_claims=claims)
        )
        assert await consolidation_service.consolidate_journals_for_user(**arguments) == 0
        await async_session.refresh(user)
        assert user.journal_portrait_full == claims[0]["text"]
        assert user.journal_portrait_sources["portrait_pending"] is False
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is False

        stable_revision = user.journal_revision
        stable_full, stable_brief = user.journal_portrait_full, user.journal_portrait_brief
        stable_compiled_at = user.journal_portrait_compiled_at
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(
                actions=[{"action": "update", "entry_id": str(entry.id), "title": entry.title}]
            ),
        )
        assert await consolidation_service.consolidate_journals_for_user(**arguments) == 0
        await async_session.refresh(user)
        assert user.journal_revision == stable_revision
        assert user.journal_portrait_full == stable_full
        assert user.journal_portrait_brief == stable_brief
        assert user.journal_portrait_compiled_at == stable_compiled_at
        assert user.journal_portrait_sources["portrait_pending"] is False
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is False

    async def test_omitted_portrait_keeps_actual_maintenance_pending(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        user = await _make_user(async_session)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        arguments = {
            "user_id": user.id,
            "personality_instruction": None,
            "personality_code": None,
            "user_language": "fr",
            "manual": True,
        }
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(
                actions=[{"action": "update", "entry_id": str(entry.id), "content": "New rule."}]
            ),
        )
        assert await consolidation_service.consolidate_journals_for_user(**arguments) == 1
        await async_session.refresh(user)
        assert user.journal_portrait_sources["portrait_pending"] is True

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())
        assert await consolidation_service.consolidate_journals_for_user(**arguments) == 0
        await async_session.refresh(user)
        assert user.journal_consolidated_revision == user.journal_revision
        assert user.journal_portrait_sources["portrait_pending"] is True
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is True

    async def test_old_extractive_policy_is_not_current_and_no_output_cannot_bless_it(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.journals.lifecycle import portrait_is_current
        from src.domains.journals.source_state import portrait_source_state

        user = await _make_user(async_session)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        old_state = await portrait_source_state(async_session, user)
        old_state["_rendering"]["portrait_policy"] = "extractive-before-natural-review"
        user.journal_portrait_full = "[memories] [personal] A copied fact."
        user.journal_portrait_brief = "[learnings] WHEN deleting email -> DO verify identifiers."
        user.journal_portrait_compiled_at = datetime.now(UTC)
        user.journal_consolidated_revision = user.journal_revision
        user.journal_portrait_sources = {
            "version": 1,
            "journal_entries": 1,
            "sources": {},
            "journal_revision": user.journal_revision,
            "source_state": old_state,
            "portrait_pending": False,
        }
        await async_session.flush()
        assert await portrait_is_current(async_session, user) is False
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is True

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())
        assert (
            await consolidation_service.consolidate_journals_for_user(
                user.id,
                personality_instruction=None,
                personality_code=None,
                user_language="fr",
                manual=True,
            )
            == 0
        )
        await async_session.refresh(user)
        # The old-policy words stay under their OLD provenance (a rewritten one would
        # bless them as current), flagged stale by the moved policy, until replaced.
        assert user.journal_portrait_full == "[memories] [personal] A copied fact."
        assert user.journal_portrait_compiled_at is not None
        assert user.journal_portrait_sources["source_state"] == old_state
        assert await portrait_is_current(async_session, user) is False
        assert user.journal_portrait_sources["portrait_pending"] is True
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is True

        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(portrait_claims=[])
        )
        assert (
            await consolidation_service.consolidate_journals_for_user(
                user.id,
                personality_instruction=None,
                personality_code=None,
                user_language="fr",
                manual=True,
            )
            == 0
        )
        await async_session.refresh(user)
        assert user.journal_portrait_sources["portrait_pending"] is False
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is False


class TestExecutionPreferences:
    """Stale caller arguments cannot reopen an opted-out history or old limits."""

    async def test_current_account_preferences_override_stale_caller_arguments(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        user = await _make_user(
            async_session,
            language="en",
            journal_consolidation_with_history=False,
            journal_max_total_chars=4000,
            journal_max_entry_chars=200,
        )
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        history = AsyncMock(side_effect=AssertionError("Opted-out history must not be read"))
        conversation = AsyncMock(wraps=consolidation_service._conversation_section)
        monkeypatch.setattr(consolidation_service, "_load_conversation_history", history)
        monkeypatch.setattr(consolidation_service, "_conversation_section", conversation)
        prompts: list[str] = []
        fake = _fake_llm()

        async def capture(**kwargs: Any) -> AIMessage:
            prompts.append(str(kwargs["messages"]))
            return await fake(**kwargs)

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", capture)
        assert (
            await consolidation_service.consolidate_journals_for_user(
                user.id,
                personality_instruction=None,
                personality_code=None,
                user_language="fr",
                consolidation_with_history=True,
                max_total_chars=5000,
                max_entry_chars=500,
                manual=True,
            )
            == 0
        )
        history.assert_not_awaited()
        conversation.assert_awaited_once()
        assert conversation.await_args.args == (user.id,)
        assert conversation.await_args.kwargs["enabled"] is False
        assert len(prompts) == 1
        assert "Write in English." in prompts[0]
        assert "Write in French." not in prompts[0]
        assert "max 200 chars" in prompts[0] and "max 500 chars" not in prompts[0]
        assert "/ 4000 characters used." in prompts[0]


class TestSourceFreshness:
    """A change in a portrait source makes the account eligible again (part B)."""

    @pytest.fixture(autouse=True)
    def _sources_installed(self) -> None:
        """The boot installs the four probes; a test process must do the same.

        Without them the query falls back to journal-only work — never MORE
        eligible than before part B, which is the safe side — so the probes
        must be present for this class to test anything.
        """
        import src.domains.habits.portrait_source  # noqa: F401
        import src.domains.interests.portrait_source  # noqa: F401
        import src.domains.memories.portrait_source  # noqa: F401
        import src.domains.relations.debrief.portrait_source  # noqa: F401

    async def _eligible(self, session: AsyncSession) -> list[uuid.UUID]:
        from src.domains.journals.repository import build_consolidation_eligible_users_query

        query = build_consolidation_eligible_users_query(
            cooldown_threshold=datetime.now(UTC) + timedelta(seconds=1), min_entries=1
        )
        return [row.id for row in (await session.execute(query)).scalars().all()]

    async def test_a_memory_written_after_the_stamp_reopens_the_account(
        self, async_session: AsyncSession
    ) -> None:
        from src.domains.memories.models import Memory

        stamp = datetime.now(UTC) - timedelta(hours=10)
        user = await _make_user(async_session, journal_last_consolidated_at=stamp)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        # The entry predates the stamp: no work from the journal itself.
        entry.updated_at = stamp - timedelta(hours=1)
        await async_session.flush()
        assert user.id not in await self._eligible(async_session)

        async_session.add(
            Memory(user_id=user.id, content="I moved to Lyon", category="personal", char_count=15)
        )
        await async_session.flush()

        assert user.id in await self._eligible(async_session)

    async def test_an_account_with_no_entry_but_a_fresh_interest_is_eligible(
        self, async_session: AsyncSession
    ) -> None:
        from src.domains.interests.models import UserInterest

        stamp = datetime.now(UTC) - timedelta(hours=10)
        user = await _make_user(async_session, journal_last_consolidated_at=stamp)
        assert user.id not in await self._eligible(async_session)
        async_session.add(
            UserInterest(
                user_id=user.id,
                topic="Rust embarqué",
                category="technology",
                last_mentioned_at=datetime.now(UTC),
            )
        )
        await async_session.flush()

        assert user.id in await self._eligible(async_session)

    async def test_an_account_that_only_talked_is_a_candidate_once_it_lets_its_exchanges_be_read(
        self, async_session: AsyncSession
    ) -> None:
        """No entry, no portrait, no source that moved: what was said is the matter."""
        now = datetime.now(UTC)
        stamp = now - timedelta(hours=10)
        user = await _make_user(async_session, journal_last_consolidated_at=stamp)
        other = await _make_user(async_session, journal_last_consolidated_at=stamp)

        def said(owner: User, words: str, at: datetime) -> ExchangeRecord:
            return ExchangeRecord(
                user_id=owner.id,
                message_id=uuid.uuid4(),
                conversation_id=uuid.uuid4(),
                author=ExchangeAuthor.PERSON,
                words=words,
                written_at=at,
            )

        # What the last consolidation already read, and what another account said since.
        async_session.add_all(
            [
                said(user, "A word said before the stamp", stamp - timedelta(hours=1)),
                said(other, "Another account's word", now),
            ]
        )
        await async_session.flush()
        assert user.id not in await self._eligible(async_session)

        async_session.add(said(user, "A word said since the stamp", now))
        await async_session.flush()
        assert user.id in await self._eligible(async_session)

        # The person does not let the consolidation read their exchanges.
        user.journal_consolidation_with_history = False
        await async_session.flush()
        assert user.id not in await self._eligible(async_session)

        # A history switched off holds nothing an analysis may read.
        user.journal_consolidation_with_history = True
        user.exchange_history_enabled = False
        await async_session.flush()
        assert user.id not in await self._eligible(async_session)

    async def test_a_consolidation_s_own_run_never_retriggers_itself(
        self, async_session: AsyncSession
    ) -> None:
        """The stamp is written after the run; a source untouched since stays quiet."""
        from src.domains.memories.models import Memory

        user = await _make_user(async_session, journal_last_consolidated_at=None)
        async_session.add(
            Memory(user_id=user.id, content="I moved to Lyon", category="personal", char_count=15)
        )
        await async_session.flush()
        assert user.id in await self._eligible(async_session)
        user.journal_last_consolidated_at = datetime.now(UTC) + timedelta(seconds=5)
        await async_session.flush()
        assert user.id not in await self._eligible(async_session)


class TestCooldownStamp:
    """`journal_last_consolidated_at` gates the scheduler — it must always move."""

    async def test_run_with_no_actions_still_consumes_the_cooldown(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        """The regression this whole finding is about.

        A consolidation whose LLM answer contains no maintenance action is the
        NORMAL outcome — the prompt explicitly says so. Before the fix it
        returned before stamping, so the scheduler's cooldown gate never closed
        and the run repeated at every tick.
        """
        user = await _make_user(async_session, journal_last_consolidated_at=None)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())

        applied = await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        assert applied == 0
        await async_session.refresh(user)
        assert user.journal_last_consolidated_at is not None, (
            "a no-action run must still consume the cooldown, otherwise the "
            "scheduler re-runs the consolidation LLM at every tick forever"
        )

    async def test_stamped_user_is_no_longer_eligible_within_the_cooldown(
        self, async_session: AsyncSession
    ) -> None:
        """The stamp actually closes the scheduler's gate.

        Pins the link between the column and the eligibility predicate: a test
        that only asserted "the column moved" would pass even if the scheduler
        read a different one.
        """
        cooldown_threshold = datetime.now(UTC) - timedelta(hours=6)
        fresh = await _make_user(async_session, journal_last_consolidated_at=datetime.now(UTC))
        stale = await _make_user(
            async_session, journal_last_consolidated_at=datetime.now(UTC) - timedelta(hours=12)
        )
        await async_session.flush()

        eligible = (
            (
                await async_session.execute(
                    select(User.id).where(
                        and_(
                            *consolidation_eligible_user_conditions(),
                            (
                                User.journal_last_consolidated_at.is_(None)
                                | (User.journal_last_consolidated_at < cooldown_threshold)
                            ),
                        )
                    )
                )
            )
            .scalars()
            .all()
        )

        assert stale.id in eligible
        assert fresh.id not in eligible


class TestTheConsolidationIsOneActOfLia:
    """One run, one row in the decision register (ADR-263 amendment 2026-09-27).

    Measured on dev over twelve days: 84 consolidations billed their model call
    under a run of their own and every embedding it wrote under yet another —
    82 ``embed_*`` runs — and not one of them reached the decision register.
    """

    async def test_it_is_filed_once_as_lias_own_initiative_under_its_run(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.agents.effects.models import AgentDecision, DecisionOutcome, EffectSource

        user = await _make_user(async_session, journal_last_consolidated_at=None)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        billed: list[str | None] = []
        embedded: list[str | None] = []

        async def persist(**kwargs: Any) -> None:
            billed.append(kwargs.get("parent_run_id"))

        def embedding_context(**kwargs: Any) -> None:
            embedded.append(kwargs.get("run_id"))

        monkeypatch.setattr(consolidation_service, "_persist_journal_tokens", persist)
        monkeypatch.setattr(
            "src.infrastructure.llm.embedding_context.set_embedding_context", embedding_context
        )
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[{"action": "delete", "entry_id": str(entry.id)}]),
        )

        await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        decision = (
            await async_session.execute(
                select(AgentDecision).where(AgentDecision.user_id == user.id)
            )
        ).scalar_one()
        assert decision.route == "journal_consolidation"
        assert decision.source is EffectSource.PROACTIVE
        assert decision.outcome is DecisionOutcome.ANSWERED
        assert decision.execution_mode == "direct"
        assert billed == [decision.run_id], "the model call billed apart from the act"
        assert embedded == [decision.run_id], "the embeddings billed apart from the act"

    async def test_a_consolidation_that_broke_after_its_model_call_is_filed_failed(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        from src.domains.agents.effects.models import AgentDecision, DecisionOutcome

        user = await _make_user(async_session, journal_last_consolidated_at=None)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        billed: list[str | None] = []

        async def persist(**kwargs: Any) -> None:
            billed.append(kwargs.get("parent_run_id"))
            raise RuntimeError("the ledger went away")

        monkeypatch.setattr(consolidation_service, "_persist_journal_tokens", persist)
        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fake_llm())

        applied = await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        assert applied == 0
        decision = (
            await async_session.execute(
                select(AgentDecision).where(AgentDecision.user_id == user.id)
            )
        ).scalar_one()
        assert decision.outcome is DecisionOutcome.FAILED
        assert decision.route == "journal_consolidation"
        assert billed == [decision.run_id], "failed billing still belongs to the recorded act"

    async def test_a_model_call_that_never_answered_files_nothing(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        """No answer, no known spend: no turn (the register's own rule)."""
        from src.domains.agents.effects.models import AgentDecision

        user = await _make_user(async_session, journal_last_consolidated_at=None)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)

        async def refuse(**_kwargs: Any) -> AIMessage:
            raise RuntimeError("provider down")

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", refuse)

        await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        rows = (
            await async_session.execute(
                select(AgentDecision).where(AgentDecision.user_id == user.id)
            )
        ).all()
        assert rows == []


class TestConsolidationDeletesCounter:
    """The pruning counter must actually count — it feeds a live Grafana panel."""

    async def test_applied_deletes_increment_the_counter(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        """A delete applied by the consolidation shows up in the metric.

        ``journal_consolidation_deletes_total`` replaced a counter that was
        declared, dashboarded and never incremented — its panel had read
        "No data" since it shipped. Wiring it without an oracle would have
        reproduced exactly that defect, one name later.
        """
        from src.infrastructure.observability.metrics_journals import (
            journal_consolidation_deletes_total,
        )

        user = await _make_user(async_session)
        doomed = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        keeper = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        entry_id = str(doomed.id)

        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[{"action": "delete", "entry_id": entry_id}]),
        )

        before = journal_consolidation_deletes_total._value.get()
        applied = await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )
        after = journal_consolidation_deletes_total._value.get()

        assert applied == 1
        assert after - before == 1.0, (
            "the consolidation deleted an entry but the counter did not move — "
            "the Grafana panel would read 'No data' exactly like its predecessor"
        )

        remaining = (
            (
                await async_session.execute(
                    select(JournalEntry.id).where(JournalEntry.user_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        assert remaining == [keeper.id]

    async def test_a_run_without_deletes_leaves_the_counter_alone(
        self,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
        _redirect_db_context: None,
    ) -> None:
        """Only real deletions count — otherwise the pruning signal is noise."""
        from src.infrastructure.observability.metrics_journals import (
            journal_consolidation_deletes_total,
        )

        user = await _make_user(async_session)
        entry = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        entry_id = str(entry.id)

        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[{"action": "update", "entry_id": entry_id, "title": "reworded"}]),
        )

        before = journal_consolidation_deletes_total._value.get()
        applied = await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="fr",
        )

        assert applied == 1
        assert journal_consolidation_deletes_total._value.get() == before


class TestEligibilityPredicate:
    """One predicate, shared by the scheduler and the portrait-age gauge."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("journals_enabled", False),
            ("journal_consolidation_enabled", False),
            ("is_active", False),
        ],
    )
    async def test_opted_out_user_is_excluded(
        self, async_session: AsyncSession, field: str, value: bool
    ) -> None:
        """A user who cannot be consolidated is not eligible."""
        user = await _make_user(async_session, **{field: value})
        await async_session.flush()

        eligible = (
            (
                await async_session.execute(
                    select(User.id).where(and_(*consolidation_eligible_user_conditions()))
                )
            )
            .scalars()
            .all()
        )
        assert user.id not in eligible

    async def test_soft_deleted_user_is_excluded(self, async_session: AsyncSession) -> None:
        """A soft-deleted user keeps their rows but must never be processed."""
        user = await _make_user(async_session, deleted_at=datetime.now(UTC))
        await async_session.flush()

        eligible = (
            (
                await async_session.execute(
                    select(User.id).where(and_(*consolidation_eligible_user_conditions()))
                )
            )
            .scalars()
            .all()
        )
        assert user.id not in eligible


class TestPortraitAgeGauge:
    """The staleness gauge must only measure what the scheduler still owns."""

    async def test_ignores_users_without_a_compiled_portrait(
        self, async_session: AsyncSession
    ) -> None:
        """Never compiled is not stale — it is a different, separate signal."""
        await _make_user(async_session, journal_portrait_compiled_at=None)
        await async_session.flush()

        age = await JournalEntryRepository(async_session).compute_max_portrait_age_hours()
        assert age == 0.0

    async def test_reports_the_oldest_eligible_portrait(self, async_session: AsyncSession) -> None:
        """The gauge is a max over eligible users."""
        await _make_user(
            async_session,
            journal_portrait_compiled_at=datetime.now(UTC) - timedelta(hours=3),
        )
        await _make_user(
            async_session,
            journal_portrait_compiled_at=datetime.now(UTC) - timedelta(hours=30),
        )
        await async_session.flush()

        age = await JournalEntryRepository(async_session).compute_max_portrait_age_hours()
        assert 29.0 < age < 31.0

    async def test_ignores_an_ineligible_user_however_stale(
        self, async_session: AsyncSession
    ) -> None:
        """A user the scheduler will never pick up must not pin the gauge.

        Without this filter a single soft-deleted account froze the gauge at an
        ever-growing value, so the staleness alert could never clear and became
        unactionable — the exact opposite of the gauge's purpose.
        """
        await _make_user(
            async_session,
            journal_portrait_compiled_at=datetime.now(UTC) - timedelta(hours=2),
        )
        await _make_user(
            async_session,
            deleted_at=datetime.now(UTC),
            journal_portrait_compiled_at=datetime.now(UTC) - timedelta(days=400),
        )
        await async_session.flush()

        age = await JournalEntryRepository(async_session).compute_max_portrait_age_hours()
        assert age < 24.0, "a soft-deleted user must not pin the staleness gauge"


class TestThemeDistribution:
    """The gauge that would have caught the ADR-159 defect on day one."""

    async def test_counts_active_entries_per_theme(self, async_session: AsyncSession) -> None:
        """Themes present in the corpus are counted."""
        user = await _make_user(async_session)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        await _make_entry(async_session, user, JournalTheme.SELF_REFLECTION.value)
        await async_session.flush()

        counts = await JournalEntryRepository(async_session).count_by_theme_global()
        assert counts[JournalTheme.LEARNINGS.value] >= 2
        assert counts[JournalTheme.SELF_REFLECTION.value] >= 1

    async def test_archived_entries_are_excluded(self, async_session: AsyncSession) -> None:
        """Only ACTIVE entries shape the corpus."""
        user = await _make_user(async_session)
        entry = await _make_entry(async_session, user, JournalTheme.IDEAS_ANALYSES.value)
        entry.status = "archived"
        await async_session.flush()

        counts = await JournalEntryRepository(async_session).count_by_theme_global()
        assert counts.get(JournalTheme.IDEAS_ANALYSES.value, 0) == 0


class TestTheConversationReadsSpeakTheRepositorysVocabulary:
    """Both enrichment reads filtered `human`/`ai` while the repository writes
    `user`/`assistant` — dead since v1.7.0, invisible to unit tests that stub
    the session — read the UTC hour as the person's, and read a run's hidden
    rows as the person's words. Proven on PostgreSQL."""

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_the_history_is_what_the_person_and_lia_said(
        self, async_session: AsyncSession
    ) -> None:
        """The block is read from the exchange history: who said it, in the order it
        was said. A run's hidden brief never entered that history (ADR-416)."""
        user = await _make_user(async_session)
        conversation = await _make_conversation(async_session, user)
        now = datetime.now(UTC)
        for author, words, minutes in (
            (ExchangeAuthor.PERSON, "Bonjour", 3),
            (ExchangeAuthor.LIA, "Salut", 2),
        ):
            async_session.add(
                ExchangeRecord(
                    user_id=user.id,
                    message_id=uuid.uuid4(),
                    conversation_id=conversation.id,
                    author=author,
                    words=words,
                    written_at=now - timedelta(minutes=minutes),
                )
            )
        await async_session.flush()

        block = await consolidation_service._load_conversation_history(
            user.id, zone=ZoneInfo("UTC"), max_days=7, max_exchanges=10, budget_tokens=10_000
        )
        history = block.text

        assert "the 2 most recent of 2 exchanges" in history
        assert str(conversation.id) in history
        assert "PERSON [x1]: Bonjour" in history and "LIA: Salut" in history
        assert history.index("PERSON [x1]: Bonjour") < history.index("LIA: Salut")

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_usage_patterns_count_the_persons_messages_in_their_own_hours(
        self, async_session: AsyncSession
    ) -> None:
        """Kiritimati is UTC+14: 20:30 UTC is 10:30 the next morning there. Read
        as the UTC hour, the same message was an « evening » one."""
        user = await _make_user(async_session, timezone="Pacific/Kiritimati")
        conversation = await _make_conversation(async_session, user)
        at = (datetime.now(UTC) - timedelta(days=1)).replace(
            hour=20, minute=30, second=0, microsecond=0
        )
        await _make_message(async_session, conversation, role="user", content="q", at=at)
        # Not the person speaking, and not the person either: a run's brief.
        await _make_message(async_session, conversation, role="assistant", content="a", at=at)
        await _make_message(
            async_session, conversation, role="user", content="run", at=at, hidden=True
        )

        section = await consolidation_service._build_usage_patterns_section(user.id)

        assert "User messages: 1." in section
        assert "morning 1" in section
        assert "evening" not in section


class TestWhatThePersonSaidAgainIsEvidence:
    """A recurrence the consolidation reads in the history confirms a rule (J7).

    The references are the block's own (``x1`` is the person's first line it shows);
    code bounds what may be cited, the model only says which line restates which rule.
    """

    @staticmethod
    async def _rule(session: AsyncSession, user: User, *, written_hours_ago: float) -> JournalEntry:
        entry = JournalEntry(
            user_id=user.id,
            theme=JournalTheme.USER_OBSERVATIONS.value,
            title="Figures first",
            content="WHEN recommending -> DO give the figures first BECAUSE asked for them.",
            mood="reflective",
            status="active",
            source="conversation",
            char_count=70,
            level="L1",
            confidence="medium",
            created_at=datetime.now(UTC) - timedelta(hours=written_hours_ago),
        )
        session.add(entry)
        await session.flush()
        return entry

    @staticmethod
    def _said(
        user: User,
        words: str,
        *,
        hours_ago: float,
        author: ExchangeAuthor = ExchangeAuthor.PERSON,
    ) -> ExchangeRecord:
        return ExchangeRecord(
            user_id=user.id,
            message_id=uuid.uuid4(),
            conversation_id=user.id,
            author=author,
            words=words,
            written_at=datetime.now(UTC) - timedelta(hours=hours_ago),
        )

    @staticmethod
    async def _consolidate(user: User) -> int:
        return await consolidation_service.consolidate_journals_for_user(
            user_id=user.id,
            personality_instruction=None,
            personality_code=None,
            user_language="en",
            manual=True,
        )

    @staticmethod
    async def _events(session: AsyncSession, entry: JournalEntry) -> list[tuple[str, str]]:
        from src.domains.journals.evidence_models import JournalEvidenceEvent

        rows = (
            await session.execute(
                select(JournalEvidenceEvent.event_key, JournalEvidenceEvent.outcome).where(
                    JournalEvidenceEvent.journal_entry_id == entry.id
                )
            )
        ).all()
        return sorted((key, outcome) for key, outcome in rows)

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_two_exchanges_that_restate_a_rule_carry_it_to_high(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        first = self._said(user, "Numbers first, please.", hours_ago=5)
        answer = self._said(user, "Here they are.", hours_ago=4.9, author=ExchangeAuthor.LIA)
        second = self._said(user, "Again: the figures, then the reasons.", hours_ago=2)
        async_session.add_all([first, answer, second])
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "confidence": "high",
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1", "x2"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "high")
        assert await self._events(async_session, rule) == sorted(
            [(f"exchange:{first.id}", "evidence"), (f"exchange:{second.id}", "evidence")]
        )

        # Cited again by a later pass, the same exchanges count for nothing more. The row
        # is read again first: one session serves every phase here, and the lease the
        # first pass released would otherwise read as held — the second pass then never
        # ran, and this half of the test proved nothing (found 2026-12-22).
        await async_session.refresh(user)
        await self._consolidate(user)
        await async_session.refresh(rule)
        await async_session.refresh(user)
        assert user.journal_last_attempt_status == "no_op"
        assert rule.evidence_count == 2

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_one_exchange_said_again_is_a_change_of_the_rule(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One recorded recurrence is an applied action: not yet « high », but owed a pass."""
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add(self._said(user, "Numbers first, please.", hours_ago=1))
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        await async_session.refresh(user)
        assert (rule.evidence_count, rule.confidence) == (1, "medium")
        assert user.journal_portrait_sources["portrait_pending"] is True

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_contradiction_said_again_lowers_the_rule(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        opposite = self._said(user, "Skip the numbers, just tell me.", hours_ago=1)
        async_session.add(opposite)
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "contradiction",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        await self._consolidate(user)

        await async_session.refresh(rule)
        assert (rule.contradiction_count, rule.confidence) == (1, "low")
        assert await self._events(async_session, rule) == [
            (f"exchange:{opposite.id}", "contradiction")
        ]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_rule_is_never_confirmed_by_what_was_said_before_it(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The exchange a rule was written from cannot also prove it."""
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=1)
        async_session.add(self._said(user, "Numbers first, please.", hours_ago=2))
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        await self._consolidate(user)

        await async_session.refresh(rule)
        assert rule.evidence_count == 0
        assert await self._events(async_session, rule) == []

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_rule_a_pass_reclassifies_keeps_the_exchanges_that_proved_it(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-22: the reclassification the prompt asks for took a rule's
        two confirmations away, in four runs of eight, and « high » fell back to « medium ».

        The same words say the same thing under another theme: the proof is theirs.
        """
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add_all(
            [
                self._said(user, "Numbers first, please.", hours_ago=5),
                self._said(user, "Again: the figures, then the reasons.", hours_ago=2),
            ]
        )
        await async_session.flush()
        said_again = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1", "x2"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[said_again])
        )
        assert await self._consolidate(user) == 1
        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "high")
        proved_at = rule.revision

        moved = {
            "action": "update",
            "entry_id": str(rule.id),
            "theme": JournalTheme.SELF_REFLECTION.value,
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[moved])
        )
        await async_session.refresh(user)
        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        assert (rule.theme, rule.revision) == (JournalTheme.SELF_REFLECTION.value, proved_at)
        assert (rule.evidence_count, rule.confidence) == (2, "high")
        assert len(await self._events(async_session, rule)) == 2

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_later_line_cited_beside_the_lines_a_rule_came_from_is_recorded(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-22: the refusal of the earlier lines lost the later one too.

        A pass confirmed a note by citing its new line beside the lines the note was
        written from. The earlier lines prove nothing and are left out; the later one is
        a recurrence, and it is recorded.
        """
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=3)
        origin = self._said(user, "Numbers first, please.", hours_ago=5)
        later = self._said(user, "Again: the figures, then the reasons.", hours_ago=1)
        async_session.add_all([origin, later])
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1", "x2"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        assert rule.evidence_count == 1
        assert await self._events(async_session, rule) == [(f"exchange:{later.id}", "evidence")]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_line_the_block_did_not_show_drops_the_action_alone(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add(self._said(user, "Numbers first, please.", hours_ago=1))
        await async_session.flush()
        actions = [
            {
                "action": "update",
                "entry_id": str(rule.id),
                "recurrence_outcome": "evidence",
                "recurrence_refs": ["x1", "x9"],
            },
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        await async_session.refresh(other)
        assert rule.evidence_count == 0 and other.title == "A clearer title"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_without_the_history_there_is_nothing_to_cite(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session, journal_consolidation_with_history=False)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add(self._said(user, "Numbers first, please.", hours_ago=1))
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        await self._consolidate(user)

        await async_session.refresh(rule)
        assert rule.evidence_count == 0

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_two_exchanges_carry_a_rule_to_high_without_anyone_asking(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Counted in production on 2026-12-22: six rules at two confirmations, none high.

        « High » was granted to a model that thought of asking for it. The confirmation
        itself now carries the confidence its certified evidence holds.
        """
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add_all(
            [
                self._said(user, "Numbers first, please.", hours_ago=5),
                self._said(user, "Again: the figures, then the reasons.", hours_ago=2),
            ]
        )
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1", "x2"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "high")

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_confirmation_of_a_later_pass_completes_the_first(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add(self._said(user, "Numbers first, please.", hours_ago=5))
        await async_session.flush()

        def cite(ref: str) -> dict[str, Any]:
            return {
                "action": "update",
                "entry_id": str(rule.id),
                "recurrence_outcome": "evidence",
                "recurrence_refs": [ref],
            }

        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cite("x1")])
        )
        await self._consolidate(user)
        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (1, "medium")

        async_session.add(self._said(user, "The figure first, as always.", hours_ago=0.01))
        await async_session.flush()
        # One session serves every phase here: the lease the first pass released is read
        # again from the row, as a pass of its own reads it in production.
        await async_session.refresh(user)
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cite("x2")])
        )
        assert await self._consolidate(user) == 1

        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "high")

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_rule_left_at_medium_is_raised_when_its_evidence_is_cited_again(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The rules production holds: two recorded confirmations, still « medium ».

        Citing an exchange already recorded counts for nothing more, and it is enough for
        the rule to take the confidence its evidence has carried all along.
        """
        from src.domains.journals.evidence_models import JournalEvidenceEvent

        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        first = self._said(user, "Numbers first, please.", hours_ago=5)
        second = self._said(user, "Again: the figures, then the reasons.", hours_ago=2)
        async_session.add_all([first, second])
        await async_session.flush()
        async_session.add_all(
            [
                JournalEvidenceEvent(
                    user_id=user.id,
                    journal_entry_id=rule.id,
                    rule_revision=rule.revision,
                    event_key=f"exchange:{said.id}",
                    outcome="evidence",
                )
                for said in (first, second)
            ]
        )
        rule.evidence_count = 2
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        await self._consolidate(user)

        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "high")

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_lower_confidence_the_action_names_is_kept(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Doubting a rule stays the consolidation's right, whatever was said again."""
        user = await _make_user(async_session)
        rule = await self._rule(async_session, user, written_hours_ago=48)
        async_session.add_all(
            [
                self._said(user, "Numbers first, please.", hours_ago=5),
                self._said(user, "Again: the figures, then the reasons.", hours_ago=2),
            ]
        )
        await async_session.flush()
        cited = {
            "action": "update",
            "entry_id": str(rule.id),
            "confidence": "low",
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1", "x2"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[cited])
        )

        await self._consolidate(user)

        await async_session.refresh(rule)
        assert (rule.evidence_count, rule.confidence) == (2, "low")


class TestTheColdReviewNotesWhatWasSaid:
    """The consolidation writes what the turns left unwritten, as cited observations.

    ADR-079 amendment 2026-12-22. The references are the block's own; a line is new when
    it was said since the account's last consolidation, and a note needs one new line.
    """

    # The person's lines and the manual pass are those of the recurrence tests above.
    _said = staticmethod(TestWhatThePersonSaidAgainIsEvidence._said)
    _consolidate = staticmethod(TestWhatThePersonSaidAgainIsEvidence._consolidate)

    @staticmethod
    def _note(*refs: str, title: str = "Tables for comparisons", **fields: Any) -> dict[str, Any]:
        return {
            "action": "create",
            "theme": JournalTheme.USER_OBSERVATIONS.value,
            "title": title,
            "content": "Observed: asked again for the comparison as a table (two discussions).",
            "level": "L0",
            "observed_in": list(refs),
            **fields,
        }

    @staticmethod
    async def _notes(session: AsyncSession, user: User) -> list[tuple[str, str, str]]:
        rows = (
            await session.execute(
                select(JournalEntry.title, JournalEntry.level, JournalEntry.source)
                .where(JournalEntry.user_id == user.id, JournalEntry.source == "consolidation")
                .order_by(JournalEntry.title)
            )
        ).all()
        return [(title, level, source) for title, level, source in rows]

    @staticmethod
    def _recording_llm(actions: list[dict[str, Any]], prompts: list[str]) -> Any:
        payload = json.dumps({"actions": actions, "portrait_claims": None})

        async def _call(**kwargs: Any) -> AIMessage:
            prompts.append(str(kwargs["messages"]))
            return AIMessage(content=payload)

        return _call

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_finding_is_written_as_an_observation_whatever_level_it_asked(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-22: left alone, the consolidation wrote directives."""
        user = await _make_user(async_session)
        async_session.add_all(
            [
                self._said(user, "Put that in a table.", hours_ago=30),
                self._said(user, "Here it is.", hours_ago=29.9, author=ExchangeAuthor.LIA),
                self._said(user, "A table again, please.", hours_ago=3),
            ]
        )
        await async_session.flush()
        asked_as_a_directive = self._note(
            "x1", "x2", level="L1", content="WHEN comparing -> DO draw a table BECAUSE asked twice."
        )
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[asked_as_a_directive]),
        )

        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == [
            ("Tables for comparisons", "L0", "consolidation")
        ]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_an_answer_wrapped_in_a_markdown_fence_is_applied_like_any_other(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-22: one model of three wrapped its answer in a fence in four
        passes of twenty-two, and the service refused the whole paid pass each time."""
        user = await _make_user(async_session)
        async_session.add(self._said(user, "A table again, please.", hours_ago=3))
        await async_session.flush()
        payload = json.dumps({"actions": [self._note("x1")], "portrait_claims": None}, indent=2)

        async def _fenced(**kwargs: Any) -> AIMessage:
            return AIMessage(content=f"```json\n{payload}\n```")

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _fenced)

        assert await self._consolidate(user) == 1

        await async_session.refresh(user)
        assert user.journal_last_attempt_status == "success"
        assert await self._notes(async_session, user) == [
            ("Tables for comparisons", "L0", "consolidation")
        ]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_rule_written_from_nowhere_is_dropped_and_the_rest_applied(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add(self._said(user, "Put that in a table.", hours_ago=3))
        await async_session.flush()
        actions = [
            {
                "action": "create",
                "theme": JournalTheme.USER_OBSERVATIONS.value,
                "title": "Tables",
                "content": "WHEN comparing -> DO draw a table BECAUSE asked.",
                "level": "L1",
            },
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(other)
        assert other.title == "A clearer title"
        assert await self._notes(async_session, user) == []

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_the_same_week_read_again_is_not_noted_again(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A line grounds a note in ONE pass: the next reads it as already reviewed."""
        user = await _make_user(async_session)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add_all(
            [
                self._said(user, "Put that in a table.", hours_ago=30),
                self._said(user, "A table again, please.", hours_ago=3),
            ]
        )
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1", "x2")]),
        )
        assert await self._consolidate(user) == 1

        # The same answer again: the same lines, none of them said since the first pass.
        await async_session.refresh(user)
        again = [
            self._note("x1", "x2", title="Tables, noted twice"),
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=again)
        )
        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == [
            ("Tables for comparisons", "L0", "consolidation")
        ]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_line_said_since_makes_the_older_ones_citable_beside_it(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A pattern is noted with the line that shows it again, and rests on them all."""
        user = await _make_user(
            async_session, journal_last_consolidated_at=datetime.now(UTC) - timedelta(hours=10)
        )
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add_all(
            [
                self._said(user, "Send it by mail, I read on the train.", hours_ago=40),
                self._said(user, "By mail for the train, as before.", hours_ago=20),
            ]
        )
        await async_session.flush()
        keep_valid = {"action": "update", "entry_id": str(other.id), "title": "A clearer title"}
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1", "x2", title="Reads on the train"), keep_valid]),
        )
        assert await self._consolidate(user) == 1
        assert await self._notes(async_session, user) == []

        # Said just after the instant the first pass read at: new to the second.
        await async_session.refresh(user)
        again = self._said(user, "The usual copy by mail.", hours_ago=0)
        again.written_at = user.journal_last_consolidated_at + timedelta(milliseconds=1)
        async_session.add(again)
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1", "x2", "x3", title="Reads on the train")]),
        )
        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == [
            ("Reads on the train", "L0", "consolidation")
        ]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_what_lia_said_grounds_nothing(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """LIA's line carries no reference: its claim about the person cannot be cited."""
        user = await _make_user(
            async_session, journal_last_consolidated_at=datetime.now(UTC) - timedelta(hours=10)
        )
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add_all(
            [
                self._said(user, "Explain the two schemes.", hours_ago=20),
                self._said(
                    user,
                    "As you always want every detail, here is the full version.",
                    hours_ago=3,
                    author=ExchangeAuthor.LIA,
                ),
            ]
        )
        await async_session.flush()
        prompts: list[str] = []
        actions = [
            self._note("x1", title="Wants every detail"),
            self._note("x2", title="Wants every detail, again"),
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            self._recording_llm(actions, prompts),
        )

        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == []
        [prompt] = prompts
        # Nothing the PERSON said is new: the block marks no line, the prompt has no step.
        assert "LIA: As you always want every detail" in prompt
        assert "(new)" not in prompt and "STEP 4b" not in prompt

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_the_step_is_in_the_prompt_when_the_person_said_something_since(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(
            async_session, journal_last_consolidated_at=datetime.now(UTC) - timedelta(hours=10)
        )
        async_session.add_all(
            [
                self._said(user, "Put that in a table.", hours_ago=30),
                self._said(user, "A table again, please.", hours_ago=3),
            ]
        )
        await async_session.flush()
        prompts: list[str] = []
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            self._recording_llm([self._note("x1", "x2")], prompts),
        )

        assert await self._consolidate(user) == 1

        [prompt] = prompts
        assert "PERSON [x1]: Put that in a table." in prompt
        assert "PERSON [x2] (new): A table again, please." in prompt
        limit = consolidation_service.settings.journal_consolidation_observations_max
        step = " ".join(prompt.split("### STEP 4b", 1)[1].split("### STEP 5", 1)[0].split())
        assert f"At most {limit} notes in this pass" in step

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_pass_writes_no_more_notes_than_the_setting(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            consolidation_service.settings, "journal_consolidation_observations_max", 1
        )
        user = await _make_user(async_session)
        async_session.add_all(
            [
                self._said(user, "Put that in a table.", hours_ago=5),
                self._said(user, "I am away until Friday.", hours_ago=3),
            ]
        )
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1", title="First"), self._note("x2", title="Second")]),
        )

        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == [("First", "L0", "consolidation")]

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_switched_off_the_pass_notes_nothing_and_is_asked_nothing(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            consolidation_service.settings, "journal_consolidation_observations_max", 0
        )
        user = await _make_user(async_session)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add(self._said(user, "Put that in a table.", hours_ago=3))
        await async_session.flush()
        prompts: list[str] = []
        actions = [
            self._note("x1"),
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            self._recording_llm(actions, prompts),
        )

        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == []
        [prompt] = prompts
        assert "PERSON [x1]: Put that in a table." in prompt
        assert "(new)" not in prompt and "STEP 4b" not in prompt and "observed_in" not in prompt

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_without_the_history_nothing_can_be_noted(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session, journal_consolidation_with_history=False)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add(self._said(user, "Put that in a table.", hours_ago=3))
        await async_session.flush()
        actions = [
            self._note("x1"),
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
        )

        assert await self._consolidate(user) == 1

        assert await self._notes(async_session, user) == []

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_line_said_after_the_pass_started_is_left_to_the_next_pass(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The pass settles « read up to » at its own instant: the block ends there."""
        user = await _make_user(async_session)
        async_session.add_all(
            [
                self._said(user, "Put that in a table.", hours_ago=3),
                self._said(user, "Said while the pass runs.", hours_ago=-1),
            ]
        )
        await async_session.flush()
        prompts: list[str] = []
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            self._recording_llm([self._note("x1")], prompts),
        )

        assert await self._consolidate(user) == 1

        [prompt] = prompts
        assert "Put that in a table." in prompt and "Said while the pass runs." not in prompt
        await async_session.refresh(user)
        later = (
            await async_session.execute(
                select(ExchangeRecord.written_at).where(
                    ExchangeRecord.user_id == user.id,
                    ExchangeRecord.written_at > user.journal_last_consolidated_at,
                )
            )
        ).all()
        assert len(later) == 1  # still new to the next pass

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_note_alone_leaves_a_portrait_this_pass_compiled_settled(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An observation is no support of a portrait: it owes it no second paid pass."""
        user = await _make_user(async_session)
        async_session.add(self._said(user, "Put that in a table.", hours_ago=3))
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1")], portrait_claims=[]),
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(user)
        assert user.journal_last_attempt_status == "success"
        assert user.journal_portrait_sources["portrait_pending"] is False
        assert user.journal_portrait_sources["journal_revision"] == user.journal_revision
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is False

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_note_beside_another_change_still_owes_the_portrait_a_pass(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        async_session.add(self._said(user, "Put that in a table.", hours_ago=3))
        await async_session.flush()
        actions = [
            self._note("x1"),
            {"action": "update", "entry_id": str(other.id), "content": "A rewritten rule."},
        ]
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=actions, portrait_claims=[]),
        )

        assert await self._consolidate(user) == 2

        await async_session.refresh(user)
        assert user.journal_portrait_sources["portrait_pending"] is True

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_note_with_no_portrait_compiled_keeps_the_rule_of_any_change(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The journal moved and nothing was compiled: the words read stale until a pass.

        The portrait is CURRENT before the note (a first pass compiled it and owes
        nothing): only the note, written by a pass that compiled nothing, can owe it one.
        """
        user = await _make_user(async_session)
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(portrait_claims=[])
        )
        await self._consolidate(user)
        await async_session.refresh(user)
        assert user.journal_portrait_sources["portrait_pending"] is False
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is False

        said = self._said(user, "Put that in a table.", hours_ago=0)
        said.written_at = user.journal_last_consolidated_at + timedelta(milliseconds=1)
        async_session.add(said)
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._note("x1")]),
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(user)
        assert user.journal_portrait_sources["portrait_pending"] is True
        assert await consolidation_lifecycle.consolidation_needed(async_session, user) is True


class TestAnObservationIsPromotedOnRecordedEvidence:
    """The consolidation promotes an observation only as far as its evidence carries it.

    ADR-079 amendment 2026-12-22 (b). Measured that day with the real consolidation: one
    pass after writing three notes it promoted two of them to directives, one with no
    new line of the person. The bar reads the certified confirmations of the
    observation's CURRENT words, on PostgreSQL, through the real service.
    """

    _DIRECTIVE = "WHEN comparing options -> DO draw a table BECAUSE the person asked again."
    _OBSERVED = "Observed: asked for the comparison as a table (two discussions)."

    _said = staticmethod(TestWhatThePersonSaidAgainIsEvidence._said)
    _consolidate = staticmethod(TestWhatThePersonSaidAgainIsEvidence._consolidate)

    @classmethod
    async def _note(
        cls, session: AsyncSession, user: User, *, source: str = "consolidation"
    ) -> JournalEntry:
        entry = JournalEntry(
            user_id=user.id,
            theme=JournalTheme.USER_OBSERVATIONS.value,
            title="Tables for comparisons",
            content=cls._OBSERVED,
            mood="reflective",
            status="active",
            source=source,
            char_count=len(cls._OBSERVED),
            level="L0",
            confidence="medium",
            created_at=datetime.now(UTC) - timedelta(hours=48),
        )
        session.add(entry)
        await session.flush()
        return entry

    @classmethod
    def _promotion(cls, note: JournalEntry) -> dict[str, Any]:
        return {
            "action": "update",
            "entry_id": str(note.id),
            "level": "L1",
            "title": "Tables when comparing",
            "content": cls._DIRECTIVE,
        }

    @staticmethod
    def _confirmation(note: JournalEntry, key: str, *, revision: int | None = None) -> Any:
        from src.domains.journals.evidence_models import JournalEvidenceEvent

        return JournalEvidenceEvent(
            user_id=note.user_id,
            journal_entry_id=note.id,
            rule_revision=note.revision if revision is None else revision,
            event_key=key,
            outcome="evidence",
        )

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_an_observation_nobody_confirmed_stays_one_and_the_rest_applies(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        actions = [
            self._promotion(note),
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(note)
        await async_session.refresh(other)
        assert (note.level, note.content, note.title) == (
            "L0",
            self._OBSERVED,
            "Tables for comparisons",
        )
        assert other.title == "A clearer title"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_directive_words_written_without_the_level_leave_the_observation_whole(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured 2026-12-22 on three models: a pass rewrote unconfirmed notes as
        `WHEN -> DO` directives and left their level alone. The words are a promotion
        that did not say its name: they wait for it, and the rest of the batch applies."""
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        other = await _make_entry(async_session, user, JournalTheme.LEARNINGS.value)
        before = (note.revision, note.confidence)
        actions = [
            {
                "action": "update",
                "entry_id": str(note.id),
                "title": "Tables when comparing",
                "content": self._DIRECTIVE,
                "mood": "curious",
            },
            {"action": "update", "entry_id": str(other.id), "title": "A clearer title"},
        ]
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
        )

        assert await self._consolidate(user) == 2

        await async_session.refresh(note)
        await async_session.refresh(other)
        assert (note.level, note.content, note.title) == (
            "L0",
            self._OBSERVED,
            "Tables for comparisons",
        )
        assert (note.revision, note.confidence) == before
        # What the action asked beside the words is the model's to ask: it applied.
        assert note.mood == "curious"
        assert other.title == "A clearer title"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_words_kept_keep_the_evidence_a_later_promotion_rests_on(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A rewrite would have started new words with no evidence: the confirmation the
        note had earned stays its own, and the promotion asked at the next pass applies."""
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._confirmation(note, f"exchange:{uuid.uuid4()}"))
        await async_session.flush()
        rewrite = {"action": "update", "entry_id": str(note.id), "content": self._DIRECTIVE}
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[rewrite])
        )

        assert await self._consolidate(user) == 0

        await async_session.refresh(note)
        assert (note.level, note.content) == ("L0", self._OBSERVED)

        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )
        await async_session.refresh(user)
        assert await self._consolidate(user) == 1

        await async_session.refresh(note)
        assert (note.level, note.content) == ("L1", self._DIRECTIVE)

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_held_promotion_alone_writes_nothing(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        revision_before = note.revision
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )

        assert await self._consolidate(user) == 0

        await async_session.refresh(note)
        await async_session.refresh(user)
        assert (note.level, note.revision) == ("L0", revision_before)
        assert user.journal_last_attempt_status == "no_op"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_recurrence_recorded_by_one_pass_lets_the_next_pass_promote(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The ladder: seen again (recorded, certified), then promoted — two passes."""
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._said(user, "A table again, please.", hours_ago=5))
        await async_session.flush()
        seen_again = {
            "action": "update",
            "entry_id": str(note.id),
            "recurrence_outcome": "evidence",
            "recurrence_refs": ["x1"],
        }
        monkeypatch.setattr(
            consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=[seen_again])
        )
        assert await self._consolidate(user) == 1
        await async_session.refresh(note)
        assert (note.level, note.evidence_count) == ("L0", 1)

        # One session serves every phase here: the released lease is read from the row.
        await async_session.refresh(user)
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )
        assert await self._consolidate(user) == 1

        await async_session.refresh(note)
        assert (note.level, note.content) == ("L1", self._DIRECTIVE)
        # New words start unproven: the directive earns its own confirmations.
        assert (note.evidence_count, note.confidence) == (0, "medium")

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_confirmation_of_older_words_carries_no_promotion(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._confirmation(note, f"exchange:{uuid.uuid4()}"))
        # The note was reworded since: its confirmation spoke of the words before.
        note.revision += 1
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )

        assert await self._consolidate(user) == 0

        await async_session.refresh(note)
        assert note.level == "L0"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_a_liked_answer_carries_no_promotion(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A whole answer liked certifies no rule: the bar reads what « high » reads."""
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._confirmation(note, f"response:{uuid.uuid4()}"))
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )

        assert await self._consolidate(user) == 0

        await async_session.refresh(note)
        assert note.level == "L0"

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_one_certified_confirmation_of_the_current_words_is_enough(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._confirmation(note, f"exchange:{uuid.uuid4()}"))
        await async_session.flush()
        monkeypatch.setattr(
            consolidation_service,
            "invoke_with_instrumentation",
            _fake_llm(actions=[self._promotion(note)]),
        )

        assert await self._consolidate(user) == 1

        await async_session.refresh(note)
        assert (note.level, note.content) == ("L1", self._DIRECTIVE)

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_the_persons_own_correction_is_promoted_at_once(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the person wrote themselves is its own ground: no recurrence is owed."""
        user = await _make_user(async_session)
        correction = await self._note(async_session, user, source="user_correction")
        prompts: list[str] = []
        payload = json.dumps({"actions": [self._promotion(correction)], "portrait_claims": None})

        async def _call(**kwargs: Any) -> AIMessage:
            prompts.append(str(kwargs["messages"]))
            return AIMessage(content=payload)

        monkeypatch.setattr(consolidation_service, "invoke_with_instrumentation", _call)

        assert await self._consolidate(user) == 1

        await async_session.refresh(correction)
        assert (correction.level, correction.content) == ("L1", self._DIRECTIVE)
        # The model was told which observation is the person's own.
        [prompt] = prompts
        assert f"[id={correction.id}" in prompt and "| source=user_correction]" in prompt

    @pytest.mark.usefixtures("_redirect_db_context")
    async def test_the_exchange_that_carried_a_promotion_is_no_proof_of_the_directive(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Measured on a second model: one pass after the promotion, the same line was
        cited again as the first proof of the directive. An exchange counts once for an
        entry, whatever its later versions: new words wait for new exchanges.
        """
        user = await _make_user(async_session)
        note = await self._note(async_session, user)
        async_session.add(self._said(user, "A table again, please.", hours_ago=5))
        await async_session.flush()

        def seen_again(ref: str) -> dict[str, Any]:
            return {
                "action": "update",
                "entry_id": str(note.id),
                "recurrence_outcome": "evidence",
                "recurrence_refs": [ref],
            }

        async def a_pass(actions: list[dict[str, Any]]) -> int:
            # One session serves every phase here: the released lease is read from the row.
            await async_session.refresh(user)
            monkeypatch.setattr(
                consolidation_service, "invoke_with_instrumentation", _fake_llm(actions=actions)
            )
            return await self._consolidate(user)

        assert await a_pass([seen_again("x1")]) == 1
        assert await a_pass([self._promotion(note)]) == 1
        await async_session.refresh(note)
        assert (note.level, note.evidence_count) == ("L1", 0)

        # The line that carried the promotion is cited again: it proves nothing more.
        assert await a_pass([seen_again("x1")]) == 0
        await async_session.refresh(note)
        assert (note.evidence_count, note.confidence) == (0, "medium")

        # The person does it again, after the directive was written: that one counts.
        await async_session.refresh(user)
        again = self._said(user, "And the table, as always.", hours_ago=0)
        again.written_at = user.journal_last_consolidated_at + timedelta(milliseconds=1)
        async_session.add(again)
        await async_session.flush()
        assert await a_pass([seen_again("x2")]) == 1
        await async_session.refresh(note)
        assert note.evidence_count == 1

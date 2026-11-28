"""The notebook on real PostgreSQL: private words, one entry per term, reviews scheduled once."""

from datetime import timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import LANGUAGE_NEW_PER_DAY
from src.domains.language_learning.models import LanguageNotebookEntry, LanguageReviewLog
from src.domains.language_learning.notebook import NotebookService
from src.domains.language_learning.notebook_schemas import (
    EntryCreate,
    EntryEdit,
    EntryKnown,
    HarvestItem,
    ReviewRequest,
)
from src.domains.language_learning.repository import lock_learner
from tests.helpers.committed_users import commit_owner
from tests.helpers.refusals import refusal_code

pytestmark = pytest.mark.integration

#: A zone far from UTC, where « today » starts at another instant.
ZONE = ZoneInfo("Asia/Tokyo")


def entry(term: str, gloss: str = "a gloss", **changes: object) -> EntryCreate:
    return EntryCreate.model_validate(
        {"language": "it", "kind": "word", "term": term, "gloss": gloss, **changes}
    )


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)


async def test_words_are_encrypted_and_one_term_is_one_entry(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        made = await notebook.add(
            owner, entry("il cornetto", "le croissant", example="Un cornetto, per favore.")
        )
        await db.commit()
        stored = await db.scalar(
            text("SELECT content_encrypted FROM language_notebook_entries WHERE id = :id"),
            {"id": made.id},
        )
        assert stored and "cornetto" not in stored
        assert (made.term, made.status, made.origin) == ("il cornetto", "new", "manual")
        assert (
            await refusal_code(notebook.add(owner, entry("Il Cornetto!")))
            == "language_entry_exists"
        )
        await db.rollback()
        page = await notebook.page(owner, "it", query="CROISSANT")
        assert [item.id for item in page.items] == [made.id] and page.total == 1
        assert (await notebook.page(owner, "it", query="pane")).total == 0
        assert (await notebook.page(owner, "es")).total == 0


async def test_a_term_edit_keeps_its_schedule_and_refuses_a_stale_form(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        first = await notebook.add(owner, entry("la stazione", "la gare"))
        other = await notebook.add(owner, entry("il binario", "le quai"))
        await notebook.review(
            owner, first.id, ReviewRequest(command_id=uuid4(), rating=3, mode="flashcard")
        )
        await db.commit()
        edited = await notebook.edit(
            owner,
            first.id,
            EntryEdit.model_validate(
                {"kind": "expression", "term": "alla stazione", "gloss": "à la gare", "revision": 1}
            ),
        )
        await db.commit()
        assert (edited.term, edited.kind, edited.reps, edited.revision) == (
            "alla stazione",
            "expression",
            1,
            2,
        )
        stale = EntryEdit.model_validate({"kind": "word", "term": "x", "gloss": "y", "revision": 1})
        assert (
            await refusal_code(notebook.edit(owner, first.id, stale))
            == "language_entry_revision_conflict"
        )
        await db.rollback()
        clash = EntryEdit.model_validate(
            {"kind": "word", "term": "Il binario", "gloss": "y", "revision": 2}
        )
        assert await refusal_code(notebook.edit(owner, first.id, clash)) == "language_entry_exists"
        await db.rollback()
        assert other.term == "il binario"


async def test_a_review_is_scheduled_once_even_when_sent_twice(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        made = await notebook.add(owner, entry("buongiorno", "bonjour"))
        await db.commit()
        request = ReviewRequest(command_id=uuid4(), rating=4, mode="typing")
        once = await notebook.review(owner, made.id, request)
        await db.commit()
        again = await notebook.review(owner, made.id, request)
        await db.commit()
        assert not once.replayed and again.replayed
        assert once.entry.due_at == again.entry.due_at and again.entry.reps == 1
        assert once.entry.status == "review"
        logged = await db.scalar(
            select(func.count())
            .select_from(LanguageReviewLog)
            .where(LanguageReviewLog.user_id == owner)
        )
        assert logged == 1


async def test_the_queue_serves_what_is_due_then_a_bounded_number_of_new_entries(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        made = [
            await notebook.add(owner, entry(f"parola {index}"))
            for index in range(LANGUAGE_NEW_PER_DAY + 3)
        ]
        await db.commit()
        reviewed = made[0]
        await notebook.review(
            owner, reviewed.id, ReviewRequest(command_id=uuid4(), rating=3, mode="flashcard")
        )
        await db.commit()
        now = await lock_learner(db, owner)
        await db.execute(
            text("UPDATE language_notebook_entries SET due_at = :due WHERE id = :id"),
            {"due": now - timedelta(minutes=1), "id": reviewed.id},
        )
        await db.commit()
        queue = await notebook.queue(owner, "it", limit=50, zone=ZONE)
        assert queue.due_total == 1 and queue.items[0].id == reviewed.id
        assert queue.new_total == LANGUAGE_NEW_PER_DAY + 2
        assert queue.new_allowance == LANGUAGE_NEW_PER_DAY - 1
        assert len(queue.items) == 1 + LANGUAGE_NEW_PER_DAY - 1
        known = await notebook.mark_known(owner, made[1].id, EntryKnown(revision=1, known=True))
        await db.commit()
        assert known.status == "known"
        assert made[1].id not in {
            item.id for item in (await notebook.queue(owner, "it", limit=50, zone=ZONE)).items
        }


async def test_a_harvest_adds_new_words_and_completes_an_existing_one(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        existing = await notebook.add(owner, entry("il conto", "l'addition"))
        await db.commit()
        now = await lock_learner(db, owner)
        result = await notebook.harvest(
            owner,
            "it",
            [
                HarvestItem.model_validate(
                    {
                        "kind": "word",
                        "term": "Il conto",
                        "gloss": "l'addition",
                        "example": "Il conto, per favore.",
                    }
                ),
                HarvestItem.model_validate(
                    {"kind": "expression", "term": "Va bene", "gloss": "d'accord"}
                ),
            ],
            origin="debrief",
            source_attempt_id=None,
            now=now,
        )
        await db.commit()
        assert result.existing == [existing.id] and len(result.added) == 1 and result.skipped == 0
        completed = (await notebook.page(owner, "it", query="conto")).items[0]
        assert completed.example == "Il conto, per favore." and completed.revision == 2


async def test_another_account_never_reaches_an_entry(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        notebook = NotebookService(db)
        made = await notebook.add(owner, entry("grazie", "merci"))
        await db.commit()
        request = ReviewRequest(command_id=uuid4(), rating=3, mode="flashcard")
        assert (
            await refusal_code(notebook.review(stranger, made.id, request))
            == "language_entry_unavailable"
        )
        await db.rollback()
        assert (
            await refusal_code(notebook.delete(stranger, made.id, 1))
            == "language_entry_unavailable"
        )
        await db.rollback()
        erased = await notebook.bulk_delete(owner, [(made.id, 1), (uuid4(), 1)])
        await db.commit()
        assert (
            erased.deleted == [made.id] and erased.skipped[0].code == "language_entry_unavailable"
        )
        assert (
            await db.scalar(
                select(LanguageNotebookEntry).where(LanguageNotebookEntry.user_id == owner)
            )
        ) is None

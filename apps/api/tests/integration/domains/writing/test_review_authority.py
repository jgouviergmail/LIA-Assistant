"""Approval is a user-authorized transition, not an LIA content write."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.review import WritingReview
from src.domains.writing.review_schemas import ProposedEdit, ReviewCommand, WritingScope
from src.domains.writing.schemas import CreateDocument
from src.domains.writing.service import WritingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_proposal_is_inert_until_accepted_and_cannot_overwrite_later_save(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        document = (
            await WritingService(db).create(
                owner,
                CreateDocument(
                    command_id=uuid4(), title="Review", format="txt", text="A typo plus context"
                ),
            )
        ).document.id
        await db.commit()
    async with AsyncSession(async_engine) as db:
        review = WritingReview(db)
        suggestion = await review.propose(
            owner, document, 1, WritingScope(start=2, end=6), ProposedEdit(replacement="fix")
        )
        stale = await review.propose(
            owner, document, 1, WritingScope(start=7, end=11), ProposedEdit(replacement="and")
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert (await WritingService(db).read(owner, document)).text == "A typo plus context"
        # Modified in the reader, the proposal is accepted as the whole document the person wrote.
        command = ReviewCommand(
            command_id=uuid4(),
            expected_revision=1,
            decision="accept",
            text="A correction plus context",
        )
        result = await WritingReview(db).decide(owner, document, suggestion.id, command)
        await db.commit()
    assert result.text == "A correction plus context"
    async with AsyncSession(async_engine) as db:
        review = WritingReview(db)
        assert (await review.decide(owner, document, suggestion.id, command)).document.revision == 2
        with pytest.raises(BaseAPIException) as conflict:
            await review.decide(
                owner,
                document,
                stale.id,
                ReviewCommand(command_id=uuid4(), expected_revision=2, decision="accept"),
            )
        assert conflict.value.status_code == 409
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        review = WritingReview(db)
        await review.decide(
            owner,
            document,
            stale.id,
            ReviewCommand(command_id=uuid4(), expected_revision=2, decision="reject"),
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        revisions = await WritingService(db).history(owner, document, 0)
        assert [item.kind for item in revisions.revisions] == ["review", "create"]
        assert [
            item.state for item in (await WritingReview(db).listing(owner, document)).views()
        ] == [
            "rejected",
            "accepted",
        ]

"""The revision that re-opens, for free, the bodies a feed's teaser stood for (ADR-402, 2026-12-13).

Until then a feed's body made its article « full » and the publisher's page was never read:
the body prepared at an opening is the feed's teaser or a picture's caption. The revision
removes the live body preparations of those revisions that called no model, so the next
opening reads the page; a paid one, another part and a revision the page was read for stay.
Proven on PostgreSQL, the revision's own statement run against the test connection.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_TRANSLATION_POLICY
from src.domains.news.contracts import NewsContentKind, NewsSourceKind
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSource
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import TranslationPart, TranslationState
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_REVISION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_13_1400-a3f6c1d9e274_news_feed_body_projections.py"
)
NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_a3f6c1d9e274", _REVISION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_revision_follows_the_chain() -> None:
    module = _load()

    assert (module.revision, module.down_revision) == ("a3f6c1d9e274", "4d4dc839e9a2")


async def _projection(
    db: AsyncSession,
    owner: UUID,
    source: UUID,
    kind: NewsContentKind,
    part: TranslationPart,
    *,
    paid: bool,
) -> UUID:
    """One article revision of the given kind and its one prepared projection."""
    article = NewsArticle(
        id=uuid4(), source_id=source, identity_hash=uuid4().hex, first_seen_at=NOW, last_seen_at=NOW
    )
    db.add(article)
    await db.flush()
    revision = NewsArticleRevision(
        id=uuid4(),
        article_id=article.id,
        content_hash=uuid4().hex,
        content_encrypted="sealed",
        content_kind=kind,
        fetched_at=NOW,
    )
    db.add(revision)
    await db.flush()
    article.current_revision_id = revision.id
    job = NewsJob(
        id=uuid4(),
        user_id=owner,
        command_id=uuid4(),
        operation=(
            NewsOperation.TRANSLATE_BODY
            if part == TranslationPart.BODY
            else NewsOperation.TRANSLATE_METADATA
        ),
        operation_key=uuid4().hex,
        work_class=NewsWorkClass.INTERACTIVE,
        state=NewsJobState.SUCCEEDED,
        due_at=NOW,
    )
    db.add(job)
    await db.flush()
    if paid:
        db.add(
            NewsJobCall(
                user_id=owner,
                billing_run_id=job.id,
                job_id=job.id,
                work_class=NewsWorkClass.INTERACTIVE,
                ordinal=0,
                state=NewsCallState.APPLIED,
                reserved_eur=Decimal("0.001"),
                actual_eur=Decimal("0.0005"),
                admitted_at=NOW,
                dispatched_at=NOW,
                received_at=NOW,
                settled_at=NOW,
                native_batch_id=uuid4(),
                tariff_digest="t" * 64,
            )
        )
    translation = NewsTranslation(
        id=uuid4(),
        user_id=owner,
        revision_id=revision.id,
        job_id=job.id,
        language="fr",
        part=part,
        policy=NEWS_TRANSLATION_POLICY,
        state=TranslationState.READY,
        view_encrypted="sealed",
    )
    db.add(translation)
    await db.flush()
    return translation.id


async def test_only_the_free_body_preparations_of_feed_declared_revisions_are_removed(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = User(email=f"reader-{uuid4().hex[:8]}@test.local", hashed_password="x")
    async_session.add(owner)
    await async_session.flush()
    source = NewsSource(
        id=uuid4(), user_id=owner.id, url_encrypted="sealed", kind=NewsSourceKind.ATOM
    )
    async_session.add(source)
    await async_session.flush()
    teaser_body = await _projection(
        async_session, owner.id, source.id, NewsContentKind.FULL, TranslationPart.BODY, paid=False
    )
    paid_body = await _projection(
        async_session, owner.id, source.id, NewsContentKind.FULL, TranslationPart.BODY, paid=True
    )
    title = await _projection(
        async_session,
        owner.id,
        source.id,
        NewsContentKind.FULL,
        TranslationPart.METADATA,
        paid=False,
    )
    page_body = await _projection(
        async_session,
        owner.id,
        source.id,
        NewsContentKind.EXCERPT,
        TranslationPart.BODY,
        paid=False,
    )
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.upgrade()
        module.downgrade()

    await (await async_session.connection()).run_sync(migrate)

    left = set(
        await async_session.scalars(
            select(NewsTranslation.id).where(NewsTranslation.user_id == owner.id)
        )
    )
    assert teaser_body not in left
    assert left == {paid_body, title, page_body}

"""What a person keeps to watch and to read, as a discussion reads it (PostgreSQL).

Two sources a discussion may start from, both a deliberate gesture of the person's: the
films and series they keep (Media), the articles they saved (News). Read for one account,
page by page with an exact total; a kept title is an intention, never a viewing; a saved
article that left is a fact gone stale, never a failed source.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError, ResourceConflictError, ResourceNotFoundError
from src.domains.media.discussion_source import KeptTitleDiscussionSource
from src.domains.media.models import MediaWatchlistItem
from src.domains.news import discussion_source as news_discussion_source
from src.domains.news.discussion_source import SavedArticleDiscussionSource
from src.domains.news.library import NewsLibrary
from src.domains.news.translation.evidence import PREVIEW_BLOCK, TITLE_BLOCK
from src.domains.news.translation.schemas import NewsFigureMark, NewsLanguageMark
from src.domains.shared.discussion_sources import (
    ReadOperation,
    ResearchRequest,
    SourceKey,
    SourceReadRequest,
)
from src.domains.users.models import User
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import person
from tests.integration.domains.proactive_discussions.test_memory_portrait_sources import NOW

pytestmark = pytest.mark.integration


def _request(
    owner: UUID,
    source: SourceKey,
    operation: ReadOperation = "recent",
    *,
    now: datetime = NOW,
    limit: int = 10,
    cursor: str | None = None,
    query: str | None = None,
    reference: str | None = None,
    window: tuple[datetime, datetime] | None = None,
    allowed: tuple[SourceKey, ...] | None = None,
    chars: int = 4000,
) -> SourceReadRequest:
    start, end = window or (now - timedelta(days=30), now + timedelta(days=1))
    dated = operation in {"history", "future"}
    return SourceReadRequest(
        owner_id=owner,
        run_id=UUID(int=2),
        policy_revision=0,
        request=ResearchRequest(
            source=source,
            operation=operation,
            query=query,
            reference=reference,
            start=start if dated else None,
            end=end if dated else None,
        ),
        cursor=cursor,
        now=now,
        window_start=start,
        window_end=end,
        allowed_sources=(source,) if allowed is None else allowed,
        item_limit=limit,
        item_max_chars=chars,
        call_limit=1,
        timeout_seconds=10,
    )


# ---------------------------------------------------------------------------
# The titles the person keeps (Media)
# ---------------------------------------------------------------------------


async def _kept(async_engine: AsyncEngine, owner: UUID, committed: list[UUID]) -> dict[str, UUID]:
    """Three titles of the owner's, kept on three days, and one of somebody else's."""
    other = uuid4()
    rows = {
        "old film": MediaWatchlistItem(
            user_id=owner,
            tmdb_id=11,
            kind="movie",
            scope="cinema",
            title="An Ordinary Summer",
            original_title="Un été ordinaire",
            release_date=date(2019, 6, 12),
            created_at=NOW - timedelta(days=20),
        ),
        "series": MediaWatchlistItem(
            user_id=owner,
            tmdb_id=22,
            kind="tv",
            scope="stream",
            title="The Night Sky",
            created_at=NOW - timedelta(days=3),
        ),
        "new film": MediaWatchlistItem(
            user_id=owner,
            tmdb_id=33,
            kind="movie",
            scope="stream",
            title="Harbour Lights",
            created_at=NOW - timedelta(days=1),
        ),
    }
    async with AsyncSession(async_engine) as db:
        db.add(
            User(
                id=other,
                email=f"discussion-stranger-{other}@example.test",
                full_name="Fictional stranger",
                is_active=True,
            )
        )
        await db.flush()
        committed.append(other)
        db.add_all(rows.values())
        db.add(
            MediaWatchlistItem(
                user_id=other, tmdb_id=44, kind="movie", scope="cinema", title="Somebody Else's"
            )
        )
        await db.flush()
        identities = {name: row.id for name, row in rows.items()}
        await db.commit()
    return identities


async def test_kept_titles_are_read_newest_first_with_their_exact_total(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", True)
    kept = await _kept(async_engine, discussion_owner, committed_user_ids)

    page = await KeptTitleDiscussionSource().read(_request(discussion_owner, SourceKey.WATCHLIST))

    assert page.status == "ok" and page.complete and page.total == 3
    assert [item.reference for item in page.items] == [
        f"watchlist:{kept['new film']}",
        f"watchlist:{kept['series']}",
        f"watchlist:{kept['old film']}",
    ]
    told = page.model_dump_json()
    assert "Somebody Else's" not in told
    newest, series, oldest = page.items
    assert 'film "Harbour Lights"' in newest.excerpt
    assert 'series "The Night Sky"' in series.excerpt
    # What the list holds beside the title: its original one, its year, the day it was kept.
    assert "Un été ordinaire" in oldest.excerpt and "2019" in oldest.excerpt
    assert (NOW - timedelta(days=20)).date().isoformat() in oldest.excerpt
    # An intention to watch, never a viewing: said as such to whoever reads it.
    assert {item.assertion for item in page.items} == {"planned"}
    assert all(item.usage_nuance and "not proof" in item.usage_nuance for item in page.items)
    assert oldest.recorded_at == NOW - timedelta(days=20)


async def test_a_page_is_cut_at_its_limit_and_goes_on_from_its_cursor(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", True)
    kept = await _kept(async_engine, discussion_owner, committed_user_ids)
    source = KeptTitleDiscussionSource()

    first = await source.read(_request(discussion_owner, SourceKey.WATCHLIST, limit=2))

    assert first.status == "truncated" and not first.complete
    assert (first.total, len(first.items)) == (3, 2)
    assert first.cursor == str(kept["series"])

    rest = await source.read(
        _request(discussion_owner, SourceKey.WATCHLIST, limit=2, cursor=first.cursor)
    )

    assert [item.reference for item in rest.items] == [f"watchlist:{kept['old film']}"]
    # The total is the selection's, never the page's; a continued read claims no whole.
    assert rest.total == 3 and rest.status == "ok" and not rest.complete


async def test_a_title_is_found_by_either_of_its_names_and_reread_by_its_reference(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", True)
    kept = await _kept(async_engine, discussion_owner, committed_user_ids)
    source = KeptTitleDiscussionSource()

    by_original = await source.read(
        _request(discussion_owner, SourceKey.WATCHLIST, "search", query="été ordinaire")
    )
    by_title = await source.read(
        _request(discussion_owner, SourceKey.WATCHLIST, "search", query="night")
    )

    assert [item.object_id for item in by_original.items] == [str(kept["old film"])]
    assert [item.object_id for item in by_title.items] == [str(kept["series"])]
    assert not by_title.complete and by_title.total == 1

    reference = f"watchlist:{kept['series']}"
    again = await source.read(
        _request(discussion_owner, SourceKey.WATCHLIST, "detail", reference=reference)
    )

    # The same fact, at the same version: a discussion re-reads what it is about to tell.
    assert [(item.reference, item.version) for item in again.items] == [
        (reference, by_title.items[0].version)
    ]


async def test_what_was_kept_during_a_period_is_its_history(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", True)
    kept = await _kept(async_engine, discussion_owner, committed_user_ids)

    page = await KeptTitleDiscussionSource().read(
        _request(
            discussion_owner,
            SourceKey.WATCHLIST,
            "history",
            window=(NOW - timedelta(days=5), NOW - timedelta(days=2)),
        )
    )

    assert [item.object_id for item in page.items] == [str(kept["series"])]
    assert page.total == 1


async def test_a_title_no_longer_kept_and_somebody_elses_are_gone_not_failed(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", True)
    await _kept(async_engine, discussion_owner, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        foreign = (
            await db.execute(
                MediaWatchlistItem.__table__.select().where(
                    MediaWatchlistItem.title == "Somebody Else's"
                )
            )
        ).first()
    assert foreign is not None
    source = KeptTitleDiscussionSource()

    for reference in (f"watchlist:{foreign.id}", f"watchlist:{uuid4()}"):
        with pytest.raises(ResourceNotFoundError):
            await source.read(
                _request(discussion_owner, SourceKey.WATCHLIST, "detail", reference=reference)
            )


async def test_kept_titles_need_the_persons_consent_and_the_instances_section(
    async_engine: AsyncEngine,
    discussion_owner: UUID,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _kept(async_engine, discussion_owner, committed_user_ids)
    source = KeptTitleDiscussionSource()

    monkeypatch.setattr(settings, "media_enabled", True)
    refused = await source.read(_request(discussion_owner, SourceKey.WATCHLIST, allowed=()))

    assert (refused.status, refused.reason, refused.items) == ("disabled", "consent", ())

    # The instance does not offer the section: the gateway reads this refusal as « feature ».
    monkeypatch.setattr(settings, "media_enabled", False)
    with pytest.raises(AuthorizationError) as switched_off:
        await source.read(_request(discussion_owner, SourceKey.WATCHLIST))

    assert switched_off.value.detail["error_code"] == "CAPABILITY_DISABLED"


# ---------------------------------------------------------------------------
# The articles the person saved (News)
# ---------------------------------------------------------------------------


#: Exceptions that crossed the snapshot: the real door rolls back and counts each one.
CROSSED: list[str] = []


def _same_session(db: AsyncSession) -> Callable[[], AbstractAsyncContextManager[AsyncSession]]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        try:
            yield db
        except BaseException as error:
            CROSSED.append(type(error).__name__)
            raise

    return session


async def _reader(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> User:
    CROSSED.clear()
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(news_discussion_source, "news_snapshot", _same_session(db))
    owner = await person(db)
    owner.language = "fr"
    await db.flush()
    return owner


def _later() -> datetime:
    """A day after the real clock: a saved copy is stamped by it, never by a fixed date."""
    return datetime.now(UTC) + timedelta(days=1)


async def test_saved_articles_are_read_in_the_persons_language_with_their_source(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    library = NewsLibrary(db_session)
    first_ref, _ = await projected(db_session, owner.id, 0, "Mémoire scientifique")
    second_ref, _ = await projected(db_session, owner.id, 1, "Une comète visible à l'œil nu")
    # Followed, never saved: it is in the feed, not among what the person chose to keep.
    await projected(db_session, owner.id, 2, "Un article seulement suivi")
    first = await library.save_article(owner.id, first_ref)
    second = await library.save_article(owner.id, second_ref)

    page = await SavedArticleDiscussionSource().read(
        _request(owner.id, SourceKey.NEWS, now=_later())
    )

    assert page.status == "ok" and page.complete and page.total == 2
    assert {item.reference for item in page.items} == {f"news:{first.id}", f"news:{second.id}"}
    told = {item.object_id: item for item in page.items}
    excerpt = told[str(first.id)].excerpt
    assert "Mémoire scientifique" in excerpt and "Un compte rendu disponible." in excerpt
    # The publisher's own words never reach a discussion untranslated.
    assert "Original must never leak" not in page.model_dump_json()
    assert "seulement suivi" not in page.model_dump_json()
    assert all(item.usage_nuance and "not proof" in item.usage_nuance for item in page.items)
    assert {item.assertion for item in page.items} == {"reported"}


async def test_a_saved_article_is_found_by_its_words_and_reread_by_its_reference(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    ref, _ = await projected(db_session, owner.id, 0, "Mémoire scientifique")
    other_ref, _ = await projected(db_session, owner.id, 1, "Une comète visible")
    saved = await NewsLibrary(db_session).save_article(owner.id, ref)
    await NewsLibrary(db_session).save_article(owner.id, other_ref)
    source = SavedArticleDiscussionSource()
    now = _later()

    found = await source.read(
        _request(owner.id, SourceKey.NEWS, "search", query="memoire", now=now)
    )

    assert [item.reference for item in found.items] == [f"news:{saved.id}"]
    assert found.total == 1 and not found.complete

    again = await source.read(
        _request(owner.id, SourceKey.NEWS, "detail", reference=f"news:{saved.id}", now=now)
    )

    assert [(item.reference, item.version) for item in again.items] == [
        (f"news:{saved.id}", found.items[0].version)
    ]


async def test_a_figure_in_doubt_is_told_the_same_way_by_the_page_and_the_reread(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    library = NewsLibrary(db_session)
    doubtful_ref, _ = await projected(
        db_session,
        owner.id,
        0,
        "Climat : 12 000 mesures",
        marks=(
            NewsFigureMark(block_id=TITLE_BLOCK, original="気候：千二百の測定"),
            # A lead left in another language: the page does not give it, nor may the reread.
            NewsLanguageMark(block_id=PREVIEW_BLOCK, language="en"),
        ),
    )
    certain_ref, _ = await projected(db_session, owner.id, 1, "Un marché calme")
    doubtful = await library.save_article(owner.id, doubtful_ref)
    certain = await library.save_article(owner.id, certain_ref)
    source = SavedArticleDiscussionSource()
    now = _later()

    page = await source.read(_request(owner.id, SourceKey.NEWS, now=now))
    told = {item.object_id: item for item in page.items}

    assert "Figure to check in the title below" in told[str(doubtful.id)].excerpt
    assert "Preview:" not in told[str(doubtful.id)].excerpt
    assert "Figure to check" not in told[str(certain.id)].excerpt
    # One article, one version: what a discussion re-reads is what it was given.
    for saved in (doubtful, certain):
        again = await source.read(
            _request(owner.id, SourceKey.NEWS, "detail", reference=f"news:{saved.id}", now=now)
        )
        assert [item.version for item in again.items] == [told[str(saved.id)].version]


async def test_an_excerpt_cut_after_the_figure_still_tells_its_doubt(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long lead reaches the excerpt's bound: what it cuts is never the doubt alone."""
    owner = await _reader(db_session, monkeypatch)
    title = "Climat : 12 000 mesures"
    ref, _ = await projected(
        db_session,
        owner.id,
        0,
        title,
        marks=(NewsFigureMark(block_id=TITLE_BLOCK, original="気候：千二百の測定"),),
    )
    await NewsLibrary(db_session).save_article(owner.id, ref)
    source = SavedArticleDiscussionSource()
    now = _later()

    (whole,) = (await source.read(_request(owner.id, SourceKey.NEWS, now=now))).items
    # The shortest excerpt that still gives the figure.
    chars = whole.excerpt.index(title) + len(title)
    (cut,) = (await source.read(_request(owner.id, SourceKey.NEWS, now=now, chars=chars))).items

    assert not whole.excerpt_truncated and cut.excerpt_truncated
    assert cut.excerpt.endswith(title)
    assert "never state that figure" in cut.excerpt


async def test_saved_articles_are_cut_at_the_limit_and_go_on_from_the_cursor(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    library = NewsLibrary(db_session)
    for index, title in enumerate(("Premier", "Deuxième", "Troisième")):
        ref, _ = await projected(db_session, owner.id, index, title)
        await library.save_article(owner.id, ref)
    source = SavedArticleDiscussionSource()
    now = _later()

    first = await source.read(_request(owner.id, SourceKey.NEWS, now=now, limit=2))

    assert first.status == "truncated" and not first.complete
    assert (first.total, len(first.items)) == (3, 2) and first.cursor

    rest = await source.read(
        _request(owner.id, SourceKey.NEWS, now=now, limit=2, cursor=first.cursor)
    )

    assert len(rest.items) == 1 and rest.total == 3 and not rest.complete
    assert not {item.reference for item in rest.items} & {item.reference for item in first.items}


async def test_a_continuation_whose_saved_articles_changed_is_stale_not_failed(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    library = NewsLibrary(db_session)
    for index, title in enumerate(("Premier", "Deuxième", "Troisième")):
        ref, _ = await projected(db_session, owner.id, index, title)
        await library.save_article(owner.id, ref)
    source = SavedArticleDiscussionSource()
    now = _later()
    first = await source.read(_request(owner.id, SourceKey.NEWS, now=now, limit=2))
    # The person keeps one more between the two pages: the selection the cursor holds moved.
    ref, _ = await projected(db_session, owner.id, 3, "Quatrième")
    await library.save_article(owner.id, ref)

    with pytest.raises(ResourceConflictError) as stale:
        await source.read(_request(owner.id, SourceKey.NEWS, now=now, limit=2, cursor=first.cursor))

    assert stale.value.detail == {"error_code": "STALE_CURSOR"}
    assert CROSSED == []


async def test_an_article_no_longer_saved_and_somebody_elses_are_gone_not_failed(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    stranger = await person(db_session)
    stranger.language = "fr"
    ref, _ = await projected(db_session, owner.id, 0, "Mémoire scientifique")
    foreign_ref, _ = await projected(db_session, stranger.id, 1, "À quelqu'un d'autre")
    library = NewsLibrary(db_session)
    mine = await library.save_article(owner.id, ref)
    theirs = await library.save_article(stranger.id, foreign_ref)
    await library.delete_saved(owner.id, mine.id)
    source = SavedArticleDiscussionSource()

    for identity in (mine.id, theirs.id, uuid4()):
        with pytest.raises(ResourceNotFoundError):
            await source.read(
                _request(
                    owner.id, SourceKey.NEWS, "detail", reference=f"news:{identity}", now=_later()
                )
            )

    # Said once the snapshot is closed, never through it: a re-read that finds the article
    # gone is an ordinary fact, not a transaction rolled back.
    assert CROSSED == []


async def test_saved_articles_need_the_persons_consent_and_the_instances_news(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    ref, _ = await projected(db_session, owner.id, 0, "Mémoire scientifique")
    await NewsLibrary(db_session).save_article(owner.id, ref)
    source = SavedArticleDiscussionSource()

    refused = await source.read(_request(owner.id, SourceKey.NEWS, now=_later(), allowed=()))

    assert (refused.status, refused.reason, refused.items) == ("disabled", "consent", ())

    monkeypatch.setattr(settings, "news_enabled", False)
    with pytest.raises(AuthorizationError) as switched_off:
        await source.read(_request(owner.id, SourceKey.NEWS, now=_later()))

    assert switched_off.value.detail["error_code"] == "CAPABILITY_DISABLED"

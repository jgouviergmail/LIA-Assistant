"""Words found across every discussion of an account — the door the field and the tool share.

Run on PostgreSQL: the matching is ``unaccent`` + ``ILIKE``, and the oracle is what
the door returns for rows written as the chat writes them. Since ADR-417 the door also
reads what the exchange history kept of a discussion since reset or deleted: one
statement over both, each message once.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationKind
from src.core.date_contract import period_bounds
from src.core.field_names import FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.core.sql_search import containing
from src.domains.conversations.discussion_search import (
    position_of,
    read_around,
    search_discussions,
    words_never_said,
)
from src.domains.conversations.exchange_history_models import (
    ExchangeAuthor,
    ExchangeRecord,
)
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User
from src.infrastructure.database.keyset import Keyset

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
#: More pages than any search of this module can hold: past it, the paging is broken.
_PAGES_AT_MOST = 20


async def _account(session: AsyncSession, email: str) -> tuple[User, Conversation]:
    user = User(email=email, hashed_password="x", is_active=True, is_superuser=False)
    session.add(user)
    await session.flush()
    main = Conversation(id=user.id, user_id=user.id, kind=ConversationKind.MAIN)
    session.add(main)
    await session.flush()
    return user, main


async def _annex(
    session: AsyncSession, user: User, title: str, *, deleted: bool = False
) -> Conversation:
    annex = Conversation(
        user_id=user.id,
        kind=ConversationKind.SECONDARY,
        title=title,
        deleted_at=_T0 if deleted else None,
    )
    session.add(annex)
    await session.flush()
    return annex


def _say(
    session: AsyncSession,
    conversation: Conversation,
    content: str,
    *,
    minutes: int,
    role: str = "user",
    hidden: bool = False,
    run_id: str | None = None,
    automated: bool = False,
    message_id: UUID | None = None,
) -> ConversationMessage:
    stamped: dict[str, object] = {}
    if run_id:
        stamped[FIELD_RUN_ID] = run_id
    if automated:
        stamped[FIELD_IS_AUTOMATED_SOURCE] = True
    message = ConversationMessage(
        id=message_id or uuid4(),
        conversation_id=conversation.id,
        role=role,
        content=content,
        hidden=hidden,
        message_metadata=stamped or None,
        created_at=_T0 + timedelta(minutes=minutes),
    )
    session.add(message)
    return message


def _kept(
    session: AsyncSession,
    user: User,
    words: str,
    *,
    minutes: int,
    said_in: UUID,
    author: ExchangeAuthor = ExchangeAuthor.PERSON,
    message_id: UUID | None = None,
    run_id: str | None = None,
    automated: bool = False,
) -> ExchangeRecord:
    """What the history kept of a message; with no ``message_id`` its message is gone."""
    record = ExchangeRecord(
        user_id=user.id,
        message_id=message_id or uuid4(),
        conversation_id=said_in,
        run_id=run_id,
        author=author,
        automated=automated,
        words=words,
        written_at=_T0 + timedelta(minutes=minutes),
    )
    session.add(record)
    return record


async def _every_page(
    session: AsyncSession, user_id: UUID, words: str, *, limit: int
) -> list[list[str]]:
    """Every page of a search, resumed as a reader resumes it.

    Bounded: a search that never reaches its last page FAILS here, it does not hang.
    """
    pages: list[list[str]] = []
    before: Keyset | None = None
    for _ in range(_PAGES_AT_MOST):
        page = await search_discussions(session, user_id, words, limit=limit, before=before)
        pages.append([hit.content for hit in page.hits])
        if not page.has_more:
            return pages
        last = page.hits[-1]
        before = Keyset(at=last.created_at, id=last.message_id)
    pytest.fail("the search never reached its last page")


async def test_every_discussion_of_the_account_is_searched_newest_first(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-across@test.local")
    trip = await _annex(async_session, user, "Voyage à Lisbonne")
    _say(async_session, main, "Le devis de la toiture est arrivé", minutes=1)
    _say(async_session, trip, "Penser au devis de l'hôtel", minutes=2, role="assistant")
    _say(async_session, main, "Rien à voir", minutes=3)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == [
        "Penser au devis de l'hôtel",
        "Le devis de la toiture est arrivé",
    ]
    assert page.has_more is False
    annex_hit, main_hit = page.hits
    assert (annex_hit.conversation_id, annex_hit.conversation_kind) == (
        trip.id,
        ConversationKind.SECONDARY,
    )
    assert annex_hit.conversation_title == "Voyage à Lisbonne"
    assert annex_hit.role == "assistant"
    assert (main_hit.conversation_id, main_hit.conversation_kind) == (
        main.id,
        ConversationKind.MAIN,
    )


async def test_another_account_s_words_are_never_found(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-mine@test.local")
    other, theirs = await _account(async_session, "search-theirs@test.local")
    _say(async_session, main, "Mon devis", minutes=1)
    _say(async_session, theirs, "Leur devis", minutes=2)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == ["Mon devis"]
    assert other.id != user.id


async def test_a_deleted_discussion_is_not_searched(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-deleted@test.local")
    gone = await _annex(async_session, user, "Supprimée", deleted=True)
    _say(async_session, gone, "Un devis oublié", minutes=1)
    _say(async_session, main, "Un devis gardé", minutes=2)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == ["Un devis gardé"]


async def test_what_the_chat_does_not_show_is_never_found(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-hidden@test.local")
    _say(async_session, main, "Devis lu par un ticket", minutes=1, hidden=True)
    _say(async_session, main, "  \n", minutes=2, role="assistant")
    _say(async_session, main, "Devis visible", minutes=3)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == ["Devis visible"]


async def test_the_matching_is_the_history_search_s(
    async_session: AsyncSession,
) -> None:
    """Case- and accent-insensitive both ways, wildcards literal — the field's own reading.

    ``unaccent()`` runs on the column AND the term (migration ``add_unaccent_ext_001``),
    and LIKE wildcards in what the person typed are escaped by the shared helper.
    """
    user, main = await _account(async_session, "search-matching@test.local")
    _say(async_session, main, "La RÉUNION de lundi", minutes=1)
    _say(async_session, main, "Prepare the reunion agenda", minutes=2)
    _say(async_session, main, "Remise de 50% appliquée", minutes=3)
    _say(async_session, main, "Remise de 500 euros", minutes=4)
    _say(async_session, main, "J'adore la Pizza margherita", minutes=5)
    await async_session.commit()

    async def found(term: str) -> list[str]:
        page = await search_discussions(async_session, user.id, term, limit=10)
        return [hit.content for hit in page.hits]

    both_spellings = ["Prepare the reunion agenda", "La RÉUNION de lundi"]
    assert await found("reunion") == both_spellings
    assert await found("réunion") == both_spellings
    assert await found("pizza") == ["J'adore la Pizza margherita"]
    assert await found("50%") == ["Remise de 50% appliquée"]
    # Unescaped, `_` would read « any character »: « Pizza » would match.
    assert await found("_izza") == []


async def test_a_sign_the_fold_turns_into_a_wildcard_is_still_read_literally(
    async_session: AsyncSession,
) -> None:
    """A wildcard is escaped AFTER the fold, never before it.

    ``unaccent()`` folds the full-width signs an East Asian keyboard types to their
    ASCII form — ``％`` to ``%``, ``＿`` to ``_``, ``＼`` to the escape character itself.
    Escaped before the fold, they came out of it as wildcards: ``50％`` found « 500
    euros ». Both widths of a sign read alike, as both spellings of an accent do.
    """
    user, main = await _account(async_session, "search-full-width@test.local")
    _say(async_session, main, "Remise de 50％ appliquée", minutes=1)
    _say(async_session, main, "Remise de 50% accordée", minutes=2)
    _say(async_session, main, "Remise de 500 euros", minutes=3)
    _say(async_session, main, "fichier mon_projet prêt", minutes=4)
    _say(async_session, main, "fichier monXprojet prêt", minutes=5)
    _say(async_session, main, "chemin 50\\% noté", minutes=6)
    _say(async_session, main, "chemin 50\\ ailleurs", minutes=7)
    await async_session.commit()

    async def found(term: str) -> list[str]:
        page = await search_discussions(async_session, user.id, term, limit=10)
        return [hit.content for hit in page.hits]

    either_width = ["Remise de 50% accordée", "Remise de 50％ appliquée"]
    assert await found("50％") == either_width
    assert await found("50%") == either_width
    assert await found("mon＿projet") == ["fichier mon_projet prêt"]
    # Folded to the escape character, the full-width backslash would hand `%` back.
    assert await found("50＼%") == ["chemin 50\\% noté"]


async def test_a_page_says_whether_more_follow_and_the_next_one_resumes_exactly(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-pages@test.local")
    for minute in range(5):
        _say(async_session, main, f"Devis numéro {minute}", minutes=minute)
    # Inside the paging window, matching nothing: never on any page.
    _say(async_session, main, "Sans rapport", minutes=2)
    # Two rows at the same instant: the primary key breaks the tie.
    _say(async_session, main, "Devis jumeau A", minutes=10)
    _say(async_session, main, "Devis jumeau B", minutes=10)
    await async_session.commit()

    pages = await _every_page(async_session, user.id, "devis", limit=3)
    seen = [words for page in pages for words in page]

    assert len(pages) == 3
    assert sorted(seen) == sorted(
        ["Devis jumeau A", "Devis jumeau B", *(f"Devis numéro {m}" for m in range(5))]
    )
    assert len(seen) == len(set(seen))


async def test_the_run_that_asks_is_not_its_own_answer(
    async_session: AsyncSession,
) -> None:
    """The question is archived before the run (ADR-117): it would be the first match."""
    user, main = await _account(async_session, "search-run@test.local")
    _say(async_session, main, "Le devis de la toiture", minutes=1, run_id="earlier-run")
    _say(async_session, main, "Retrouve le devis", minutes=2, run_id="this-run")
    _say(async_session, main, "Devis sans tour", minutes=3)
    await async_session.commit()

    page = await search_discussions(
        async_session, user.id, "devis", limit=10, excluding_run="this-run"
    )

    assert [hit.content for hit in page.hits] == [
        "Devis sans tour",
        "Le devis de la toiture",
    ]


async def test_a_blank_term_finds_nothing_rather_than_everything(
    async_session: AsyncSession,
) -> None:
    user, _main = await _account(async_session, "search-blank@test.local")

    with pytest.raises(ValueError):
        await search_discussions(async_session, user.id, "   ", limit=10)


async def test_an_account_with_no_match_gets_an_empty_page(
    async_session: AsyncSession,
) -> None:
    page = await search_discussions(async_session, uuid4(), "devis", limit=5)

    assert (page.hits, page.has_more) == ([], False)


# ---------------------------------------------------------------------------
# Every word of a search, in any order (ADR-417 amendment 2026-12-24)
# ---------------------------------------------------------------------------


async def test_every_word_must_be_there_in_any_order(
    async_session: AsyncSession,
) -> None:
    """A person recalls two words of something said; they are rarely side by side."""
    user, main = await _account(async_session, "search-every-word@test.local")
    _say(async_session, main, "Le devis de la toiture est arrivé", minutes=1)
    _say(
        async_session,
        main,
        "La TOITURE attend toujours son dévis",
        minutes=2,
        role="assistant",
    )
    _say(async_session, main, "Un devis pour l'hôtel", minutes=3)
    _say(async_session, main, "La toiture fuit", minutes=4)
    # What the history kept is read the same way: one statement over both.
    _kept(async_session, user, "Avant : toiture, puis devis", minutes=0, said_in=main.id)
    await async_session.commit()

    async def found(words: str) -> list[str]:
        page = await search_discussions(async_session, user.id, words, limit=10)
        return [hit.content for hit in page.hits]

    both = [
        "La TOITURE attend toujours son dévis",
        "Le devis de la toiture est arrivé",
        "Avant : toiture, puis devis",
    ]
    assert await found("devis toiture") == both
    assert await found("toiture   DEVIS") == both
    # The punctuation around a word says nothing of it.
    assert await found("« dévis », toiture !") == both
    # One word no message holds beside the others: nothing is found.
    assert await found("devis toiture hôtel") == []
    # One word alone reads as it always did.
    assert await found("hôtel") == ["Un devis pour l'hôtel"]


async def test_what_one_string_found_every_word_still_finds(
    async_session: AsyncSession,
) -> None:
    """The reading only ever widens: no search loses a message it found as ONE string.

    The oracle is the reading it replaces (``containing``, the whole search as a literal
    needle), asked of the same rows.
    """
    user, main = await _account(async_session, "search-widens@test.local")
    said = [
        "Le devis de la toiture est arrivé",
        "Devis, puis toiture (vendredi)",
        "Remise de 50% sur le devis",
        "Remise de 500 euros",
        "fichier mon_projet prêt",
        "fichier monXprojet prêt",
        "Rendez-vous à l’hôtel demain ?",
        "J'arrive à l'hotel - enfin !",
        "会议时间是三点",
        "a.b puis a et b",
        "La RÉUNION de lundi",
    ]
    for minute, words in enumerate(said):
        _say(async_session, main, words, minutes=minute)
    await async_session.commit()

    async def as_one_string(search: str) -> set[str]:
        rows = await async_session.scalars(
            select(ConversationMessage.content).where(
                ConversationMessage.conversation_id == main.id,
                containing(ConversationMessage.content, search),
            )
        )
        return set(rows)

    async def as_words(search: str) -> set[str]:
        page = await search_discussions(async_session, user.id, search, limit=50)
        return {hit.content for hit in page.hits}

    searches = [
        "devis",
        "devis de la toiture",
        "Devis, puis",
        "(vendredi)",
        "50%",
        "50% sur",
        "mon_projet",
        "l'hôtel",
        "l’hotel demain",
        "- enfin !",
        "?",
        "会议时间",
        "a.b",
        "réunion de lundi",
        "  toiture  ",
        "toiture devis",
    ]
    widened = 0
    for search in searches:
        one_string, words = await as_one_string(search), await as_words(search)
        assert one_string <= words, search
        widened += words > one_string
    # Not a vacuous property: the old reading found something, the new one found more.
    assert any([await as_one_string(search) for search in searches])
    assert widened > 0
    # And a wildcard typed stays the character it is, word by word.
    assert await as_words("50% sur") == {"Remise de 50% sur le devis"}
    assert await as_words("mon_projet prêt") == {"fichier mon_projet prêt"}


async def test_a_word_reads_alike_with_either_apostrophe(
    async_session: AsyncSession,
) -> None:
    """A phone writes « ’ », a keyboard « ' »: neither hides a word from the other."""
    user, main = await _account(async_session, "search-apostrophes@test.local")
    _say(async_session, main, "Rendez-vous à l’hôtel demain", minutes=1)
    _say(async_session, main, "J'arrive à l'hotel", minutes=2)
    await async_session.commit()

    async def found(words: str) -> list[str]:
        page = await search_discussions(async_session, user.id, words, limit=10)
        return [hit.content for hit in page.hits]

    either = ["J'arrive à l'hotel", "Rendez-vous à l’hôtel demain"]
    assert await found("l'hôtel") == either
    assert await found("l’hotel") == either


async def test_the_words_nothing_said_holds_are_named(
    async_session: AsyncSession,
) -> None:
    """An empty search says why: which of its words no message holds, as it was narrowed."""
    user, main = await _account(async_session, "search-never-said@test.local")
    _other, theirs = await _account(async_session, "search-never-said-theirs@test.local")
    _say(async_session, main, "Le devis est arrivé", minutes=1)
    _say(async_session, main, "La toiture est refaite", minutes=2, role="assistant")
    _kept(async_session, user, "On parlait de la véranda", minutes=0, said_in=main.id)
    _say(async_session, theirs, "Leur piscine", minutes=3)
    asked = "devis toiture véranda piscine"
    _say(async_session, main, f"Retrouve {asked}", minutes=4, run_id="this-run")
    await async_session.commit()

    assert await words_never_said(async_session, user.id, asked, excluding_run="this-run") == (
        "piscine",
    )
    # Its own question, archived before the run, holds every word it asks about.
    assert await words_never_said(async_session, user.id, asked) == ()
    # Narrowed as the search was: what LIA said is not what the person said…
    assert await words_never_said(
        async_session,
        user.id,
        "devis toiture",
        said_by=ExchangeAuthor.PERSON,
        excluding_run="this-run",
    ) == ("toiture",)
    # … and what was said before a period is not said in it.
    assert await words_never_said(
        async_session,
        user.id,
        "devis véranda",
        since=_T0 + timedelta(minutes=1),
        excluding_run="this-run",
    ) == ("véranda",)
    # … nor what was said from its end on: the upper bound is excluded.
    assert await words_never_said(
        async_session,
        user.id,
        "devis toiture",
        until=_T0 + timedelta(minutes=2),
        excluding_run="this-run",
    ) == ("toiture",)
    # A search that names no word is refused, as the search itself refuses it.
    with pytest.raises(ValueError):
        await words_never_said(async_session, user.id, "   ")
    # Every word held, though never together: nothing to name.
    assert (
        await words_never_said(async_session, user.id, "devis toiture", excluding_run="this-run")
        == ()
    )


async def test_a_history_switched_off_holds_no_word_for_a_search(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-never-said-off@test.local")
    user.exchange_history_enabled = False
    _say(async_session, main, "Le devis est arrivé", minutes=1)
    _kept(async_session, user, "On parlait de la véranda", minutes=0, said_in=main.id)
    await async_session.commit()

    assert await words_never_said(async_session, user.id, "devis véranda") == ("véranda",)


# ---------------------------------------------------------------------------
# What the exchange history kept of a discussion since reset or deleted (ADR-417)
# ---------------------------------------------------------------------------


async def test_what_outlived_its_discussion_is_found_beside_what_is_still_shown(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-outlived@test.local")
    _say(async_session, main, "Le devis du jour", minutes=9)
    # Said in Main before it was reset: its message is gone, the history kept its words.
    _kept(async_session, user, "Un devis d'avant", minutes=1, said_in=main.id)
    _kept(
        async_session,
        user,
        "Le devis est prêt.",
        minutes=2,
        said_in=main.id,
        author=ExchangeAuthor.LIA,
    )
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [(hit.content, hit.role, hit.in_discussion) for hit in page.hits] == [
        ("Le devis du jour", "user", True),
        ("Le devis est prêt.", "assistant", False),
        ("Un devis d'avant", "user", False),
    ]
    # A reset discussion is still there: what it said before keeps its name.
    assert {hit.conversation_kind for hit in page.hits} == {ConversationKind.MAIN}
    assert {hit.conversation_id for hit in page.hits} == {main.id}


async def test_a_message_the_chat_still_shows_is_found_once_as_the_chat_shows_it(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-once@test.local")
    card = '<div class="lia-response"><p>Le devis signé</p></div>'
    shown = _say(async_session, main, card, minutes=1, role="assistant")
    await async_session.flush()
    _kept(
        async_session,
        user,
        "Le devis signé",
        minutes=1,
        said_in=main.id,
        author=ExchangeAuthor.LIA,
        message_id=shown.id,
    )
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [(hit.message_id, hit.content, hit.in_discussion) for hit in page.hits] == [
        (shown.id, card, True)
    ]


async def test_what_a_deleted_discussion_said_is_found_without_its_name(
    async_session: AsyncSession,
) -> None:
    user, _main = await _account(async_session, "search-retired@test.local")
    gone = await _annex(async_session, user, "Travaux", deleted=True)
    _kept(async_session, user, "Le devis de la toiture", minutes=1, said_in=gone.id)
    _kept(async_session, user, "Un devis sans discussion", minutes=2, said_in=uuid4())
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == [
        "Un devis sans discussion",
        "Le devis de la toiture",
    ]
    for hit in page.hits:
        assert hit.in_discussion is False
        assert (
            hit.conversation_kind,
            hit.conversation_title,
            hit.conversation_revision,
        ) == (
            None,
            None,
            None,
        )


async def test_a_message_left_behind_under_a_deleted_discussion_never_hides_what_was_kept(
    async_session: AsyncSession,
) -> None:
    """The chat no longer shows such a message: the history's copy is the one found."""
    user, _main = await _account(async_session, "search-left-behind@test.local")
    gone = await _annex(async_session, user, "Supprimée", deleted=True)
    left = _say(async_session, gone, "<p>Un devis laissé là</p>", minutes=1, role="assistant")
    await async_session.flush()
    _kept(
        async_session,
        user,
        "Un devis laissé là",
        minutes=1,
        said_in=gone.id,
        author=ExchangeAuthor.LIA,
        message_id=left.id,
    )
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [(hit.content, hit.in_discussion) for hit in page.hits] == [
        ("Un devis laissé là", False)
    ]


async def test_a_history_switched_off_is_read_by_no_search(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-switched-off@test.local")
    user.exchange_history_enabled = False
    _say(async_session, main, "Le devis du jour", minutes=9)
    _kept(async_session, user, "Un devis d'avant", minutes=1, said_in=main.id)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == ["Le devis du jour"]


async def test_another_account_s_history_is_never_found(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-my-history@test.local")
    other, theirs = await _account(async_session, "search-their-history@test.local")
    _kept(async_session, user, "Mon devis d'avant", minutes=1, said_in=main.id)
    _kept(async_session, other, "Leur devis d'avant", minutes=2, said_in=theirs.id)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [hit.content for hit in page.hits] == ["Mon devis d'avant"]


async def test_an_exchange_never_takes_the_name_of_another_account_s_discussion(
    async_session: AsyncSession,
) -> None:
    """A kept row names a discussion of its own account, whatever identifier it holds."""
    user, _main = await _account(async_session, "search-own-names@test.local")
    other, _theirs = await _account(async_session, "search-other-names@test.local")
    private = await _annex(async_session, other, "Leur projet confidentiel")
    _kept(async_session, user, "Mon devis", minutes=1, said_in=private.id)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    (hit,) = page.hits
    assert (hit.content, hit.conversation_kind, hit.conversation_title) == (
        "Mon devis",
        None,
        None,
    )


async def test_the_author_narrows_what_is_shown_and_what_was_kept(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-author@test.local")
    _say(async_session, main, "Mon devis", minutes=4)
    _say(async_session, main, "Voici le devis", minutes=5, role="assistant")
    _kept(async_session, user, "Mon devis d'avant", minutes=1, said_in=main.id)
    _kept(
        async_session,
        user,
        "Le devis d'avant est prêt",
        minutes=2,
        said_in=main.id,
        author=ExchangeAuthor.LIA,
    )
    await async_session.commit()

    async def found(author: ExchangeAuthor) -> list[str]:
        page = await search_discussions(async_session, user.id, "devis", limit=10, said_by=author)
        return [hit.content for hit in page.hits]

    assert await found(ExchangeAuthor.PERSON) == ["Mon devis", "Mon devis d'avant"]
    assert await found(ExchangeAuthor.LIA) == [
        "Voici le devis",
        "Le devis d'avant est prêt",
    ]


async def test_a_period_narrows_both_sides_and_needs_no_word(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-period@test.local")
    _kept(async_session, user, "Avant la période", minutes=1, said_in=main.id)
    _kept(async_session, user, "Au début de la période", minutes=10, said_in=main.id)
    _say(async_session, main, "Dans la période", minutes=15)
    _say(async_session, main, "À sa fin, exclue", minutes=20)
    await async_session.commit()

    page = await search_discussions(
        async_session,
        user.id,
        None,
        limit=10,
        since=_T0 + timedelta(minutes=10),
        until=_T0 + timedelta(minutes=20),
    )

    assert [hit.content for hit in page.hits] == [
        "Dans la période",
        "Au début de la période",
    ]


@pytest.mark.parametrize("zone", ["Europe/Paris", "America/New_York"])
async def test_a_period_open_to_the_edges_of_the_calendar_finds_everything(
    async_session: AsyncSession, zone: str
) -> None:
    """A model writes « no end » 9999-12-31: the driver and the server read that bound too."""
    user, main = await _account(async_session, "search-edges@test.local")
    _kept(async_session, user, "Ce qui est gardé", minutes=1, said_in=main.id)
    _say(async_session, main, "Ce qui est montré", minutes=2)
    await async_session.commit()
    since, until = period_bounds(
        "0001-01-01", "9999-12-31", ZoneInfo(zone), now=_T0, default_days=None
    )

    page = await search_discussions(
        async_session, user.id, None, limit=10, since=since, until=until
    )

    assert [hit.content for hit in page.hits] == ["Ce qui est montré", "Ce qui est gardé"]


async def test_pages_run_across_both_sides_in_one_order(
    async_session: AsyncSession,
) -> None:
    """Two messages of one instant straddle a page: the identifier alone orders them.

    Twice, once with the shown message first and once with the kept one first: an order
    that stopped at the instant would serve one of the two pairs in the order its rows
    happen to be read, and the next page would lose a message.
    """
    user, main = await _account(async_session, "search-both-pages@test.local")
    _say(async_session, main, "Devis 50", minutes=50)
    _kept(async_session, user, "Devis 45", minutes=45, said_in=main.id)
    # Pair A ends page one: the kept message holds the greater identifier, it comes first.
    _say(async_session, main, "Devis A montré", minutes=40, message_id=UUID(int=10))
    _kept(
        async_session,
        user,
        "Devis A gardé",
        minutes=40,
        said_in=main.id,
        message_id=UUID(int=20),
    )
    _kept(async_session, user, "Devis 35", minutes=35, said_in=main.id)
    # Pair B ends page two: this time the shown message holds the greater identifier.
    _kept(
        async_session,
        user,
        "Devis B gardé",
        minutes=30,
        said_in=main.id,
        message_id=UUID(int=30),
    )
    _say(async_session, main, "Devis B montré", minutes=30, message_id=UUID(int=40))
    for minute in (2, 1, 0):
        _say(async_session, main, f"Devis {minute}", minutes=minute)
    await async_session.commit()

    pages = await _every_page(async_session, user.id, "devis", limit=3)

    assert pages == [
        ["Devis 50", "Devis 45", "Devis A gardé"],
        ["Devis A montré", "Devis 35", "Devis B montré"],
        ["Devis B gardé", "Devis 2", "Devis 1"],
        ["Devis 0"],
    ]


async def test_the_run_that_asks_is_left_out_of_the_history_too(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-run-kept@test.local")
    _kept(
        async_session,
        user,
        "Retrouve le devis",
        minutes=2,
        said_in=main.id,
        run_id="this-run",
    )
    _kept(
        async_session,
        user,
        "Le devis d'hier",
        minutes=1,
        said_in=main.id,
        run_id="earlier",
    )
    await async_session.commit()

    page = await search_discussions(
        async_session, user.id, "devis", limit=10, excluding_run="this-run"
    )

    assert [hit.content for hit in page.hits] == ["Le devis d'hier"]


async def test_a_routine_s_replayed_instruction_is_marked_on_both_sides(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-routine@test.local")
    _say(async_session, main, "Devis du matin, rejoué", minutes=4, automated=True)
    _say(async_session, main, "Devis tapé", minutes=3)
    _kept(
        async_session,
        user,
        "Devis d'avant, rejoué",
        minutes=2,
        said_in=main.id,
        automated=True,
    )
    _kept(async_session, user, "Devis d'avant, tapé", minutes=1, said_in=main.id)
    await async_session.commit()

    page = await search_discussions(async_session, user.id, "devis", limit=10)

    assert [(hit.content, hit.automated) for hit in page.hits] == [
        ("Devis du matin, rejoué", True),
        ("Devis tapé", False),
        ("Devis d'avant, rejoué", True),
        ("Devis d'avant, tapé", False),
    ]


async def test_the_position_of_a_message_resumes_a_search_right_after_it(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "search-position@test.local")
    _say(async_session, main, "Devis trois", minutes=3)
    middle = _kept(async_session, user, "Devis deux", minutes=2, said_in=main.id)
    oldest = _say(async_session, main, "Devis un", minutes=1)
    await async_session.commit()

    position = await position_of(async_session, user.id, middle.message_id)

    assert position == Keyset(at=_T0 + timedelta(minutes=2), id=middle.message_id)
    page = await search_discussions(async_session, user.id, "devis", limit=10, before=position)
    assert [hit.content for hit in page.hits] == ["Devis un"]
    # A message the chat still shows has its position too.
    assert await position_of(async_session, user.id, oldest.id) == Keyset(
        at=_T0 + timedelta(minutes=1), id=oldest.id
    )


async def test_a_message_the_account_does_not_hold_has_no_position(
    async_session: AsyncSession,
) -> None:
    user, _main = await _account(async_session, "search-position-mine@test.local")
    other, theirs = await _account(async_session, "search-position-theirs@test.local")
    shown = _say(async_session, theirs, "Leur devis", minutes=1)
    held = _kept(async_session, other, "Leur devis d'avant", minutes=2, said_in=theirs.id)
    await async_session.commit()

    assert await position_of(async_session, user.id, shown.id) is None
    assert await position_of(async_session, user.id, held.message_id) is None
    assert await position_of(async_session, user.id, uuid4()) is None


# ---------------------------------------------------------------------------
# Reading around a message, in the discussion it was said in (ADR-417)
# ---------------------------------------------------------------------------


async def test_reading_around_a_message_gives_what_was_said_before_and_after_it(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "around-both@test.local")
    trip = await _annex(async_session, user, "Voyage")
    kept = [
        _kept(async_session, user, f"Avant {minute}", minutes=minute, said_in=main.id)
        for minute in range(1, 5)
    ]
    anchor = kept[2]  # « Avant 3 »
    _say(async_session, main, "Après la remise à zéro", minutes=6, role="assistant")
    _say(async_session, main, "Encore après", minutes=7)
    # Said meanwhile in another discussion: never part of this one's surroundings.
    _say(async_session, trip, "Ailleurs, au même moment", minutes=3)
    _say(async_session, main, "Caché", minutes=5, hidden=True)
    await async_session.commit()

    around = await read_around(async_session, user.id, anchor.message_id, span=2)

    assert around is not None
    assert [hit.content for hit in around.hits] == [
        "Avant 1",
        "Avant 2",
        "Avant 3",
        "Avant 4",
        "Après la remise à zéro",
    ]
    assert around.anchor == anchor.message_id
    # Nothing was said before « Avant 1 »; « Encore après » follows the last one read.
    assert (around.earlier, around.later) == (False, True)


async def test_reading_around_says_when_more_was_said_before(
    async_session: AsyncSession,
) -> None:
    user, main = await _account(async_session, "around-earlier@test.local")
    rows = [
        _say(async_session, main, f"Message {minute}", minutes=minute) for minute in range(1, 6)
    ]
    await async_session.commit()

    around = await read_around(async_session, user.id, rows[-1].id, span=2)

    assert around is not None
    assert [hit.content for hit in around.hits] == [
        "Message 3",
        "Message 4",
        "Message 5",
    ]
    assert (around.earlier, around.later) == (True, False)


async def test_reading_around_a_message_of_another_account_reads_nothing(
    async_session: AsyncSession,
) -> None:
    user, _main = await _account(async_session, "around-mine@test.local")
    other, theirs = await _account(async_session, "around-theirs@test.local")
    shown = _say(async_session, theirs, "Leur message", minutes=1)
    held = _kept(async_session, other, "Leur échange d'avant", minutes=2, said_in=theirs.id)
    await async_session.commit()

    assert await read_around(async_session, user.id, shown.id, span=2) is None
    assert await read_around(async_session, user.id, held.message_id, span=2) is None
    assert await read_around(async_session, user.id, uuid4(), span=2) is None

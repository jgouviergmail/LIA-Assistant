"""What a routine watching the News reads, on the feed's own statement (ADR-322).

The evaluator's unit tests replace the door; only a server proves what the door
means: the filter a routine keeps is a needle the feed's search accepts, it finds
the account's own prepared articles and nobody else's, and News the operator
withdrew — or a person with no source — reads « not configured », never « nothing
matches ».
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.briefing import news_card
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.news.translation.evidence import TITLE_BLOCK
from src.domains.news.translation.schemas import NewsFigureMark
from src.infrastructure.scheduler.condition_evaluators import CONDITION_EVALUATORS
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import person

pytestmark = pytest.mark.integration


@pytest.fixture
def operator_switch(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> dict[str, bool]:
    """The card's readers on this test's transaction, and the operator's switch in hand."""
    switch = {"on": True}

    @asynccontextmanager
    async def snapshot() -> AsyncIterator[AsyncSession]:
        yield db_session

    async def enabled(capability: object) -> bool:
        return switch["on"]

    monkeypatch.setattr(news_card, "news_snapshot", snapshot)
    monkeypatch.setattr(news_card, "is_capability_enabled", enabled)
    return switch


async def test_a_watch_finds_the_accounts_own_prepared_articles_holding_the_words(
    db_session: AsyncSession, operator_switch: dict[str, bool]
) -> None:
    owner = await person(db_session)
    owner.language = "fr"
    stranger = await person(db_session)
    await projected(db_session, owner.id, 0, "Accord sur le climat à Paris")
    await projected(db_session, owner.id, 1, "Résultats de la Ligue 1")
    # Collected, not prepared in the person's language yet: no words to match.
    await projected(db_session, owner.id, 2, None)
    await projected(db_session, stranger.id, 3, "Climat : ailleurs")
    await db_session.flush()

    page = await news_card.fetch_news_matches(
        user_id=owner.id, language="fr", search="CLIMAT", limit=20
    )
    assert [item.title for item in page.items] == ["Accord sur le climat à Paris"]

    # The stored filter as a routine keeps it, one fact per article.
    verdict = await CONDITION_EVALUATORS["news_match"](
        owner, {"type": "news_match", "query": " climat "}
    )
    assert [fact.label for fact in verdict.facts] == ["Accord sur le climat à Paris"]
    assert verdict.note_for(verdict.keys) == "New articles: Accord sur le climat à Paris"


async def test_a_match_whose_title_holds_a_figure_in_doubt_is_noted_as_such(
    db_session: AsyncSession, operator_switch: dict[str, bool]
) -> None:
    owner = await person(db_session)
    owner.language = "fr"
    title = "Climat : 12 000 mesures"
    doubt = NewsFigureMark(block_id=TITLE_BLOCK, original="気候：千二百の測定")
    await projected(db_session, owner.id, 0, title, marks=(doubt,))
    await db_session.flush()

    verdict = await CONDITION_EVALUATORS["news_match"](
        owner, {"type": "news_match", "query": "climat"}
    )

    note = verdict.note_for(verdict.keys)
    assert note is not None and note.startswith(f"New articles: {title} (")
    assert "not verified" in note


async def test_a_watch_reads_the_newest_matches_up_to_its_bound(
    db_session: AsyncSession, operator_switch: dict[str, bool]
) -> None:
    owner = await person(db_session)
    for index in range(3):
        # ``projected`` observes each article one minute before the one before it.
        await projected(db_session, owner.id, index, f"Climat {index}")
    await db_session.flush()

    page = await news_card.fetch_news_matches(
        user_id=owner.id, language="fr", search="climat", limit=2
    )

    assert [item.title for item in page.items] == ["Climat 0", "Climat 1"]
    assert page.total == 3


async def test_news_withdrawn_or_never_set_up_is_not_configured_never_no_match(
    db_session: AsyncSession, operator_switch: dict[str, bool]
) -> None:
    owner = await person(db_session)
    # No source chosen yet: something the person can do.
    with pytest.raises(ConnectorNotConfiguredError) as unset:
        await news_card.fetch_news_matches(
            user_id=owner.id, language="fr", search="climat", limit=20
        )
    assert unset.value.error_code == "news_sources_not_configured"

    await projected(db_session, owner.id, 0, "Accord sur le climat")
    await db_session.flush()
    operator_switch["on"] = False
    # The records are kept, the capability is gone: a check reads none of them.
    with pytest.raises(ConnectorNotConfiguredError) as withdrawn:
        await news_card.fetch_news_matches(
            user_id=owner.id, language="fr", search="climat", limit=20
        )
    assert withdrawn.value.error_code == "connector_not_configured"

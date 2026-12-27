"""The instance's search as a bench asks it: of whom, and what nobody answered (lot 0).

A bench asks within the hour what a person asks in a month, and the public engines then
refuse the instance's address. What is proven here is that the bench can ask another of
them by name, in its own process, and that it never takes their refusal for the work's.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from scripts.missions import searches
from src.domains.connectors.clients.searxng_client import SearXNGAnswer, SearXNGClient

pytestmark = pytest.mark.unit

LINK = {"url": "https://example.org/passport", "title": "Passport"}


@pytest.fixture
def searxng(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The instance's search: it keeps what it is asked and answers what it is told."""
    service = SimpleNamespace(asked=[], answer=SearXNGAnswer(), failure=None)

    async def search(_client: SearXNGClient, query: str, **told: Any) -> SearXNGAnswer:
        service.asked.append((query, told))
        if service.failure is not None:
            raise service.failure
        return service.answer

    monkeypatch.setattr(SearXNGClient, "search", search)
    return service


async def test_the_engines_named_are_asked_in_the_service_s_own_syntax(
    searxng: SimpleNamespace,
) -> None:
    with searches.searched_on(["yahoo", "google cse"], searches.SearchTally()):
        await SearXNGClient().search("renew a passport", language="en", news=True)

    # The rest of the request is the product's: only whom it is asked of changes.
    told = {"language": "en", "news": True}
    assert searxng.asked == [("!yahoo !google_cse renew a passport", told)]


async def test_with_none_named_the_instance_is_asked_as_it_is_and_still_counted(
    searxng: SimpleNamespace,
) -> None:
    searxng.answer = SearXNGAnswer(unresponsive_engines=[("brave", "too many requests")])
    tally = searches.SearchTally()

    with searches.searched_on([], tally):
        await SearXNGClient().search("renew a passport", language="en")

    assert searxng.asked == [("renew a passport", {"language": "en"})]
    assert tally == searches.SearchTally(asked=1, unanswered=1)


async def test_outside_the_block_the_search_is_the_instance_s_again(
    searxng: SimpleNamespace,
) -> None:
    tally = searches.SearchTally()
    with searches.searched_on(["yahoo"], tally):
        pass

    await SearXNGClient().search("renew a passport", language="en")

    assert searxng.asked == [("renew a passport", {"language": "en"})]
    assert tally.asked == 0


@pytest.mark.parametrize(
    ("links", "refusing", "unanswered"),
    [
        pytest.param([], [("brave", "too many requests")], 1, id="nobody answered"),
        pytest.param([], [], 0, id="asked, and nothing was found"),
        pytest.param([LINK], [("brave", "too many requests")], 0, id="the others answered"),
    ],
)
async def test_a_search_nobody_answered_is_told_from_one_that_found_nothing(
    searxng: SimpleNamespace,
    links: list[dict[str, str]],
    refusing: list[tuple[str, str]],
    unanswered: int,
) -> None:
    searxng.answer = SearXNGAnswer(results=links, unresponsive_engines=refusing)
    tally = searches.SearchTally()

    with searches.searched_on(["brave"], tally):
        answer = await SearXNGClient().search("renew a passport", language="en")

    # The run reads what the product reads: the bench counts, it answers in nobody's place.
    assert answer is searxng.answer
    assert tally == searches.SearchTally(asked=1, unanswered=unanswered)


async def test_a_search_that_failed_is_counted_and_still_fails(
    searxng: SimpleNamespace,
) -> None:
    searxng.failure = httpx.ConnectTimeout("late")
    tally = searches.SearchTally()

    with (
        searches.searched_on(["yahoo"], tally),
        pytest.raises(httpx.ConnectTimeout),
    ):
        await SearXNGClient().search("renew a passport", language="en")

    assert tally == searches.SearchTally(asked=1, unanswered=1)


async def test_the_engines_of_the_instance_are_read_from_its_own_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A name nobody knows would be searched as a word of the query.
    asked: list[str] = []

    def config(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json={"engines": [{"name": "yahoo"}, {"name": "google cse"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(config))
    monkeypatch.setattr(searches.httpx, "AsyncClient", lambda **_told: client)
    monkeypatch.setitem(searches.settings.__dict__, "searxng_url", "http://searxng:8080/")

    assert await searches.engines_of_the_instance() == {"yahoo", "google cse"}
    assert asked == ["/config"]

"""One search over every memory the person holds, on PostgreSQL (owner request 2026-12-12).

The memory screen searches the four memories at once — the rules and directives, the facts
that last, the facts that pass, what was said (the exchange history) — and LIA's journal,
the way the chat's search reads words (case- and accent-insensitive, wildcards literal).
Each part answers a page of its matches, the newest first, beside the EXACT count of them
all (ADR-185); a part is paged further on its own. The folding, the counts and the order
are SQL, so they are proven where they run.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import CONVERSATION_SEARCH_MAX_LENGTH, CONVERSATION_SEARCH_MIN_LENGTH
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.journals.models import JournalEntry
from src.domains.memories.models import Memory
from src.domains.memories.router import router
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


@asynccontextmanager
async def _client(async_session: AsyncSession, user: User) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: async_session
    app.dependency_overrides[get_current_active_session] = lambda: user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


async def _account(session: AsyncSession, name: str) -> User:
    user = User(email=f"{name}-{uuid4().hex[:6]}@test.local", hashed_password="x", is_active=True)
    session.add(user)
    await session.flush()
    return user


def _memory(
    owner: User,
    content: str,
    *,
    minutes: int,
    category: str = "event",
    pinned: bool = False,
    **fields: object,
) -> Memory:
    return Memory(
        user_id=owner.id,
        content=content,
        category=category,
        pinned=pinned,
        created_at=_NOW - timedelta(minutes=minutes),
        **fields,
    )


def _said(owner: User, words: str, *, minutes: int) -> ExchangeRecord:
    return ExchangeRecord(
        user_id=owner.id,
        message_id=uuid4(),
        conversation_id=uuid4(),
        author=ExchangeAuthor.PERSON,
        automated=False,
        words=words,
        written_at=_NOW - timedelta(minutes=minutes),
    )


def _noted(owner: User, title: str, content: str, *, minutes: int, status: str = "active"):
    return JournalEntry(
        user_id=owner.id,
        theme="self_reflection",
        title=title,
        content=content,
        mood="reflective",
        source="conversation",
        level="L1",
        confidence="medium",
        status=status,
        created_at=_NOW - timedelta(minutes=minutes),
    )


def _contents(part: dict) -> list[str]:
    return [item.get("content") or item.get("words") or item.get("title") for item in part["items"]]


async def test_one_search_reads_every_memory_with_exact_counts(async_session: AsyncSession):
    owner, other = await _account(async_session, "owner"), await _account(async_session, "other")
    async_session.add_all(
        [
            _memory(
                owner,
                "Toujours me tutoyer quand on parle de vélo",
                minutes=5,
                category="procedural",
                pinned=True,
            ),
            _memory(owner, "Me répondre en anglais", minutes=6, category="procedural", pinned=True),
            # A directive whatever its row's pin says (ADR-415), and found by its topic.
            _memory(
                owner,
                "Ne jamais me presser le matin",
                minutes=7,
                category="procedural",
                pinned=False,
                trigger_topic="vélo",
            ),
            _memory(owner, "Mon VÉLO est un gravel bleu", minutes=10, pinned=True),
            _memory(owner, "Je fais du velo le dimanche", minutes=12, pinned=True),
            _memory(owner, "Ma sœur s'appelle Marie", minutes=13, pinned=True),
            _memory(
                owner,
                "Rendez-vous chez le dentiste mardi",
                minutes=14,
                usage_nuance="pas de vélo ce jour-là",
            ),
            _memory(owner, "Acheter du pain", minutes=15),
            # Forgotten: out of the live set, as on the screen's parts.
            _memory(owner, "Ancien vélo vendu", minutes=20, invalidated_at=_NOW, forgotten=True),
            _memory(other, "Le vélo de quelqu'un d'autre", minutes=1, pinned=True),
            _said(owner, "Je vais réparer mon vélo ce soir", minutes=30),
            _said(owner, "Le VELO est réparé", minutes=31),
            _said(owner, "Quel temps fera-t-il ?", minutes=32),
            _said(other, "Mon vélo à moi", minutes=33),
            _noted(owner, "Le vélo compte", "Il parle souvent de sorties.", minutes=40),
            _noted(
                owner, "Sorties", "Ses sorties à vélo le détendent.", minutes=41, status="archived"
            ),
            _noted(owner, "Travail", "Il travaille tard.", minutes=42),
            _noted(other, "Vélo d'un autre", "rien", minutes=43),
        ]
    )
    await async_session.flush()

    async with _client(async_session, owner) as client:
        response = await client.get("/memories/search", params={"q": "velo"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["query"] == "velo"
    assert {
        part: body[part]["total"]
        for part in ("directives", "lasting", "passing", "exchanges", "journal")
    } == {
        "directives": 2,
        "lasting": 2,
        "passing": 1,
        "exchanges": 2,
        "journal": 2,
    }
    assert _contents(body["directives"]) == [
        "Toujours me tutoyer quand on parle de vélo",
        "Ne jamais me presser le matin",
    ]
    assert _contents(body["lasting"]) == [
        "Mon VÉLO est un gravel bleu",
        "Je fais du velo le dimanche",
    ]
    # Found by its nuance, which the row shows.
    assert _contents(body["passing"]) == ["Rendez-vous chez le dentiste mardi"]
    assert _contents(body["exchanges"]) == [
        "Je vais réparer mon vélo ce soir",
        "Le VELO est réparé",
    ]
    assert [item["title"] for item in body["journal"]["items"]] == ["Le vélo compte", "Sorties"]
    assert [item["status"] for item in body["journal"]["items"]] == ["active", "archived"]


async def test_a_part_is_paged_on_its_own_and_keeps_its_exact_total(async_session: AsyncSession):
    owner = await _account(async_session, "pages")
    async_session.add_all(
        [_memory(owner, f"Course à pied numéro {index}", minutes=index) for index in range(5)]
        + [_said(owner, f"course numéro {index}", minutes=100 + index) for index in range(3)]
        + [_noted(owner, f"Course {index}", "texte", minutes=200 + index) for index in range(3)]
    )
    await async_session.flush()

    async with _client(async_session, owner) as client:
        first = (await client.get("/memories/search", params={"q": "course", "limit": 2})).json()
        passing = [
            (
                await client.get(
                    "/memories/search/passing", params={"q": "course", "limit": 2, "offset": offset}
                )
            ).json()
            for offset in (2, 4)
        ]
        exchanges = (
            await client.get(
                "/memories/search/exchanges", params={"q": "course", "limit": 2, "offset": 2}
            )
        ).json()
        journal = (
            await client.get(
                "/memories/search/journal", params={"q": "course", "limit": 2, "offset": 2}
            )
        ).json()

    assert first["passing"]["total"] == 5 and len(first["passing"]["items"]) == 2
    assert _contents(first["passing"]) == ["Course à pied numéro 0", "Course à pied numéro 1"]
    assert [_contents(page) for page in passing] == [
        ["Course à pied numéro 2", "Course à pied numéro 3"],
        ["Course à pied numéro 4"],
    ]
    assert all(page["total"] == 5 for page in passing)
    assert exchanges == {"items": exchanges["items"], "total": 3}
    assert _contents(exchanges) == ["course numéro 2"]
    assert [item["title"] for item in journal["items"]] == ["Course 2"] and journal["total"] == 3


async def test_the_words_typed_are_literal_never_wildcards(async_session: AsyncSession):
    owner = await _account(async_session, "literal")
    async_session.add_all(
        [
            _memory(owner, "Budget 100% bio", minutes=1),
            _memory(owner, "Budget 1000 euros", minutes=2),
            _memory(owner, "fichier mon_projet", minutes=3),
            _memory(owner, "fichier monXprojet", minutes=4),
        ]
    )
    await async_session.flush()

    async with _client(async_session, owner) as client:
        percent = (await client.get("/memories/search", params={"q": "100%"})).json()
        underscore = (await client.get("/memories/search", params={"q": "mon_p"})).json()

    assert _contents(percent["passing"]) == ["Budget 100% bio"]
    assert _contents(underscore["passing"]) == ["fichier mon_projet"]


async def test_every_word_is_looked_for_across_what_a_row_shows(async_session: AsyncSession):
    """Every word of the search, in any order (ADR-417 amendment 2026-12-24).

    A memory row shows its text, its nuance and its topic, a journal entry its title and
    its content: a word in one and another in the other are both in what the person
    reads. A word is never made of the end of one and the start of the next.
    """
    owner = await _account(async_session, "words")
    async_session.add_all(
        [
            _memory(
                owner,
                "Mon vélo est un gravel bleu",
                minutes=1,
                trigger_topic="sorties du dimanche",
            ),
            _memory(
                owner,
                "Je vends mon vélo",
                minutes=2,
                usage_nuance="ne pas en reparler le dimanche",
            ),
            _memory(owner, "Mon vélo de route", minutes=3),
            _memory(owner, "Fin de semaine", minutes=4, trigger_topic="dimanche"),
            # « gra » ends its text, « vel » starts its topic: no row shows « gravel ».
            _memory(owner, "Une roue de gra", minutes=5, trigger_topic="vel neuf"),
            _said(owner, "Dimanche je sors le vélo", minutes=10),
            _said(owner, "Le vélo est prêt", minutes=11),
            _noted(owner, "Vélo", "Il roule le dimanche.", minutes=20),
            _noted(owner, "Vélo", "Il aime rouler.", minutes=21),
        ]
    )
    await async_session.flush()

    async with _client(async_session, owner) as client:
        both = (await client.get("/memories/search", params={"q": "dimanche, vélo"})).json()
        cut = (await client.get("/memories/search", params={"q": "gravel"})).json()

    assert _contents(both["passing"]) == ["Mon vélo est un gravel bleu", "Je vends mon vélo"]
    assert {part: both[part]["total"] for part in ("passing", "exchanges", "journal")} == {
        "passing": 2,
        "exchanges": 1,
        "journal": 1,
    }
    assert _contents(both["exchanges"]) == ["Dimanche je sors le vélo"]
    assert [item["content"] for item in both["journal"]["items"]] == ["Il roule le dimanche."]
    assert _contents(cut["passing"]) == ["Mon vélo est un gravel bleu"]


@pytest.mark.parametrize(
    "query",
    [
        " " * CONVERSATION_SEARCH_MIN_LENGTH,
        "a" * (CONVERSATION_SEARCH_MIN_LENGTH - 1),
        "a" * (CONVERSATION_SEARCH_MAX_LENGTH + 1),
    ],
)
async def test_a_search_outside_its_published_bounds_is_refused(
    async_session: AsyncSession, query: str
):
    owner = await _account(async_session, "bounds")
    async with _client(async_session, owner) as client:
        whole = await client.get("/memories/search", params={"q": query})
        part = await client.get("/memories/search/lasting", params={"q": query})
    assert whole.status_code == 422 and part.status_code == 422


@pytest.mark.parametrize("offset", [-1, 10**20])
async def test_an_offset_the_database_cannot_read_is_refused(
    async_session: AsyncSession, offset: int
):
    """Past int64 the driver used to raise mid-query: a 500 where the caller is at fault."""
    owner = await _account(async_session, "offset")
    async with _client(async_session, owner) as client:
        responses = [
            await client.get(path, params={"q": "velo", "offset": offset})
            for path in (
                "/memories/search/passing",
                "/memories/search/exchanges",
                "/memories/search/journal",
            )
        ]
    assert [response.status_code for response in responses] == [422, 422, 422]


async def test_an_unknown_part_is_refused(async_session: AsyncSession):
    owner = await _account(async_session, "unknown")
    async with _client(async_session, owner) as client:
        response = await client.get("/memories/search/everything", params={"q": "velo"})
    assert response.status_code == 422


async def test_the_memory_list_publishes_the_search_bounds(async_session: AsyncSession):
    owner = await _account(async_session, "published")
    async with _client(async_session, owner) as client:
        body = (await client.get("/memories")).json()
    assert body["search_min_chars"] == CONVERSATION_SEARCH_MIN_LENGTH
    assert body["search_max_chars"] == CONVERSATION_SEARCH_MAX_LENGTH

"""The Composio catalogue as the person sees it: cached per account, read exactly.

A page and its counts come from ONE filtered reading of the whole catalogue: the total is
exact, the categories are counted over everything (ADR-185). Each toolkit says how it
connects and where the person stands with it; a logo is shown only from the vendor's
logo host.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.domains.connectors.clients.composio_models import (
    ComposioError,
    ComposioErrorCode,
    ComposioToolkit,
)
from src.domains.user_mcp.composio import catalogue
from src.domains.user_mcp.composio.catalogue import CatalogueQuery, catalogue_page

pytestmark = pytest.mark.unit


def _kit(slug: str, **over: Any) -> ComposioToolkit:
    values: dict[str, Any] = {
        "slug": slug,
        "name": slug.title(),
        "description": f"{slug} things",
        "logo": f"https://logos.composio.dev/api/{slug}",
        "categories": ("productivity",),
        "auth_schemes": ("OAUTH2",),
        "managed_auth_schemes": ("OAUTH2",),
        **over,
    }
    return ComposioToolkit(**values)


KITS = (
    _kit("gmail", categories=("email",)),
    _kit("slack", categories=("communication",)),
    _kit("spotify", managed_auth_schemes=(), categories=("music",)),
    _kit(
        "telegram",
        auth_schemes=("API_KEY",),
        managed_auth_schemes=(),
        categories=("communication",),
    ),
    _kit(
        "hackernews",
        auth_schemes=("NO_AUTH",),
        managed_auth_schemes=(),
        no_auth=True,
        logo="https://evil.example/x.png",
    ),
)


def _row(slug: str, *, status: str = "active", enabled: bool = True) -> Any:
    return SimpleNamespace(id=uuid4(), managed_item=slug, status=status, is_enabled=enabled)


def test_every_toolkit_says_how_it_connects() -> None:
    kinds = {
        item.slug: item.connection for item in catalogue_page(KITS, [], CatalogueQuery()).items
    }

    assert kinds == {
        "gmail": "managed",
        "slack": "managed",
        "spotify": "setup",
        "telegram": "credentials",
        "hackernews": "none",
    }


def test_where_the_person_stands_with_each() -> None:
    rows = [_row("gmail"), _row("slack", enabled=False), _row("telegram", status="auth_required")]

    states = {item.slug: item.state for item in catalogue_page(KITS, rows, CatalogueQuery()).items}

    assert states == {
        "gmail": "connected",
        "slack": "disabled",
        "spotify": "available",
        "telegram": "pending",
        "hackernews": "available",
    }


def test_a_page_its_exact_total_and_counts_over_everything() -> None:
    page = catalogue_page(KITS, [], CatalogueQuery(category="communication", offset=0, limit=1))

    assert [item.slug for item in page.items] == ["slack"]
    assert page.total == 2
    assert {c.name: c.count for c in page.categories} == {
        "communication": 2,
        "email": 1,
        "music": 1,
        "productivity": 1,
    }


def test_the_search_reads_name_slug_and_description_whatever_the_case() -> None:
    assert [i.slug for i in catalogue_page(KITS, [], CatalogueQuery(query="TELEG")).items] == [
        "telegram"
    ]
    assert [
        i.slug for i in catalogue_page(KITS, [], CatalogueQuery(query="spotify THINGS")).items
    ] == ["spotify"]


def test_the_state_filter_reads_the_person_s_servers() -> None:
    page = catalogue_page(KITS, [_row("gmail")], CatalogueQuery(state="connected"))

    assert [item.slug for item in page.items] == ["gmail"]
    assert page.items[0].server_id is not None


def test_a_logo_only_from_the_vendor_s_logo_host() -> None:
    logos = {item.slug: item.logo for item in catalogue_page(KITS, [], CatalogueQuery()).items}

    assert logos["gmail"] == "https://logos.composio.dev/api/gmail"
    assert logos["hackernews"] is None


class _Redis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.store[key], self.ttl[key] = value, ex or 0
        return True


async def test_the_catalogue_is_read_once_then_served_from_the_account_s_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings

    redis = _Redis()
    reads: list[str | None] = []

    class _Client:
        async def list_toolkits(self) -> tuple[ComposioToolkit, ...]:
            reads.append("all")
            return tuple(KITS)

        async def close(self) -> None:
            return None

    async def client_for(account_id: Any) -> _Client:
        return _Client()

    async def cache() -> _Redis:
        return redis

    monkeypatch.setattr(catalogue, "client_for", client_for)
    monkeypatch.setattr(catalogue, "get_redis_cache", cache)
    owner = uuid4()

    first = await catalogue.read_toolkits(owner)
    second = await catalogue.read_toolkits(owner)

    assert [kit.slug for kit in first] == [kit.slug for kit in KITS] == [k.slug for k in second]
    assert reads == ["all"]
    (key,) = redis.store
    assert key.endswith(str(owner))
    assert redis.ttl[key] == settings.composio_catalogue_cache_ttl_seconds
    assert json.loads(redis.store[key])[0]["slug"] == "gmail"


async def test_a_vendor_failure_caches_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    redis = _Redis()
    attempts: list[int] = []

    class _Client:
        async def list_toolkits(self) -> tuple[ComposioToolkit, ...]:
            attempts.append(1)
            raise ComposioError(ComposioErrorCode.UNAVAILABLE)

        async def close(self) -> None:
            return None

    async def client_for(account_id: Any) -> _Client:
        return _Client()

    async def cache() -> _Redis:
        return redis

    monkeypatch.setattr(catalogue, "client_for", client_for)
    monkeypatch.setattr(catalogue, "get_redis_cache", cache)

    for _ in range(2):
        with pytest.raises(ComposioError):
            await catalogue.read_toolkits(uuid4())

    assert redis.store == {} and len(attempts) == 2

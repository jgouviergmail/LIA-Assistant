"""The settings routes of the person's grants, end to end on PostgreSQL (ADR-418)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.authority.acts import Act, Target, TargetKind
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_ROUTE = "/api/v1/act-authorizations"


@pytest.fixture(autouse=True)
def _switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)


async def test_a_typed_grant_is_normalised_listed_and_revoked(
    authenticated_client: tuple[AsyncClient, User],
) -> None:
    client, _user = authenticated_client

    created = await client.post(
        _ROUTE,
        json={"act": "mail", "target_kind": "address", "target": " Alice <ALICE@example.com>"},
    )
    assert created.status_code == 201
    grant = created.json()
    assert (grant["act"], grant["target"], grant["granted_from"]) == (
        "mail",
        "alice@example.com",
        "settings",
    )

    again = await client.post(
        _ROUTE, json={"act": "mail", "target_kind": "address", "target": "alice@example.com"}
    )
    assert again.json()["id"] == grant["id"]

    page = (await client.get(_ROUTE)).json()
    assert page["enabled"] is True and page["total"] == 1
    assert [g["id"] for g in page["grants"]] == [grant["id"]]
    assert {"act": "reminder", "target_kinds": ["own"]} in page["acts"]
    assert {"act": "event", "target_kinds": ["address", "own"]} in page["acts"]
    # The vocabulary's own order, writing first — never an alphabetical one.
    assert [entry["act"] for entry in page["acts"]] == [act.value for act in Act]

    revoked = await client.delete(f"{_ROUTE}/{grant['id']}")
    assert revoked.status_code == 204
    assert (await client.get(_ROUTE)).json()["total"] == 0
    assert (await client.delete(f"{_ROUTE}/{grant['id']}")).status_code == 404


@pytest.mark.parametrize(
    ("body", "error_type"),
    [
        (
            {"act": "mail", "target_kind": "phone", "target": "+33612345678"},
            "act_target_kind_not_taken",
        ),
        ({"act": "mail", "target_kind": "address", "target": "alice"}, "act_target_unreadable"),
        ({"act": "sms", "target_kind": "phone", "target": "call me"}, "act_target_unreadable"),
    ],
)
async def test_what_names_no_target_of_the_act_is_refused_and_said(
    authenticated_client: tuple[AsyncClient, User], body: dict[str, str], error_type: str
) -> None:
    client, _user = authenticated_client

    refused = await client.post(_ROUTE, json=body)

    assert refused.status_code == 422
    assert error_type in refused.text
    assert (await client.get(_ROUTE)).json()["total"] == 0


async def test_an_unknown_act_is_refused(authenticated_client: tuple[AsyncClient, User]) -> None:
    client, _user = authenticated_client

    assert (
        await client.post(_ROUTE, json={"act": "pay", "target_kind": "own", "target": ""})
    ).status_code == 422


async def test_switched_off_the_grants_stay_revocable_and_none_is_added(
    authenticated_client: tuple[AsyncClient, User],
    async_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = authenticated_client
    [kept] = await ActAuthorizationRepository(async_session).grant(
        user.id, Act.TASK, [Target(TargetKind.OWN, "own")], granted_from="card"
    )
    await async_session.commit()
    monkeypatch.setattr(settings, "act_authorizations_enabled", False)

    refused = await client.post(_ROUTE, json={"act": "task", "target_kind": "own", "target": ""})
    page = (await client.get(_ROUTE)).json()

    assert refused.status_code == 422 and "act_authorizations_disabled" in refused.text
    assert page["enabled"] is False and page["total"] == 1
    assert (await client.delete(f"{_ROUTE}/{kept.id}")).status_code == 204


async def test_nobody_revokes_another_account_s_grant(
    authenticated_client: tuple[AsyncClient, User], async_session: AsyncSession
) -> None:
    client, _user = authenticated_client
    other = User(email=f"other-{uuid4().hex[:6]}@example.com", hashed_password="x", is_active=True)
    async_session.add(other)
    await async_session.flush()
    [theirs] = await ActAuthorizationRepository(async_session).grant(
        other.id, Act.MAIL, [Target(TargetKind.ADDRESS, "alice@example.com")], granted_from="card"
    )
    await async_session.commit()

    assert (await client.delete(f"{_ROUTE}/{theirs.id}")).status_code == 404
    assert (await client.get(_ROUTE)).json()["total"] == 0
    still = await ActAuthorizationRepository(async_session).list_active(other.id)
    assert [row.id for row in still] == [theirs.id]

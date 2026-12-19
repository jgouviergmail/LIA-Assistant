"""A key's life on PostgreSQL: made, resolved, rotated, changed, revoked, bounded."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import EXTERNAL_ACCESS_SECRET_PREFIX, EXTERNAL_ACCESS_SECRET_SHOWN_CHARS
from src.core.exceptions import BaseAPIException
from src.core.security.bearer_tokens import hash_token
from src.domains.external_access import errors, keys
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.preferences import (
    ExternalAccessPreferences,
    set_external_access_enabled,
)
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.vocabulary import AccessLevel, CredentialKind
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _deployment_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "external_access_enabled", True)


async def _account(db: AsyncSession, *, preferences: dict[str, object] | None = None) -> User:
    user = User(
        email=f"external-{uuid4().hex[:8]}@example.test",
        hashed_password="x",
        is_active=True,
        sms_preferences={"kept": True},
    )
    user.external_access_preferences = preferences  # type: ignore[assignment]
    db.add(user)
    await db.flush()
    return user


async def _issue(db: AsyncSession, owner: User, **overrides: object) -> keys.IssuedKey:
    arguments: dict[str, object] = {
        "label": "Kitchen ESP32",
        "level": AccessLevel.STANDARD,
        "concise_answers": False,
    }
    arguments.update(overrides)
    return await keys.issue_key(db, owner.id, **arguments)  # type: ignore[arg-type]


def _code(raised: pytest.ExceptionInfo[BaseAPIException]) -> str:
    detail = raised.value.detail
    assert isinstance(detail, dict)
    return str(detail["code"])


async def test_a_key_is_shown_once_and_only_its_digest_is_kept(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)

    issued = await _issue(async_session, owner, concise_answers=True)

    assert issued.secret.startswith(EXTERNAL_ACCESS_SECRET_PREFIX)
    assert issued.key.prefix == issued.secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]
    assert (issued.key.label, issued.key.level, issued.key.concise_answers) == (
        "Kitchen ESP32",
        AccessLevel.STANDARD,
        True,
    )
    stored = (await async_session.scalars(select(ExternalAccessToken))).all()
    assert [token.token_hash for token in stored if token.grant_id == issued.key.id] == [
        hash_token(issued.secret)
    ]
    grant = await async_session.get(ExternalAccessGrant, issued.key.id)
    assert grant is not None and "Kitchen" not in grant.label_encrypted
    resolved = await ExternalAccessRepository(async_session).resolve(
        hash_token(issued.secret), CredentialKind.PERSONAL_KEY
    )
    assert resolved is not None and resolved[1].id == owner.id
    assert [view.id for view in await keys.list_keys(async_session, owner.id)] == [issued.key.id]


async def test_a_rotation_stops_the_previous_secret_and_keeps_the_key(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    first = await _issue(async_session, owner, level=AccessLevel.READ, concise_answers=True)

    second = await keys.rotate_key(async_session, owner.id, first.key.id)

    repo = ExternalAccessRepository(async_session)
    assert await repo.resolve(hash_token(first.secret), CredentialKind.PERSONAL_KEY) is None
    assert await repo.resolve(hash_token(second.secret), CredentialKind.PERSONAL_KEY) is not None
    assert second.key.id == first.key.id and second.secret != first.secret
    assert (second.key.level, second.key.concise_answers) == (AccessLevel.READ, True)
    assert [view.prefix for view in await keys.list_keys(async_session, owner.id)] == [
        second.secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]
    ]


async def test_a_level_or_an_option_changes_and_the_secret_stays(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    issued = await _issue(async_session, owner)

    changed = await keys.change_level(async_session, owner.id, issued.key.id, AccessLevel.READ)
    concise = await keys.set_concise_answers(async_session, owner.id, issued.key.id, True)

    assert changed.level is AccessLevel.READ and concise.concise_answers is True
    assert concise.level is AccessLevel.READ
    assert await ExternalAccessRepository(async_session).resolve(
        hash_token(issued.secret), CredentialKind.PERSONAL_KEY
    )


async def test_a_complete_key_is_made_and_a_key_raised_to_it(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    standard = await _issue(async_session, owner)

    complete = await _issue(async_session, owner, level=AccessLevel.FULL)
    raised = await keys.change_level(async_session, owner.id, standard.key.id, AccessLevel.FULL)

    assert complete.key.level is AccessLevel.FULL and raised.level is AccessLevel.FULL
    assert {view.level for view in await keys.list_keys(async_session, owner.id)} == {
        AccessLevel.FULL
    }


async def test_a_revoked_key_opens_nothing_and_frees_its_place(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "external_access_max_keys_per_user", 2)
    owner = await _account(async_session)
    first = await _issue(async_session, owner)
    await _issue(async_session, owner, label="Phone")

    with pytest.raises(BaseAPIException) as refused:
        await _issue(async_session, owner, label="Third")
    assert (_code(refused), refused.value.status_code) == (errors.KEY_LIMIT, 409)

    await keys.revoke_key(async_session, owner.id, first.key.id)

    assert (
        await ExternalAccessRepository(async_session).resolve(
            hash_token(first.secret), CredentialKind.PERSONAL_KEY
        )
        is None
    )
    third = await _issue(async_session, owner, label="Third")
    assert {view.label for view in await keys.list_keys(async_session, owner.id)} == {
        "Phone",
        "Third",
    }
    with pytest.raises(BaseAPIException) as gone:
        await keys.rotate_key(async_session, owner.id, first.key.id)
    assert (_code(gone), gone.value.status_code) == (errors.KEY_UNKNOWN, 404)
    assert third.key.id != first.key.id


async def test_another_accounts_key_answers_like_one_that_never_was(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    stranger = await _account(async_session)
    issued = await _issue(async_session, owner)

    for act in (
        keys.rotate_key(async_session, stranger.id, issued.key.id),
        keys.change_level(async_session, stranger.id, issued.key.id, AccessLevel.READ),
        keys.set_concise_answers(async_session, stranger.id, issued.key.id, True),
        keys.revoke_key(async_session, stranger.id, issued.key.id),
    ):
        with pytest.raises(BaseAPIException) as refused:
            await act
        assert (_code(refused), refused.value.status_code) == (errors.KEY_UNKNOWN, 404)
    assert await ExternalAccessRepository(async_session).resolve(
        hash_token(issued.secret), CredentialKind.PERSONAL_KEY
    )


async def test_a_secret_of_an_account_gone_or_inactive_opens_nothing(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    issued = await _issue(async_session, owner)
    repo = ExternalAccessRepository(async_session)

    owner.is_active = False
    await async_session.flush()
    assert await repo.resolve(hash_token(issued.secret), CredentialKind.PERSONAL_KEY) is None


async def test_the_operator_switch_refuses_what_adds_a_door_and_never_a_revocation(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _account(async_session, preferences={"enabled": True})
    issued = await _issue(async_session, owner)
    monkeypatch.setattr(settings, "external_access_enabled", False)

    with pytest.raises(CapabilityAdmissionError):
        await _issue(async_session, owner, label="Another")
    with pytest.raises(CapabilityAdmissionError):
        await keys.rotate_key(async_session, owner.id, issued.key.id)
    with pytest.raises(CapabilityAdmissionError):
        await set_external_access_enabled(async_session, owner.id, True)

    assert (await set_external_access_enabled(async_session, owner.id, False)).enabled is False
    await keys.set_concise_answers(async_session, owner.id, issued.key.id, True)
    await keys.revoke_key(async_session, owner.id, issued.key.id)
    assert await keys.list_keys(async_session, owner.id) == []


async def test_the_switch_is_written_as_a_new_value_beside_what_it_holds(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, preferences={"enabled": False, "later": "kept"})

    stored = await set_external_access_enabled(async_session, owner.id, True)

    await async_session.refresh(owner)
    assert stored == ExternalAccessPreferences(enabled=True)
    assert owner.external_access_preferences == {"enabled": True, "later": "kept"}
    assert owner.sms_preferences == {"kept": True}


async def test_keys_are_listed_newest_first(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    made: list[UUID] = []
    for label in ("one", "two", "three"):
        made.append((await _issue(async_session, owner, label=label)).key.id)

    listed = [view.id for view in await keys.list_keys(async_session, owner.id)]

    assert listed == list(reversed(made))

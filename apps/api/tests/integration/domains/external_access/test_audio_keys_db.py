"""Audio Direct keys on PostgreSQL: a kind of their own, with no level and no answer option, never
counted, listed or opened as an API key, nor an API key as one of them."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import EXTERNAL_ACCESS_SECRET_PREFIX, EXTERNAL_ACCESS_SECRET_SHOWN_CHARS
from src.core.exceptions import BaseAPIException
from src.core.security.bearer_tokens import hash_token
from src.domains.capabilities import service as capabilities_service
from src.domains.external_access import errors, keys
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.vocabulary import AccessLevel, CredentialKind, TokenKind
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _deployment_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "external_access_enabled", True)


def _code(raised: pytest.ExceptionInfo[BaseAPIException]) -> tuple[int, str]:
    detail = raised.value.detail
    assert isinstance(detail, dict)
    return raised.value.status_code, str(detail["code"])


async def _account(db: AsyncSession) -> User:
    user = User(email=f"audio-{uuid4().hex[:8]}@example.test", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


def _grant(
    owner: User, kind: CredentialKind, level: str | None, *, concise: bool = False
) -> ExternalAccessGrant:
    return ExternalAccessGrant(
        id=uuid4(),
        user_id=owner.id,
        kind=kind.value,
        label_encrypted="ciphertext",
        access_level=level,
        concise_answers=concise,
    )


async def _key(
    db: AsyncSession, owner: User, kind: CredentialKind
) -> tuple[ExternalAccessGrant, str]:
    """A key of the kind, with its live secret."""
    grant = _grant(owner, kind, "standard" if kind is CredentialKind.PERSONAL_KEY else None)
    db.add(grant)
    await db.flush()
    secret = EXTERNAL_ACCESS_SECRET_PREFIX + uuid4().hex
    db.add(
        ExternalAccessToken(
            id=uuid4(),
            user_id=owner.id,
            grant_id=grant.id,
            kind=TokenKind.PERSONAL.value,
            token_hash=hash_token(secret),
            token_prefix=secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS],
        )
    )
    await db.flush()
    return grant, secret


async def _refused(db: AsyncSession, grant: ExternalAccessGrant) -> bool:
    """Whether the table refuses the row (in a savepoint: the session stays usable)."""
    savepoint = await db.begin_nested()
    db.add(grant)
    try:
        await db.flush()
    except IntegrityError:
        await savepoint.rollback()
        return True
    await savepoint.rollback()
    return False


async def test_an_audio_key_carries_no_level_and_no_answer_option(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)

    assert not await _refused(async_session, _grant(owner, CredentialKind.AUDIO_DIRECT_KEY, None))
    assert await _refused(async_session, _grant(owner, CredentialKind.AUDIO_DIRECT_KEY, "read"))
    assert await _refused(
        async_session, _grant(owner, CredentialKind.AUDIO_DIRECT_KEY, None, concise=True)
    )


async def test_an_api_key_still_needs_its_level(async_session: AsyncSession) -> None:
    owner = await _account(async_session)

    assert await _refused(async_session, _grant(owner, CredentialKind.PERSONAL_KEY, None))
    assert not await _refused(async_session, _grant(owner, CredentialKind.PERSONAL_KEY, "full"))


async def test_the_kinds_are_counted_listed_and_found_apart(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    api, _ = await _key(async_session, owner, CredentialKind.PERSONAL_KEY)
    audio, _ = await _key(async_session, owner, CredentialKind.AUDIO_DIRECT_KEY)
    repo = ExternalAccessRepository(async_session)

    assert await repo.count_active(owner.id, CredentialKind.PERSONAL_KEY) == 1
    assert await repo.count_active(owner.id, CredentialKind.AUDIO_DIRECT_KEY) == 1
    listed = await repo.active_with_prefix(owner.id, CredentialKind.AUDIO_DIRECT_KEY)
    assert [grant.id for grant, _ in listed] == [audio.id]
    listed = await repo.active_with_prefix(owner.id, CredentialKind.PERSONAL_KEY)
    assert [grant.id for grant, _ in listed] == [api.id]
    assert await repo.owned_active(owner.id, audio.id, CredentialKind.PERSONAL_KEY) is None
    assert await repo.owned_active(owner.id, api.id, CredentialKind.AUDIO_DIRECT_KEY) is None
    found = await repo.owned_active(owner.id, audio.id, CredentialKind.AUDIO_DIRECT_KEY)
    assert found is not None and found.id == audio.id


async def test_a_secret_opens_only_a_key_of_the_kind_asked(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    _, api_secret = await _key(async_session, owner, CredentialKind.PERSONAL_KEY)
    audio, audio_secret = await _key(async_session, owner, CredentialKind.AUDIO_DIRECT_KEY)
    repo = ExternalAccessRepository(async_session)

    assert await repo.resolve(hash_token(audio_secret), CredentialKind.PERSONAL_KEY) is None
    assert await repo.resolve(hash_token(api_secret), CredentialKind.AUDIO_DIRECT_KEY) is None
    opened = await repo.resolve(hash_token(audio_secret), CredentialKind.AUDIO_DIRECT_KEY)
    assert opened is not None and (opened[0].id, opened[1].id) == (audio.id, owner.id)


# --- The key's life -------------------------------------------------------------------------


async def test_an_audio_key_is_shown_once_and_only_its_digest_is_kept(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)

    issued = await keys.issue_audio_key(async_session, owner.id, label="Kitchen companion")

    assert issued.secret.startswith(EXTERNAL_ACCESS_SECRET_PREFIX)
    assert issued.key.prefix == issued.secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]
    assert issued.key.label == "Kitchen companion" and issued.key.last_used_at is None
    stored = (await async_session.scalars(select(ExternalAccessToken))).all()
    assert [token.token_hash for token in stored if token.grant_id == issued.key.id] == [
        hash_token(issued.secret)
    ]
    grant = await async_session.get(ExternalAccessGrant, issued.key.id)
    assert grant is not None and "Kitchen" not in grant.label_encrypted
    assert (grant.kind, grant.access_level, grant.concise_answers) == (
        CredentialKind.AUDIO_DIRECT_KEY.value,
        None,
        False,
    )
    assert [view.id for view in await keys.list_audio_keys(async_session, owner.id)] == [
        issued.key.id
    ]
    assert await keys.list_keys(async_session, owner.id) == []


async def test_a_rotation_stops_the_previous_secret_and_a_revocation_every_one(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    first = await keys.issue_audio_key(async_session, owner.id, label="Desk")
    repo = ExternalAccessRepository(async_session)

    second = await keys.rotate_audio_key(async_session, owner.id, first.key.id)

    assert second.key.id == first.key.id and second.secret != first.secret
    assert await repo.resolve(hash_token(first.secret), CredentialKind.AUDIO_DIRECT_KEY) is None
    assert await repo.resolve(hash_token(second.secret), CredentialKind.AUDIO_DIRECT_KEY)
    await keys.revoke_audio_key(async_session, owner.id, first.key.id)
    assert await repo.resolve(hash_token(second.secret), CredentialKind.AUDIO_DIRECT_KEY) is None
    assert await keys.list_audio_keys(async_session, owner.id) == []


async def test_each_kind_is_changed_only_by_its_own_functions(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    api = await keys.issue_key(
        async_session, owner.id, label="Phone", level=AccessLevel.READ, concise_answers=False
    )
    audio = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    for act in (
        keys.rotate_audio_key(async_session, owner.id, api.key.id),
        keys.revoke_audio_key(async_session, owner.id, api.key.id),
        keys.rotate_key(async_session, owner.id, audio.key.id),
        keys.revoke_key(async_session, owner.id, audio.key.id),
        keys.change_level(async_session, owner.id, audio.key.id, AccessLevel.FULL),
        keys.set_concise_answers(async_session, owner.id, audio.key.id, True),
    ):
        with pytest.raises(BaseAPIException) as refused:
            await act
        assert _code(refused) == (404, errors.KEY_UNKNOWN)
    repo = ExternalAccessRepository(async_session)
    assert await repo.resolve(hash_token(api.secret), CredentialKind.PERSONAL_KEY)
    assert await repo.resolve(hash_token(audio.secret), CredentialKind.AUDIO_DIRECT_KEY)


async def test_the_key_limit_is_counted_by_kind(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "external_access_max_keys_per_user", 2)
    owner = await _account(async_session)
    for label in ("one", "two"):
        await keys.issue_key(
            async_session, owner.id, label=label, level=AccessLevel.READ, concise_answers=False
        )

    for label in ("first", "second"):
        await keys.issue_audio_key(async_session, owner.id, label=label)
    with pytest.raises(BaseAPIException) as refused:
        await keys.issue_audio_key(async_session, owner.id, label="third")

    assert _code(refused) == (409, errors.KEY_LIMIT)
    assert len(await keys.list_keys(async_session, owner.id)) == 2


async def test_the_operator_switch_refuses_a_new_door_and_never_a_revocation(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _account(async_session)
    issued = await keys.issue_audio_key(async_session, owner.id, label="Companion")
    monkeypatch.setattr(settings, "external_access_enabled", False)

    with pytest.raises(CapabilityAdmissionError):
        await keys.issue_audio_key(async_session, owner.id, label="Another")
    with pytest.raises(CapabilityAdmissionError):
        await keys.rotate_audio_key(async_session, owner.id, issued.key.id)

    assert [view.id for view in await keys.list_audio_keys(async_session, owner.id)] == [
        issued.key.id
    ]
    await keys.revoke_audio_key(async_session, owner.id, issued.key.id)
    assert await keys.list_audio_keys(async_session, owner.id) == []


async def test_another_accounts_audio_key_reads_as_one_that_never_was(
    async_session: AsyncSession,
) -> None:
    owner, stranger = await _account(async_session), await _account(async_session)
    issued = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    for act in (
        keys.rotate_audio_key(async_session, stranger.id, issued.key.id),
        keys.revoke_audio_key(async_session, stranger.id, issued.key.id),
    ):
        with pytest.raises(BaseAPIException) as refused:
            await act
        assert _code(refused) == (404, errors.KEY_UNKNOWN)
    assert await keys.list_audio_keys(async_session, stranger.id) == []
    assert [view.id for view in await keys.list_audio_keys(async_session, owner.id)] == [
        issued.key.id
    ]


async def test_the_api_sections_card_counts_its_own_keys_alone(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The capability node is the « External access (API) » section's card: an Audio Direct key,
    # listed in a section of its own, must not swell the count the API section shows.
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(capabilities_service, "get_db_context", session)
    owner = await _account(async_session)
    await keys.issue_key(
        async_session, owner.id, label="Phone", level=AccessLevel.READ, concise_answers=False
    )
    for label in ("Kitchen", "Desk"):
        await keys.issue_audio_key(async_session, owner.id, label=label)
    node = next(n for n in capabilities_service.COUNTED_NODES if n.key == "external_access")

    probe = await capabilities_service._counted(node, owner.id, frozenset())

    assert (probe.available, probe.active, probe.detail) == (True, True, 1)

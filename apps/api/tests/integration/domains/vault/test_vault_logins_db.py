"""The vault on PostgreSQL: kept sealed, listed without a password, the account's own (ADR-419).

Every write here goes through the settings' service, the one door that keeps, replaces and
deletes a login; the races run on two real connections, because the bound and the
one-login-per-site rule hold under the account's lock or not at all.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.exceptions import BaseAPIException
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User
from src.domains.vault import service as vault_service
from src.domains.vault.crypto import open_sealed
from src.domains.vault.models import PASSWORD_FIELD, VaultLogin
from src.domains.vault.schemas import VaultLoginCreateRequest, VaultLoginUpdateRequest
from src.domains.vault.service import VaultService
from src.domains.vault.sign_in import confirmed_login, login_for_page, opened

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PASSWORD = " correct horse battery staple "


async def _account(db: AsyncSession, email: str | None = None) -> User:
    user = User(
        email=email or f"vault-{uuid4().hex[:8]}@example.test",
        hashed_password="x",
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


def _login(
    site: str = "https://www.example.org/login", key: str | None = None
) -> VaultLoginCreateRequest:
    return VaultLoginCreateRequest(
        site=site,
        username="  person@example.org ",
        password=SecretStr(PASSWORD),
        authenticator_key=None if key is None else SecretStr(key),
    )


#: An authenticator key as a site shows it, and as the vault keeps it (A3).
SHOWN_KEY, KEPT_KEY = "jbsw y3dp ehpk 3pxp", "JBSWY3DPEHPK3PXP"


def _code(error: BaseAPIException) -> str:
    detail = error.detail
    return str(detail.get("code")) if isinstance(detail, dict) else ""


async def _row(db: AsyncSession, login_id: UUID) -> VaultLogin:
    return (await db.execute(select(VaultLogin).where(VaultLogin.id == login_id))).scalar_one()


async def test_a_kept_login_is_listed_without_its_password(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)

    kept = await service.keep(owner.id, _login())
    page = await service.page(owner.id)

    assert (kept.site, kept.username, kept.readable) == ("example.org", "person@example.org", True)
    assert page.total == 1 and page.logins == [kept]
    assert "horse" not in page.model_dump_json()


async def test_the_password_rests_sealed_and_comes_back_exactly_as_typed(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    kept = await VaultService(async_session).keep(owner.id, _login())

    row = await _row(async_session, kept.id)

    assert "horse" not in row.password_sealed
    assert "person@example.org" not in row.username_sealed
    assert (
        open_sealed(row.password_sealed, user_id=owner.id, login_id=row.id, field=PASSWORD_FIELD)
        == PASSWORD
    )


async def test_one_login_per_site_and_the_www_twin_is_the_same_site(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    await service.keep(owner.id, _login("example.org"))

    with pytest.raises(BaseAPIException) as refused:
        await service.keep(owner.id, _login("https://www.example.org/"))

    assert _code(refused.value) == "vault_site_already_kept"


async def test_two_accounts_each_keep_their_own_login_for_one_site(
    async_session: AsyncSession,
) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    service = VaultService(async_session)

    await service.keep(owner.id, _login())
    await service.keep(other.id, _login())

    assert (await service.page(owner.id)).total == (await service.page(other.id)).total == 1


async def test_a_site_that_is_no_https_host_is_refused(async_session: AsyncSession) -> None:
    owner = await _account(async_session)

    with pytest.raises(BaseAPIException) as refused:
        await VaultService(async_session).keep(owner.id, _login("http://example.org"))

    assert _code(refused.value) == "vault_site_unreadable"


async def test_replacing_the_password_keeps_the_identifier(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login())

    replaced = await service.replace(
        owner.id, kept.id, VaultLoginUpdateRequest(password=SecretStr("a new one"))
    )
    row = await _row(async_session, kept.id)

    assert (replaced.username, replaced.readable) == ("person@example.org", True)
    assert replaced.updated_at >= kept.updated_at
    assert (
        open_sealed(row.password_sealed, user_id=owner.id, login_id=row.id, field=PASSWORD_FIELD)
        == "a new one"
    )


async def test_another_account_s_login_is_never_reached(async_session: AsyncSession) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login())

    with pytest.raises(BaseAPIException) as on_replace:
        await service.replace(other.id, kept.id, VaultLoginUpdateRequest(username="mine"))
    with pytest.raises(BaseAPIException) as on_delete:
        await service.delete(other.id, kept.id)

    assert on_replace.value.status_code == on_delete.value.status_code == 404
    assert (await service.page(owner.id)).logins[0].username == "person@example.org"


async def test_switched_off_nothing_is_kept_or_replaced_and_a_login_is_still_deleted(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login())
    monkeypatch.setattr(vault_service.settings, "vault_enabled", False)

    with pytest.raises(BaseAPIException) as on_keep:
        await service.keep(owner.id, _login("another.example"))
    with pytest.raises(BaseAPIException) as on_replace:
        await service.replace(owner.id, kept.id, VaultLoginUpdateRequest(username="x"))
    listed = await service.page(owner.id)
    await service.delete(owner.id, kept.id)

    assert _code(on_keep.value) == _code(on_replace.value) == "vault_disabled"
    assert (listed.enabled, listed.total) == (False, 1)
    assert (await service.page(owner.id)).total == 0


async def test_a_full_vault_keeps_no_more(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vault_service, "VAULT_LOGINS_MAX_PER_USER", 1)
    owner = await _account(async_session)
    service = VaultService(async_session)
    await service.keep(owner.id, _login("one.example"))

    with pytest.raises(BaseAPIException) as refused:
        await service.keep(owner.id, _login("two.example"))

    assert _code(refused.value) == "vault_full"


async def test_a_login_whose_seal_no_longer_opens_is_said_unreadable(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login())
    row = await _row(async_session, kept.id)
    row.password_sealed = row.username_sealed  # a seal moved to another field
    await async_session.flush()

    [listed] = (await service.page(owner.id)).logins

    assert (listed.readable, listed.username) == (False, None)


async def test_the_account_purge_takes_its_logins_and_no_one_else_s(
    async_session: AsyncSession,
) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    service = VaultService(async_session)
    await service.keep(owner.id, _login())
    await service.keep(other.id, _login())

    await async_session.execute(dict(build_purge_statements(owner.id))["vault_logins"])

    left = await async_session.execute(
        select(VaultLogin.user_id).where(VaultLogin.user_id.in_([owner.id, other.id]))
    )
    assert left.scalars().all() == [other.id]


async def test_a_page_finds_the_login_of_its_own_site_alone(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    await VaultService(async_session).keep(owner.id, _login("example.org"))

    on_twin = await login_for_page(async_session, owner.id, "https://www.example.org/login")
    on_sibling = await login_for_page(async_session, owner.id, "https://app.example.org/login")
    for_other = await login_for_page(async_session, other.id, "https://example.org/login")
    monkeypatch.setattr(vault_service.settings, "vault_enabled", False)
    switched_off = await login_for_page(async_session, owner.id, "https://example.org/login")

    assert on_twin is not None and opened(on_twin).password.get_secret_value() == PASSWORD
    assert on_sibling is None and for_other is None and switched_off is None


async def test_a_confirmed_sign_in_reads_its_login_again_at_the_act(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The card named a login; the act opens it only if it is still that one, on that site."""
    owner, other = await _account(async_session), await _account(async_session)
    kept = await VaultService(async_session).keep(owner.id, _login("example.org"))
    login_id = str(kept.id)

    same = await confirmed_login(async_session, owner.id, login_id, "example.org")
    elsewhere = await confirmed_login(async_session, owner.id, login_id, "other.example")
    unreadable = await confirmed_login(async_session, owner.id, "not-an-id", "example.org")
    for_other = await confirmed_login(async_session, other.id, login_id, "example.org")
    monkeypatch.setattr(vault_service.settings, "vault_enabled", False)
    switched_off = await confirmed_login(async_session, owner.id, login_id, "example.org")

    assert same is not None and opened(same).password.get_secret_value() == PASSWORD
    assert (elsewhere, unreadable, for_other, switched_off) == (None, None, None, None)


async def test_an_authenticator_key_is_kept_sealed_and_never_returned(
    async_session: AsyncSession,
) -> None:
    """A3: the key as the site showed it, kept bare and sealed; the screen says only « kept »."""
    owner = await _account(async_session)

    kept = await VaultService(async_session).keep(owner.id, _login("example.org", SHOWN_KEY))
    row = await _row(async_session, kept.id)

    assert kept.authenticator is True
    assert row.authenticator_sealed is not None and KEPT_KEY not in row.authenticator_sealed
    login = opened(row)
    assert login.authenticator is not None
    assert login.authenticator.get_secret_value() == KEPT_KEY
    assert KEPT_KEY not in kept.model_dump_json() and "JBSW" not in repr(login)


async def test_a_login_with_no_key_types_no_code(async_session: AsyncSession) -> None:
    owner = await _account(async_session)

    kept = await VaultService(async_session).keep(owner.id, _login("example.org"))
    row = await _row(async_session, kept.id)

    assert kept.authenticator is False and row.authenticator_sealed is None
    assert opened(row).authenticator is None


async def test_a_typed_key_that_is_no_key_is_refused_and_nothing_is_kept(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)

    with pytest.raises(BaseAPIException) as refused:
        await service.keep(owner.id, _login("example.org", "not a key, 1 0 8"))

    assert _code(refused.value) == "vault_authenticator_unreadable"
    assert "not a key" not in str(refused.value.detail)
    assert (await service.page(owner.id)).total == 0


async def test_a_key_is_replaced_then_forgotten_and_a_bad_one_changes_nothing(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login("example.org"))

    added = await service.replace(
        owner.id, kept.id, VaultLoginUpdateRequest(authenticator_key=SecretStr(SHOWN_KEY))
    )
    assert added.authenticator is True
    with pytest.raises(BaseAPIException) as refused:
        await service.replace(
            owner.id,
            kept.id,
            VaultLoginUpdateRequest(username="someone else", authenticator_key=SecretStr("1")),
        )
    assert _code(refused.value) == "vault_authenticator_unreadable"
    unchanged = await _row(async_session, kept.id)
    assert opened(unchanged).username == "person@example.org"
    forgotten = await service.replace(
        owner.id, kept.id, VaultLoginUpdateRequest(forget_authenticator=True)
    )

    assert forgotten.authenticator is False
    assert (await _row(async_session, kept.id)).authenticator_sealed is None


async def test_a_key_seal_that_no_longer_opens_makes_the_login_unreadable(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    service = VaultService(async_session)
    kept = await service.keep(owner.id, _login("example.org", SHOWN_KEY))
    row = await _row(async_session, kept.id)

    row.authenticator_sealed = row.password_sealed  # a seal moved to another field
    await async_session.flush()
    [listed] = (await service.page(owner.id)).logins

    assert listed.readable is False and listed.username is None


@pytest_asyncio.fixture
async def committed(test_database_url: str) -> Any:
    """Sessions whose writes really commit — a race needs two connections."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = uuid4().hex
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email.like(f"%{marker}%")))
        await session.commit()
    await engine.dispose()


async def _keep_and_commit(maker: Any, owner_id: UUID, site: str) -> str:
    async with maker() as session:
        try:
            await VaultService(session).keep(owner_id, _login(site))
        except BaseAPIException as refused:
            return _code(refused)
        await session.commit()
        return "kept"


class TestUnderConcurrency:
    async def test_two_requests_keeping_one_site_cannot_both_land(self, committed: Any) -> None:
        maker, marker = committed
        async with maker() as session:
            owner = await _account(session, f"vault-race-{marker}@example.test")
            await session.commit()

        outcomes = await asyncio.gather(
            _keep_and_commit(maker, owner.id, "example.org"),
            _keep_and_commit(maker, owner.id, "www.example.org"),
        )

        assert sorted(outcomes) == ["kept", "vault_site_already_kept"]

    async def test_two_requests_racing_for_the_last_place_cannot_both_land(
        self, committed: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        maker, marker = committed
        monkeypatch.setattr(vault_service, "VAULT_LOGINS_MAX_PER_USER", 1)
        async with maker() as session:
            owner = await _account(session, f"vault-full-{marker}@example.test")
            await session.commit()

        outcomes = await asyncio.gather(
            _keep_and_commit(maker, owner.id, "one.example"),
            _keep_and_commit(maker, owner.id, "two.example"),
        )

        assert sorted(outcomes) == ["kept", "vault_full"]
        async with maker() as session:
            assert (await VaultService(session).page(owner.id)).total == 1

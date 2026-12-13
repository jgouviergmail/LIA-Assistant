"""The one door that opens a kept password: to sign in, on the site it was kept for (ADR-419, A2).

The settings never read a password back (``vault/service.py``); LIA's sign-in is the only
reader. A login is opened for a page only when the page IS its site: served over https from
the kept host or its « www. » twin (``vault/sites``). Never the wider « site » the browser keeps
cookies by (``infrastructure/browser/stakes.site_of``, a registrable domain): that one holds two
tenants of a hosting domain together, right for cookies, wrong for typing a password. With the
operator's switch off, no login is opened. What is opened lives in memory for the length of
the act; its representation hides the password and nothing logs it.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.vault.crypto import open_sealed
from src.domains.vault.models import (
    AUTHENTICATOR_FIELD,
    PASSWORD_FIELD,
    USERNAME_FIELD,
    VaultLogin,
)
from src.domains.vault.repository import VaultLoginRepository
from src.domains.vault.sites import normalize_site


@dataclass(frozen=True, slots=True)
class KeptLogin:
    """A login opened to sign in: the site it belongs to, its identifier, its password.

    Attributes:
        login_id: The login.
        site: Its site (``vault/sites``).
        username: The identifier.
        password: The password, whose representation is withheld.
        authenticator: The site's authenticator key (A3), withheld likewise; None when none.
    """

    login_id: UUID
    site: str
    username: str
    password: SecretStr
    authenticator: SecretStr | None = None


def page_is_site(url: str, site: str) -> bool:
    """Whether a page is served from a kept login's site: its host or its « www. » twin.

    Args:
        url: The page's address.
        site: The login's site.

    Returns:
        True for an https page of that host or its twin; False for any other.
    """
    return normalize_site(url) == site


async def login_for_page(db: AsyncSession, user_id: UUID, url: str) -> VaultLogin | None:
    """The login the account kept for a page's site, sealed; None when none may serve it.

    Args:
        db: The caller's session.
        user_id: The account.
        url: The page's address.

    Returns:
        The login's row, or None: the vault switched off, the page no https site, none kept.
    """
    site = normalize_site(url)
    if not settings.vault_enabled or site is None:
        return None
    return await VaultLoginRepository(db).login_for_site(user_id, site)


async def confirmed_login(
    db: AsyncSession, user_id: UUID, login_id: str, site: str
) -> VaultLogin | None:
    """The login a confirmed sign-in names, still the one its card showed; sealed.

    Read at the act, not when the card was drawn: the switch, the login and its site may have
    changed while the card waited.

    Args:
        db: The caller's session.
        user_id: The account.
        login_id: The login the card named.
        site: The site the card named.

    Returns:
        The login's row, or None: the vault switched off, an unreadable id, the login deleted,
        or replaced by one of another site.
    """
    if not settings.vault_enabled:
        return None
    try:
        key = UUID(login_id)
    except ValueError:
        return None
    row = await VaultLoginRepository(db).login_of(user_id, key)
    return row if row is not None and row.site == site else None


def identifier_of(row: VaultLogin) -> str:
    """A login's identifier alone, which the sign-in's card shows.

    Args:
        row: The login.

    Returns:
        The identifier.

    Raises:
        VaultSealError: Its seal no longer opens.
    """
    return open_sealed(
        row.username_sealed, user_id=row.user_id, login_id=row.id, field=USERNAME_FIELD
    )


def opened(row: VaultLogin) -> KeptLogin:
    """A login opened whole, for the sign-in alone.

    Args:
        row: The login.

    Returns:
        Its site, identifier and password, and its authenticator key when one is kept.

    Raises:
        VaultSealError: One of its seals no longer opens.
    """
    key = (
        None
        if row.authenticator_sealed is None
        else SecretStr(
            open_sealed(
                row.authenticator_sealed,
                user_id=row.user_id,
                login_id=row.id,
                field=AUTHENTICATOR_FIELD,
            )
        )
    )
    return KeptLogin(
        login_id=row.id,
        site=row.site,
        username=identifier_of(row),
        password=SecretStr(
            open_sealed(
                row.password_sealed, user_id=row.user_id, login_id=row.id, field=PASSWORD_FIELD
            )
        ),
        authenticator=key,
    )

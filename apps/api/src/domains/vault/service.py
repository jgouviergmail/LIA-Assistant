"""The person's vault in the settings: list, keep, replace, delete a login (ADR-419).

Strictly the account's own. A login is sealed as it is kept (``vault/crypto``), its password
and its authenticator key never read back to anyone: the page lists a site, an identifier and
whether a key is kept, and says when a login's seals no longer open (kept under another key, or
altered) so the person replaces it. Nothing logged names a site, an identifier, a password or
a key.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import structlog
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import VAULT_LOGINS_MAX_PER_USER, VAULT_OWNER_LOCK_SCOPE
from src.core.exceptions import raise_not_found_or_unauthorized
from src.domains.vault.authenticator import normalize_authenticator_key
from src.domains.vault.crypto import VaultSealError, open_sealed, seal
from src.domains.vault.errors import (
    VAULT_AUTHENTICATOR_UNREADABLE,
    VAULT_DISABLED,
    VAULT_FULL,
    VAULT_SITE_ALREADY_KEPT,
    VAULT_SITE_UNREADABLE,
    raise_vault_refused,
)
from src.domains.vault.models import (
    AUTHENTICATOR_FIELD,
    PASSWORD_FIELD,
    USERNAME_FIELD,
    VaultLogin,
)
from src.domains.vault.repository import VaultLoginRepository
from src.domains.vault.schemas import (
    VaultLoginCreateRequest,
    VaultLoginResponse,
    VaultLoginUpdateRequest,
    VaultPageResponse,
)
from src.domains.vault.sites import normalize_site
from src.infrastructure.database.owner_lock import hold_owner_lock

logger = structlog.get_logger(__name__)

_RESOURCE = "vault_login"


def _shown(row: VaultLogin) -> VaultLoginResponse:
    """A login as the screen lists it: its identifier opened, its password never returned.

    The password and a kept authenticator key are opened too, then dropped: a login is said
    readable only when it can still sign in whole.
    """
    try:
        username: str | None = open_sealed(
            row.username_sealed, user_id=row.user_id, login_id=row.id, field=USERNAME_FIELD
        )
        open_sealed(row.password_sealed, user_id=row.user_id, login_id=row.id, field=PASSWORD_FIELD)
        if row.authenticator_sealed is not None:
            open_sealed(
                row.authenticator_sealed,
                user_id=row.user_id,
                login_id=row.id,
                field=AUTHENTICATOR_FIELD,
            )
        readable = True
    except VaultSealError:
        logger.warning("vault_login_unreadable", login_id=str(row.id))
        username, readable = None, False
    return VaultLoginResponse(
        id=row.id,
        site=row.site,
        username=username,
        readable=readable,
        authenticator=row.authenticator_sealed is not None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _key_of(typed: SecretStr | None) -> str | None:
    """The authenticator key as kept, None when none was typed; refused when it is no key.

    Raises:
        BaseAPIException: 422 ``vault_authenticator_unreadable``.
    """
    if typed is None:
        return None
    key = normalize_authenticator_key(typed.get_secret_value())
    if key is None:
        raise_vault_refused(VAULT_AUTHENTICATOR_UNREADABLE)
    return key


class VaultService:
    """List, keep, replace and delete the account's logins."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the service to a session.

        Args:
            db: The request's session.
        """
        self.db = db
        self.repository = VaultLoginRepository(db)

    async def page(self, user_id: UUID) -> VaultPageResponse:
        """The vault's screen: the logins, their exact count, the bound, the switch.

        Args:
            user_id: The account.

        Returns:
            The page.
        """
        logins = await self.repository.logins_of(user_id)
        return VaultPageResponse(
            enabled=settings.vault_enabled,
            logins=[_shown(row) for row in logins],
            total=len(logins),
            max_logins=VAULT_LOGINS_MAX_PER_USER,
        )

    async def keep(self, user_id: UUID, request: VaultLoginCreateRequest) -> VaultLoginResponse:
        """Keep a login the person typed, sealed.

        Args:
            user_id: The account.
            request: The site, the identifier, the password, perhaps the site's authenticator key.

        Returns:
            The login kept, as the screen lists it.

        Raises:
            BaseAPIException: 422 with a code — the vault switched off, a site that names no
                https host, a key that is no authenticator key, a login already kept for that
                site, a full vault.
        """
        if not settings.vault_enabled:
            raise_vault_refused(VAULT_DISABLED)
        site = normalize_site(request.site)
        if site is None:
            raise_vault_refused(VAULT_SITE_UNREADABLE)
        key = _key_of(request.authenticator_key)
        # Counted and written under the account's lock: two requests can neither both keep
        # one site nor both pass the bound.
        await hold_owner_lock(self.db, VAULT_OWNER_LOCK_SCOPE, user_id)
        if await self.repository.site_kept(user_id, site):
            raise_vault_refused(VAULT_SITE_ALREADY_KEPT)
        if await self.repository.count_logins(user_id) >= VAULT_LOGINS_MAX_PER_USER:
            raise_vault_refused(VAULT_FULL)
        login_id = uuid4()
        row = VaultLogin(
            id=login_id,
            user_id=user_id,
            site=site,
            username_sealed=seal(
                request.username, user_id=user_id, login_id=login_id, field=USERNAME_FIELD
            ),
            password_sealed=seal(
                request.password.get_secret_value(),
                user_id=user_id,
                login_id=login_id,
                field=PASSWORD_FIELD,
            ),
            authenticator_sealed=(
                None
                if key is None
                else seal(key, user_id=user_id, login_id=login_id, field=AUTHENTICATOR_FIELD)
            ),
        )
        self.db.add(row)
        await self.db.flush()
        logger.info("vault_login_kept", login_id=str(login_id), authenticator=key is not None)
        return _shown(row)

    async def replace(
        self, user_id: UUID, login_id: UUID, request: VaultLoginUpdateRequest
    ) -> VaultLoginResponse:
        """Replace a login's identifier, password or authenticator key, or forget the key.

        Its site never changes. A key typed is read before anything is written.

        Args:
            user_id: The account.
            login_id: The login.
            request: What the person replaces.

        Returns:
            The login, as the screen lists it.

        Raises:
            BaseAPIException: 422 when the vault is switched off, or a typed key is none.
            ResourceNotFoundError: The account keeps no such login (404 either way).
        """
        if not settings.vault_enabled:
            raise_vault_refused(VAULT_DISABLED)
        key = _key_of(request.authenticator_key)  # refused before anything changes
        row = await self.repository.login_of(user_id, login_id)
        if row is None:
            raise_not_found_or_unauthorized(_RESOURCE, login_id)
        if key is not None:
            row.authenticator_sealed = seal(
                key, user_id=user_id, login_id=row.id, field=AUTHENTICATOR_FIELD
            )
        elif request.forget_authenticator:
            row.authenticator_sealed = None
        if request.username is not None:
            row.username_sealed = seal(
                request.username, user_id=user_id, login_id=row.id, field=USERNAME_FIELD
            )
        if request.password is not None:
            row.password_sealed = seal(
                request.password.get_secret_value(),
                user_id=user_id,
                login_id=row.id,
                field=PASSWORD_FIELD,
            )
        await self.db.flush()
        logger.info(
            "vault_login_replaced",
            login_id=str(row.id),
            username_replaced=request.username is not None,
            password_replaced=request.password is not None,
            authenticator_replaced=key is not None,
            authenticator_forgotten=request.forget_authenticator,
        )
        return _shown(row)

    async def delete(self, user_id: UUID, login_id: UUID) -> None:
        """Delete one of the account's logins — allowed with the vault switched off.

        Args:
            user_id: The account.
            login_id: The login.

        Raises:
            ResourceNotFoundError: The account keeps no such login (404 either way).
        """
        if not await self.repository.remove_login(user_id, login_id):
            raise_not_found_or_unauthorized(_RESOURCE, login_id)
        logger.info("vault_login_deleted", login_id=str(login_id))

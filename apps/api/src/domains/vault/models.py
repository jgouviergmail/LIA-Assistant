"""The person's vault: the logins they kept for LIA to sign in with (ADR-419).

One row per (account, site). The identifier, the password and, when the person keeps one, the
site's authenticator key rest SEALED (``vault/crypto``: authenticated encryption bound to the
account, the login and the field, each seal naming its key version); neither the password nor
the key is ever returned — each is replaced. The site is kept in clear: it
is what a page is matched against, and what the list shows. The account's deletion purges
the rows (the account row is soft-deleted, so the purge deletes them; the CASCADE serves a
hard delete); a reset of the conversations keeps them.
"""

from typing import Final
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import VAULT_SITE_MAX_LENGTH
from src.infrastructure.database.models import BaseModel

#: The fields a login's seals are bound to (``vault/crypto``): a seal opens in its own alone.
USERNAME_FIELD: Final = "username"
PASSWORD_FIELD: Final = "password"
AUTHENTICATOR_FIELD: Final = "authenticator"


class VaultLogin(BaseModel):
    """One login the person kept: a site, an identifier, a password, perhaps a code's key."""

    __tablename__ = "vault_logins"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account that kept it; purged with the account.",
    )
    site: Mapped[str] = mapped_column(
        String(VAULT_SITE_MAX_LENGTH),
        nullable=False,
        comment="The https host it belongs to: lowercase, ASCII, without www (vault/sites).",
    )
    username_sealed: Mapped[str] = mapped_column(
        Text(),
        nullable=False,
        comment="The identifier, sealed to the account, the login and the field (vault/crypto).",
    )
    password_sealed: Mapped[str] = mapped_column(
        Text(),
        nullable=False,
        comment="The password, sealed likewise; never returned, only replaced.",
    )
    authenticator_sealed: Mapped[str | None] = mapped_column(
        Text(),
        nullable=True,
        comment="The site's authenticator key (A3), sealed likewise; NULL when none is kept.",
    )

    __table_args__ = (Index("uq_vault_logins_site", "user_id", "site", unique=True),)

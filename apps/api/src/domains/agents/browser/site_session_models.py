"""A sign-in the person chose to keep for one site (ADR-403).

When the person takes the wheel to sign in, they may keep that sign-in: the site's cookies are
stored encrypted, for one site, and loaded into a later task's browser only when the agent goes
to THAT site and its context holds no cookie of the site yet. The person sees every kept site in
the settings and forgets any; the account's deletion takes them all (foreign key cascade).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel

#: The longest host name DNS allows (RFC 1035): a registrable domain fits within it.
SITE_MAX_LENGTH = 253


class BrowserSiteSession(BaseModel):
    """One site's kept sign-in, for one account.

    Attributes:
        user_id: Whose sign-in. Every read filters on it.
        site: The registrable domain the cookies belong to (``post_net.site_of``).
        cookies_encrypted: The site's cookies, as JSON, encrypted (``encrypt_data``).
        last_used_at: The last task that loaded it, for the settings list.
        expires_at: When it is no longer loaded (``BROWSER_SITE_SESSION_DAYS``).
    """

    __tablename__ = "browser_site_sessions"

    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    site: Mapped[str] = mapped_column(
        String(SITE_MAX_LENGTH), nullable=False, comment="Registrable domain of the cookies."
    )
    cookies_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, comment="The site's cookies as JSON, Fernet-encrypted."
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Last task that loaded it."
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment="No longer loaded after this instant."
    )

    __table_args__ = (
        # One kept sign-in per site per account: keeping it again replaces it.
        UniqueConstraint("user_id", "site", name="uq_browser_site_sessions_user_site"),
    )

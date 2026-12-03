"""Authenticated private continuations over a fixed owner/locale/filter snapshot."""

import hashlib
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from src.core.constants import NEWS_CURSOR_SECONDS
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.errors import NewsError, refuse
from src.domains.news.read_schemas import NewsQuery


class NewsCursor(BaseModel):
    """The encrypted token carries no authority independent of the current owned SQL cohort."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    owner: UUID = Field(description="Authenticated account.")
    filters: str = Field(description="Full query and target-language digest.")
    as_of: AwareDatetime = Field(description="First-page observation instant.")
    selection: str | None = Field(default=None, description="Current cohort fingerprint.")
    stamp: AwareDatetime | None = Field(default=None, description="Last emitted ordering instant.")
    id: UUID | None = Field(default=None, description="Last emitted total-order tie-break.")

    def encode(self) -> str:
        """Fernet authenticates and conceals the serialized continuation."""
        return encrypt_data(self.model_dump_json())


def cursor_for(owner: UUID, query: NewsQuery, *, language: str, now: datetime) -> NewsCursor:
    """Reject tampering, cross-account/locale reuse, filter drift and expired continuations."""
    digest = hashlib.sha256(
        ("news-v1:" + language + query.model_dump_json(exclude={"cursor"})).encode()
    ).hexdigest()
    if query.cursor is None:
        return NewsCursor(owner=owner, filters=digest, as_of=now)
    try:
        cursor = NewsCursor.model_validate_json(decrypt_data(query.cursor))
    except ValueError:
        refuse(NewsError.STALE_CURSOR, 409)
    if (
        cursor.owner != owner
        or cursor.filters != digest
        or cursor.as_of > now
        or now - cursor.as_of > timedelta(seconds=NEWS_CURSOR_SECONDS)
        or cursor.id is None
        or cursor.stamp is None
        or cursor.selection is None
    ):
        refuse(NewsError.STALE_CURSOR, 409)
    return cursor

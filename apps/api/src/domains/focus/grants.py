"""Content-free signed grants and keyed request digests; never bearer resource access."""

import base64
import hashlib
import hmac
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from src.core.config import settings
from src.core.constants import FOCUS_CREATION_GRANT_CONTEXT, FOCUS_GRANT_SECONDS
from src.domains.focus.errors import refuse
from src.domains.focus.schemas import GrantView


class CreationGrant(BaseModel):
    """Verified immutable scope for one resource creation."""

    model_config = ConfigDict(extra="forbid")
    owner: UUID = Field(description="Grant owner")
    resource: UUID = Field(description="One proposed resource")
    nonce: UUID = Field(description="Single-use nonce")
    kind: str = Field(description="Resource family")
    issued: AwareDatetime = Field(description="Original issue time")
    expires: AwareDatetime = Field(description="Original deadline")


def fingerprint(value: str) -> str:
    """Key the digest so retained low-entropy private words cannot be guessed offline."""
    return hmac.new(
        settings.secret_key.encode(), ("focus:" + value).encode(), hashlib.sha256
    ).hexdigest()


def _grant_signature(body: str) -> bytes:
    """Authorize only creation payloads; a public content digest cannot sign one."""
    return (
        hmac.new(
            settings.secret_key.encode(),
            FOCUS_CREATION_GRANT_CONTEXT + body.encode(),
            hashlib.sha256,
        )
        .hexdigest()
        .encode("ascii")
    )


def issue_grant(owner: UUID, now: datetime, kind: str = "interval") -> GrantView:
    """Sign a short-lived account/resource/nonce scope without persisting a grant row."""
    payload = CreationGrant(
        owner=owner,
        resource=uuid4(),
        nonce=uuid4(),
        kind=kind,
        issued=now,
        expires=now + timedelta(seconds=FOCUS_GRANT_SECONDS),
    )
    body = base64.urlsafe_b64encode(payload.model_dump_json().encode()).decode()
    return GrantView(
        resource_id=payload.resource,
        grant=f"{body}.{_grant_signature(body).decode('ascii')}",
        expires_at=payload.expires,
    )


def verify_grant(
    token: str, owner: UUID, resource: UUID, now: datetime, kind: str = "interval"
) -> CreationGrant:
    """Validate only after receipt lookup: a known command may outlive its grant."""
    try:
        body, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(signature.encode("utf-8"), _grant_signature(body)):
            refuse("focus_grant_invalid", 400)
        payload = CreationGrant.model_validate_json(base64.urlsafe_b64decode(body))
    except ValueError, ValidationError:
        refuse("focus_grant_invalid", 400)
    if (payload.owner, payload.resource, payload.kind) != (owner, resource, kind):
        refuse("focus_grant_invalid", 400)
    if payload.expires <= now or payload.issued > now:
        refuse("focus_grant_expired", 410)
    return payload

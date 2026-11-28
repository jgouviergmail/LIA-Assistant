"""Signed short-lived creation scope and keyed command fingerprints."""

import hashlib
import hmac
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import jwt
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from src.core.config import settings
from src.core.constants import TRAINING_GRANT_SECONDS
from src.core.training import TrainingFeature
from src.domains.training.errors import refuse
from src.domains.training.schemas import GrantView

_AUDIENCE = "training_preparation"


class CreationGrant(BaseModel):
    """Only a verified server signature makes these timestamps authoritative."""

    model_config = ConfigDict(extra="forbid")
    aud: str = Field(description="Exclusive token family")
    feature: TrainingFeature = Field(
        default=TrainingFeature.THEATRE,
        description="Installed destination authorized to create this resource",
    )
    owner: UUID = Field(description="Account bound at issuance")
    resource: UUID = Field(description="One preparation identity")
    issued_at: AwareDatetime = Field(description="Post-lock database issue time")
    expires_at: AwareDatetime = Field(description="Immutable creation deadline")


def fingerprint(operation: str, resource: UUID, payload: str) -> str:
    """Bind the whole command, including its target, without keeping guessable prose hashes."""
    value = f"{_AUDIENCE}:{operation}:{resource}:{payload}"
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def issue_grant(
    owner: UUID, now: datetime, feature: TrainingFeature = TrainingFeature.THEATRE
) -> GrantView:
    """Offer a resource identity without recording a preparation or spending."""
    scope = CreationGrant(
        aud=_AUDIENCE,
        owner=owner,
        feature=feature,
        resource=uuid4(),
        issued_at=now,
        expires_at=now + timedelta(seconds=TRAINING_GRANT_SECONDS),
    )
    token = jwt.encode(scope.model_dump(mode="json"), settings.secret_key, algorithm="HS256")
    return GrantView(resource_id=scope.resource, grant=token, expires_at=scope.expires_at)


def verify_grant(
    token: str,
    owner: UUID,
    resource: UUID,
    now: datetime,
    feature: TrainingFeature = TrainingFeature.THEATRE,
) -> None:
    """Check against post-lock database time, after any known receipt was read back."""
    try:
        scope = CreationGrant.model_validate(
            jwt.decode(token, settings.secret_key, algorithms=["HS256"], audience=_AUDIENCE)
        )
    except jwt.InvalidTokenError, ValidationError:
        refuse("training_grant_invalid", 400)
    if scope.owner != owner or scope.resource != resource or scope.feature != feature:
        refuse("training_grant_invalid", 400)
    if not scope.issued_at <= now < scope.expires_at:
        refuse("training_grant_expired", 410)

"""The settings screen's grants: list, grant what was typed, revoke (ADR-418).

A grant typed here speaks the vocabulary a draft's reader yields (``authority/acts``): the
act must take the target's kind, and the target is normalised by the same function the
readers use, so what the person types matches the draft it is meant for. A target that
names nothing of its kind is refused and said, never stored as typed. With the operator's
switch off the grants stay listed and revocable, and none is added.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import raise_not_found_or_unauthorized
from src.domains.agents.authority.acts import (
    ACT_TARGET_KINDS,
    Act,
    TargetKind,
    normalize_target,
)
from src.domains.agents.authority.errors import (
    ACT_AUTHORIZATIONS_DISABLED,
    ACT_TARGET_KIND_NOT_TAKEN,
    ACT_TARGET_UNREADABLE,
    raise_act_authority_refused,
)
from src.domains.agents.authority.models import ActAuthorization
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.agents.authority.schemas import (
    ActAuthorizationGrantRequest,
    ActAuthorizationListResponse,
    ActAuthorizationResponse,
    ActVocabularyEntry,
)
from src.domains.agents.authority.standing import GRANTED_FROM_SETTINGS

logger = structlog.get_logger(__name__)

#: The resource name a refused revocation reports, whatever the reason.
_RESOURCE = "act_authorization"


class ActAuthorizationService:
    """The person's grants, as the settings screen reads and writes them."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the service to a session.

        Args:
            db: The request's session.
        """
        self.repository = ActAuthorizationRepository(db)

    async def list_page(self, user_id: UUID) -> ActAuthorizationListResponse:
        """The screen: the switch, the acts it offers, and every grant that holds.

        Args:
            user_id: The account.

        Returns:
            The page; the total is the exact count of what it lists.
        """
        grants = await self.repository.list_active(user_id)
        return ActAuthorizationListResponse(
            enabled=settings.act_authorizations_enabled,
            # In the vocabulary's own order — the acts as the person meets them, writing
            # first — never an alphabetical one, which would open the form on « call ».
            acts=[
                ActVocabularyEntry(
                    act=act,
                    target_kinds=[kind for kind in TargetKind if kind in ACT_TARGET_KINDS[act]],
                )
                for act in Act
                if act in ACT_TARGET_KINDS
            ],
            grants=[ActAuthorizationResponse.model_validate(grant) for grant in grants],
            total=len(grants),
        )

    async def grant(
        self, user_id: UUID, request: ActAuthorizationGrantRequest
    ) -> ActAuthorizationResponse:
        """Grant what the person typed.

        Args:
            user_id: The account.
            request: The act, the target's kind and the target as typed.

        Returns:
            The grant that holds — the one already there when the target was granted.

        Raises:
            BaseAPIException: 422, coded — the switch is off, the act takes no target of
                that kind, or the target names nothing of its kind.
        """
        if not settings.act_authorizations_enabled:
            raise_act_authority_refused(ACT_AUTHORIZATIONS_DISABLED)
        if request.target_kind not in ACT_TARGET_KINDS[request.act]:
            raise_act_authority_refused(ACT_TARGET_KIND_NOT_TAKEN)
        target = normalize_target(request.target_kind, request.target)
        if target is None:
            raise_act_authority_refused(ACT_TARGET_UNREADABLE)
        [granted] = await self.repository.grant(
            user_id, request.act, [target], granted_from=GRANTED_FROM_SETTINGS
        )
        logger.info(
            "act_authority_granted",
            act=request.act.value,
            target_kind=target.kind.value,
            granted_from=GRANTED_FROM_SETTINGS,
        )
        return ActAuthorizationResponse.model_validate(granted)

    async def revoke(self, user_id: UUID, grant_id: UUID) -> None:
        """Withdraw one of the account's grants.

        Args:
            user_id: The account.
            grant_id: The grant.

        Raises:
            ResourceNotFoundError: The account holds no such active grant (never
                said apart from another account's: 404 either way).
        """
        revoked: ActAuthorization | None = await self.repository.revoke(user_id, grant_id)
        if revoked is None:
            raise_not_found_or_unauthorized(_RESOURCE, grant_id)
        logger.info("act_authority_revoked", act=revoked.act)

"""Whether the person's grants answer a draft in their place, and granting from a card (ADR-418).

A draft is ANSWERED by grants when its act is dispensable and every target it reaches holds
an active grant of that act (``authority/acts``). The answer is filed in the register as
authorized in advance — ``standing_authorization``, bound like the card's to the draft and
its content (``effects/draft_approval``) — never as a confirmation the person gave for this
card. A read that fails asks: doubt is a card.

Only the card's own button grants (``grant_from_card``), and only what that very draft
reaches; the settings screen grants what the person typed (``authority/service``). No
model output, typed answer or tool ever writes a grant (ADR-368 §7: from the chat, LIA
asks more, never less).

A turn a Complete external-access key started is answered by that key first (ADR-420): its
own kind in the register, for the acts ``authority/external_keys`` names, and nothing is
written — a key dispenses for its turns, it never grants.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.core.access_levels import level_dispenses
from src.core.config import settings
from src.domains.agents.api.access_scope import current_external_access
from src.domains.agents.authority.acts import Act, act_reach
from src.domains.agents.authority.external_keys import key_dispenses
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.effects.draft_approval import (
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    STANDING_AUTHORIZATION_KIND,
)
from src.infrastructure.database import get_db_context
from src.infrastructure.observability.metrics_external_access import (
    external_access_dispensed_total,
)

logger = structlog.get_logger(__name__)

#: Where a grant was made from the card.
GRANTED_FROM_CARD: Final = "card"
#: Where a grant was typed in the settings.
GRANTED_FROM_SETTINGS: Final = "settings"


def acting_account() -> UUID | None:
    """The account the run acts for, when the run says it.

    A grant answers only for a KNOWN account. Outside a run, or in one that carries no
    context — a defect every other reader of the context refuses loudly — no grant is
    read and none is written here: the card asks, which is what a grant never changes.

    Returns:
        The account's id, or None.
    """
    try:
        context = runtime_context_if_running()
    except RuntimeError:
        logger.debug("act_authority_no_run_context")
        return None
    return context.user_id if context is not None else None


@dataclass(frozen=True)
class StandingApproval:
    """A draft answered before its card: by the person's grants, or by a Complete key."""

    act: Act
    #: The register's kind: the grants', or a Complete key's (ADR-420).
    kind: str = STANDING_AUTHORIZATION_KIND

    def decision_fields(self) -> dict[str, str]:
        """How a decision entry says what approved it, for the executor to file.

        The draft it decides is its reference, as for the card (``draft_executor``).
        """
        return {"approval_kind": self.kind}


def _key_approval(draft_type: str, draft_content: Mapping[str, Any]) -> StandingApproval | None:
    """Whether the Complete key this turn came through answers the draft (ADR-420).

    Read before the grants and with no database read: the turn's key is in its context. The
    operator's switch for grants governs a key too, and a key answers only the acts
    ``authority/external_keys`` names.

    Args:
        draft_type: The draft's type.
        draft_content: What its card would show.

    Returns:
        The approval under the key's kind, or None.
    """
    access = current_external_access()
    if access is None or not level_dispenses(access.level):
        return None
    reach = act_reach(draft_type, draft_content)
    if reach is None or not key_dispenses(reach.act):
        return None
    external_access_dispensed_total.labels(act=reach.act.value).inc()
    logger.info(
        "external_access_dispensed",
        draft_type=draft_type,
        act=reach.act.value,
        grant_id=str(access.grant_id),
        target_count=len(reach.targets),
    )
    return StandingApproval(reach.act, kind=EXTERNAL_KEY_AUTHORIZATION_KIND)


async def standing_approval(
    user_id: UUID, draft_type: str, draft_content: Mapping[str, Any]
) -> StandingApproval | None:
    """Whether the person's grants answer this draft now.

    Args:
        user_id: The account the draft acts for.
        draft_type: The draft's type.
        draft_content: What its card would show.

    Returns:
        The approval when the turn's Complete key answers it, or when every target holds an
        active grant of the act; None when the operator switched grants off, the draft
        always asks, a target holds none, or the grants could not be read.
    """
    if not settings.act_authorizations_enabled:
        return None
    keyed = _key_approval(draft_type, draft_content)
    if keyed is not None:
        return keyed
    reach = act_reach(draft_type, draft_content)
    if reach is None:
        return None
    try:
        async with get_db_context() as db:
            held = await ActAuthorizationRepository(db).held_at(
                user_id, reach.act, reach.targets, datetime.now(UTC)
            )
    except SQLAlchemyError as exc:
        logger.warning(
            "act_authority_read_failed", draft_type=draft_type, error_type=type(exc).__name__
        )
        return None
    if not held.issuperset(reach.targets):
        return None
    logger.info(
        "act_authority_answered",
        draft_type=draft_type,
        act=reach.act.value,
        target_count=len(reach.targets),
    )
    return StandingApproval(reach.act)


async def grant_from_card(
    user_id: UUID, draft_type: str, draft_content: Mapping[str, Any]
) -> Act | None:
    """Grant the act toward every target the card's draft reaches.

    Args:
        user_id: The account whose card it is.
        draft_type: The draft's type.
        draft_content: What the card showed.

    Returns:
        The act granted, or None when nothing could be (grants off, the draft always asks).
    """
    if not settings.act_authorizations_enabled:
        logger.info("act_authority_grant_skipped_disabled", draft_type=draft_type)
        return None
    reach = act_reach(draft_type, draft_content)
    if reach is None:
        logger.warning("act_authority_grant_refused_not_dispensable", draft_type=draft_type)
        return None
    async with get_db_context() as db:
        await ActAuthorizationRepository(db).grant(
            user_id, reach.act, list(reach.targets), granted_from=GRANTED_FROM_CARD
        )
    logger.info(
        "act_authority_granted",
        act=reach.act.value,
        target_count=len(reach.targets),
        granted_from=GRANTED_FROM_CARD,
    )
    return reach.act

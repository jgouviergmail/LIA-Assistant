"""The act of connecting LIA's own mailbox (spec 2026-12-23).

One route, included in the connectors router so the demonstrator's refusal of account
linking covers it, and guarded by the capability: connecting is the ability an operator
switches off. The connector, once stored, is listed, reconnected by the health notices
and removed like any other — a switch removes the capability, never the record.

The provider returns to the grouped flow's address (``oauth_bulk_router``), which tells
this journey from the others by the mode its state carries: a self-hoster registers no
second redirect URI.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.connectors.oauth_bulk_service import BulkOAuthService
from src.domains.connectors.schemas import ConnectorOAuthInitiate
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User

router = APIRouter()


@router.get(
    "/lia-mailbox/authorize",
    response_model=ConnectorOAuthInitiate,
    summary="Start connecting the mailbox LIA owns",
    description=(
        "Returns the Google authorization URL of the account the person created for LIA. "
        "The account is judged when Google returns: it may be neither the person's own "
        "address nor a mailbox they already connected."
    ),
    dependencies=capability_dependencies(PlatformCapability.LIA_MAILBOX),
)
async def authorize_lia_mailbox(
    acknowledge_existing_mail: bool = Query(
        default=False,
        description=(
            "The person confirmed connecting a mailbox that already holds messages: every "
            "new e-mail they did not write will be moved to its trash."
        ),
    ),
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ConnectorOAuthInitiate:
    """Issue the authorization URL of LIA's own mailbox."""
    return await BulkOAuthService(db).initiate_lia_mailbox(
        current_user.id, acknowledge_existing_mail=acknowledge_existing_mail
    )

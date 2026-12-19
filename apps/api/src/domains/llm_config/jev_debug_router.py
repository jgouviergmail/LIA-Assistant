"""Private debug feed of one discussion's native calls: its turns and what they launch."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from src.core.constants import CONVERSATION_REVISION_MAX
from src.core.debug_observation import jev_observation_scope
from src.core.exceptions import ExternalServiceError, raise_permission_denied
from src.core.session_dependencies import get_current_active_session
from src.domains.system_settings.debug_access import can_read_debug
from src.domains.users.models import User
from src.infrastructure.llm.jev_debug_models import JevTracePage
from src.infrastructure.llm.jev_debug_store import read_traces

router = APIRouter(prefix="/debug/jev", tags=["llm-debug"])


@router.get("", response_model=JevTracePage)
async def get_jev_calls(
    response: Response,
    conversation_id: Annotated[UUID, Query(description="The discussion the panel shows.")],
    conversation_revision: Annotated[
        int,
        Query(ge=0, le=CONVERSATION_REVISION_MAX, description="Its generation on screen."),
    ],
    user: User = Depends(get_current_active_session),
) -> JevTracePage:
    """The caller's own diagnostics of one discussion; never a selectable user id.

    The calls are read in the authenticated account's own namespace alone, so a discussion
    coordinate cannot reach another account's calls.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        async with asyncio.timeout(1):
            if await can_read_debug(user):
                return await read_traces(
                    user.id, jev_observation_scope(conversation_id, conversation_revision)
                )
    except Exception as exc:
        raise ExternalServiceError(
            "jev_debug", headers={"Cache-Control": "no-store"}, error_type=type(exc).__name__
        ) from None
    raise_permission_denied(action="read", resource_type="debug", user_id=user.id)

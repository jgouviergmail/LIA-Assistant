"""Shared Media HTTP admission and detached preference/source reads."""

from typing import Annotated

from fastapi import Depends, Path

from src.core.constants import MEDIA_TMDB_ID_MAX, RATE_LIMIT_MEDIA_READS_PER_MINUTE
from src.core.exceptions import (
    raise_external_service_fetch_error,
    raise_not_found_or_unauthorized,
    raise_service_not_set_up,
)
from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import effective_country, load_preferences
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_details import read_work_detail
from src.domains.media.works import WorkRef
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

MEDIA_ABILITY = capability_dependencies(PlatformCapability.MEDIA)
rate_limit_reads = create_user_rate_limiter(
    action="media_read",
    max_calls=RATE_LIMIT_MEDIA_READS_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
MEDIA_READ = [*MEDIA_ABILITY, Depends(rate_limit_reads)]
TmdbIdPath = Annotated[
    int, Path(ge=1, le=MEDIA_TMDB_ID_MAX, description="ID in the work namespace.")
]


async def reader(user: User, asked: str | None) -> tuple[str, MediaPreferences | None]:
    """Resolve preferences in one short session that ends before any source read."""
    async with get_db_context() as db:
        preferences = await load_preferences(db, user.id)
    return asked or effective_country(preferences, user.language), preferences


async def required_detail(ref: WorkRef, *, country: str, user: User) -> WorkDetail:
    """Read source facts outside SQL; only a provider-confirmed absence becomes a 404."""
    try:
        detail = await read_work_detail(
            ref, country=country, language=normalize_language(user.language)
        )
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)
    except TmdbError as error:
        raise_external_service_fetch_error("tmdb", error.reason, error.status)
    if detail is None:
        raise_not_found_or_unauthorized("media_work")
    return detail

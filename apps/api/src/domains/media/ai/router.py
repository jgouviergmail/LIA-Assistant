"""The Media section's AI routes (lot H): tonight for me, a search, why watch it, a translation.

Each route IS the ability: it carries both operator switches — the section's
(``PlatformCapability.MEDIA``) and its AI's (``PlatformCapability.MEDIA_AI``) — and a per-account
limit, since every click may ask a paid model. What the AI wrote before stays kept while the
switch is off (ADR-280); nothing new is asked. No route holds a session across a wait
(ADR-304): each authenticates on a session of its own and its reads open short ones.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from src.core.constants import RATE_LIMIT_MEDIA_AI_PER_MINUTE
from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.ai.schemas import (
    SearchRequest,
    SearchResponse,
    TonightRequest,
    TonightResponse,
    TranslationResponse,
    WhyResponse,
    WorkRequest,
)
from src.domains.media.ai.search import search_in_plain_words
from src.domains.media.ai.tonight import tonight_for_me
from src.domains.media.ai.why import translate_work, why_watch
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import effective_country, load_preferences
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(prefix="/media/ai", tags=["Media"])

#: Both operator switches: the section's, and its AI's.
_ABILITY = [
    *capability_dependencies(PlatformCapability.MEDIA),
    *capability_dependencies(PlatformCapability.MEDIA_AI),
]
rate_limit_ai = create_user_rate_limiter(
    action="media_ai",
    max_calls=RATE_LIMIT_MEDIA_AI_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
_ASK = [*_ABILITY, Depends(rate_limit_ai)]


async def _reader(user: User, asked: str | None) -> tuple[str, MediaPreferences | None]:
    """The country a click is for, and the person's choices (read once, on their own)."""
    async with get_db_context() as db:
        preferences = await load_preferences(db, user.id)
    code = asked.upper() if asked else effective_country(preferences, user.language)
    return code, preferences


@router.post(
    "/tonight",
    response_model=TonightResponse,
    summary="Tonight's picks and why each is worth the evening",
    dependencies=_ASK,
)
async def post_tonight(
    body: TonightRequest, user: User = Depends(get_current_active_session_for_stream)
) -> TonightResponse:
    """Three broadcasts of tonight's prime time and the best-rated film showing, each with a
    reason; the picks are chosen by rule, only their reasons are written by a model."""
    code, preferences = await _reader(user, body.country)
    answered = await tonight_for_me(
        user_id=user.id,
        language=normalize_language(user.language),
        code=code,
        favorites=list(preferences.favorite_channels) if preferences else [],
        now=datetime.now(UTC),
    )
    return TonightResponse(answer=answered.value, usage=answered.usage, held=answered.held)


@router.post(
    "/search",
    response_model=SearchResponse,
    summary="The page's filters, read from the person's own words",
    dependencies=_ASK,
)
async def post_search(
    body: SearchRequest, user: User = Depends(get_current_active_session_for_stream)
) -> SearchResponse:
    """The tab's filters a search in plain words names, for the page to apply and show."""
    code, _preferences = await _reader(user, body.country)
    answered = await search_in_plain_words(
        body,
        user_id=user.id,
        language=normalize_language(user.language),
        code=code,
        now=datetime.now(UTC),
    )
    return SearchResponse(answer=answered.value, usage=answered.usage, held=answered.held)


@router.post(
    "/why",
    response_model=WhyResponse,
    summary="Why a film or a programme may be worth the person's time",
    dependencies=_ASK,
)
async def post_why(
    body: WorkRequest, user: User = Depends(get_current_active_session_for_stream)
) -> WhyResponse:
    """Two or three sentences from the facts the page shows, shared by every reader."""
    code, _preferences = await _reader(user, body.country)
    answered = await why_watch(
        body,
        user_id=user.id,
        language=normalize_language(user.language),
        code=code,
        now=datetime.now(UTC),
    )
    return WhyResponse(answer=answered.value, usage=answered.usage, held=answered.held)


@router.post(
    "/translate",
    response_model=TranslationResponse,
    summary="A synopsis or a description in the reader's language",
    dependencies=_ASK,
)
async def post_translate(
    body: WorkRequest, user: User = Depends(get_current_active_session_for_stream)
) -> TranslationResponse:
    """The work's text, read on the server, in the reader's language."""
    code, _preferences = await _reader(user, body.country)
    answered = await translate_work(
        body,
        user_id=user.id,
        language=normalize_language(user.language),
        code=code,
        now=datetime.now(UTC),
    )
    return TranslationResponse(answer=answered.value, usage=answered.usage, held=answered.held)


__all__ = ["rate_limit_ai", "router"]

"""Relations domain router (N-09) — personal CRM.

Read surface aggregates existing DB-local signals:

- GET /relations          : the overview (people ranked by recent interaction)
- GET /relations/{name}   : the 360° view of one relationship
- GET /relations/lookup/name?name=… : an exact match for a relationship link

The ONLY write surface is the favorites star (the CRM's sole persisted
state — everything else is a lens over data other domains own):

- PUT    /relations/favorites/{name} : star a relationship (idempotent)
- DELETE /relations/favorites/{name} : unstar it (idempotent)

Both answer 204: the frontend toggles optimistically and reconciles on the
next overview read. Favorites routes are declared BEFORE the ``/{name}``
catch-all so the literal segment wins — and so is ``/{name}/context``, whose
longer path would otherwise be swallowed by it.

- GET /relations/{name}/context : the provider-backed sections (Bloc C)
- GET/PUT /relations/overview-scope : what a 360° point may read
- GET /relations/face?name=… : the contact's photo and job line, from the person's address book
"""

import base64
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from src.core.config import settings
from src.core.constants import (
    RELATION_NAME_MAX_CHARS,
    RELATIONS_FACE_RATE_LIMIT_CALLS,
    RELATIONS_FACE_RATE_LIMIT_WINDOW_SECONDS,
)
from src.core.exceptions import raise_invalid_input
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
)
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.relations.debrief.schemas import RelationDebriefRead
from src.domains.relations.debrief.service import RelationDebriefService
from src.domains.relations.overview_scope import RelationOverviewScope
from src.domains.relations.providers.client import ProviderNotConfigured
from src.domains.relations.providers.contacts import RelationFace, fetch_contact_face
from src.domains.relations.providers.schemas import (
    RelationContext,
    RelationFacePhoto,
    RelationFaceRead,
)
from src.domains.relations.providers.service import RelationContextService
from src.domains.relations.schemas import (
    RelationDetail,
    RelationMergeRequest,
    RelationSettingsUpdate,
    RelationsOverview,
    RelationTimeline,
)
from src.domains.relations.service import RelationsService
from src.domains.relations.timeline import build_timeline
from src.domains.shared.text_normalization import fold_name
from src.domains.users.models import User

router = APIRouter(
    prefix="/relations", tags=["relations"], route_class=PrivateApplicationInputRoute
)

# Read once at import, like every settings-driven module constant. This guards
# EXTERNAL quota, not the database: one provider-backed read costs up to
# 1 + 3×addresses + 1 API calls (mail asks from/to/cc separately), and every
# distinct NAME is its own cache entry — so the cache cannot bound a caller
# walking through names, and an exhausted Google/Microsoft quota breaks far
# more than this page.
rate_limit_relation_context = create_user_rate_limiter(
    action="relations_context",
    max_calls=settings.relations_provider_rate_limit_calls,
    window_seconds=settings.relations_provider_rate_limit_window_seconds,
)

# Its OWN action, deliberately not the one above. Sharing a budget would let a
# reader walking cards exhaust the debrief allowance, and a rebuild loop
# exhaust the 360° allowance — two capabilities failing for each other's
# reasons. A build costs an LLM call ON TOP of the provider reads, so it is
# counted over a DAY rather than a minute: the once-a-day rule already bounds
# the nominal case, and this bounds the pathological one.
rate_limit_relation_debrief = create_user_rate_limiter(
    action="relations_debrief_build",
    max_calls=settings.relation_debrief_daily_build_cap,
    window_seconds=86400,
)

# The contact faces a page of cards shows: one per card on screen, on a budget of their own.
# The account is read through the route's own door: no request session is held across the
# provider's answer.
rate_limit_relation_face = create_user_rate_limiter(
    action="relations_face",
    max_calls=RELATIONS_FACE_RATE_LIMIT_CALLS,
    window_seconds=RELATIONS_FACE_RATE_LIMIT_WINDOW_SECONDS,
    authenticate=get_current_active_session_for_stream,
)


@router.put(
    "/favorites/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Star a relationship (idempotent)",
)
async def add_relation_favorite(
    name: str,
    current_user: User = Depends(get_current_active_session),
) -> Response:
    """Persist the star; starring twice refreshes the stored spelling."""
    await RelationsService(current_user.id).add_favorite(name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/favorites/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unstar a relationship (idempotent)",
)
async def remove_relation_favorite(
    name: str,
    current_user: User = Depends(get_current_active_session),
) -> Response:
    """Remove the star; unstarring an unstarred name is a no-op."""
    await RelationsService(current_user.id).remove_favorite(name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/merges",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Merge two relationships into one (idempotent, reversible)",
    responses={
        400: {"description": "Blank name, or the same relationship on both sides"},
    },
)
async def merge_relations(
    payload: RelationMergeRequest,
    current_user: User = Depends(get_current_active_session),
) -> Response:
    """Record that two relationships are the same person.

    Manual by design: folding already merges what is literally the same
    spelling, and everything beyond that is a judgement only the user can
    make. Nothing is rewritten in the sources, so the merge is reversible.
    """
    try:
        await RelationsService(current_user.id).merge_relations(
            source=payload.source, target=payload.target
        )
    except ValueError as exc:
        raise_invalid_input(str(exc))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/merges/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Undo a merge — the relationship becomes its own card again",
    responses={400: {"description": "Blank name"}},
)
async def split_relation(
    name: str,
    current_user: User = Depends(get_current_active_session),
) -> Response:
    """Split one merged-away relationship back out (idempotent)."""
    try:
        await RelationsService(current_user.id).split_relation(name)
    except ValueError as exc:
        raise_invalid_input(str(exc))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/settings",
    response_model=RelationSettingsUpdate,
    summary="Turn the daily relationship debrief on or off",
    description=(
        "The account's own switch. The debrief is only ever built when a card "
        "is opened, so the cost follows use — but it spends LLM budget and "
        "reads a relationship in full, and that decision belongs to the reader."
    ),
)
async def update_relation_settings(
    payload: RelationSettingsUpdate,
    current_user: User = Depends(get_current_active_session),
) -> RelationSettingsUpdate:
    """Persist the debrief preference and echo what was stored."""
    stored = await RelationsService(current_user.id).set_debrief_enabled(payload.debrief_enabled)
    return RelationSettingsUpdate(debrief_enabled=stored)


@router.get(
    "/overview-scope",
    response_model=RelationOverviewScope,
    summary="What my 360° point is allowed to read",
    description=(
        "Pre-fills the selector on a relationship card. Absent = the defaults "
        "(every section, both directions, both roles, five items)."
    ),
)
async def get_overview_scope(
    current_user: User = Depends(get_current_active_session),
) -> RelationOverviewScope:
    """Read the caller's 360° scope (defaults when never saved)."""
    return await RelationsService(current_user.id).get_overview_scope()


@router.put(
    "/overview-scope",
    response_model=RelationOverviewScope,
    summary="Set what my 360° point reads",
    description=(
        "Written BEFORE the chat link opens: the request itself carries only "
        "prose, so this is what makes the reader's selection a guarantee "
        "rather than a hint the planner may or may not honor. It also becomes "
        "the pre-filled default next time."
    ),
)
async def set_overview_scope(
    payload: RelationOverviewScope,
    current_user: User = Depends(get_current_active_session),
) -> RelationOverviewScope:
    """Persist the caller's 360° scope and echo it back."""
    await RelationsService(current_user.id).set_overview_scope(payload)
    return payload


@router.get(
    "",
    response_model=RelationsOverview,
    summary="Personal CRM overview — relationships ranked by recent interaction",
)
async def get_relations_overview(
    current_user: User = Depends(get_current_active_session),
) -> RelationsOverview:
    """Aggregate open loops + calls into a ranked list of relationships.

    The debrief switch travels with the list because the page needs both and
    the session dependency already resolved the user — one round-trip, and no
    second query inside an aggregation that computes nothing else about them.
    """
    overview = await RelationsService(current_user.id).build_overview()
    return overview.model_copy(
        update={"debrief_enabled": bool(getattr(current_user, "relation_debrief_enabled", True))}
    )


@router.get(
    "/lookup/name",
    response_model=str | None,
    summary="Find an exact relationship by name",
)
async def lookup_relation_name(
    name: Annotated[
        str,
        Query(min_length=1, max_length=RELATION_NAME_MAX_CHARS, description="The contact's name."),
    ],
    current_user: Annotated[User, Depends(get_current_active_session_for_stream)],
) -> str | None:
    """Return the name used to open the relationship, including SMS-only ones."""
    return await RelationsService(current_user.id).lookup_display_name(name)


def _face_read(face: RelationFace | None) -> RelationFaceRead:
    """The wire form of a face; no face is an empty one."""
    if face is None:
        return RelationFaceRead()
    photo = face.photo
    return RelationFaceRead(
        organization=face.organization,
        occupation=face.occupation,
        photo=(
            RelationFacePhoto(
                mime_type=photo.mime_type, data=base64.b64encode(photo.data).decode("ascii")
            )
            if photo is not None
            else None
        ),
    )


@router.get(
    "/face",
    response_model=RelationFaceRead,
    summary="The contact's photo and job line of one relationship",
    description=(
        "What the person's own address book holds of the contact whose name folds to the "
        "relationship's: its organization, its job title and its photo, in ONE provider "
        "lookup that shares the 360° contact card's search (owner requests 2026-12-05 and "
        "2026-12-11). Kept by no cache. Every field null when there is no such contact, no "
        "contacts connector, or the provider sections are off; a provider failure is an "
        "error, never an empty face. Declared before ``/{name}``, whose catch-all would "
        "swallow it; its own budget, never the 360° reads'."
    ),
    dependencies=[Depends(rate_limit_relation_face)],
)
async def get_relation_face(
    name: Annotated[
        str,
        Query(
            min_length=1,
            max_length=RELATION_NAME_MAX_CHARS,
            description="The relationship's displayed name.",
        ),
    ],
    response: Response,
    # No request session: the face is a provider read, and nothing is held across it.
    current_user: Annotated[User, Depends(get_current_active_session_for_stream)],
) -> RelationFaceRead:
    """Read the face of one relationship's contact."""
    response.headers["Cache-Control"] = "no-store"
    target_key = fold_name(name)
    face = None
    if settings.relations_provider_sections_enabled and target_key:
        # No contacts connector is no face: the avatar keeps its initials.
        with suppress(ProviderNotConfigured):
            face = await fetch_contact_face(
                current_user.id, target_key=target_key, search_name=name
            )
    return _face_read(face)


@router.get(
    "/{name}/debrief",
    response_model=RelationDebriefRead,
    summary="The stored debrief of one relationship (never builds)",
    description=(
        "Cheap and always safe: it answers what is stored, or states that "
        "nothing is. Building is a separate, capped verb — a read that could "
        "spend an LLM call is a read nobody can put on a page."
    ),
)
async def get_relation_debrief(
    name: str,
    current_user: User = Depends(get_current_active_session),
) -> RelationDebriefRead:
    """Read one relationship's debrief and everything that makes it honest."""
    return await RelationDebriefService(current_user.id).read(name)


@router.post(
    "/{name}/debrief",
    response_model=RelationDebriefRead,
    summary="Build today's debrief for one relationship (or rebuild it)",
    description=(
        "Builds at most once per LOCAL day, unless ``force`` is set. Claimed "
        "atomically, so two tabs never spend two calls, and capped per account "
        "per day on its own budget. When the evidence has not moved since the "
        "stored debrief, no model is called at all and the answer says so by "
        "keeping the date it was written on."
    ),
    dependencies=[Depends(rate_limit_relation_debrief)],
)
async def build_relation_debrief(
    name: str,
    force: bool = Query(
        default=False,
        description=(
            "Ask again even though today's is already there. Still free when "
            "the evidence is unchanged — it is verified, not assumed."
        ),
    ),
    current_user: User = Depends(get_current_active_session),
) -> RelationDebriefRead:
    """Build (or rebuild) one relationship's debrief."""
    return await RelationDebriefService(current_user.id).build(name, force=force)


@router.get(
    "/{name}/context",
    response_model=RelationContext,
    summary="Provider-backed sections of a relationship (contact, mail, meetings)",
    description=(
        "Contact card, mail exchanged and meetings shared with this person. "
        "SEPARATE from the 360° detail on purpose: it reaches the connectors, "
        "so it is slower and may fail per section — the detail must never wait "
        "for it. Each section carries its own status and no count (a provider "
        "page cannot prove a total). Rate limited per user: this spends "
        "external API quota, which the per-name cache cannot bound."
    ),
    dependencies=[Depends(rate_limit_relation_context)],
)
async def get_relation_context(
    name: str,
    refresh: str | None = Query(
        default=None,
        description=(
            "Comma-separated sections whose cache must be bypassed "
            "(contact, emails, events). Unknown names are ignored — a stale "
            "client must never turn a read into an error."
        ),
    ),
    current_user: User = Depends(get_current_active_session),
) -> RelationContext:
    """The provider half of the 360° view, section by section."""
    forced = frozenset(part.strip() for part in (refresh or "").split(",") if part.strip())
    return await RelationContextService(current_user.id).build(name, refresh=forced)


@router.get(
    "/{name}/timeline",
    response_model=RelationTimeline,
    summary="One relationship's dated records, newest first, a page at a time",
)
async def get_relation_timeline(
    name: str,
    cursor: str | None = Query(
        default=None,
        max_length=512,
        description="Where the page starts: the previous page's `next_cursor`.",
    ),
    current_user: User = Depends(get_current_active_session),
) -> RelationTimeline:
    """Commitments, calls, memories, relayed messages and text messages, merged by date."""
    return await build_timeline(current_user.id, name, cursor=cursor)


@router.get(
    "/{name}",
    response_model=RelationDetail,
    summary="360° view of one relationship (open loops, calls, memories)",
)
async def get_relation_detail(
    name: str,
    current_user: User = Depends(get_current_active_session),
) -> RelationDetail:
    """The full picture of one person, resolved by best-effort name match."""
    return await RelationsService(current_user.id).build_detail(name)


# Query aliases preserve arbitrary received sender names without path shadowing.
router.add_api_route(
    "/lookup/person", get_relation_detail, methods=["GET"], response_model=RelationDetail
)
router.add_api_route(
    "/lookup/person/timeline",
    get_relation_timeline,
    methods=["GET"],
    response_model=RelationTimeline,
)
router.add_api_route(
    "/lookup/person/context",
    get_relation_context,
    methods=["GET"],
    response_model=RelationContext,
    dependencies=[Depends(rate_limit_relation_context)],
)
router.add_api_route(
    "/lookup/person/debrief",
    get_relation_debrief,
    methods=["GET"],
    response_model=RelationDebriefRead,
)
router.add_api_route(
    "/lookup/person/debrief",
    build_relation_debrief,
    methods=["POST"],
    response_model=RelationDebriefRead,
    dependencies=[Depends(rate_limit_relation_debrief)],
)

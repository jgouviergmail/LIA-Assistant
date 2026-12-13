"""Catalogue manifests of the watch list's two tools (Media, lot G).

``get_watchlist_tool`` reads one independent list's films; ``update_watchlist_tool`` keeps one film or takes it
out, a ``reversible`` act (the opposite call undoes it, ADR-263). Aggregated into
``MEDIA_TOOL_MANIFESTS`` by ``catalogue_manifests``, registered with them.
"""

from __future__ import annotations

from src.core.constants import MEDIA_TMDB_ID_MAX, MEDIA_WATCHLIST_MAX
from src.domains.agents.constants import AGENT_FILM, CONTEXT_DOMAIN_FILMS
from src.domains.agents.media.wordings import (
    TMDB_ID_DESCRIPTION,
    WATCHLIST_KEEP_DESCRIPTION,
    WATCHLIST_SCOPE_DESCRIPTION,
)
from src.domains.agents.registry.catalogue import (
    REASON_UNDONE_BY_ONE_CALL,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_dispositions import BEHAVIOUR_SWITCH

_OWN_LIST = PermissionProfile(
    required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
)
_LIST_COST = CostProfile(est_tokens_in=60, est_tokens_out=500, est_cost_usd=0.0, est_latency_ms=200)


def _scope_parameter() -> ParameterSchema:
    return ParameterSchema(
        name="scope",
        type="string",
        required=False,
        description=WATCHLIST_SCOPE_DESCRIPTION,
        constraints=[ParameterConstraint(kind="enum", value=["cinema", "stream"])],
        semantic_disposition=BEHAVIOUR_SWITCH,
    )


def _film_outputs(prefix: str) -> list[OutputFieldSchema]:
    return [
        OutputFieldSchema(
            path=f"{prefix}tmdb_id",
            type="integer",
            description="TMDB's id",
            semantic_type="tmdb_film_id",
        ),
        OutputFieldSchema(path=f"{prefix}title", type="string", description="Title"),
        OutputFieldSchema(
            path=f"{prefix}release_date",
            type="string",
            nullable=True,
            description="TMDB's release date (YYYY-MM-DD)",
        ),
    ]


get_watchlist_catalogue_manifest = ToolManifest(
    name="get_watchlist_tool",
    tool_category="search",
    agent=AGENT_FILM,
    description=(
        "**Tool: get_watchlist_tool** — Every film the person keeps to watch (at most "
        f"{MEDIA_WATCHLIST_MAX} per list), newest first, in Cinema or Stream according to "
        "scope. These lists are independent, including for the same film. "
        "No TV guide or current streaming availability is read.\n"
        "**Output**: `{films: [...], total, scope}`."
    ),
    semantic_keywords=[
        "my watch list",
        "films I want to see",
        "films to watch later",
        "what is on my list of films",
        "ma liste de films à voir",
    ],
    parameters=[_scope_parameter()],
    outputs=[
        OutputFieldSchema(path="films", type="array", description="The films kept"),
        *_film_outputs("films[]."),
        OutputFieldSchema(path="total", type="integer", description="Films kept, exactly"),
        OutputFieldSchema(
            path="scope",
            type="string",
            description="The independent list read",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    cost=_LIST_COST,
    permissions=_OWN_LIST,
    context_key=CONTEXT_DOMAIN_FILMS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🎟️", i18n_key="get_watchlist", visible=True, category="tool"),
)

update_watchlist_catalogue_manifest = ToolManifest(
    name="update_watchlist_tool",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_UNDONE_BY_ONE_CALL,
    tool_category="update",
    agent=AGENT_FILM,
    description=(
        "**Tool: update_watchlist_tool** — Keep a film to watch, or take it out of the "
        f"person's Cinema or Stream list, by its TMDB id. Limit {MEDIA_WATCHLIST_MAX} works per list; "
        "scope selects the independent list and the opposite call undoes it only there.\n"
        "**Output**: `{film: {...}, kept, scope}`."
    ),
    semantic_keywords=[
        "add this film to my watch list",
        "keep this film for later",
        "remove the film from my list",
        "ajoute ce film à ma liste à voir",
    ],
    parameters=[
        _scope_parameter(),
        ParameterSchema(
            name="tmdb_id",
            type="integer",
            required=True,
            description=TMDB_ID_DESCRIPTION,
            semantic_type="tmdb_film_id",
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=MEDIA_TMDB_ID_MAX),
            ],
        ),
        ParameterSchema(
            name="keep", type="boolean", required=True, description=WATCHLIST_KEEP_DESCRIPTION
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="film", type="object", description="The film acted on", semantic_type="Film"
        ),
        *_film_outputs("film."),
        OutputFieldSchema(path="kept", type="boolean", description="Whether the list now holds it"),
        OutputFieldSchema(
            path="scope",
            type="string",
            description="The independent list changed",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    cost=_LIST_COST,
    permissions=_OWN_LIST,
    context_key=CONTEXT_DOMAIN_FILMS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🎟️", i18n_key="update_watchlist", visible=True, category="tool"),
)

WATCHLIST_TOOL_MANIFESTS = [get_watchlist_catalogue_manifest, update_watchlist_catalogue_manifest]

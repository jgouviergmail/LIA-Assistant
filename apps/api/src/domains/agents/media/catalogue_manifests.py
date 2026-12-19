"""Catalogue manifests of the Media section's agents and tools (lot F, 2026-11-27).

Three manifests, one per routable domain: broadcasts, films and series. No compiled agent.
Registered by :func:`src.domains.agents.registry.catalogue_loader.initialize_catalogue`
where the deployment mounts the section; the operator's switch removes all three agents
from a turn's catalogue (``CapabilitySpec(MEDIA).agents``).

Every bound a tool enforces is published here from the constant the tool reads
(ADR-184): the planner never sends what a validator would refuse.
"""

from __future__ import annotations

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_BROADCASTS_MAX,
    MEDIA_TOOL_FILM_SEARCH_MAX,
    MEDIA_TOOL_FILMS_MAX,
    MEDIA_TOOL_NAME_MAX_CHARS,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.domains.agents.constants import (
    AGENT_BROADCAST,
    AGENT_FILM,
    CONTEXT_DOMAIN_BROADCASTS,
    CONTEXT_DOMAIN_FILMS,
)
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.media.makers_manifests import (
    MAKERS_TOOL_MANIFESTS,
    get_film_directors_works_catalogue_manifest,
)
from src.domains.agents.media.output_schemas import (
    GUIDE_UNTIL_DESCRIPTION,
    airings_outputs,
    broadcast_outputs,
    film_outputs,
)
from src.domains.agents.media.stream_manifests import SERIES_AGENT_MANIFEST, STREAM_TOOL_MANIFESTS
from src.domains.agents.media.watchlist_manifests import WATCHLIST_TOOL_MANIFESTS
from src.domains.agents.media.wordings import (
    BROADCAST_CHANNEL_DESCRIPTION,
    BROADCAST_START_DESCRIPTION,
    CHANNELS_DESCRIPTION,
    CINEMA_VIEW_DESCRIPTION,
    COUNTRY_DESCRIPTION,
    FILM_GENRES_DESCRIPTION,
    FILM_ORIGIN_DESCRIPTION,
    FILM_QUERY_DESCRIPTION,
    FILMS_LIMIT_DESCRIPTION,
    MOMENTS_DESCRIPTION,
    SEARCH_LIMIT_DESCRIPTION,
    TMDB_ID_DESCRIPTION,
    TV_DAY_DESCRIPTION,
    TV_GENRES_DESCRIPTION,
    TV_QUERY_DESCRIPTION,
    TV_VIEW_DESCRIPTION,
)
from src.domains.agents.registry.catalogue import (
    AgentManifest,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import CinemaView, TvView

ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_BROADCASTS,
        agent_name=AGENT_BROADCAST,
        primary_id_field="id",
        display_name_field="title",
        reference_fields=["title", "channel", "start_local", "genre"],
        icon="📺",
    )
)
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_FILMS,
        agent_name=AGENT_FILM,
        primary_id_field="tmdb_id",
        display_name_field="title",
        reference_fields=["title", "original_title", "year"],
        icon="🎬",
    )
)

_ISO_DAY = r"^\d{4}-\d{2}-\d{2}$"


def _country_param() -> ParameterSchema:
    return ParameterSchema(
        name="country",
        type="string",
        required=False,
        description=COUNTRY_DESCRIPTION,
        constraints=[ParameterConstraint(kind="enum", value=sorted(MEDIA_COUNTRIES))],
    )


def _names_param(name: str, description: str, maximum: int) -> ParameterSchema:
    return ParameterSchema(
        name=name,
        type="array",
        required=False,
        description=description,
        constraints=[ParameterConstraint(kind="max_length", value=maximum)],
        schema={
            "type": "array",
            "items": {
                "type": "string",
                "minLength": 1,
                "maxLength": MEDIA_TOOL_NAME_MAX_CHARS,
            },
            "maxItems": maximum,
        },
    )


def _enum_list_param(name: str, description: str, values: list[str]) -> ParameterSchema:
    return ParameterSchema(
        name=name,
        type="array",
        required=False,
        description=description,
        constraints=[ParameterConstraint(kind="max_length", value=len(values))],
        schema={
            "type": "array",
            "items": {"type": "string", "enum": values},
            "maxItems": len(values),
        },
    )


def _limit_param(description: str, maximum: int) -> ParameterSchema:
    return ParameterSchema(
        name="limit",
        type="integer",
        required=False,
        description=description,
        constraints=[
            ParameterConstraint(kind="minimum", value=1),
            ParameterConstraint(kind="maximum", value=maximum),
        ],
    )


_READ = PermissionProfile(required_scopes=[], hitl_required=False, data_classification="PUBLIC")
_GUIDE_COST = CostProfile(
    est_tokens_in=120, est_tokens_out=900, est_cost_usd=0.0, est_latency_ms=300
)
_TMDB_COST = CostProfile(est_tokens_in=80, est_tokens_out=600, est_cost_usd=0.0, est_latency_ms=500)

get_tv_guide_catalogue_manifest = ToolManifest(
    name="get_tv_guide_tool",
    tool_category="search",
    agent=AGENT_BROADCAST,
    description=(
        "**Tool: get_tv_guide_tool** — The TV guide of the person's country: what airs now, "
        "tonight, tomorrow or on a given day, by channel, genre, part of the day or words.\n"
        "Times are on the guide's own clock (`start_local`). A film on TV carries the TMDB "
        "rating of its matched film. A guide being prepared, or a country with no source, "
        "is said rather than answered empty. At most "
        f"{MEDIA_TOOL_BROADCASTS_MAX} broadcasts, the cut stated with the exact total.\n"
        "**Output**: `{broadcasts: [...], channels_shown, channels_total, broadcasts_total, "
        "truncated, state, zone, days, genres_available}`."
    ),
    semantic_keywords=[
        "what is on TV tonight",
        "TV guide this evening",
        "what is on now on TV",
        "films on TV tonight",
        "what is on TF1 tomorrow",
        "programme TV ce soir",
        "TV schedule of a channel",
    ],
    parameters=[
        ParameterSchema(
            name="view",
            type="string",
            required=False,
            description=TV_VIEW_DESCRIPTION,
            constraints=[ParameterConstraint(kind="enum", value=[v.value for v in TvView])],
        ),
        ParameterSchema(
            name="day",
            type="string",
            required=False,
            description=TV_DAY_DESCRIPTION,
            constraints=[ParameterConstraint(kind="pattern", value=_ISO_DAY)],
        ),
        _names_param("channels", CHANNELS_DESCRIPTION, MEDIA_TV_FILTER_VALUES_MAX),
        _enum_list_param("genres", TV_GENRES_DESCRIPTION, [g.value for g in TvGenre]),
        _enum_list_param("moments", MOMENTS_DESCRIPTION, [m.value for m in TimeSlice]),
        ParameterSchema(
            name="query",
            type="string",
            required=False,
            description=TV_QUERY_DESCRIPTION,
            constraints=[ParameterConstraint(kind="max_length", value=MEDIA_TV_SEARCH_MAX_CHARS)],
        ),
        _country_param(),
    ],
    outputs=[
        OutputFieldSchema(path="broadcasts", type="array", description="The broadcasts"),
        *broadcast_outputs("broadcasts[]."),
        OutputFieldSchema(
            path="channels_total", type="integer", description="Channels the view holds"
        ),
        OutputFieldSchema(
            path="channels_shown", type="integer", description="Channels in this answer"
        ),
        OutputFieldSchema(
            path="broadcasts_total",
            type="integer",
            nullable=True,
            description="Broadcasts the view holds, exactly; null when not every channel was read",
        ),
        OutputFieldSchema(
            path="days", type="array", description="The days the guide covers from today on"
        ),
        OutputFieldSchema(
            path="genres_available",
            type="boolean",
            description="Whether this guide gives genres at all",
        ),
        OutputFieldSchema(
            path="truncated", type="boolean", description="Whether the answer was cut"
        ),
        OutputFieldSchema(path="state", type="string", description="ready, preparing, unavailable"),
    ],
    cost=_GUIDE_COST,
    permissions=_READ,
    context_key=CONTEXT_DOMAIN_BROADCASTS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📺", i18n_key="get_tv_guide", visible=True, category="tool"),
)

get_tv_broadcast_catalogue_manifest = ToolManifest(
    name="get_tv_broadcast_tool",
    tool_category="search",
    agent=AGENT_BROADCAST,
    description=(
        "**Tool: get_tv_broadcast_tool** — One broadcast whole: its full description and "
        "credits, from a guide answer's `channel_id` and `start_at`.\n"
        "**Output**: `{broadcast: {..., description, credits}}`."
    ),
    semantic_keywords=[
        "what is this programme about",
        "who plays in the film tonight",
        "details of a TV programme",
    ],
    parameters=[
        ParameterSchema(
            name="channel_id",
            type="string",
            required=True,
            description=BROADCAST_CHANNEL_DESCRIPTION,
        ),
        ParameterSchema(
            name="start_at",
            type="string",
            required=True,
            description=BROADCAST_START_DESCRIPTION,
            semantic_type="datetime",
        ),
        _country_param(),
    ],
    outputs=[
        OutputFieldSchema(
            path="broadcast",
            type="object",
            description="The broadcast",
            semantic_type="TVBroadcast",
        ),
        *broadcast_outputs("broadcast."),
        OutputFieldSchema(
            path="broadcast.description",
            type="string",
            nullable=True,
            description="Full description",
        ),
        OutputFieldSchema(
            path="broadcast.credits",
            type="object",
            description="Names by role (director, actor...)",
        ),
    ],
    cost=_GUIDE_COST,
    permissions=_READ,
    context_key=CONTEXT_DOMAIN_BROADCASTS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📺", i18n_key="get_tv_broadcast", visible=True, category="tool"),
)

list_cinema_films_catalogue_manifest = ToolManifest(
    name="list_cinema_films_tool",
    tool_category="search",
    agent=AGENT_FILM,
    description=(
        "**Tool: list_cinema_films_tool** — Films at the cinema in the person's country: now "
        "showing, this week's releases, still showing, coming soon, best rated, hidden gems; "
        "genres by name; one origin (a country, or a part of the world). In the view's own "
        "order; a cut stated with the exact total; `origin_unread` counts the films left "
        "out because their origin could not be read.\n"
        "**Output**: `{films: [...], total, truncated, week_start, week_end, origin, "
        "origin_unread}`."
    ),
    semantic_keywords=[
        "films at the cinema this week",
        "new releases at the movies",
        "what films are showing",
        "upcoming films",
        "best rated films in theaters",
        "films à l'affiche",
        "Korean films at the cinema",
        "French films showing now",
    ],
    parameters=[
        ParameterSchema(
            name="view",
            type="string",
            required=False,
            description=CINEMA_VIEW_DESCRIPTION,
            constraints=[ParameterConstraint(kind="enum", value=[v.value for v in CinemaView])],
        ),
        _names_param("genres", FILM_GENRES_DESCRIPTION, MEDIA_TV_FILTER_VALUES_MAX),
        ParameterSchema(
            name="origin",
            type="string",
            required=False,
            description=FILM_ORIGIN_DESCRIPTION,
            constraints=[ParameterConstraint(kind="enum", value=[o.value for o in CinemaOrigin])],
        ),
        _limit_param(FILMS_LIMIT_DESCRIPTION, MEDIA_TOOL_FILMS_MAX),
        _country_param(),
    ],
    outputs=[
        OutputFieldSchema(path="films", type="array", description="The films"),
        *film_outputs("films[]."),
        OutputFieldSchema(
            path="total",
            type="integer",
            nullable=True,
            description="Films the view holds, exactly; null when TMDB's lists were read in part",
        ),
        OutputFieldSchema(
            path="listing_complete",
            type="boolean",
            description="Whether TMDB's lists were read whole",
        ),
        OutputFieldSchema(
            path="origin", type="string", nullable=True, description="The origin asked, if any"
        ),
        OutputFieldSchema(
            path="origin_unread",
            type="integer",
            description="Films left out because their origin could not be read",
        ),
        OutputFieldSchema(
            path="truncated", type="boolean", description="Whether the answer was cut"
        ),
    ],
    cost=_TMDB_COST,
    permissions=_READ,
    context_key=CONTEXT_DOMAIN_FILMS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🎬", i18n_key="list_cinema_films", visible=True, category="tool"
    ),
)

search_films_catalogue_manifest = ToolManifest(
    name="search_films_tool",
    tool_category="search",
    agent=AGENT_FILM,
    description=(
        "**Tool: search_films_tool** — Films TMDB knows for a title, most relevant first, "
        "with the exact number found. Fresh cached regional offers accompany matches when "
        "already observed; otherwise availability_source is not_requested, never absent. "
        "Use get_film_details_tool to verify an individual film's offers.\n"
        "**Output**: `{films: [...], total, truncated}`."
    ),
    semantic_keywords=[
        "tell me about the film Dune",
        "find a movie by its title",
        "what is the film about",
        "search a film",
    ],
    parameters=[
        ParameterSchema(
            name="query",
            type="string",
            required=True,
            description=FILM_QUERY_DESCRIPTION,
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
                ParameterConstraint(kind="max_length", value=MEDIA_FILM_SEARCH_MAX_CHARS),
            ],
        ),
        _limit_param(SEARCH_LIMIT_DESCRIPTION, MEDIA_TOOL_FILM_SEARCH_MAX),
        _country_param(),
    ],
    outputs=[
        OutputFieldSchema(path="films", type="array", description="The films found"),
        *film_outputs("films[]."),
        OutputFieldSchema(path="total", type="integer", description="Films TMDB found"),
        OutputFieldSchema(
            path="truncated", type="boolean", description="Whether the answer was cut"
        ),
    ],
    cost=_TMDB_COST,
    permissions=_READ,
    context_key=CONTEXT_DOMAIN_FILMS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🔎", i18n_key="search_films", visible=True, category="tool"),
)

get_film_details_catalogue_manifest = ToolManifest(
    name="get_film_details_tool",
    tool_category="search",
    agent=AGENT_FILM,
    description=(
        "**Tool: get_film_details_tool** — One film whole: synopsis (and its language when "
        "not the person's), runtime, genres, release and certification in the country, "
        "directors, producers, countries of origin, cast, rating, trailer link, and where "
        "to see it on TV: its upcoming "
        "broadcasts in the country's guide (`airings`; `airings_total` exact, or null when "
        "not known; `tv_guide_until` where the guide's days end).\n"
        "**Output**: `{film: {..., runtime_minutes, genres, directors, cast, trailer_url, "
        "airings, airings_total}}`."
    ),
    semantic_keywords=[
        "who is in this film",
        "film runtime and cast",
        "trailer of the film",
        "details of a movie",
    ],
    parameters=[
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
        _country_param(),
    ],
    outputs=[
        OutputFieldSchema(path="film", type="object", description="The film", semantic_type="Film"),
        *film_outputs("film."),
        OutputFieldSchema(
            path="film.runtime_minutes", type="integer", nullable=True, description="Runtime"
        ),
        OutputFieldSchema(path="film.genres", type="array", description="Genre names"),
        OutputFieldSchema(path="film.directors", type="array", description="Directors' names"),
        OutputFieldSchema(path="film.producers", type="array", description="Producers' names"),
        OutputFieldSchema(
            path="film.origin_countries",
            type="array",
            description="ISO 3166-1 codes of the countries the film comes from",
        ),
        OutputFieldSchema(path="film.cast", type="array", description="Cast (name, role)"),
        OutputFieldSchema(
            path="film.trailer_url", type="string", nullable=True, description="Trailer link"
        ),
        OutputFieldSchema(
            path="film.trailer_kind", type="string", nullable=True, description="Trailer or Teaser"
        ),
        OutputFieldSchema(
            path="film.regional_release",
            type="string",
            nullable=True,
            description="Its first theatrical date in the country (YYYY-MM-DD)",
        ),
        OutputFieldSchema(
            path="film.regional_release_kind",
            type="string",
            nullable=True,
            description="limited or theatrical",
        ),
        OutputFieldSchema(
            path="film.certification",
            type="string",
            nullable=True,
            description="The country's age certification",
        ),
        OutputFieldSchema(path="film.tagline", type="string", nullable=True, description="Tagline"),
        OutputFieldSchema(
            path="film.airings",
            type="array",
            description="Its upcoming broadcasts: channel, start_local, day_local, zone",
        ),
        *airings_outputs("film."),
        OutputFieldSchema(
            path="film.tv_guide_until",
            type="string",
            nullable=True,
            description=GUIDE_UNTIL_DESCRIPTION,
        ),
    ],
    cost=_TMDB_COST,
    permissions=_READ,
    context_key=CONTEXT_DOMAIN_FILMS,
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🎬", i18n_key="get_film_details", visible=True, category="tool"),
)

BROADCAST_AGENT_MANIFEST = AgentManifest(
    name=AGENT_BROADCAST,
    description=(
        "Agent reading the TV guide of the person's country: what airs now, tonight, "
        "tomorrow or on a given day, by channel, genre, part of the day or words, and one "
        "broadcast in full. Times are said on the guide's clock."
    ),
    tools=["get_tv_guide_tool", "get_tv_broadcast_tool"],
    max_parallel_runs=2,
    default_timeout_ms=8000,
    prompt_version="v1",
    owner_team="Team AI",
    version="1.0.0",
)

FILM_AGENT_MANIFEST = AgentManifest(
    name=AGENT_FILM,
    description=(
        "Agent reading the films at the cinema in the person's country and any film TMDB "
        "knows: lists by view and genre, a title search, one film in full with its trailer "
        "and where to see it on TV, the other works of a film's directors, and the person's "
        "watch list (keep or take out a film)."
    ),
    tools=[
        "list_cinema_films_tool",
        "list_stream_films_tool",
        "search_films_tool",
        "get_film_details_tool",
        get_film_directors_works_catalogue_manifest.name,
        "get_watchlist_tool",
        "update_watchlist_tool",
    ],
    max_parallel_runs=2,
    default_timeout_ms=10000,
    prompt_version="v1",
    owner_team="Team AI",
    version="1.0.0",
)

MEDIA_AGENT_MANIFESTS = [BROADCAST_AGENT_MANIFEST, FILM_AGENT_MANIFEST, SERIES_AGENT_MANIFEST]

MEDIA_TOOL_MANIFESTS = [
    get_tv_guide_catalogue_manifest,
    get_tv_broadcast_catalogue_manifest,
    list_cinema_films_catalogue_manifest,
    search_films_catalogue_manifest,
    get_film_details_catalogue_manifest,
    *WATCHLIST_TOOL_MANIFESTS,
    *STREAM_TOOL_MANIFESTS,
    *MAKERS_TOOL_MANIFESTS,
]

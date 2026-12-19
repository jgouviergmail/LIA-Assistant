"""Stream's six assistant doors, with one parameter contract per shared operation."""

from dataclasses import asdict
from typing import get_args

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_STREAM_SEARCH_MAX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_FILMS_MAX,
    MEDIA_TOOL_NAME_MAX_CHARS,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_WATCHLIST_MAX,
)
from src.domains.agents.constants import AGENT_SERIES, CONTEXT_DOMAIN_SERIES
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.media.makers_manifests import MAKERS_TOOL_MANIFESTS
from src.domains.agents.media.stream_wordings import (
    KEEP_DESCRIPTION,
    PLATFORM_DESCRIPTION,
    SERIES_ID_DESCRIPTION,
    TITLE_DESCRIPTION,
    TITLE_LIMIT_DESCRIPTION,
    VIEW_DESCRIPTION,
)
from src.domains.agents.media.wordings import (
    COUNTRY_DESCRIPTION,
    FILM_GENRES_DESCRIPTION,
    FILM_ORIGIN_DESCRIPTION,
    FILMS_LIMIT_DESCRIPTION,
)
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.agents.registry.catalogue import (
    REASON_UNDONE_BY_ONE_CALL,
    AgentManifest,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    DISPLAY_LABEL,
    FREE_QUERY,
    RESULT_BOUND,
    RESULT_COLLECTION,
)
from src.domains.agents.semantic.card_entities import card_entity
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.stream_models import StreamView
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.works import WorkKind

ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_SERIES,
        agent_name=AGENT_SERIES,
        primary_id_field="tmdb_id",
        display_name_field="title",
        reference_fields=["title", "original_title", "year"],
        icon="📺",
    )
)

_COST = CostProfile(est_tokens_in=80, est_tokens_out=600, est_cost_usd=0.0, est_latency_ms=500)
_PUBLIC = PermissionProfile(required_scopes=[], hitl_required=False, data_classification="PUBLIC")
_PRIVATE = PermissionProfile(
    required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
)


def _enum(name: str, words: str, values: list[str]) -> ParameterSchema:
    return ParameterSchema(
        name=name,
        type="string",
        required=False,
        description=words,
        semantic_disposition=BEHAVIOUR_SWITCH,
        constraints=[ParameterConstraint(kind="enum", value=values)],
    )


def _country() -> ParameterSchema:
    return _enum("country", COUNTRY_DESCRIPTION, sorted(MEDIA_COUNTRIES))


def _limit(words: str, maximum: int) -> ParameterSchema:
    return ParameterSchema(
        name="limit",
        type="integer",
        required=False,
        description=words,
        semantic_disposition=RESULT_BOUND,
        constraints=[
            ParameterConstraint(kind="minimum", value=1),
            ParameterConstraint(kind="maximum", value=maximum),
        ],
    )


def _id() -> ParameterSchema:
    return ParameterSchema(
        name="tmdb_id",
        type="integer",
        required=True,
        description=SERIES_ID_DESCRIPTION,
        semantic_type=WORK_VOCABULARY["tv"].semantic_id,
        schema={"type": "integer", "exclusiveMinimum": 0, "maximum": MEDIA_TMDB_ID_MAX},
        constraints=[
            ParameterConstraint(kind="minimum", value=1),
            ParameterConstraint(kind="maximum", value=MEDIA_TMDB_ID_MAX),
        ],
    )


def _outputs(kind: WorkKind, *, single: bool = False) -> list[OutputFieldSchema]:
    vocabulary = WORK_VOCABULARY[kind]
    root = vocabulary.result_key
    prefix = root + ("." if single else "[].")
    return [
        OutputFieldSchema(
            path=root,
            type="object" if single else "array",
            description="Typed source facts; offers are dated regional observations, never a permanent availability claim",
            # The work's own class: its fields mean what it relates (ADR-335, 2026-12-06).
            semantic_type=card_entity(vocabulary.item_type),
        ),
        OutputFieldSchema(
            path=prefix + "tmdb_id",
            type="integer",
            description="TMDB identifier within its kind",
            semantic_type=vocabulary.semantic_id,
        ),
        OutputFieldSchema(
            path=prefix + "title",
            type="string",
            description="Source title",
            semantic_disposition=DISPLAY_LABEL,
        ),
        OutputFieldSchema(
            path=prefix + "availability",
            type="object",
            nullable=True,
            description="Country, offers with provider and monetization, observed_at and expires_at; null means unchecked or unavailable, never absent",
            semantic_disposition=RESULT_COLLECTION,
        ),
    ]


def _manifest(
    name: str,
    kind: WorkKind,
    description: str,
    keywords: list[str],
    parameters: list[ParameterSchema],
    *,
    private: bool = False,
    write: bool = False,
    single: bool = False,
) -> ToolManifest:
    vocabulary = WORK_VOCABULARY[kind]
    return ToolManifest(
        name=name,
        agent=vocabulary.agent,
        description=description,
        semantic_keywords=keywords,
        parameters=parameters,
        outputs=(
            [
                OutputFieldSchema(
                    path="series",
                    type="object",
                    description="Typed reference acted on",
                    semantic_type="TVSeries",
                ),
                OutputFieldSchema(
                    path="series.tmdb_id",
                    type="integer",
                    description="Series identifier",
                    semantic_type=vocabulary.semantic_id,
                ),
                OutputFieldSchema(
                    path="series.kind",
                    type="string",
                    description="tv namespace",
                    semantic_disposition=DISPLAY_LABEL,
                ),
                OutputFieldSchema(
                    path="kept",
                    type="boolean",
                    description="Whether the list now holds this series",
                    semantic_disposition=BEHAVIOUR_SWITCH,
                ),
            ]
            if write
            else _outputs(kind, single=single)
        ),
        cost=_COST,
        permissions=_PRIVATE if private else _PUBLIC,
        context_key=vocabulary.result_key,
        tool_category="update" if write else "search",
        mutation_policy="reversible" if write else "read",
        mutation_policy_reason=REASON_UNDONE_BY_ONE_CALL if write else None,
        version="1.0.0",
        maintainer="Team Agents",
        display=DisplayMetadata(
            emoji="📺", i18n_key=name.removesuffix("_tool"), visible=True, category="tool"
        ),
    )


def _listing(kind: WorkKind) -> ToolManifest:
    key = WORK_VOCABULARY[kind].result_key
    return _manifest(
        f"list_stream_{key}_tool",
        kind,
        f"List {key} in Media Stream's bounded regional selection. One page, never the whole provider catalogue. "
        "Preparing/unavailable is a refusal, not an empty result; do not loop while preparing. "
        "A retained stale page is dated evidence only. Exact total describes this selection, not all available titles. "
        "Unknown genres are stated. Rental/purchase offers do not imply inclusion in a followed brand. "
        f"Output: {{{key}, total, truncated, freshness, fresh_until, failed_sources, unmatched_genres}}.",
        (
            [
                "streaming films",
                "films en streaming",
                "Streaming Filme",
                "películas en streaming",
                "film in streaming",
                "流媒体电影",
            ]
            if kind == "movie"
            else [
                "streaming series",
                "séries en streaming",
                "Streaming Serien",
                "series en streaming",
                "serie in streaming",
                "流媒体电视剧",
            ]
        ),
        [
            _enum("view", VIEW_DESCRIPTION, list(get_args(StreamView.__value__))),
            _enum("platform", PLATFORM_DESCRIPTION, [key.value for key in PlatformKey]),
            ParameterSchema(
                name="genres",
                type="array",
                required=False,
                description=FILM_GENRES_DESCRIPTION,
                semantic_disposition=BEHAVIOUR_SWITCH,
                constraints=[
                    ParameterConstraint(kind="max_length", value=MEDIA_TV_FILTER_VALUES_MAX)
                ],
                schema={
                    "type": "array",
                    "maxItems": MEDIA_TV_FILTER_VALUES_MAX,
                    "items": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": MEDIA_TOOL_NAME_MAX_CHARS,
                        "x-semantic-disposition": asdict(FREE_QUERY),
                    },
                },
            ),
            _enum("origin", FILM_ORIGIN_DESCRIPTION, [origin.value for origin in CinemaOrigin]),
            _limit(FILMS_LIMIT_DESCRIPTION, MEDIA_TOOL_FILMS_MAX),
            _country(),
        ],
    )


STREAM_TOOL_MANIFESTS = [
    _listing("movie"),
    _listing("tv"),
    _manifest(
        "search_series_tool",
        "tv",
        "Search TMDB series by title beyond the selection. One bounded source page, separately dated regional offers. A cold search reports preparing; never poll repeatedly in one turn. Output: {series, provider_totals, examined, truncated, offer_failures, failed_sources}.",
        [
            "find a series by title",
            "chercher une série",
            "Serie suchen",
            "buscar serie",
            "cerca serie",
            "搜索电视剧",
        ],
        [
            ParameterSchema(
                name="query",
                type="string",
                required=True,
                description=TITLE_DESCRIPTION,
                semantic_disposition=FREE_QUERY,
                constraints=[
                    ParameterConstraint(kind="min_length", value=1),
                    ParameterConstraint(kind="max_length", value=MEDIA_FILM_SEARCH_MAX_CHARS),
                ],
            ),
            _limit(TITLE_LIMIT_DESCRIPTION, MEDIA_STREAM_SEARCH_MAX),
            _country(),
        ],
    ),
    _manifest(
        "get_series_details_tool",
        "tv",
        "Read one series: synopsis, creators, cast, seasons, episodes, typical episode duration separately from last episode duration, official trailer and dated regional offers. An absent value is unknown, never zero. Output: {series: {...}}.",
        [
            "series cast and seasons",
            "fiche série",
            "Details zur Serie",
            "detalles de la serie",
            "dettagli serie",
            "电视剧详情",
        ],
        [_id(), _country()],
        single=True,
    ),
    _manifest(
        "get_series_watchlist_tool",
        "tv",
        f"Read every series the person kept, without provider calls. No current availability claim. Common quota: {MEDIA_WATCHLIST_MAX} films and series. Output: {{series: [...], total, truncated: false}}.",
        [
            "my saved series",
            "mes séries à voir",
            "meine Serienliste",
            "mis series guardadas",
            "le mie serie",
            "待看电视剧",
        ],
        [],
        private=True,
    ),
    _manifest(
        "update_series_watchlist_tool",
        "tv",
        f"Keep a series by its typed ID, or remove it. Shared quota {MEDIA_WATCHLIST_MAX} films and series; idempotent and undone by one opposite call. Output: {{series: {{tmdb_id, kind}}, kept}}.",
        [
            "keep this series",
            "garde la deuxième série",
            "Serie merken",
            "guardar serie",
            "salva serie",
            "收藏电视剧",
        ],
        [
            _id(),
            ParameterSchema(
                name="keep",
                type="boolean",
                required=True,
                description=KEEP_DESCRIPTION,
                semantic_disposition=BEHAVIOUR_SWITCH,
            ),
        ],
        private=True,
        write=True,
        single=True,
    ),
]

SERIES_AGENT_MANIFEST = AgentManifest(
    name=AGENT_SERIES,
    description=(
        "Series in Media Stream, title lookup, dated regional offers, details, the other works "
        "of a series' creators and personal watch list."
    ),
    tools=[
        tool.name
        for tool in (*STREAM_TOOL_MANIFESTS, *MAKERS_TOOL_MANIFESTS)
        if tool.agent == AGENT_SERIES
    ],
    max_parallel_runs=2,
    default_timeout_ms=10000,
    prompt_version="v1",
    owner_team="Team AI",
    version="1.0.0",
)

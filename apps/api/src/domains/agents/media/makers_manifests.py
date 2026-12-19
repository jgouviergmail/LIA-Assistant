"""Catalogue manifests of the makers' works tools (ADR-401 amendment 2026-12-17).

« Films of the director » for the assistant, as the sheet shows them: the works of a film's
directors for the film agent, of a series' creators for the series agent — read through the
page's own door (``domains/media/makers.py``), no model and nothing billed (TMDB is the
instance's keyless connector).

The works come back in two typed lists, ``films`` and ``series``: the cards they draw, and the
identifiers each sheet's tool reads (a TMDB number names a film or a series, never both).
Aggregated into the film and series agents (``catalogue_manifests``, ``stream_manifests``); every
bound is published from the constant the tool reads (ADR-184).
"""

from __future__ import annotations

from src.core.constants import MEDIA_TMDB_ID_MAX, MEDIA_TOOL_MAKER_WORKS_MAX
from src.domains.agents.media.stream_wordings import SERIES_ID_DESCRIPTION
from src.domains.agents.media.wordings import (
    COUNTRY_DESCRIPTION,
    MAKER_WORKS_LIMIT_DESCRIPTION,
    TMDB_ID_DESCRIPTION,
)
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.agents.registry.catalogue import (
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
    CUT_FLAG,
    DISPLAY_LABEL,
    EXACT_COUNT,
    OUTCOME_FLAG,
    RESULT_BOUND,
    RESULT_COLLECTION,
)
from src.domains.agents.semantic.card_entities import card_entity
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.works import WorkKind

# One work's page and up to three makers' pages, each cached for days.
_COST = CostProfile(est_tokens_in=80, est_tokens_out=900, est_cost_usd=0.0, est_latency_ms=700)
_PUBLIC = PermissionProfile(required_scopes=[], hitl_required=False, data_classification="PUBLIC")

#: What each sheet's id is said to be, by the kind of work it names.
_ID_DESCRIPTIONS: dict[WorkKind, str] = {
    "movie": TMDB_ID_DESCRIPTION,
    "tv": SERIES_ID_DESCRIPTION,
}


def _parameters(kind: WorkKind) -> list[ParameterSchema]:
    """The work the makers are asked of, how many works each, and the country its sheet reads."""
    return [
        ParameterSchema(
            name="tmdb_id",
            type="integer",
            required=True,
            description=_ID_DESCRIPTIONS[kind],
            semantic_type=WORK_VOCABULARY[kind].semantic_id,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=MEDIA_TMDB_ID_MAX),
            ],
        ),
        ParameterSchema(
            name="limit",
            type="integer",
            required=False,
            description=MAKER_WORKS_LIMIT_DESCRIPTION,
            semantic_disposition=RESULT_BOUND,
            constraints=[
                ParameterConstraint(kind="minimum", value=1),
                ParameterConstraint(kind="maximum", value=MEDIA_TOOL_MAKER_WORKS_MAX),
            ],
        ),
        ParameterSchema(
            name="country",
            type="string",
            required=False,
            description=COUNTRY_DESCRIPTION,
            semantic_disposition=BEHAVIOUR_SWITCH,
            constraints=[ParameterConstraint(kind="enum", value=sorted(MEDIA_COUNTRIES))],
        ),
    ]


def _works(kind: WorkKind) -> list[OutputFieldSchema]:
    """One kind's works: the cards they draw, each identifier in its own namespace."""
    vocabulary = WORK_VOCABULARY[kind]
    root = vocabulary.result_key
    return [
        OutputFieldSchema(
            path=root,
            type="array",
            description="The makers' works of this kind, the latest first",
            # The work's own class: its fields mean what it relates (ADR-335).
            semantic_type=card_entity(vocabulary.item_type),
        ),
        OutputFieldSchema(
            path=f"{root}[].tmdb_id",
            type="integer",
            description="TMDB identifier within its kind",
            semantic_type=vocabulary.semantic_id,
        ),
        OutputFieldSchema(
            path=f"{root}[].title",
            type="string",
            description="Title, in the person's language when TMDB holds one",
            semantic_disposition=DISPLAY_LABEL,
        ),
    ]


_MAKERS_OUTPUTS = [
    OutputFieldSchema(
        path="makers",
        type="array",
        description="The work's makers TMDB names by id, in its credits' order",
        semantic_disposition=RESULT_COLLECTION,
    ),
    OutputFieldSchema(
        path="makers[].name",
        type="string",
        description="Their name",
        semantic_disposition=DISPLAY_LABEL,
    ),
    OutputFieldSchema(
        path="makers[].status",
        type="string",
        description=(
            "used (works listed), empty (TMDB lists none), unavailable (their page could not "
            "be read: never « no work »)"
        ),
        semantic_disposition=OUTCOME_FLAG,
    ),
    OutputFieldSchema(
        path="makers[].total",
        type="integer",
        nullable=True,
        description="Every work they made, exactly; null when their page was not read",
        semantic_disposition=EXACT_COUNT,
    ),
    OutputFieldSchema(
        path="makers[].truncated",
        type="boolean",
        description="Whether only their latest works are listed",
        semantic_disposition=CUT_FLAG,
    ),
]

_OUTPUT_LINE = (
    "**Output**: `{makers: [{name, role, status, total, truncated}], films: [{tmdb_id, title, "
    "year, release_date, genres, made_by, current}], series: [...]}` — `made_by` lists which of "
    "the work's makers made it (name, role), `current` marks the work asked."
)


def _manifest(name: str, kind: WorkKind, description: str, keywords: list[str]) -> ToolManifest:
    """A makers' works tool of the agent that owns ``kind``."""
    vocabulary = WORK_VOCABULARY[kind]
    return ToolManifest(
        name=name,
        agent=vocabulary.agent,
        tool_category="search",
        mutation_policy="read",
        description=f"**Tool: {name}** — {description}\n{_OUTPUT_LINE}",
        semantic_keywords=keywords,
        parameters=_parameters(kind),
        outputs=[*_MAKERS_OUTPUTS, *_works("movie"), *_works("tv")],
        cost=_COST,
        permissions=_PUBLIC,
        context_key=vocabulary.result_key,
        version="1.0.0",
        maintainer="Team Agents",
        display=DisplayMetadata(
            emoji="🎬", i18n_key=name.removesuffix("_tool"), visible=True, category="tool"
        ),
    )


get_film_directors_works_catalogue_manifest = _manifest(
    "get_film_directors_works_tool",
    "movie",
    "The works of a film's directors, the latest first: their films and their series, each "
    "with its year and genres. Read from the FILM's TMDB id (search_films_tool finds it from a "
    "title): a person's name alone is not searched. A director whose TMDB page could not be read "
    "is said (`status: unavailable`), never « no work »; each director's latest `limit` works "
    "are listed, `total` exact.",
    [
        "other films by the director of this film",
        "the director's filmography",
        "autres films du réalisateur",
        "filmographie du réalisateur de ce film",
        "weitere Filme des Regisseurs",
        "otras películas del director",
        "altri film del regista",
        "这部电影导演的其他作品",
    ],
)

get_series_creators_works_catalogue_manifest = _manifest(
    "get_series_creators_works_tool",
    "tv",
    "The works of a series' creators, the latest first: their series and their films, each "
    "with its year and genres. Read from the SERIES' TMDB id (search_series_tool finds it from a "
    "title): a person's name alone is not searched. A creator whose TMDB page could not be read "
    "is said (`status: unavailable`), never « no work »; each creator's latest `limit` works are "
    "listed, `total` exact.",
    [
        "other series by the creator of this series",
        "the showrunner's other works",
        "autres œuvres du créateur de la série",
        "weitere Werke des Serienschöpfers",
        "otras obras del creador de la serie",
        "altre opere del creatore della serie",
        "这部剧主创的其他作品",
    ],
)

MAKERS_TOOL_MANIFESTS = [
    get_film_directors_works_catalogue_manifest,
    get_series_creators_works_catalogue_manifest,
]

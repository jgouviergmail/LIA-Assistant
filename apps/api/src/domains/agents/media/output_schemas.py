"""What the Media tools answer: their output schemas, shared by their manifests (lots F, G).

A field published here is one the tools' payloads carry (``media/payloads.py``); a value
the tools may not know is ``nullable`` and says what its null means (ADR-292): « not
known » is never « not on TV ».
"""

from __future__ import annotations

from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.value_dispositions import RESULT_COLLECTION

#: Where the guide's days end; « not on TV » means « not before ». Null: guide not read.
GUIDE_UNTIL_DESCRIPTION = "Where the TV guide's days end (ISO); null when it was not read"


def broadcast_outputs(prefix: str) -> list[OutputFieldSchema]:
    """A broadcast as the guide's tools answer it."""
    return [
        OutputFieldSchema(path=f"{prefix}id", type="string", description="The item's id"),
        OutputFieldSchema(path=f"{prefix}channel", type="string", description="Channel name"),
        OutputFieldSchema(
            path=f"{prefix}channel_id", type="string", description="Channel source id"
        ),
        OutputFieldSchema(path=f"{prefix}title", type="string", description="Title"),
        OutputFieldSchema(
            path=f"{prefix}start_at",
            type="string",
            description="Start instant (ISO 8601 with offset)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path=f"{prefix}start_local",
            type="string",
            description="Start on the guide's clock (HH:MM, the guide's zone in `zone`)",
        ),
        OutputFieldSchema(
            path=f"{prefix}country", type="string", description="Its guide's country"
        ),
        OutputFieldSchema(path=f"{prefix}zone", type="string", description="Its guide's zone"),
        OutputFieldSchema(
            path=f"{prefix}stop_local", type="string", description="End on the guide's clock"
        ),
        OutputFieldSchema(
            path=f"{prefix}duration_minutes", type="integer", description="Length in minutes"
        ),
        OutputFieldSchema(path=f"{prefix}genre", type="string", description="Genre"),
        OutputFieldSchema(
            path=f"{prefix}synopsis", type="string", nullable=True, description="Synopsis"
        ),
        OutputFieldSchema(
            path=f"{prefix}on_air", type="boolean", description="Whether it aired when read"
        ),
        OutputFieldSchema(
            path=f"{prefix}then",
            type="object",
            nullable=True,
            description="What airs next on its channel (live view): title, start_local",
        ),
        OutputFieldSchema(
            path=f"{prefix}age_rating",
            type="integer",
            nullable=True,
            description="The minimum age it is rated for",
        ),
        OutputFieldSchema(
            path=f"{prefix}has_subtitles", type="boolean", description="Whether it is subtitled"
        ),
        OutputFieldSchema(
            path=f"{prefix}audio_described",
            type="boolean",
            description="Whether it is audio described",
        ),
        OutputFieldSchema(
            path=f"{prefix}film",
            type="object",
            nullable=True,
            description="The TMDB film it was matched to (tmdb_id, rating, votes)",
        ),
        OutputFieldSchema(
            path=f"{prefix}film.tmdb_id",
            type="integer",
            nullable=True,
            description="TMDB's id of the matched film (for its details)",
            semantic_type="tmdb_film_id",
        ),
    ]


def film_outputs(prefix: str) -> list[OutputFieldSchema]:
    """A film as the cinema's tools answer it."""
    return [
        OutputFieldSchema(
            path=f"{prefix}availability",
            type="object",
            nullable=True,
            description="Optional regional offers, with country, observed_at and expires_at; absent means not checked or unavailable, never no offers. Search reads cached offers only; detail verifies them.",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path=f"{prefix}tmdb_id",
            type="integer",
            description="TMDB's id",
            semantic_type="tmdb_film_id",
        ),
        OutputFieldSchema(path=f"{prefix}title", type="string", description="Title"),
        OutputFieldSchema(
            path=f"{prefix}original_title",
            type="string",
            nullable=True,
            description="Original title",
        ),
        OutputFieldSchema(
            path=f"{prefix}release_date",
            type="string",
            nullable=True,
            description=(
                "On a list, the country's first theatrical date; on a film read whole, "
                "TMDB's primary date (the country's is `regional_release`). YYYY-MM-DD"
            ),
        ),
        OutputFieldSchema(
            path=f"{prefix}vote_average",
            type="number",
            nullable=True,
            description="TMDB members' rating out of 10",
        ),
        OutputFieldSchema(
            path=f"{prefix}vote_count", type="integer", description="How many members rated it"
        ),
        OutputFieldSchema(
            path=f"{prefix}overview", type="string", nullable=True, description="Synopsis"
        ),
    ]


def airings_outputs(prefix: str) -> list[OutputFieldSchema]:
    """Where a film airs on TV, as both the details and the watch list publish it."""
    return [
        OutputFieldSchema(
            path=f"{prefix}airings_total",
            type="integer",
            nullable=True,
            description=(
                "Its upcoming broadcasts, exactly; null = NOT KNOWN (guide not read, or still "
                "identifying films), never « not on TV »"
            ),
        ),
    ]

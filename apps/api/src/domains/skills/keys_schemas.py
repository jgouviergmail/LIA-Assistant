"""What the skill keys' routes take and answer (ADR-327 amendment 2026-12-04).

A key is WRITE-ONLY: the request carries it once, and no answer ever does —
a listing shows its last characters at most, enough to tell two keys apart.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, SecretStr

from src.core.constants import SKILL_KEY_DEFAULT_HEADER, SKILL_KEY_HEADER_MAX_CHARS
from src.domains.agents.python_sandbox.egress.hosts import MAX_HOST_LENGTH


class SkillKeyWrite(BaseModel):
    """A key to keep under the name the route carries — created, or replaced.

    The lengths below are outer guards, twice what a field may hold: what a
    person can type wrong is refused by the service, by the FIELD and its reason
    (``skills/keys.py``), which the screen translates — never by this schema's
    own list, which it could only read as « could not be saved ».
    """

    value: SecretStr = Field(
        ...,
        description=(
            "The key itself. Encrypted at rest, never returned, and never handed to a "
            "sandbox: a command holds a per-run token the egress proxy swaps."
        ),
    )
    host: str = Field(
        ...,
        max_length=MAX_HOST_LENGTH * 2,
        description=(
            "The bare hostname the key may travel to (no scheme, no port, no path). "
            "The proxy swaps the token there alone; that host is permitted for this "
            "skill's commands, without the conversation's files."
        ),
    )
    header_name: str = Field(
        default=SKILL_KEY_DEFAULT_HEADER,
        max_length=SKILL_KEY_HEADER_MAX_CHARS * 2,
        description=(
            "The header the key may travel in. The address's query is covered too, "
            "so a key sent as a URL parameter needs nothing more."
        ),
    )


class SkillKeyView(BaseModel):
    """A stored key as its owner reads it — everything but the key."""

    name: str = Field(..., description="The environment variable a command reads.")
    host: str = Field(..., description="The host the key may travel to.")
    header_name: str = Field(..., description="The header the key may travel in.")
    value_hint: str = Field(
        ...,
        description=(
            "The key's last characters when it is long enough for them to reveal "
            "nothing; empty otherwise."
        ),
    )
    updated_at: datetime = Field(..., description="When the key was last written.")


class SkillKeysResponse(BaseModel):
    """The keys of one skill or one plugin, with the bounds a writer is held to."""

    keys: list[SkillKeyView] = Field(..., description="Every key of the scope, by name.")
    max_keys: int = Field(
        ...,
        description="How many keys the scope may keep (ADR-184); 0: the instance keeps none.",
    )
    name_max_chars: int = Field(..., description="Longest variable name.")
    value_min_chars: int = Field(
        ...,
        description=(
            "Shortest key: under it, a value would not be removed from what a command prints."
        ),
    )
    value_max_chars: int = Field(..., description="Longest key.")
    default_header: str = Field(..., description="The header a key travels in when none is typed.")
    network_available: bool = Field(
        ...,
        description=(
            "Whether a skill's command may reach the network on this instance now. "
            "False: a key is kept, and nothing carries it — the screen says so."
        ),
    )


__all__ = ["SkillKeyView", "SkillKeyWrite", "SkillKeysResponse"]

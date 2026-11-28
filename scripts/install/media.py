"""Optional TMDB key for Media's cinema (ADR-401): a closed name and an env-safe value."""

from __future__ import annotations

import re
from collections.abc import Mapping

TMDB_ENV_KEYS = ("TMDB_API_KEY",)


def valid_tmdb_value(value: str) -> bool:
    """A bounded single-line key, not a claim that TMDB accepts it."""
    return re.fullmatch(r"[A-Za-z0-9_.-]{16,1024}", value) is not None


def validate_media_settings(values: Mapping[str, str]) -> dict[str, str]:
    """Accept a skipped cinema, or an injection-safe instance key.

    Args:
        values: ``{"TMDB_API_KEY": value}``; an empty value means no cinema.

    Returns:
        The validated settings, or an empty mapping when the key was skipped.

    Raises:
        ValueError: ``invalid_media_configuration`` for a malformed key, or
            ``incomplete_media_configuration`` for an unexpected name.
    """
    if not values:
        return {}
    if set(values) != set(TMDB_ENV_KEYS):
        raise ValueError("incomplete_media_configuration")
    key = values["TMDB_API_KEY"]
    if not key:
        return {}
    if not valid_tmdb_value(key):
        raise ValueError("invalid_media_configuration")
    return dict(values)

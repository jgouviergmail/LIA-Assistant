"""Small, typed value readers shared by movie and TV catalogue projections."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import date
from typing import Final

from src.domains.media.tv_normalization import clean_line

_IMAGE_PATH_RE: Final = re.compile(r"^/[A-Za-z0-9]{1,64}\.(?:jpg|png)$")
_LANGUAGE_RE: Final = re.compile(r"^[a-z]{2}$")


def mapping(raw: object) -> Mapping[str, object]:
    """Read an object without inventing fields for a malformed nested block."""
    return raw if isinstance(raw, dict) else {}


def items(raw: object) -> list[object]:
    """Read a list; required source boundaries validate its shape before using this."""
    return raw if isinstance(raw, list) else []


def text(raw: object, max_chars: int) -> str | None:
    """Normalize bounded plain catalogue text using the existing Media sanitizer."""
    return clean_line(raw, max_chars) if isinstance(raw, str) else None


def whole(raw: object) -> int | None:
    """Read an integer without accepting the JSON boolean subclass."""
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else None


def number(raw: object) -> float | None:
    """Read a finite numeric fact; JSON booleans and nonfinite numbers are unreadable."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    try:
        value = float(raw)
    except OverflowError:
        return None
    return value if math.isfinite(value) else None


def day(raw: object) -> date | None:
    """Read a provider date or date prefix; no host timezone is involved."""
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def language(raw: object) -> str | None:
    """Read a source language code, not an account's language preference."""
    return raw if isinstance(raw, str) and _LANGUAGE_RE.fullmatch(raw) else None


def image_path(raw: object) -> str | None:
    """Admit one raster filename at TMDB's CDN root, never a document or external URL."""
    return raw if isinstance(raw, str) and _IMAGE_PATH_RE.fullmatch(raw) else None

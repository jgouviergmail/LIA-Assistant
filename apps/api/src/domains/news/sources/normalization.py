"""Lossless News identity, text and dates; no editorial filtering or language fallback."""

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.core.constants import NEWS_LANGUAGE_TAG_MAX_CHARS, NEWS_URL_MAX_BYTES
from src.infrastructure.web_content.metadata import json_array, json_object
from src.infrastructure.web_content.urls import public_reference

_LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
_TRACKING_KEYS = frozenset({"fbclid", "gclid", "dclid", "mc_cid", "mc_eid"})
_CREDENTIAL_KEYS = frozenset(
    {"access_token", "api_key", "apikey", "auth_token", "authorization", "password"}
)


def author_names(value: object) -> tuple[str, ...]:
    """Retain explicitly named authors from feed or JSON-LD declarations, never URLs as names."""
    entries = json_array(value) if isinstance(value, list) else [value]
    names: list[str] = []
    for entry in entries:
        name = text_value(entry if isinstance(entry, str) else json_object(entry).get("name"))
        if name and name.strip():
            names.append(name.strip())
    return tuple(dict.fromkeys(names))


def source_language(value: object) -> str | None:
    """Keep a syntactically valid source tag, including languages the app does not offer."""
    if not isinstance(value, str):
        return None
    tag = value.strip().replace("_", "-")
    if len(tag) > NEWS_LANGUAGE_TAG_MAX_CHARS or not _LANGUAGE_TAG.fullmatch(tag):
        return None
    return tag


def canonical_url(value: str, base: str) -> str | None:
    """Resolve public link spelling without performing DNS or removing semantic query fields.

    Fetching still requires the pinned validator. Empty links, credentials, controls,
    invalid ports and literal internal addresses are refused before they can be stored.
    """
    absolute = public_reference(value, base)
    if absolute is None:
        return None
    parts = urlsplit(absolute)
    parameters = parse_qsl(parts.query, keep_blank_values=True)
    if any(key.lower() in _CREDENTIAL_KEYS for key, _ in parameters):
        return None
    query = urlencode(
        [
            (key, val)
            for key, val in parameters
            if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_KEYS
        ]
    )
    result = urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
    return result if len(result.encode()) <= NEWS_URL_MAX_BYTES else None


def article_destination(value: str | None) -> str | None:
    """The safe original link offered by cards, readers and authenticated redirects."""
    return canonical_url(value, value) if value else None


def source_date(value: str | None) -> datetime | None:
    """An offset-bearing publisher instant in UTC; a missing/naive date stays unknown."""
    if not value:
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        try:
            instant = parsedate_to_datetime(value)
        except ValueError, TypeError, OverflowError:
            return None
    if instant.tzinfo is None:
        return None
    try:
        return instant.astimezone(UTC)
    except OverflowError, ValueError:
        return None


def text_value(value: object) -> str | None:
    """A string field without controls; invalid Unicode raises for the source boundary to refuse."""
    if not isinstance(value, str):
        return None
    value.encode("utf-8", errors="strict")
    cleaned = "".join(char if ord(char) >= 32 or char in "\n\t" else " " for char in value)
    return cleaned.strip() or None


def content_digest(fields: Mapping[str, str | None | tuple[str, ...]]) -> str:
    """Hash source evidence, never fetch time, preferences or mutable model configuration."""
    payload = json.dumps(dict(fields), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()

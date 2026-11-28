"""Every cache-TTL setting is read by the code (connector settings audit, 2026-11-25).

Eleven of them configured caches that do not exist: no client caches a calendar, a
Drive listing, a task list, a mail LIST or a Wikipedia answer, yet ``.env.example``
documented a lifetime for each. Their only reader was a string-keyed table inside the
configuration (``get_connector_cache_ttl``) that no caller asked for those keys, and
that answered any key it did not know with a silent 300 seconds. A knob nobody reads
teaches an operator that turning it does something.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.core.config import Settings

API_ROOT = Path(__file__).resolve().parents[2]
SRC = API_ROOT / "src"


def _cache_ttl_settings() -> list[str]:
    return sorted(name for name in Settings.model_fields if "cache" in name and "ttl" in name)


def _source_outside_config() -> str:
    chunks: list[str] = []
    for path in SRC.rglob("*.py"):
        if "core" in path.parts and "config" in path.parts:
            continue
        chunks.append(path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def _unread(names: list[str], source: str) -> list[str]:
    """Names neither read as an attribute nor named as a setting string."""
    return [
        name
        for name in names
        if not re.search(rf"\.{re.escape(name)}\b|[\"']{re.escape(name)}[\"']", source)
    ]


def test_the_guard_sees_the_settings() -> None:
    assert len(_cache_ttl_settings()) > 5


def test_the_guard_refuses_an_unread_setting() -> None:
    """Proven on a fixture: a setting only the configuration mentions is reported."""
    fixture = (
        "ttl = settings.contacts_cache_list_ttl_seconds\nkey = 'emails_cache_search_ttl_seconds'"
    )

    unread = _unread(
        ["contacts_cache_list_ttl_seconds", "emails_cache_search_ttl_seconds", "ghost_cache_ttl"],
        fixture,
    )

    assert unread == ["ghost_cache_ttl"]


def test_every_cache_ttl_setting_has_a_reader() -> None:
    unread = _unread(_cache_ttl_settings(), _source_outside_config())

    assert not unread, (
        f"cache TTL settings with no reader: {unread} — delete them (and their .env lines), "
        "or wire the cache they configure"
    )

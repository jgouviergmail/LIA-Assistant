"""A place's Google Maps link is ONE contract, read in two languages.

The API emits it (``build_place_url``) and the browser admits it into the Position
map (``apps/web/src/lib/place-position-data.ts``). On 2026-11-25 the API started to
hand Google's own ``googleMapsUri`` (``https://maps.google.com/?cid=…``) while the
browser still admitted ``www.google.com/maps/place|search/`` alone: every Position
map of the next day fell back to its source list (production, 2026-11-26).

Both sides now answer one oracle, ``apps/web/src/lib/__tests__/google-maps-links.json``
(the browser's own test reads it too), and the browser's host list is held to the
API's. It reads the TypeScript source rather than a generated artefact: a generator
would be a third place to keep in step.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.domains.agents.display.urls import GOOGLE_MAPS_HOSTS, build_place_url
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_PLACE_ID = "ChIJabc"
_WORDS = "Le Comptoir"


def _web_lib(*parts: str) -> Path:
    """A file of ``apps/web/src/lib``."""
    path = Path(repo_root_or_skip()).joinpath("apps", "web", "src", "lib", *parts)
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path


def _oracle() -> dict[str, list[str]]:
    """The links both sides admit, and those both refuse."""
    text = _web_lib("__tests__", "google-maps-links.json").read_text(encoding="utf-8")
    oracle: dict[str, list[str]] = json.loads(text)
    return oracle


def _emitted(given: str) -> str:
    return build_place_url(place_id=_PLACE_ID, query=_WORDS, maps_url=given)


class TestOneLinkContract:
    def test_the_api_emits_every_link_the_browser_admits(self) -> None:
        accepted = _oracle()["accepted"]
        assert accepted
        assert [url for url in accepted if _emitted(url) != url] == []

    def test_the_api_never_emits_a_link_the_browser_refuses(self) -> None:
        """A refused link gives way to the documented search, which is admitted."""
        fallback = build_place_url(place_id=_PLACE_ID, query=_WORDS)
        refused = _oracle()["refused"]
        assert refused
        assert [url for url in refused if _emitted(url) != fallback] == []

    def test_the_documented_search_is_itself_an_admitted_link(self) -> None:
        fallback = build_place_url(place_id=_PLACE_ID, query=_WORDS)
        assert _emitted(fallback) == fallback

    def test_the_browser_admits_the_hosts_the_api_emits(self) -> None:
        source = _web_lib("place-position-data.ts").read_text(encoding="utf-8")
        match = re.search(r"export const GOOGLE_MAPS_HOSTS = \[(.*?)\] as const", source, re.S)
        assert match, "GOOGLE_MAPS_HOSTS is not declared as an `as const` tuple"
        assert set(re.findall(r"'([^']+)'", match.group(1))) == set(GOOGLE_MAPS_HOSTS)

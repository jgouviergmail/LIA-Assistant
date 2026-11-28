"""
URL safety and URL building for the card layer.

Extracted from ``components/base.py`` (file-size ratchet): the helpers that
decide what may end up in an ``href``/``src`` form a cohesive unit, and one of
them — :func:`safe_url` — is the only thing standing between a payload URL and
a clickable link in the assistant's answer.

Re-exported by ``components/base.py`` so cards keep a single import surface.
"""

from __future__ import annotations

import html
import re
from urllib.parse import quote, urlsplit


def _escape(text: str) -> str:
    """Escape HTML special characters.

    Local to this module on purpose: ``components/base.py`` imports FROM here,
    so importing its ``escape_html`` back would close an import cycle.
    """
    return html.escape(text)


# A hex color, with or without the leading '#': #RGB / #RRGGBB / #RRGGBBAA.
_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
# A bare CSS color keyword: "red", "dodgerblue". Digits/spaces/punctuation out.
_CSS_KEYWORD_RE = re.compile(r"^[a-zA-Z]+$")


def safe_css_color(color: str | None, *, default: str = "") -> str:
    """
    Return ``color`` normalised for an inline ``style`` attribute, else ``default``.

    Accepts a hex color (with or without the leading ``#`` — Google returns both)
    or a bare CSS color keyword. Everything else — a value carrying a quote, a
    semicolon, ``url(...)``, or an ``on*`` breakout — is rejected. Transit line
    colors reach the route card straight from the Google Routes API and are
    interpolated verbatim into ``style="... {color} ..."``; without this gate a
    ``"`` ends the attribute and the remainder injects an event handler.

    Args:
        color: Candidate color from external data (may be None).
        default: Value returned when the candidate is unsafe or empty.

    Returns:
        A hex color prefixed with ``#``, a lowercase-safe keyword, or ``default``.

    Example:
        >>> safe_css_color("#FF0000")
        '#FF0000'
        >>> safe_css_color("00aa00")
        '#00aa00'
        >>> safe_css_color("red")
        'red'
        >>> safe_css_color('#fff" onmouseover="alert(1)')
        ''
    """
    if not color:
        return default

    candidate = str(color).strip()

    if _HEX_COLOR_RE.match(candidate):
        return candidate if candidate.startswith("#") else f"#{candidate}"

    if _CSS_KEYWORD_RE.match(candidate):
        return candidate

    return default


# Schemes a card may put in an href/src. Everything else — javascript:, data:,
# vbscript:, file: — is dropped. HTML escaping alone does NOT protect these:
# "javascript:alert(1)" contains no character html.escape() touches.
_SAFE_URL_SCHEMES: tuple[str, ...] = ("http://", "https://", "mailto:", "tel:")

# Characters a browser strips (or ignores) BEFORE resolving the scheme, which
# would otherwise smuggle "java\tscript:..." past a naive prefix check.
_URL_IGNORABLE_CHARS_RE = re.compile(r"[\x00-\x20\x7f]")


def safe_url(url: str | None) -> str:
    """
    Escape a URL for an ``href``/``src`` attribute, dropping unsafe schemes.

    Card payloads carry URLs from places the user does not control: web-search
    results, Wikipedia, place websites, Drive links, arbitrary MCP servers and
    user-authored skills. HTML escaping makes such a value safe as TEXT but
    not as a URI: ``javascript:alert(1)`` survives escaping untouched and runs
    on click, in the application origin.

    Args:
        url: Raw URL from a payload (may be None).

    Returns:
        The HTML-escaped URL when its scheme is allowed (or when it is a
        site-relative path), and an empty string otherwise.

    Example:
        >>> safe_url("https://example.com/a?b=1&c=2")
        'https://example.com/a?b=1&amp;c=2'
        >>> safe_url("javascript:alert(1)")
        ''
    """
    if not url:
        return ""

    candidate = str(url).strip()
    # WHATWG's special URL parser treats backslashes as path/authority separators.
    # In particular, /\host is cross-origin despite looking site-relative here.
    if "\\" in candidate:
        return ""
    normalised = _URL_IGNORABLE_CHARS_RE.sub("", candidate).lower()

    if normalised.startswith(_SAFE_URL_SCHEMES):
        return _escape(candidate)

    # Site-relative paths (the attachment proxy builds one) — but never the
    # protocol-relative "//host" form, which would leave the origin open.
    if normalised.startswith("/") and not normalised.startswith("//"):
        return _escape(candidate)

    return ""


def safe_image_url(url: str | None) -> str:
    """HTTP(S) or same-origin media only, including in static card fallbacks."""
    if not url or "\\" in url or _URL_IGNORABLE_CHARS_RE.search(url):
        return ""
    if not url.lower().startswith(("https://", "http://", "/")):
        return ""
    return safe_url(url)


def build_route_url(
    origin: str,
    destination: str,
    travel_mode: str,
    waypoints: list[str] | None = None,
    *,
    avoid_tolls: bool = False,
    avoid_highways: bool = False,
    avoid_ferries: bool = False,
) -> str:
    """Build a universal Maps URL; refuse mobile-unsupported or oversized routes."""
    if len(waypoints or []) > 3:
        return ""
    modes = {
        "DRIVE": "driving",
        "WALK": "walking",
        "BICYCLE": "bicycling",
        "TRANSIT": "transit",
        "TWO_WHEELER": "two-wheeler",
    }
    params = [
        "api=1",
        f"destination={quote(destination, safe='')}",
        f"travelmode={modes.get(travel_mode.upper(), 'driving')}",
    ]
    if origin:
        params.append(f"origin={quote(origin, safe='')}")
    if waypoints:
        params.append("waypoints=" + "%7C".join(quote(value, safe="") for value in waypoints))
    avoid = [
        name
        for name, enabled in (
            ("tolls", avoid_tolls),
            ("highways", avoid_highways),
            ("ferries", avoid_ferries),
        )
        if enabled
    ]
    if avoid:
        params.append("avoid=" + "%2C".join(avoid))
    url = "https://www.google.com/maps/dir/?" + "&".join(params)
    return url if len(url) <= 2048 else ""


def build_directions_url(destination: str) -> str:
    """
    Build a Google Maps Directions URL for the given destination.

    Uses Google Maps Directions API format which will automatically use
    the user's current location (GPS on mobile, or prompt on desktop).

    This is the centralized function for all address/location links across
    all card components to ensure consistent behavior.

    Args:
        destination: Address or location name to navigate to

    Returns:
        Google Maps Directions URL

    Example:
        >>> build_directions_url("123 Main St, Paris")
        'https://www.google.com/maps/dir/?api=1&destination=123%20Main%20St%2C%20Paris'
    """
    # str(): the destination reaches this helper from provider payloads and MCP
    # results, where a non-string would make quote() raise and cost the answer
    # every card (the render step catches TypeError globally).
    encoded_destination = quote(str(destination), safe="")
    return f"https://www.google.com/maps/dir/?api=1&destination={encoded_destination}"


#: The hosts Google answers a place's own link on (``googleMapsUri``). The browser admits
#: exactly these into the Position map (``apps/web/src/lib/place-position-data.ts``): a link
#: emitted here and refused there costs the whole map (2026-11-26). One oracle holds both,
#: ``apps/web/src/lib/__tests__/google-maps-links.json``.
GOOGLE_MAPS_HOSTS = frozenset(
    {"maps.google.com", "www.google.com", "google.com", "maps.app.goo.gl"}
)
#: What Python and the browser's URL parser read apart is refused on both sides.
_UNSAFE_LINK_CHARACTERS = re.compile(r"[\x00-\x20\x7f\\]")


def _google_maps_link(url: str | None) -> str:
    """``url`` when it is a link of Google Maps over HTTPS, else an empty string.

    Refused as the browser refuses it: another host, another scheme, credentials, a port
    other than HTTPS's own, a blank, a control character or a backslash.
    """
    if not url or not isinstance(url, str) or _UNSAFE_LINK_CHARACTERS.search(url):
        return ""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return ""
    if (
        parts.scheme != "https"
        or (parts.hostname or "") not in GOOGLE_MAPS_HOSTS
        or port not in (None, 443)
        or parts.username is not None
        or parts.password is not None
    ):
        return ""
    return url


def build_place_url(
    place_id: str | None = None, query: str | None = None, maps_url: str | None = None
) -> str:
    """
    The Google Maps page of a place (not directions).

    The link Google itself gave for the place wins (``googleMapsUri``): it opens that
    place on the web and in the application alike. Without it, the documented Maps
    URL names the place by its words and its id (``query`` is required there,
    ``query_place_id`` wins when Google knows it). The former
    ``maps/place/?q=place_id:`` form is documented nowhere and opened the wrong place
    (owner report 2026-11-25).

    Args:
        place_id: Google Place ID (e.g., 'ChIJ...')
        query: The place's words (name + address)
        maps_url: The place's own link as the provider gave it, if any

    Returns:
        Google Maps Place/Search URL, empty when nothing names the place

    Example:
        >>> build_place_url(place_id="ChIJabc", query="Eiffel Tower, Paris")
        'https://www.google.com/maps/search/?api=1&query=Eiffel%20Tower%2C%20Paris&query_place_id=ChIJabc'
        >>> build_place_url(query="Eiffel Tower, Paris")
        'https://www.google.com/maps/search/?api=1&query=Eiffel%20Tower%2C%20Paris'
    """
    given = _google_maps_link(maps_url)
    if given:
        return given
    words = str(query or place_id or "").strip()
    if not words:
        return ""
    url = f"https://www.google.com/maps/search/?api=1&query={quote(words, safe='')}"
    if place_id:
        url += f"&query_place_id={quote(str(place_id), safe='')}"
    return url

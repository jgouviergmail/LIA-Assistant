"""Which site a vault login belongs to (ADR-419).

A login names a SITE: an https host, as the person types it — « linkedin.com »,
« https://www.linkedin.com/login » — kept as its host, lowercase, in its ASCII form (the one a
browser reports), its « www. » taken off, a port other than 443 kept. A sibling subdomain is
another site, so a login is never typed where the person did not keep it. What names no host
— another scheme, an address, a single word, a malformed name — names no site.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import urlsplit

#: The one scheme a login is kept for.
SITE_SCHEME: Final = "https"
#: The prefix a site is kept without, its twin being the same site.
WWW: Final = "www."
#: A host's longest form (RFC 1035), its port aside.
_HOST_MAX_CHARS: Final = 253
#: Dotted labels of letters, digits and inner hyphens, the last one starting with a letter
#: (so an IP address is no site).
_HOST_SHAPE: Final = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


def site_host(scheme: str, hostname: str | None, port: int | None) -> str | None:
    """``host[:port]`` of an https address, lowercase and ASCII; None for anything else.

    Args:
        scheme: The address's scheme.
        hostname: Its host, as ``urlsplit`` reads it.
        port: Its port, when one is written.

    Returns:
        The host, its port kept unless 443; None for another scheme or no well-formed host.
    """
    if scheme != SITE_SCHEME or not hostname:
        return None
    try:
        host = hostname.rstrip(".").lower().encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if len(host) > _HOST_MAX_CHARS or not _HOST_SHAPE.fullmatch(host):
        return None
    return f"{host}:{port}" if port and port != 443 else host


def normalize_site(raw: str) -> str | None:
    """The site a typed address names, or None when it names none.

    Args:
        raw: What the person typed: a host, or an address on the site.

    Returns:
        The site (``host[:port]``, its « www. » taken off), or None.
    """
    text = raw.strip()
    if not text or any(character.isspace() for character in text):
        return None
    if "://" not in text:
        text = f"{SITE_SCHEME}://{text}"
    try:
        parsed = urlsplit(text)
        host = site_host(parsed.scheme.lower(), parsed.hostname, parsed.port)
    except ValueError:
        return None
    if host is None:
        return None
    name, colon, port = host.partition(":")
    bare = name.removeprefix(WWW)
    # « www. » is taken off only when what is left is still a host, never a bare TLD.
    return f"{bare}{colon}{port}" if _HOST_SHAPE.fullmatch(bare) else host

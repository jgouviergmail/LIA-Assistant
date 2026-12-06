"""Public reference spelling, before the one DNS/pinned-fetch validation door.

Also the one reading of « does this page belong to a declared site » (a host, or a host and a
path prefix), shared by News' reference sources and Media's specialised sites.
"""

from urllib.parse import urljoin, urlsplit, urlunsplit

from src.core.constants import PUBLIC_REFERENCE_MAX_BYTES
from src.infrastructure.utils.url_validation import literal_refusal


def public_reference(value: str, base: str) -> str | None:
    """Resolve a reference without credentials/controls; fetching still requires DNS validation.

    This does not change query fields: image signatures and publication identities
    belong to their caller's policy. No reference is evidence of permission to fetch.
    """
    if not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    try:
        absolute = urljoin(base, value.strip())
        parts = urlsplit(absolute)
        if parts.username is not None or parts.password is not None or parts.port == 0:
            return None
        if literal_refusal(absolute) is not None:
            return None
        result = urlunsplit(
            (parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, "")
        )
        return result if len(result.encode()) <= PUBLIC_REFERENCE_MAX_BYTES else None
    except ValueError:
        return None


def declared_site_holds(site: str, address: str) -> bool:
    """Whether a page's address belongs to a declared site.

    Its host, or one of its sub-domains (``www.`` aside), under its path prefix as whole
    segments: « ec.europa.eu/eurostat » holds « /eurostat/… », never « /eurostats/… » nor
    another part of the host.

    Args:
        site: The site as declared: a host, or a host and a path prefix, lower-case.
        address: The page's address, as a search returned it.

    Returns:
        Whether the page is one of the site's.
    """
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    declared_host, _, prefix = site.partition("/")
    host = (parts.hostname or "").removeprefix("www.")
    if host != declared_host and not host.endswith(f".{declared_host}"):
        return False
    prefix = prefix.strip("/")
    path = parts.path.strip("/")
    return not prefix or path == prefix or path.startswith(f"{prefix}/")

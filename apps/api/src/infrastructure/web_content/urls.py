"""Public reference spelling, before the one DNS/pinned-fetch validation door."""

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

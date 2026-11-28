"""The timestamped HMAC both voice vendors sign their post-call event with (ADR-393).

Stripe's scheme, twice: a header ``t=<unix seconds>,<version>=<hex digest>``
whose digest is HMAC-SHA256 of ``"{t}."`` followed by the RAW request body, keyed
with the connector's secret. Only the element naming the digest differs from one
vendor to the next (``v0`` at one, ``v1`` at the other), so the check is written
once and each vendor names its element — and a header signed under ANOTHER
element is refused: a scheme is never read as its neighbour.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime


def verify_timestamped_hmac(
    body: bytes, signature: str, secret: str, tolerance_seconds: int, *, version: str
) -> bool:
    """Whether ``signature`` signs ``body`` under ``secret``, within the replay window.

    Elements the scheme does not know (a later version riding beside the
    current one) are ignored, as both vendors ask.

    Args:
        body: The raw request body — before any JSON parsing.
        signature: The header's value.
        secret: The connector's signing secret.
        tolerance_seconds: How far from now the timestamp may be.
        version: The element carrying the digest (``v0``, ``v1``).

    Returns:
        False on a missing header or secret, a malformed timestamp, a
        timestamp outside the window, or a digest that does not match
        (constant-time comparison).
    """
    if not signature or not secret:
        return False

    timestamp: str | None = None
    provided: str | None = None
    for part in signature.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == version:
            provided = value
    if not timestamp or not provided:
        return False

    try:
        sent_at = int(timestamp)
    except ValueError:
        return False
    if abs(int(datetime.now(UTC).timestamp()) - sent_at) > tolerance_seconds:
        return False

    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return hmac.compare_digest(expected.hexdigest(), provided)


__all__ = ["verify_timestamped_hmac"]

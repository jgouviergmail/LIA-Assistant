"""Strict clock metadata for situated observations, independent of card retention."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta


def aware_timestamp(value: object) -> datetime | None:
    """Read an explicit offset, never assign one to an ambiguous wall clock."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return (
        value.astimezone(UTC)
        if isinstance(value, datetime) and value.utcoffset() is not None
        else None
    )


def observation_bounds(meta: Mapping[str, object]) -> tuple[str, str | None] | None:
    """Read timestamp/TTL bounds without accepting bools, malformed values or overflow."""
    observed = aware_timestamp(meta.get("timestamp"))
    ttl = meta.get("ttl_seconds")
    if observed is None or (ttl is not None and (type(ttl) is not int or ttl < 0)):
        return None
    try:
        expires = observed + timedelta(seconds=ttl) if isinstance(ttl, int) else None
    except OverflowError:
        return None
    return observed.isoformat(), expires.isoformat() if expires is not None else None


def observation_is_current(observed_at: object, expires_at: object) -> bool:
    """Check both ends on UTC instants; a persisted proof continues to age during HITL."""
    observed = aware_timestamp(observed_at)
    expires = aware_timestamp(expires_at) if expires_at is not None else None
    now = datetime.now(UTC)
    return (
        observed is not None
        and observed <= now
        and (expires_at is None or (expires is not None and observed <= now <= expires))
    )

"""One call-time eligibility door for public Stream sources, caches included."""

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.media.cinema_service import CinemaUnavailable, ensure_tmdb_available


async def ensure_stream_available() -> None:
    """Refuse the capability or connector before external facts are read or produced."""
    if not await is_capability_enabled(PlatformCapability.MEDIA):
        raise CinemaUnavailable("disabled_by_admin")
    await ensure_tmdb_available()

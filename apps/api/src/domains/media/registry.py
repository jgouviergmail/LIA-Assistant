"""One completeness door for Media's declared countries, sources and selections."""

from src.domains.media.cinema_origins import assert_origins_complete
from src.domains.media.countries import assert_countries_complete
from src.domains.media.stream_platforms import assert_stream_platforms_complete
from src.domains.media.tv_sources import assert_tv_sources_complete


def assert_media_registries_complete() -> None:
    """Refuse incomplete source declarations before any Media feature is served.

    Raises:
        StartupCompletenessError: A language names an undeclared country, a TV
            source or override is incomplete, a cinema origin is not exactly a
            country or region, or a Stream brand has no admission rule.
    """
    assert_countries_complete()
    assert_tv_sources_complete()
    assert_origins_complete()
    assert_stream_platforms_complete()

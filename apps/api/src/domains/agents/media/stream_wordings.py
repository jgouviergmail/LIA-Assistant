"""Published Stream bounds shared by manifests and the bound tool schemas."""

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_STREAM_SEARCH_MAX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_FILM_SEARCH_DEFAULT,
)
from src.domains.media.stream_models import stream_views_line
from src.domains.media.stream_platforms import STREAM_PLATFORMS

SERIES_ID_DESCRIPTION = (
    f"TMDB series id from a series result, 1 to {MEDIA_TMDB_ID_MAX}; never a film id."
)
TITLE_DESCRIPTION = (
    f"Title as said, 1 to {MEDIA_FILM_SEARCH_MAX_CHARS} characters; no semantic search."
)
TITLE_LIMIT_DESCRIPTION = f"Maximum matches examined, 1 to {MEDIA_STREAM_SEARCH_MAX}; default {MEDIA_TOOL_FILM_SEARCH_DEFAULT}."
PLATFORM_DESCRIPTION = (
    "One brand key: "
    + ", ".join(STREAM_PLATFORMS)
    + ". Omitted: all brands; never an inferred subscription."
)
VIEW_DESCRIPTION = stream_views_line() + ". Omitted: the person's Stream view."
KEEP_DESCRIPTION = "true: keep this series once; false: remove it without reading the provider. The opposite call undoes it."

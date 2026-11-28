"""The wire paths of the Media section's images, spelled once (the ``attachments.urls`` rule).

The API hands the client a RELATIVE path the web app resolves against the API origin
(``apiResourceUrl``); the route ``GET /api/v1/media/images/{reference}`` serves it. A
third-party address never reaches the client: only references this server issued.
"""

from __future__ import annotations

from typing import Final

from src.domains.media.images import guide_image_reference, tmdb_image_reference

#: The route the image proxy serves, as a prefix.
MEDIA_IMAGE_PATH_PREFIX: Final = "/api/v1/media/images/"


def guide_image_url(country: str, address: str | None) -> str | None:
    """The path of a guide image or a channel logo, or ``None`` for none."""
    reference = guide_image_reference(country, address)
    return f"{MEDIA_IMAGE_PATH_PREFIX}{reference}" if reference else None


def tmdb_image_url(size: str, path: str | None) -> str | None:
    """The path of a TMDB image at a declared size, or ``None`` for none."""
    reference = tmdb_image_reference(size, path)
    return f"{MEDIA_IMAGE_PATH_PREFIX}{reference}" if reference else None

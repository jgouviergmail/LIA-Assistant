"""Radio compatibility facade for the shared pinned public reader."""

from typing import Final

from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome as FetchOutcome
from src.infrastructure.web_content.fetch import FetchResult as FetchResult
from src.infrastructure.web_content.fetch import fetch_public as _fetch_public
from src.infrastructure.web_content.fetch import public_url as public_url

NEWSROOM_USER_AGENT: Final = "LIA-Radio/1.0 (+https://github.com/jgouviergmail/LIA)"


async def fetch_public(
    client: PinnedAsyncClient,
    url: str,
    *,
    max_bytes: int,
    etag: str | None = None,
    last_modified: str | None = None,
    user_agent: str = NEWSROOM_USER_AGENT,
) -> FetchResult:
    """Keep the newsroom's caller contract and crawler identity unchanged."""
    return await _fetch_public(
        client,
        url,
        max_bytes=max_bytes,
        etag=etag,
        last_modified=last_modified,
        user_agent=user_agent,
    )

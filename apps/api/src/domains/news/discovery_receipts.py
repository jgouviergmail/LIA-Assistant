"""Private authenticated discovery receipts carry validated source identity, never publisher prose."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from src.core.config import settings
from src.core.constants import NEWS_DISCOVERY_RECEIPT_SECONDS, NEWS_DISCOVERY_SAMPLE_ITEMS
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.api_schemas import NewsDiscoverySample, NewsDiscoveryView, NewsSourceCandidate
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.sources.discovery import DiscoveryCandidate, DiscoveryPolicy, discover_source
from src.domains.news.sources.models import ParsedFeed


class _Receipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    owner: UUID = Field(description="Account that requested verification.")
    url: str = Field(description="Actually verified final public address.")
    kind: NewsSourceKind = Field(description="Actually parsed supported format.")
    expires_at: AwareDatetime = Field(description="End of the bounded preview lifetime.")


async def preview_source(owner: UUID, url: str) -> NewsDiscoveryView:
    """Public I/O only; the HTTP caller has already released its authentication/authority session."""
    result = await discover_source(
        url,
        policy=DiscoveryPolicy(
            request_timeout_seconds=settings.news_http_timeout_seconds,
            max_bytes=settings.news_http_max_bytes,
        ),
    )
    expires = datetime.now(UTC) + timedelta(seconds=NEWS_DISCOVERY_RECEIPT_SECONDS)
    candidates: list[NewsSourceCandidate] = []
    for candidate in result.candidates:
        if candidate.feed.kind is None:
            continue
        receipt = _Receipt(
            owner=owner, url=candidate.url, kind=candidate.feed.kind, expires_at=expires
        )
        candidates.append(
            NewsSourceCandidate(
                receipt=encrypt_data(receipt.model_dump_json()),
                url=candidate.url,
                kind=candidate.feed.kind,
                article_count=len(candidate.feed.items),
                samples=tuple(
                    NewsDiscoverySample(url=item.url, published_at=item.published_at)
                    for item in candidate.feed.items[:NEWS_DISCOVERY_SAMPLE_ITEMS]
                    if item.url is not None
                ),
                expires_at=expires,
            )
        )
    return NewsDiscoveryView(
        status=result.status,
        candidates=tuple(candidates),
        attempted_candidates=result.attempted_candidates,
        limited=result.limited,
    )


@dataclass(frozen=True, slots=True)
class VerifiedDiscovery:
    """Authenticated evidence and its freshness boundary; replay is judged by the command owner."""

    candidate: DiscoveryCandidate
    expires_at: datetime


def read_discovery(owner: UUID, token: str) -> VerifiedDiscovery:
    """Authenticate the entire proof before its owning service judges replay and freshness."""
    try:
        receipt = _Receipt.model_validate_json(decrypt_data(token))
    except ValueError:
        refuse(NewsError.SOURCE_INVALID, 422)
    if receipt.owner != owner:
        refuse(NewsError.NOT_FOUND, 404)
    return VerifiedDiscovery(
        DiscoveryCandidate(receipt.url, ParsedFeed(valid=True, kind=receipt.kind)),
        receipt.expires_at,
    )


def open_discovery(owner: UUID, token: str, *, now: datetime | None = None) -> DiscoveryCandidate:
    """A new address replacement must use an authenticated, still-fresh preview."""
    proof = read_discovery(owner, token)
    if proof.expires_at <= (now or datetime.now(UTC)):
        refuse(NewsError.SOURCE_INVALID, 409)
    return proof.candidate

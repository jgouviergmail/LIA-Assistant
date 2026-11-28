"""A guide's malformed or hostile values drop one fact, never the whole guide (review of lot A).

Each case is a value a third-party file can carry that once escaped the parser as an
exception and failed the refresh of a whole country.
"""

from __future__ import annotations

import gzip
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from src.domains.media import tv_ingestion
from src.domains.media.tv_ingestion import GuideDownloadError, fetch_guide
from src.domains.media.tv_normalization import episode_numbers, image_url, read_instant
from src.domains.media.tv_sources import TimestampPolicy, TvSource, tv_source
from src.domains.media.xmltv_parser import parse_batches
from src.infrastructure.utils.url_validation import UrlValidationResult

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def _france() -> TvSource:
    source = tv_source("FR")
    assert source is not None
    return source


@pytest.mark.parametrize(
    "src",
    ["https://static-cdn.tv.sfr.net:abc/x.jpg", "https://static-cdn.tv.sfr.net:99999/x.jpg"],
)
def test_an_image_with_an_unreadable_port_is_dropped(src: str) -> None:
    assert image_url(src, frozenset({"static-cdn.tv.sfr.net"}), 2048) is None


def test_an_address_rebuilt_over_https_still_fits_its_column() -> None:
    """An http:// address at the bound grows by one character over https: dropped, never
    written (2049 characters in a 2048 column failed the whole country's refresh)."""
    hosts = frozenset({"static-cdn.tv.sfr.net"})
    prefix = "http://static-cdn.tv.sfr.net/"
    at_bound = prefix + "a" * (2048 - len(prefix))
    assert len(at_bound) == 2048
    assert image_url(at_bound, hosts, 2048) is None
    kept = image_url(at_bound[:-1], hosts, 2048)
    assert kept is not None and len(kept) == 2048


@pytest.mark.parametrize(
    ("xmltv_ns", "expected"),
    [("².1.", (None, 2)), ("9" * 5000 + ".0.", (None, 1)), ("99999999999.0.", (None, 1))],
)
def test_an_episode_number_that_is_no_small_ascii_number_is_dropped(
    xmltv_ns: str, expected: tuple[int | None, int | None]
) -> None:
    assert episode_numbers(xmltv_ns, None) == expected


@pytest.mark.parametrize(
    ("raw", "policy"),
    [
        ("000101010000 +0100", TimestampPolicy.DECLARED),
        ("000101010000 +0000", TimestampPolicy.NAIVE_LOCAL),
        ("99991231235900 -0100", TimestampPolicy.DECLARED),
    ],
)
def test_an_instant_at_the_edge_of_the_calendar_is_unreadable_not_fatal(
    raw: str, policy: TimestampPolicy
) -> None:
    assert read_instant(raw, policy, ZoneInfo("Asia/Shanghai")) is None


def test_an_onscreen_episode_number_is_read_in_bounded_time() -> None:
    started = time.perf_counter()
    assert episode_numbers(None, "S1" + " " * 1_000_000 + "X") == (None, None)
    assert time.perf_counter() - started < 0.5


def test_a_long_channel_id_still_matches_its_programmes() -> None:
    long_id = "c" * 130
    xml = (
        f'<tv><channel id="{long_id}"><display-name>Long</display-name></channel>'
        f'<programme start="20261126200000 +0100" stop="20261126210000 +0100" channel="{long_id}">'
        "<title>Programme</title></programme></tv>"
    )
    (batch,) = list(
        parse_batches(gzip.compress(xml.encode()), _france(), zone=PARIS, now=NOW, batch_size=10)
    )
    assert len(batch.broadcasts) == 1 and not batch.skipped


def test_a_folded_title_never_outgrows_its_column() -> None:
    title = "한" * 300
    xml = (
        '<tv><channel id="K"><display-name>K</display-name></channel>'
        '<programme start="20261126200000 +0100" stop="20261126210000 +0100" channel="K">'
        f"<title>{title}</title></programme></tv>"
    )
    (batch,) = list(
        parse_batches(gzip.compress(xml.encode()), _france(), zone=PARIS, now=NOW, batch_size=10)
    )
    assert len(batch.broadcasts[0].title_folded) <= 300


async def test_a_guide_dripping_its_body_is_cut_at_the_whole_transfer_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def valid(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    @asynccontextmanager
    async def dripping(*args: object, **kwargs: object) -> AsyncIterator[httpx.Response]:
        await tv_ingestion.asyncio.sleep(5)
        yield httpx.Response(200)

    monkeypatch.setattr(tv_ingestion, "validate_url", valid)
    monkeypatch.setattr(tv_ingestion, "pinned_stream", dripping)
    monkeypatch.setattr(tv_ingestion, "MEDIA_TV_DOWNLOAD_TIMEOUT_SECONDS", 0.05)

    with pytest.raises(GuideDownloadError) as refused:
        await fetch_guide("https://xmltvfr.fr/xmltv/xmltv_tnt.xml.gz", {}, 1024)
    assert refused.value.reason == "total_timeout"

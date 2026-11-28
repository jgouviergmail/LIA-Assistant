"""The image proxy fetches only what this server named, on a declared host, as an image."""

from __future__ import annotations

import io
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from PIL import Image
from prometheus_client import REGISTRY

from src.core.constants import MEDIA_IMAGE_VARIANTS
from src.domains.media import images
from src.domains.media.images import (
    ImageRefused,
    guide_image_reference,
    read_media_image,
    tmdb_image_reference,
)
from src.infrastructure.utils.url_validation import UrlValidationResult

pytestmark = pytest.mark.unit

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64
GUIDE_IMAGE = "https://static-cdn.tv.sfr.net/data/img/pl/0/0/2/2077462-0.jpg"


class Origin:
    """The image host: what it answers, and every address the proxy asked."""

    def __init__(self, response: httpx.Response | Exception) -> None:
        self.response = response
        self.validated: list[str] = []
        self.fetched: list[str] = []


@pytest.fixture
def origin(monkeypatch: pytest.MonkeyPatch) -> Origin:
    host = Origin(httpx.Response(200, content=JPEG))

    async def validate_url(url: str) -> UrlValidationResult:
        host.validated.append(url)
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    @asynccontextmanager
    async def pinned_stream(
        _client: object, _method: str, verdict: UrlValidationResult, **_kwargs: object
    ) -> AsyncIterator[httpx.Response]:
        host.fetched.append(verdict.url)
        if isinstance(host.response, Exception):
            raise host.response
        yield host.response

    monkeypatch.setattr(images, "validate_url", validate_url)
    monkeypatch.setattr(images, "pinned_stream", pinned_stream)
    return host


def _count(kind: str, outcome: str) -> float:
    labels = {"kind": kind, "outcome": outcome}
    return REGISTRY.get_sample_value("media_image_fetches_total", labels) or 0.0


class TestReferences:
    def test_a_tmdb_reference_names_a_declared_size_and_a_cdn_file(self) -> None:
        assert tmdb_image_reference("w342", "/kqjL17yufvn9OVLyXYpvtyrFfak.jpg") == (
            "tmdb-w342-kqjL17yufvn9OVLyXYpvtyrFfak.jpg"
        )

    @pytest.mark.parametrize(
        ("size", "path"),
        [("w9999", "/a.jpg"), ("original", "/a.jpg"), ("w342", "/a.svg"), ("w342", None)],
    )
    def test_no_reference_for_anything_else(self, size: str, path: str | None) -> None:
        assert tmdb_image_reference(size, path) is None

    def test_no_guide_reference_without_an_address(self) -> None:
        assert guide_image_reference("FR", None) is None
        assert guide_image_reference("FR", "https://x.example/" + "a" * 3000) is None


class TestFetching:
    async def test_a_tmdb_image_is_fetched_on_tmdb_at_its_size(self, origin: Origin) -> None:
        before = _count("tmdb", "ok")
        image = await read_media_image("tmdb-w342-kqjL17yufvn9OVLyXYpvtyrFfak.jpg")
        assert (image.content, image.content_type) == (JPEG, "image/jpeg")
        assert origin.fetched == ["https://image.tmdb.org/t/p/w342/kqjL17yufvn9OVLyXYpvtyrFfak.jpg"]
        assert _count("tmdb", "ok") == before + 1

    async def test_a_guide_image_is_the_address_the_server_signed(self, origin: Origin) -> None:
        origin.response = httpx.Response(200, content=PNG)
        reference = guide_image_reference("FR", GUIDE_IMAGE)
        assert reference is not None and GUIDE_IMAGE not in reference
        image = await read_media_image(reference)
        assert image.content_type == "image/png"
        assert origin.fetched == [GUIDE_IMAGE]

    async def test_the_same_address_keeps_its_reference(self) -> None:
        # A refresh writes new rows; the browser's cache keeps serving the image.
        assert guide_image_reference("FR", GUIDE_IMAGE) == guide_image_reference("FR", GUIDE_IMAGE)

    async def test_webp_is_an_image_too(self, origin: Origin) -> None:
        origin.response = httpx.Response(200, content=WEBP)
        image = await read_media_image("tmdb-w92-a1.png")
        assert image.content_type == "image/webp"

    async def test_a_named_frame_gets_the_picture_drawn_for_it(self, origin: Origin) -> None:
        source = io.BytesIO()
        Image.new("RGB", (1920, 1080), (200, 30, 30)).save(source, "JPEG")
        origin.response = httpx.Response(200, content=source.getvalue())
        reference = guide_image_reference("FR", GUIDE_IMAGE)
        assert reference is not None

        image = await read_media_image(reference, "row")

        assert image.content_type == "image/webp"
        with Image.open(io.BytesIO(image.content)) as drawn:
            assert drawn.size == MEDIA_IMAGE_VARIANTS["row"]
        assert len(image.content) < len(source.getvalue())

    async def test_a_source_no_frame_can_be_drawn_from_is_not_an_image(
        self, origin: Origin
    ) -> None:
        # A JPEG's first bytes and nothing after: typed as an image, unreadable as a picture.
        before = _count("tmdb", "not_an_image")
        with pytest.raises(ImageRefused) as refused:
            await read_media_image("tmdb-w342-a1.jpg", "row")
        assert refused.value.reason == "not_an_image"
        assert _count("tmdb", "not_an_image") == before + 1


class TestRefusals:
    @pytest.mark.parametrize(
        "reference",
        [
            "../../etc/passwd",
            "tmdb-w342-../secret.jpg",
            "tmdb-w342-a.svg",
            "tmdb-original-a.jpg",
            "https://evil.example/a.jpg",
            "tv-FR-aHR0cHM6Ly9ldmlsLmV4YW1wbGUvYS5qcGc",
            "tv-FR-aHR0cHM6Ly9ldmlsLmV4YW1wbGUvYS5qcGc.000000000000000000000000",
            "",
        ],
    )
    async def test_a_reference_this_server_never_issued_fetches_nothing(
        self, origin: Origin, reference: str
    ) -> None:
        before = _count("unknown", "refused")
        with pytest.raises(ImageRefused) as refused:
            await read_media_image(reference)
        assert refused.value.reason == "refused"
        assert origin.validated == [] and origin.fetched == []
        assert _count("unknown", "refused") == before + 1

    async def test_a_tampered_address_breaks_its_signature(self, origin: Origin) -> None:
        reference = guide_image_reference("FR", GUIDE_IMAGE)
        assert reference is not None
        forged_country = reference.replace("tv-FR-", "tv-GB-", 1)
        address, signature = reference.removeprefix("tv-FR-").split(".")
        forged_address = f"tv-FR-{address[:-2]}AA.{signature}"
        for forged in (forged_country, forged_address):
            with pytest.raises(ImageRefused):
                await read_media_image(forged)
        assert origin.fetched == []

    async def test_another_instance_secret_does_not_verify(
        self, origin: Origin, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reference = guide_image_reference("FR", GUIDE_IMAGE)
        assert reference is not None
        monkeypatch.setattr(images.settings, "secret_key", "another-instance-secret-0123456789")
        with pytest.raises(ImageRefused):
            await read_media_image(reference)
        assert origin.fetched == []

    async def test_a_signed_address_off_the_sources_hosts_is_refused(self, origin: Origin) -> None:
        # Signed, but no longer on a host the French guide declares.
        reference = guide_image_reference("FR", "https://images.example.org/a.jpg")
        assert reference is not None
        with pytest.raises(ImageRefused) as refused:
            await read_media_image(reference)
        assert refused.value.reason == "refused"
        assert origin.validated == []

    @pytest.mark.parametrize(
        ("response", "reason"),
        [
            (httpx.Response(200, content=b"<html><body>Not here</body></html>"), "not_an_image"),
            (
                httpx.Response(200, content=b'<svg xmlns="http://www.w3.org/2000/svg"/>'),
                "not_an_image",
            ),
            (httpx.Response(404), "not_found"),
            (httpx.Response(410), "not_found"),
            (httpx.Response(503), "failed"),
            (httpx.Response(302, headers={"location": "https://evil.example/"}), "failed"),
            (httpx.ConnectError("refused"), "failed"),
        ],
    )
    async def test_what_the_host_answers_is_checked(
        self, origin: Origin, response: httpx.Response | Exception, reason: str
    ) -> None:
        origin.response = response
        before = _count("tmdb", reason)
        with pytest.raises(ImageRefused) as refused:
            await read_media_image("tmdb-w342-a1.jpg")
        assert refused.value.reason == reason
        assert _count("tmdb", reason) == before + 1

    async def test_an_image_past_its_ceiling_is_cut(
        self, origin: Origin, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(images, "MEDIA_IMAGE_MAX_BYTES", 16)
        with pytest.raises(ImageRefused) as refused:
            await read_media_image("tmdb-w342-a1.jpg")
        assert refused.value.reason == "too_large"

"""A busy renderer is not evidence that a publisher has no illustration."""

import asyncio
import threading
from unittest.mock import AsyncMock

import pytest

from src.core.constants import PUBLIC_PICTURE_DECODE_SLOTS
from src.domains.news import images
from src.infrastructure.web_content import pictures
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult

pytestmark = pytest.mark.unit


async def test_image_burst_waits_without_hiding_valid_pictures_or_blocking_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hold all real decoder slots, then release them while more image reads wait."""
    entered = threading.Barrier(PUBLIC_PICTURE_DECODE_SLOTS + 1)
    release = threading.Event()
    lock = threading.Lock()
    active = peak = 0
    first = PUBLIC_PICTURE_DECODE_SLOTS

    def decode(
        data: bytes,
        *,
        max_pixels: int,
        edge: int,
        quality: int,
        formats: frozenset[str],
        backdrop: str | None,
    ) -> bytes:
        """The real decoder's signature: a double that lags it raises in its thread."""
        nonlocal active, peak, first
        with lock:
            active += 1
            peak = max(peak, active)
            rendezvous = first > 0
            first -= 1
        try:
            if rendezvous:
                entered.wait(timeout=5)
            assert release.wait(timeout=5)
            return data
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(pictures, "_decode_picture", decode)
    monkeypatch.setattr(
        images,
        "fetch_public",
        AsyncMock(
            return_value=FetchResult(
                FetchOutcome.OK,
                "https://public.example/image.png",
                status=200,
                content=b"valid-webp",
            )
        ),
    )
    tasks = [
        asyncio.create_task(images._fetch_picture(f"https://public.example/{n}.png"))
        for n in range(PUBLIC_PICTURE_DECODE_SLOTS)
    ]
    try:
        await asyncio.to_thread(entered.wait, 5)
        tasks += [
            asyncio.create_task(images._fetch_picture(f"https://public.example/extra-{n}.png"))
            for n in range(PUBLIC_PICTURE_DECODE_SLOTS * 3)
        ]
        await asyncio.sleep(0.1)
    finally:
        release.set()
        results = await asyncio.gather(*tasks)
    assert results == [b"valid-webp"] * len(tasks)
    assert peak == PUBLIC_PICTURE_DECODE_SLOTS


@pytest.mark.parametrize(
    "outcome,status",
    [
        (FetchOutcome.NETWORK_ERROR, None),
        (FetchOutcome.HTTP_ERROR, 503),
        (FetchOutcome.HTTP_ERROR, 429),
    ],
)
async def test_transient_fetch_is_unavailable_not_missing(
    monkeypatch: pytest.MonkeyPatch, outcome: FetchOutcome, status: int | None
) -> None:
    """A transient result must leave the negative-image cache untouched."""
    from fastapi import HTTPException

    monkeypatch.setattr(
        images,
        "fetch_public",
        AsyncMock(
            return_value=FetchResult(outcome, "https://public.example/image.png", status=status)
        ),
    )
    with pytest.raises(HTTPException) as refused:
        await images._fetch_picture("https://public.example/image.png")
    assert refused.value.status_code == 503

"""One billed call to the configured image model — the door image producers share (ADR-305).

The image tools and a document's illustrations run the same act: open the
configured model's client on this loop, ask it, and record what the vendor
BILLED (ADR-272) — an image delivered, or an image produced and lost on the way
(``ImageDeliveryError``). A refusal, a throttle or a timeout bills no image. A
failure is re-raised typed: each caller says it in its own words, the tool to
the model, a document in its report.

A vendor that bills TOKENS beside the image (Gemini: the prompt, a reference
image, its thinking) has them recorded whenever it reports them — beside a
delivered image, a lost one, or a call that thought and drew nothing.

A cancelled call records nothing: whether the vendor finished is unknown, and a
generation whose outcome is unknown is neither relaunched nor guessed (ADR-221).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from src.domains.image_generation.client import create_image_client
from src.domains.image_generation.options_cache import ModelOptions
from src.domains.image_generation.providers.base import (
    ImageDeliveryError,
    ImageGenerationClient,
    ImageGenerationError,
    ImageResult,
    ImageTokenUsage,
)
from src.domains.image_generation.tracker import (
    track_image_generation_call,
    track_image_token_usage,
)

#: What to ask the configured model's client.
ProviderCall = Callable[[ImageGenerationClient], Awaitable[ImageResult]]
#: Records the cost of a call the vendor billed, given its duration in milliseconds.
Bill = Callable[[float], None]


def _elapsed_ms(started: float) -> float:
    return (time.monotonic() - started) * 1000


async def _record_tokens(
    options: ModelOptions,
    usage: ImageTokenUsage | None,
    *,
    started_at: float,
    duration_ms: float,
    failed: bool,
) -> None:
    """Record the tokens the vendor billed beside the image, when it reported any."""
    if usage is not None:
        await track_image_token_usage(
            model=options.model,
            provider=options.provider,
            usage=usage,
            started_at=started_at,
            duration_ms=duration_ms,
            failed=failed,
        )


async def call_billed(options: ModelOptions, call: ProviderCall, *, bill: Bill) -> ImageResult:
    """Run one vendor call on the configured model's client, and bill what it cost.

    Args:
        options: The configured model's offer; its provider picks the client.
        call: What to ask the client.
        bill: Records the images' cost; invoked once for every image the vendor
            billed — delivered, or produced and lost on the way.

    Returns:
        The image.

    Raises:
        ImageGenerationError: The client's typed failure, re-raised after the
            bill when the vendor billed it.
    """
    started = time.monotonic()
    started_at = time.time()
    try:
        async with create_image_client(options.provider) as client:
            result = await call(client)
    except ImageGenerationError as error:
        duration_ms = _elapsed_ms(started)
        if isinstance(error, ImageDeliveryError):
            bill(duration_ms)
        await _record_tokens(
            options,
            error.token_usage,
            started_at=started_at,
            duration_ms=duration_ms,
            failed=True,
        )
        raise
    duration_ms = _elapsed_ms(started)
    bill(duration_ms)
    await _record_tokens(
        options,
        result.token_usage,
        started_at=started_at,
        duration_ms=duration_ms,
        failed=False,
    )
    return result


async def generate_billed(
    options: ModelOptions, *, prompt: str, quality: str, size: str
) -> ImageResult:
    """Generate one image, billed as one image of its quality and size.

    Args:
        options: The configured model's offer.
        prompt: What the vendor receives — and what the bill records.
        quality: A quality the model offers.
        size: A size the model offers.

    Returns:
        The image.

    Raises:
        ImageGenerationError: The client's typed failure.
    """
    return await call_billed(
        options,
        lambda client: client.generate(
            prompt=prompt, model=options.model, quality=quality, size=size
        ),
        bill=lambda duration_ms: track_image_generation_call(
            model=options.model,
            quality=quality,
            size=size,
            image_count=1,
            prompt=prompt,
            duration_ms=duration_ms,
        ),
    )


__all__ = ["Bill", "ProviderCall", "call_billed", "generate_billed"]

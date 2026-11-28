"""TrackingContext helpers for image generation cost recording.

Two parts of one bill, recorded into the current request's TrackingContext via
the ``current_tracker`` ContextVar:

- :func:`track_image_generation_call` — the images, at their per-image price
  (``image_generation_pricing``);
- :func:`track_image_token_usage` — what a vendor bills in TOKENS beside them
  (Gemini: the prompt, a reference image, the thinking), at the model's token
  tariff (``llm_model_pricing``), as an ``image_generation`` call of the run.

Follows the same pattern as track_google_api_call() in
src/domains/connectors/clients/google_api_tracker.py.
"""

from src.core.constants import IMAGE_GENERATION_LLM_TYPE
from src.core.context import current_tracker
from src.domains.image_generation.providers.base import ImageTokenUsage
from src.infrastructure.llm.inference_params import capture_inference_params
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: The call category the debug panel files a token record under (``IMG``).
_IMAGE_CALL_TYPE = "image_generation"


def track_image_generation_call(
    model: str,
    quality: str,
    size: str,
    image_count: int,
    prompt: str,
    duration_ms: float = 0.0,
    input_image_count: int = 0,
) -> None:
    """Record an image generation call in the current TrackingContext.

    This is a synchronous function that uses the pre-loaded pricing cache
    via TrackingContext.record_image_generation_call().

    Safe to call outside chat context (e.g., direct API usage):
    silently no-ops if no tracker is active.

    Args:
        model: Image generation model used (e.g., "gpt-image-1").
        quality: Quality level used (e.g., "medium").
        size: Image dimensions used (e.g., "1024x1024").
        image_count: Number of images generated.
        prompt: Original prompt text (truncated for audit).
        duration_ms: API call duration in milliseconds.
        input_image_count: Reference images sent to an edit (ADR-305).
    """
    tracker = current_tracker.get()
    if tracker is not None:
        tracker.record_image_generation_call(
            model=model,
            quality=quality,
            size=size,
            image_count=image_count,
            prompt_preview=prompt,
            duration_ms=duration_ms,
            input_image_count=input_image_count,
        )
    else:
        logger.debug(
            "image_generation_tracking_skipped_no_tracker",
            model=model,
            quality=quality,
            size=size,
            image_count=image_count,
            input_image_count=input_image_count,
        )


async def track_image_token_usage(
    *,
    model: str,
    provider: str,
    usage: ImageTokenUsage,
    started_at: float,
    duration_ms: float,
    failed: bool,
) -> None:
    """Record the tokens a vendor billed beside an image call.

    Priced at the model's token tariff by the tracker, like every model call.
    The row names the provider that answered, as every native door does
    (ADR-263); no sampling or reasoning parameter is sent, so none is filed.
    Best effort, like every observation: a ledger that fails never turns the
    call — whose image may already be the person's — into a failure.

    Args:
        model: The image model that ran (the configured one).
        provider: The provider that served it (the configured model's).
        usage: The tokens the vendor reported.
        started_at: Epoch seconds when the call started (the price's instant).
        duration_ms: The call's duration.
        failed: Whether the call delivered no image.
    """
    tracker = current_tracker.get()
    if tracker is None:
        logger.debug(
            "image_token_usage_skipped_no_tracker",
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )
        return
    try:
        await tracker.record_node_tokens(
            node_name=IMAGE_GENERATION_LLM_TYPE,
            model_name=model,
            prompt_tokens=usage.input_tokens,
            completion_tokens=usage.output_tokens,
            cached_tokens=0,
            # No prompt cache on an image call: the explicit zero is the decision (ADR-306).
            cache_write_tokens=0,
            duration_ms=duration_ms,
            started_at=started_at,
            call_type=_IMAGE_CALL_TYPE,
            llm_type=IMAGE_GENERATION_LLM_TYPE,
            status="error" if failed else "success",
            params=capture_inference_params({"model": model}, declared_provider=provider),
        )
    except Exception as exc:  # noqa: BLE001 - an observation never fails its call
        logger.error(
            "image_token_usage_record_failed",
            model=model,
            error_type=type(exc).__name__,
        )

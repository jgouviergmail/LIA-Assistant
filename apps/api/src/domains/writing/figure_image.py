"""An image drawn for a Word document, through the image tools' own door (ADR-305).

Nothing here is Writing's own: the configured image model and what it offers, the person's
stored quality, size and format mapped onto that offer, their opt-in to the prompt
enhancement (ADR-315), the one billed call and the one delivery encoding are the image
domain's. Writing decides only WHEN — a person asked for a picture at their caret — and what
it reserves for it: the exact price of the planned image.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import structlog
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import IMAGE_GENERATION_LLM_TYPE, WRITING_MICROS_PER_EUR
from src.core.llm_config_helper import run_bound_seconds
from src.domains.agents.image_generation.prompt_enhancement import (
    LLM_TYPE as ENHANCEMENT_SLOT,
)
from src.domains.agents.image_generation.prompt_enhancement import enhance_image_prompt
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.image_generation.billed_call import generate_billed
from src.domains.image_generation.encoding import DeliveredImage, encode_for_delivery_async
from src.domains.image_generation.options_cache import ModelOptions
from src.domains.image_generation.preferences import (
    ImageModelNotServedError,
    active_image_options,
    effective_quality,
    effective_size,
    prompt_enhancement_offered,
)
from src.domains.image_generation.pricing_service import ImageGenerationPricingService
from src.domains.image_generation.providers.base import ImageResult
from src.domains.users.models import User
from src.domains.writing.errors import refuse

logger = structlog.get_logger(__name__)

#: The format an image too heavy for a document is written again in.
_COMPACT_FORMAT = "jpeg"


@dataclass(frozen=True)
class ImagePlan:
    """What the next image of this person will be, decided before anything is spent.

    Attributes:
        options: The configured model's offer.
        quality: The quality it runs at (the person's, mapped onto the offer).
        size: The size it is drawn in (the same mapping).
        output_format: The format the person receives their images in.
        enhance: Whether the description is rewritten for the image model first.
        reserved_micros: The image's price, in millionths of a euro.
    """

    options: ModelOptions
    quality: str
    size: str
    output_format: str
    enhance: bool
    reserved_micros: int

    def timeout_seconds(self) -> float:
        """The bound of the calls this image makes: the image tool's own rule (ADR-221).

        The image family's wall clock stands, unless the model calls it surrounds may take
        longer: the optional rewriting of the description, then the image itself.
        """
        slots = (
            (ENHANCEMENT_SLOT, IMAGE_GENERATION_LLM_TYPE)
            if self.enhance
            else (IMAGE_GENERATION_LLM_TYPE,)
        )
        return run_bound_seconds(float(settings.image_generation_tool_timeout_seconds), *slots)


async def plan_image(user: User) -> ImagePlan:
    """Decide the image a person's request would produce, or refuse it.

    Args:
        user: The account asking.

    Returns:
        The plan.

    Raises:
        BaseAPIException: 403 ``writing_image_unavailable`` when the instance offers no
            image generation, ``writing_image_switched_off`` when the person turned theirs
            off; 503 ``writing_image_unavailable`` when the configured model is not served
            or not priced.
    """
    # The EFFECTIVE state: the deployment ceiling and the administrator's switch.
    if not await is_capability_enabled(PlatformCapability.IMAGE_GENERATION):
        refuse("writing_image_unavailable", 403)
    if not user.image_generation_enabled:
        refuse("writing_image_switched_off", 403)
    try:
        options = active_image_options()
    except ImageModelNotServedError:
        refuse("writing_image_unavailable", 503)
    quality = effective_quality(user.image_generation_default_quality, options)
    size = effective_size(user.image_generation_default_size, options)
    if ImageGenerationPricingService.get_price(options.model, quality, size) is None:
        # An image nobody can price is never drawn: the reservation would be a guess.
        refuse("writing_image_unavailable", 503)
    _, cost_eur, _ = ImageGenerationPricingService.cost_of_call(
        model=options.model, quality=quality, size=size, image_count=1, input_image_count=0
    )
    return ImagePlan(
        options=options,
        quality=quality,
        size=size,
        output_format=user.image_generation_output_format,
        enhance=bool(user.image_generation_prompt_enhancement) and prompt_enhancement_offered(),
        reserved_micros=ceil(cost_eur * WRITING_MICROS_PER_EUR),
    )


async def generate_image(
    plan: ImagePlan, description: str, *, user_id: str, config: RunnableConfig
) -> ImageResult:
    """Ask the image model, billed on the ambient tracker: the calls a wall clock bounds.

    Args:
        plan: What was decided at admission.
        description: The person's words; the gallery keeps them, the vendor may receive
            their enhancement.
        user_id: The account, for the enhancement's ceilings.
        config: Carries the callback that bills the enhancement on the run's tracker.

    Returns:
        The image the vendor delivered, and billed.

    Raises:
        ImageGenerationError: The image client's typed failure.
    """
    sent = description
    if plan.enhance:
        # Never a gate: a refused or failed enhancement hands the original back.
        sent = (await enhance_image_prompt(description, user_id=user_id, config=config)).text
    return await generate_billed(plan.options, prompt=sent, quality=plan.quality, size=plan.size)


async def deliver_image(plan: ImagePlan, result: ImageResult) -> DeliveredImage:
    """Write a generated image in the person's format, light enough for a document.

    Runs under no wall clock: the image is paid for, and nothing may lose it now.

    Args:
        plan: What was decided at admission.
        result: The image the vendor delivered.

    Returns:
        The image to store. One heavier than a document's image ceiling is written again
        as JPEG, so that the editor can take it.
    """
    delivered = await encode_for_delivery_async(result.data, result.mime_type, plan.output_format)
    ceiling = settings.writing_max_image_bytes
    if ceiling and len(delivered.data) > ceiling and plan.output_format != _COMPACT_FORMAT:
        logger.info(
            "writing_image_compacted", size_bytes=len(delivered.data), ceiling_bytes=ceiling
        )
        delivered = await encode_for_delivery_async(result.data, result.mime_type, _COMPACT_FORMAT)
    return delivered


__all__ = ["ImagePlan", "deliver_image", "generate_image", "plan_image"]

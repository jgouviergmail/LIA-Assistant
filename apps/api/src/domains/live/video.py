"""Whether a live session may offer the person's camera, and how its images travel.

ADR-299 amendment 2026-12-04. A live model that sees reads images, one a second
at most; the provider bills them at a rate of their own. The camera is offered
where three facts hold, decided ONCE at the session's start:

- the deployment allows it (``LIVE_VIDEO_ENABLED``);
- the session's model reads images (``LiveModelCapabilities.video_input``);
- the session's tariff prices an image — a frame the meter could not price
  would leave the person's spend ceiling unenforceable (ADR-185), the rule that
  already keeps a model with no audio pair out of the live mode.

The person still turns the camera on: nothing is captured, sent or billed until
they do, and only while the session is live.
"""

from __future__ import annotations

from src.core.config import settings
from src.domains.live.providers.protocol import LiveModelCapabilities
from src.domains.live.schemas import LiveRates, LiveVideoInput


def video_input_for(
    capabilities: LiveModelCapabilities, rates: LiveRates | None
) -> LiveVideoInput | None:
    """The camera's image policy for a session, or None where it may not be offered.

    Args:
        capabilities: What the session's model can do.
        rates: The session's tariff; None on a vendor-billed model, which the
            platform prices nothing of.

    Returns:
        The policy the browser sends images under, or None.
    """
    if not settings.live_video_enabled or not capabilities.video_input:
        return None
    if rates is None or rates.video_input_unit_price is None:
        return None
    return LiveVideoInput(
        frame_interval_ms=settings.live_video_frame_interval_ms,
        max_edge_px=settings.live_video_max_edge_px,
        jpeg_quality=settings.live_video_jpeg_quality,
        resolution=settings.live_video_resolution,
    )


__all__ = ["video_input_for"]

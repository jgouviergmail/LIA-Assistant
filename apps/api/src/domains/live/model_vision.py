"""Whether a live model sees: its technical characteristic, read from the catalogue.

ADR-299 amendment 2026-12-18. A live session may show the person's camera to a
model where two facts hold: its provider's WIRE carries a camera (still images on
Gemini's socket, a video track on GPT-Live's WebRTC connection, nothing on Fish
Audio's), which the provider declares in code; and the MODEL takes images, which
is its catalogue row's ``supports_vision`` — the capability the administrator sees
under « Capabilities », edits, exports and imports with the workbook. Before, each
provider listed its seeing models in code, and the catalogue said otherwise for
five of them: one fact, two doors.

A model the catalogue does not hold, or holds as inactive, sees nothing.
"""

from __future__ import annotations

from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache


def model_sees(model: str) -> bool:
    """Whether the catalogue says ``model`` takes images.

    Args:
        model: The provider model id a live session opens.

    Returns:
        The catalogue row's ``supports_vision``; False when the model is unknown.
    """
    profile = ModelCapabilitiesCache.get(model)
    return profile is not None and profile.supports_vision


__all__ = ["model_sees"]

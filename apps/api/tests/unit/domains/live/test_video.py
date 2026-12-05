"""Whether a live session may offer the person's camera (ADR-299 amendment 2026-12-04).

The camera is offered where three facts hold, decided once at the start: the
deployment allows it, the model reads images, and the session's tariff prices an
image — a frame the meter could not price would leave the person's ceiling
unenforceable (ADR-185). Nothing here sends a frame: the person turns the camera on.
"""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.config.live import LiveSettings
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.domains.live.providers.protocol import LiveModelCapabilities
from src.domains.live.schemas import LiveRates, LiveVideoInput
from src.domains.live.video import video_input_for
from tests.unit.domains.live.test_service import MODULE, USER, _connector, _fake_provider, _service

pytestmark = pytest.mark.unit

SEES = LiveModelCapabilities(
    async_delegation=True,
    delivery_scheduling=True,
    reports_idle=False,
    cancels_on_interruption=True,
    configurable_vad=True,
    resumes=True,
    thinking=False,
    video_input=True,
)
RATES = LiveRates(
    pricing_unit="per_1m_tokens",
    input_unit_price=0.75,
    output_unit_price=4.5,
    audio_input_unit_price=3.0,
    audio_output_unit_price=12.0,
    video_input_unit_price=1.0,
    usd_eur_rate=0.9,
)


class TestWhenTheCameraIsOffered:
    def test_to_a_model_that_sees_under_a_tariff_that_prices_its_images(self) -> None:
        assert video_input_for(SEES, RATES) == LiveVideoInput(
            frame_interval_ms=settings.live_video_frame_interval_ms,
            max_edge_px=settings.live_video_max_edge_px,
            jpeg_quality=settings.live_video_jpeg_quality,
            resolution=settings.live_video_resolution,
        )

    @pytest.mark.parametrize(
        ("capabilities", "rates"),
        [
            (replace(SEES, video_input=False), RATES),
            # A vendor-billed model: the platform prices nothing of it.
            (SEES, None),
            # A tariff that declares no image rate: nothing could price a frame.
            (SEES, RATES.model_copy(update={"video_input_unit_price": None})),
        ],
        ids=["a model that does not see", "no tariff", "no image rate"],
    )
    def test_never_otherwise(
        self, capabilities: LiveModelCapabilities, rates: LiveRates | None
    ) -> None:
        assert video_input_for(capabilities, rates) is None

    def test_never_where_the_deployment_withholds_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "live_video_enabled", False)
        assert video_input_for(SEES, RATES) is None

    def test_no_interval_shorter_than_the_providers_bound_is_accepted(self) -> None:
        """The Live API reads one image a second at most: a faster pace is refused at boot."""
        with pytest.raises(ValidationError, match="live_video_frame_interval_ms"):
            LiveSettings(live_video_frame_interval_ms=999)


class TestTheModelsThatSee:
    @pytest.mark.parametrize(
        "model",
        [
            "gemini-3.8-live",
            "gemini-3.8-live-extended-thinking",
            "gemini-2.5-flash-native-audio-preview-12-2025",
        ],
    )
    def test_every_documented_live_family_reads_images(self, model: str) -> None:
        assert GeminiLiveProvider().capabilities_of(model).video_input

    def test_a_live_model_nobody_documented_is_not_assumed_to_see(self) -> None:
        assert not GeminiLiveProvider().capabilities_of("gemini-live-undocumented").video_input


class TestTheStart:
    async def test_publishes_the_policy_for_a_model_that_sees(self) -> None:
        service, _, _ = _service(_connector())
        provider = _fake_provider()
        seeing = provider.capabilities_of.side_effect
        provider.capabilities_of = MagicMock(
            side_effect=lambda model: replace(seeing(model), video_input=True)
        )
        with patch(f"{MODULE}.PROVIDERS", {"gemini_live": provider}):
            response = await service.start(
                USER, language="fr", timezone="Europe/Paris", display_name="Alex"
            )
        assert response.video is not None
        assert response.video.frame_interval_ms == settings.live_video_frame_interval_ms

    async def test_publishes_none_for_a_model_that_does_not(self) -> None:
        service, _, _ = _service(_connector())
        with patch(f"{MODULE}.PROVIDERS", {"gemini_live": _fake_provider()}):
            response = await service.start(
                USER, language="fr", timezone="Europe/Paris", display_name="Alex"
            )
        assert response.video is None

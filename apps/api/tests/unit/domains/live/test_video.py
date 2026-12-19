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
from src.domains.live.providers.fishaudio_realtime import FishAudioRealtimeProvider
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.domains.live.providers.openai_live import OpenAiLiveProvider
from src.domains.live.providers.protocol import LiveModelCapabilities
from src.domains.live.schemas import LiveRates, LiveVideoInput
from src.domains.live.video import video_input_for
from tests.fixtures.model_catalogue import declare_catalogue_vision
from tests.unit.domains.live.test_service import USER, _connector, _fake_provider, _service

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

    def test_to_a_model_that_sees_under_a_tariff_that_prices_its_minutes(self) -> None:
        """A time-billed tariff prices the camera per minute shared (amendment 2026-12-18)."""
        by_the_minute = LiveRates(
            pricing_unit="per_audio_minute",
            input_unit_price=0.05,
            output_unit_price=0.0,
            audio_input_unit_price=None,
            audio_output_unit_price=None,
            video_input_unit_price=0.02,
            usd_eur_rate=0.9,
        )
        assert video_input_for(SEES, by_the_minute) == video_input_for(SEES, RATES)
        unpriced = by_the_minute.model_copy(update={"video_input_unit_price": None})
        assert video_input_for(SEES, unpriced) is None

    def test_never_where_the_deployment_withholds_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "live_video_enabled", False)
        assert video_input_for(SEES, RATES) is None

    def test_no_interval_shorter_than_the_providers_bound_is_accepted(self) -> None:
        """The Live API reads one image a second at most: a faster pace is refused at boot."""
        with pytest.raises(ValidationError, match="live_video_frame_interval_ms"):
            LiveSettings(live_video_frame_interval_ms=999)


class TestTheModelsThatSee:
    """A model sees by its catalogue row (ADR-299 amendment 2026-12-18): the technical
    characteristic the administrator edits, exports and imports, never a list in code."""

    @pytest.mark.parametrize(
        "model",
        ["gemini-3.8-live", "gemini-3.8-live-extended-thinking", "gemini-live-1"],
    )
    def test_the_socket_offers_the_camera_to_a_model_whose_row_sees(
        self, model: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declare_catalogue_vision(monkeypatch, seeing=[model])
        assert GeminiLiveProvider().capabilities_of(model).video_input

    def test_a_row_that_says_no_and_a_model_the_catalogue_lacks_see_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declare_catalogue_vision(monkeypatch, blind=["gemini-3.8-live"])
        provider = GeminiLiveProvider()
        assert not provider.capabilities_of("gemini-3.8-live").video_input
        assert not provider.capabilities_of("gemini-live-undocumented").video_input

    def test_the_webrtc_wire_follows_the_row_too(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """GPT-Live-1.2's page, read 2026-12-18: « Input modalities: audio, text, video »."""
        declare_catalogue_vision(monkeypatch, seeing=["gpt-live-1.2"], blind=["gpt-live-1.1"])
        provider = OpenAiLiveProvider()
        assert provider.capabilities_of("gpt-live-1.2").video_input
        assert not provider.capabilities_of("gpt-live-1.1").video_input
        assert not provider.capabilities_of("gpt-live-1").video_input

    def test_a_wire_that_carries_no_camera_offers_none_whatever_the_row(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declare_catalogue_vision(monkeypatch, seeing=["realtime-1-mini"])
        assert not FishAudioRealtimeProvider().capabilities_of("realtime-1-mini").video_input


class TestTheStart:
    async def test_publishes_the_policy_for_a_model_that_sees(self) -> None:
        service, _, _ = _service(_connector())
        provider = _fake_provider()
        seeing = provider.capabilities_of.side_effect
        provider.capabilities_of = MagicMock(
            side_effect=lambda model: replace(seeing(model), video_input=True)
        )
        with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}):
            response = await service.start(
                USER, language="fr", timezone="Europe/Paris", display_name="Alex"
            )
        assert response.video is not None
        assert response.video.frame_interval_ms == settings.live_video_frame_interval_ms

    async def test_publishes_none_for_a_model_that_does_not(self) -> None:
        service, _, _ = _service(_connector())
        with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": _fake_provider()}):
            response = await service.start(
                USER, language="fr", timezone="Europe/Paris", display_name="Alex"
            )
        assert response.video is None

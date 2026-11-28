"""Unit tests for image generation tracker helper.

Tests the track_image_generation_call() function that records costs
into the current TrackingContext via the current_tracker ContextVar.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from structlog.testing import capture_logs

from src.core.constants import IMAGE_GENERATION_LLM_TYPE
from src.domains.image_generation.providers.base import ImageTokenUsage
from src.domains.image_generation.tracker import (
    track_image_generation_call,
    track_image_token_usage,
)


@pytest.mark.unit
class TestTrackImageGenerationCall:
    """Tests for track_image_generation_call()."""

    def test_records_when_tracker_active(self) -> None:
        """Records cost when a TrackingContext is active."""
        mock_tracker = MagicMock()
        with patch("src.domains.image_generation.tracker.current_tracker") as mock_ctx:
            mock_ctx.get.return_value = mock_tracker

            track_image_generation_call(
                model="gpt-image-1",
                quality="low",
                size="1024x1024",
                image_count=1,
                input_image_count=1,
                prompt="a cat",
            )

        mock_tracker.record_image_generation_call.assert_called_once_with(
            model="gpt-image-1",
            quality="low",
            size="1024x1024",
            image_count=1,
            prompt_preview="a cat",
            duration_ms=0.0,
            input_image_count=1,
        )

    def test_noop_when_no_tracker(self) -> None:
        """Silently no-ops when no TrackingContext is active."""
        with patch("src.domains.image_generation.tracker.current_tracker") as mock_ctx:
            mock_ctx.get.return_value = None

            # Should not raise
            track_image_generation_call(
                model="gpt-image-1",
                quality="low",
                size="1024x1024",
                image_count=1,
                prompt="a cat",
            )


_USAGE = ImageTokenUsage(input_tokens=1132, output_tokens=506)


def _tracker() -> MagicMock:
    tracker = MagicMock()
    tracker.record_node_tokens = AsyncMock()
    return tracker


@pytest.mark.unit
class TestTrackImageTokenUsage:
    """The part of an image call a vendor bills in TOKENS beside the image (ADR-305):
    the prompt, a reference image, the model's thinking and any text it wrote."""

    @pytest.mark.parametrize(("failed", "status"), [(False, "success"), (True, "error")])
    async def test_the_tokens_are_recorded_as_an_image_generation_call(
        self, failed: bool, status: str
    ) -> None:
        tracker = _tracker()
        with patch("src.domains.image_generation.tracker.current_tracker") as ctx:
            ctx.get.return_value = tracker
            await track_image_token_usage(
                model="gemini-nano-banana-2.1",
                provider="gemini",
                usage=_USAGE,
                started_at=1_700_000_000.0,
                duration_ms=12_000.0,
                failed=failed,
            )

        tracker.record_node_tokens.assert_awaited_once()
        assert tracker.record_node_tokens.await_args is not None
        kwargs = dict(tracker.record_node_tokens.await_args.kwargs)
        params = kwargs.pop("params")
        assert kwargs == {
            "node_name": IMAGE_GENERATION_LLM_TYPE,
            "model_name": "gemini-nano-banana-2.1",
            "prompt_tokens": 1132,
            "completion_tokens": 506,
            "cached_tokens": 0,
            # No prompt cache on an image call: the explicit zero is the decision (ADR-306).
            "cache_write_tokens": 0,
            "duration_ms": 12_000.0,
            "started_at": 1_700_000_000.0,
            "call_type": "image_generation",
            "llm_type": IMAGE_GENERATION_LLM_TYPE,
            "status": status,
        }
        # The register names who answered (ADR-263), like every native door,
        # and invents no sampling or reasoning parameter the call never sent.
        assert params.provider == "gemini"
        assert (
            params.temperature,
            params.top_p,
            params.max_output_tokens,
            params.reasoning_level,
            params.reasoning_budget_tokens,
        ) == (None, None, None, None, None)

    async def test_noop_when_no_tracker(self) -> None:
        with patch("src.domains.image_generation.tracker.current_tracker") as ctx:
            ctx.get.return_value = None
            await track_image_token_usage(
                model="gemini-nano-banana-2.1",
                provider="gemini",
                usage=_USAGE,
                started_at=1_700_000_000.0,
                duration_ms=1.0,
                failed=False,
            )

    async def test_a_recording_failure_never_becomes_the_call_s_failure(self) -> None:
        """Best effort, like every observation: the image is already the person's."""
        tracker = _tracker()
        tracker.record_node_tokens.side_effect = RuntimeError("ledger down")
        with (
            patch("src.domains.image_generation.tracker.current_tracker") as ctx,
            capture_logs() as logs,
        ):
            ctx.get.return_value = tracker
            await track_image_token_usage(
                model="gemini-nano-banana-2.1",
                provider="gemini",
                usage=_USAGE,
                started_at=1_700_000_000.0,
                duration_ms=1.0,
                failed=False,
            )

        assert [entry["event"] for entry in logs] == ["image_token_usage_record_failed"]

"""
Unit tests for emit_progressive_screenshot() from browser_tool_support.py.

Validates the progressive screenshot emission logic including debouncing,
feature-flag gating, side-channel queue delivery, and browser_screenshot_store
integration.

Phase: evolution — Browser Progressive Screenshots
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest
from langchain.tools import ToolRuntime

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.browser_tool_support import (
    emit_progressive_screenshot,
)
from tests.helpers.runtime_context import DEFAULT_TEST_USER_ID, make_tool_runtime

# ============================================================================
# FIXTURES
# ============================================================================

FAKE_FULL_RES = b"\xff\xd8\xff\xe0" + b"\x00" * 1000  # Fake JPEG header + padding
FAKE_THUMBNAIL = b"\xff\xd8\xff\xe0" + b"\x00" * 200
_CONVERSATION = "00000000-0000-4000-8000-000000000101"
_RUNTIME = UUID("00000000-0000-4000-8000-000000000102")


def _make_runtime(
    queue: object | None = None,
    user_id: UUID = DEFAULT_TEST_USER_ID,
    thread_id: str = "conv-456",
    runtime_id: UUID = _RUNTIME,
) -> ToolRuntime[LiaRuntimeContext, Any]:
    """The ToolRuntime the tool layer injects (ADR-231).

    The side channel and parent runtime travel on the typed run context.

    Args:
        queue: The side-channel queue (or None to omit).
        user_id: The acting user.
        thread_id: The run's thread.
        runtime_id: Explicit root runtime, independent of a child thread name.

    Returns:
        A ready-to-inject ToolRuntime.
    """
    return make_tool_runtime(
        user_id=user_id,
        thread_id=thread_id,
        conversation_id=_CONVERSATION,
        runtime_id=runtime_id,
        conversation_revision=2,
        side_channel_queue=queue,
    )


def _make_session(
    full_res: bytes | None = FAKE_FULL_RES,
    thumbnail: bytes | None = FAKE_THUMBNAIL,
) -> AsyncMock:
    """Create a mock browser session with screenshot_with_thumbnail().

    Args:
        full_res: Full-resolution bytes to return.
        thumbnail: Thumbnail bytes to return.

    Returns:
        AsyncMock session.
    """
    session = AsyncMock()
    session.last_screenshot_at = 0.0
    session.screenshot_with_thumbnail = AsyncMock(return_value=(full_res, thumbnail))
    return session


# ============================================================================
# TESTS
# ============================================================================


async def test_a_fresh_runtime_is_not_debounced_by_the_previous_discussion() -> None:
    first_queue, second_queue = MagicMock(), MagicMock()
    with (
        patch("src.domains.agents.tools.browser_tool_support.settings") as config,
        patch("src.domains.agents.tools.browser_tool_support.time.monotonic", return_value=100),
    ):
        config.browser_progressive_screenshots = True
        config.browser_screenshot_debounce_seconds = 0.5
        await emit_progressive_screenshot(_make_runtime(queue=first_queue), _make_session())
        await emit_progressive_screenshot(
            _make_runtime(queue=second_queue, runtime_id=UUID(int=321)), _make_session()
        )
    first_queue.put_nowait.assert_called_once()
    second_queue.put_nowait.assert_called_once()


class TestEmitProgressiveScreenshot:
    """Tests for emit_progressive_screenshot()."""

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_puts_screenshot_in_queue_when_enabled(self, mock_settings: MagicMock) -> None:
        """Puts a ChatStreamChunk in the queue when feature is enabled."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue)
        session = _make_session()

        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")

        queue.put_nowait.assert_called_once()
        chunk = queue.put_nowait.call_args[0][0]
        assert chunk.type == "browser_screenshot"
        assert chunk.content["url"] == "https://example.com"
        assert chunk.content["title"] == "Example"
        assert "image_base64" in chunk.content

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_noop_when_feature_disabled(self, mock_settings: MagicMock) -> None:
        """No-op when browser_progressive_screenshots setting is False."""
        mock_settings.browser_progressive_screenshots = False
        queue = MagicMock()
        runtime = _make_runtime(queue=queue)
        session = _make_session()

        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")

        queue.put_nowait.assert_not_called()
        session.screenshot_with_thumbnail.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_noop_when_queue_missing(self, mock_settings: MagicMock) -> None:
        """No-op when __side_channel_queue is not in configurable."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        runtime = _make_runtime(queue=None)  # No queue
        session = _make_session()

        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")

        session.screenshot_with_thumbnail.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.time")
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_debounce_skips_rapid_calls(
        self, mock_settings: MagicMock, mock_time: MagicMock
    ) -> None:
        """Debounce skips emission when called too rapidly (within interval)."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue, user_id="user-debounce")
        session = _make_session()

        # First call at t=100.0
        mock_time.monotonic.return_value = 100.0
        await emit_progressive_screenshot(runtime, session, "https://a.com", "A")
        assert queue.put_nowait.call_count == 1

        # Second call at t=100.2 (within debounce window of 0.5s)
        mock_time.monotonic.return_value = 100.2
        await emit_progressive_screenshot(runtime, session, "https://b.com", "B")
        # Should still be 1 — second call was debounced
        assert queue.put_nowait.call_count == 1

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.time")
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_debounce_allows_after_interval(
        self, mock_settings: MagicMock, mock_time: MagicMock
    ) -> None:
        """Debounce allows emission after the interval has elapsed."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue, user_id="user-debounce-2")
        session = _make_session()

        # First call at t=100.0
        mock_time.monotonic.return_value = 100.0
        await emit_progressive_screenshot(runtime, session, "https://a.com", "A")
        assert queue.put_nowait.call_count == 1

        # Second call at t=100.6 (after 0.5s debounce interval)
        mock_time.monotonic.return_value = 100.6
        await emit_progressive_screenshot(runtime, session, "https://b.com", "B")
        assert queue.put_nowait.call_count == 2

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_noop_when_screenshot_returns_none(self, mock_settings: MagicMock) -> None:
        """No-op when screenshot_with_thumbnail() returns (None, None)."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue)
        session = _make_session(full_res=None, thumbnail=None)

        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")

        queue.put_nowait.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_never_raises_on_any_error(self, mock_settings: MagicMock) -> None:
        """Never raises — silently handles any exception."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        queue.put_nowait.side_effect = RuntimeError("Queue exploded")
        runtime = _make_runtime(queue=queue)
        session = _make_session()

        # Should not raise
        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")

    @pytest.mark.asyncio
    @patch(
        "src.domains.agents.tools.browser_tool_support.store_last_browser_screenshot",
        create=True,
    )
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_stores_full_res_in_browser_screenshot_store(
        self, mock_settings: MagicMock, mock_store: MagicMock
    ) -> None:
        """Stores full-res bytes in browser_screenshot_store for card finale."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue, thread_id="research-child")
        session = _make_session()

        # Patch the lazy import inside the function
        with patch(
            "src.domains.agents.tools.browser_screenshot_store.store_last_browser_screenshot"
        ) as patched_store:
            await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")
            patched_store.assert_called_once_with(str(_RUNTIME), FAKE_FULL_RES)

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_noop_when_runtime_is_none(self, mock_settings: MagicMock) -> None:
        """No-op when runtime is None (graceful degradation)."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        session = _make_session()

        # Should not raise
        await emit_progressive_screenshot(None, session, "https://example.com", "Example")

    @pytest.mark.asyncio
    @patch("src.domains.agents.tools.browser_tool_support.settings")
    async def test_screenshot_session_exception_handled(self, mock_settings: MagicMock) -> None:
        """Handles exceptions from session.screenshot_with_thumbnail() gracefully."""
        mock_settings.browser_progressive_screenshots = True
        mock_settings.browser_screenshot_debounce_seconds = 0.5
        queue = MagicMock()
        runtime = _make_runtime(queue=queue)
        session = AsyncMock()
        session.screenshot_with_thumbnail = AsyncMock(
            side_effect=RuntimeError("Playwright crashed")
        )

        # Should not raise
        await emit_progressive_screenshot(runtime, session, "https://example.com", "Example")
        queue.put_nowait.assert_not_called()

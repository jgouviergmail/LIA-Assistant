"""Tests for notification channel dispatch (module-level functions + dispatcher integration)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.proactive.notification import (
    NotificationDispatcher,
    NotificationResult,
    send_notification_to_channels,
)

# Path for the lazy import inside send_notification_to_channels()
_REPO_PATCH = "src.domains.channels.repository.UserChannelBindingRepository"
_SEND_PATCH = "src.infrastructure.proactive.notification._send_to_channel"


@pytest.fixture(autouse=True)
def _short_session() -> Iterator[None]:
    """The bindings are read in a short session of their own (ADR-304)."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[MagicMock]:
        yield MagicMock()

    with patch("src.infrastructure.database.session.get_db_context", _session):
        yield


# =============================================================================
# NotificationResult
# =============================================================================


class TestNotificationResult:
    """Tests for the NotificationResult dataclass."""

    def test_channel_sent_default_zero(self) -> None:
        result = NotificationResult()
        assert result.channel_sent == 0

    def test_a_result_no_channel_answered_is_no_delivery(self) -> None:
        assert not NotificationResult().durably_delivered


# =============================================================================
# NotificationDispatcher.__init__
# =============================================================================


class TestNotificationDispatcherInit:
    """Tests for channel_enabled initialization."""

    def test_channel_enabled_explicit_true(self) -> None:
        dispatcher = NotificationDispatcher(channel_enabled=True)
        assert dispatcher.channel_enabled is True

    def test_channel_enabled_explicit_false(self) -> None:
        dispatcher = NotificationDispatcher(channel_enabled=False)
        assert dispatcher.channel_enabled is False

    @patch("src.infrastructure.proactive.notification.settings")
    def test_channel_enabled_auto_detect_true(self, mock_settings: MagicMock) -> None:
        mock_settings.channels_enabled = True
        dispatcher = NotificationDispatcher()
        assert dispatcher.channel_enabled is True

    @patch("src.infrastructure.proactive.notification.settings")
    def test_channel_enabled_auto_detect_missing(self, mock_settings: MagicMock) -> None:
        """If settings.channels_enabled doesn't exist, defaults to False."""
        del mock_settings.channels_enabled
        dispatcher = NotificationDispatcher()
        assert dispatcher.channel_enabled is False


# =============================================================================
# Helper
# =============================================================================


def _make_binding(channel_type: str = "telegram", channel_user_id: str = "12345678") -> MagicMock:
    """Create a mock UserChannelBinding."""
    binding = MagicMock()
    binding.channel_type = channel_type
    binding.channel_user_id = channel_user_id
    return binding


# =============================================================================
# send_notification_to_channels (module-level function)
# =============================================================================


class TestSendChannels:
    """Tests for the send_notification_to_channels function."""

    @pytest.mark.asyncio
    async def test_sends_to_active_bindings(self) -> None:
        """Should send notification to each active binding."""
        binding = _make_binding()

        with (
            patch(_SEND_PATCH, new_callable=AsyncMock) as mock_send,
            patch(_REPO_PATCH) as mock_repo_cls,
        ):
            mock_repo = mock_repo_cls.return_value
            mock_repo.get_active_for_user = AsyncMock(return_value=[binding])
            mock_send.return_value = True

            result = await send_notification_to_channels(
                user_id=uuid4(),
                title="Test Title",
                body="Test body",
                task_type="interest",
                target_id="target-123",
                language="fr",
            )

        assert result == 1
        # The person's language reaches the channel, which draws the body in it.
        mock_send.assert_called_once_with(
            channel_type="telegram",
            channel_user_id="12345678",
            title="Test Title",
            body="Test body",
            task_type="interest",
            target_id="target-123",
            language="fr",
            reply_markup=None,
        )

    @pytest.mark.asyncio
    async def test_no_bindings_returns_zero(self) -> None:
        """No active bindings should return 0."""

        with patch(_REPO_PATCH) as mock_repo_cls:
            mock_repo = mock_repo_cls.return_value
            mock_repo.get_active_for_user = AsyncMock(return_value=[])

            result = await send_notification_to_channels(
                user_id=uuid4(),
                title="Test",
                body="Body",
                task_type="interest",
                target_id="target",
            )

        assert result == 0

    @pytest.mark.asyncio
    async def test_partial_failure(self) -> None:
        """Should count only successful sends."""
        bindings = [_make_binding(channel_user_id="111"), _make_binding(channel_user_id="222")]

        with (
            patch(_SEND_PATCH, new_callable=AsyncMock, side_effect=[True, False]),
            patch(_REPO_PATCH) as mock_repo_cls,
        ):
            mock_repo = mock_repo_cls.return_value
            mock_repo.get_active_for_user = AsyncMock(return_value=bindings)

            result = await send_notification_to_channels(
                user_id=uuid4(),
                title="Test",
                body="Body",
                task_type="birthday",
                target_id="target",
            )

        assert result == 1

    @pytest.mark.asyncio
    async def test_exception_in_send_continues(self) -> None:
        """Exception in one binding should not prevent others."""
        bindings = [_make_binding(channel_user_id="111"), _make_binding(channel_user_id="222")]

        with (
            patch(
                _SEND_PATCH,
                new_callable=AsyncMock,
                side_effect=[RuntimeError("Network error"), True],
            ),
            patch(_REPO_PATCH) as mock_repo_cls,
        ):
            mock_repo = mock_repo_cls.return_value
            mock_repo.get_active_for_user = AsyncMock(return_value=bindings)

            result = await send_notification_to_channels(
                user_id=uuid4(),
                title="Test",
                body="Body",
                task_type="event",
                target_id="target",
            )

        assert result == 1


# =============================================================================
# _send_to_channel (module-level routing)
# =============================================================================


class TestSendToChannel:
    """Tests for _send_to_channel routing."""

    @pytest.mark.asyncio
    async def test_telegram_channel_delegates(self) -> None:
        """send_notification_to_channels should delegate to _send_to_channel."""
        binding = _make_binding(channel_type="telegram", channel_user_id="99999")

        with (
            patch(_SEND_PATCH, new_callable=AsyncMock) as mock_send,
            patch(_REPO_PATCH) as mock_repo_cls,
        ):
            mock_repo = mock_repo_cls.return_value
            mock_repo.get_active_for_user = AsyncMock(return_value=[binding])
            mock_send.return_value = True

            result = await send_notification_to_channels(
                user_id=uuid4(),
                title="Title",
                body="Body",
                task_type="interest",
                target_id="target-1",
            )

        assert result == 1
        mock_send.assert_called_once_with(
            channel_type="telegram",
            channel_user_id="99999",
            title="Title",
            body="Body",
            task_type="interest",
            target_id="target-1",
            language=None,
            reply_markup=None,
        )

    @pytest.mark.asyncio
    async def test_a_keyboard_reaches_every_bound_channel_and_its_sender(self) -> None:
        """A fired reminder's buttons travel to each channel that draws them (ADR-268)."""
        from src.infrastructure.proactive.notification import _send_to_channel

        keyboard = {"inline_keyboard": [[{"text": "Dans 10 min", "callback_data": "rmd:short:x"}]]}
        bindings = [_make_binding(channel_user_id="111"), _make_binding(channel_user_id="222")]
        with (
            patch(_SEND_PATCH, new_callable=AsyncMock, return_value=True) as mock_send,
            patch(_REPO_PATCH) as mock_repo_cls,
        ):
            mock_repo_cls.return_value.get_active_for_user = AsyncMock(return_value=bindings)
            await send_notification_to_channels(
                user_id=uuid4(),
                title="Rappel",
                body="Arroser les plantes",
                task_type="reminder",
                target_id="reminder-1",
                language="fr",
                reply_markup=keyboard,
            )
        assert [call.kwargs["reply_markup"] for call in mock_send.await_args_list] == [
            keyboard,
            keyboard,
        ]

        with patch("src.infrastructure.channels.telegram.sender.TelegramSender") as sender_cls:
            sender_cls.return_value.send_notification = AsyncMock(return_value=True)
            await _send_to_channel(
                channel_type="telegram",
                channel_user_id="111",
                title="Rappel",
                body="Arroser les plantes",
                task_type="reminder",
                target_id="reminder-1",
                language="fr",
                reply_markup=keyboard,
            )
        kwargs = sender_cls.return_value.send_notification.await_args.kwargs
        assert kwargs["reply_markup"] == keyboard

    @pytest.mark.asyncio
    async def test_unsupported_channel_returns_false(self) -> None:
        """Unsupported channel types should return False."""
        from src.infrastructure.proactive.notification import _send_to_channel

        result = await _send_to_channel(
            channel_type="discord",
            channel_user_id="12345",
            title="Title",
            body="Body",
            task_type="interest",
            target_id="target-1",
        )

        assert result is False


@pytest.mark.unit
class TestTheBodiesReadTheReferences:
    """A peer's comment is quoted literally for the chat (ADR-316): the push
    reads its references as the chat does (review 14) — the push body read
    « &#60;3 ». A channel receives the content as the chat shows it and draws
    it itself (Telegram lot 3): flattened here, it lost its bold and its quote."""

    async def test_push_and_channel_bodies(self) -> None:
        dispatcher = NotificationDispatcher(
            fcm_enabled=True, sse_enabled=False, archive_enabled=False, channel_enabled=True
        )
        fcm = AsyncMock(return_value={"success": 1, "failed": 0})
        channels = AsyncMock(return_value=1)

        with (
            patch.object(dispatcher, "_send_fcm", fcm),
            patch.object(dispatcher, "_send_channels", channels),
        ):
            await dispatcher.dispatch(
                user=MagicMock(id=uuid4(), language="fr"),
                content="**Léa** t'a envoyé une image.\n\n> Bisous &#60;3 &#91;promis&#93;",
                task_type="peer_image",
                target_id="target-1",
                metadata={},
                db=AsyncMock(spec=AsyncSession),
                title="Title",
            )

        assert fcm.await_args is not None and channels.await_args is not None
        assert fcm.await_args.kwargs["body"] == (
            "**Léa** t'a envoyé une image. > Bisous <3 [promis]"
        )
        assert channels.await_args.kwargs["body"] == (
            "**Léa** t'a envoyé une image.\n\n> Bisous &#60;3 &#91;promis&#93;"
        )
        # Drawn in the person's language, never the instance's.
        assert channels.await_args.kwargs["language"] == "fr"

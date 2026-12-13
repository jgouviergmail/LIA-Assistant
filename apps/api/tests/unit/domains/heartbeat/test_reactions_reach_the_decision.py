"""What the person made of a notification reaches the decision that writes the next one.

A thumb was stored, shown in the history and counted by one proposal — and read
by nothing on the decision's path (measured 2026-12-08: no reader of
``user_feedback`` between the row and the prompt). A notification the person
disliked could be written again the next morning, word for word in spirit.

The recent notifications the decision reads now carry the reaction, when there
was one: a thumb, or an answer typed under the notification while it was fresh
(ADR-375 amendment 2026-12-08). Silence is never shown as a verdict: most
notifications get no reaction, and that says nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.constants import HEARTBEAT_REPLY_WINDOW_MINUTES
from src.domains.heartbeat import context_aggregator
from src.domains.heartbeat.context_aggregator import ContextAggregator
from src.domains.heartbeat.engagement import reaction_of
from src.domains.heartbeat.schemas import HeartbeatContext

pytestmark = pytest.mark.unit

SENT = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
FRESH = SENT + timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES - 1)
LATE = SENT + timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES + 1)


class TestTheReaction:
    @pytest.mark.parametrize(
        ("thumb", "replied_at", "reaction"),
        [
            ("thumbs_up", None, "liked"),
            ("thumbs_down", None, "disliked"),
            (None, FRESH, "answered"),
            # What they said outright wins over what their answer implies.
            ("thumbs_down", FRESH, "disliked"),
            # Written under it hours later: they came back, they did not answer.
            (None, LATE, None),
            (None, None, None),
            # A value the vocabulary does not know is not guessed.
            ("shrug", None, None),
        ],
    )
    def test_a_thumb_or_an_answer_given_while_it_was_fresh(
        self, thumb: str | None, replied_at: datetime | None, reaction: str | None
    ) -> None:
        assert reaction_of(thumb, replied_at, SENT) == reaction


class TestWhatTheDecisionReads:
    def test_a_reaction_is_shown_beside_what_was_sent(self) -> None:
        summary = HeartbeatContext(
            recent_heartbeats=[
                {
                    "created_at": "2026-12-08 09:30",
                    "content": "Rain at noon.",
                    "reaction": "disliked",
                },
                {"created_at": "2026-12-07 18:00", "content": "A train at 08:10."},
            ]
        ).recent_heartbeats_summary

        assert summary is not None
        rain, train = summary.splitlines()
        assert "Rain at noon." in rain and "disliked" in rain
        assert train.strip() == "- [2026-12-07 18:00] A train at 08:10."


class TestWhatIsFetched:
    async def test_each_recent_notification_carries_its_reaction(self) -> None:
        rows = [
            SimpleNamespace(
                sources_used="[]",
                decision_reason=None,
                created_at=SENT,
                content="Rain at noon.",
                user_feedback="thumbs_down",
                replied_at=None,
            ),
            SimpleNamespace(
                sources_used="[]",
                decision_reason=None,
                created_at=SENT,
                content="A train at 08:10.",
                user_feedback=None,
                replied_at=None,
            ),
        ]
        repository = MagicMock()
        repository.get_recent_by_user = AsyncMock(return_value=rows)
        user: Any = SimpleNamespace(timezone="Asia/Tokyo")

        with patch.object(
            context_aggregator, "HeartbeatNotificationRepository", return_value=repository
        ):
            recent = await ContextAggregator(MagicMock())._fetch_recent_heartbeats(
                MagicMock(), uuid4(), user
            )

        assert recent is not None
        assert [entry.get("reaction") for entry in recent] == ["disliked", None]

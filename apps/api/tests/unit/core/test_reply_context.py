"""The reply a browser names is a strict, versioned reference to an archived message."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from src.core.reply_context import ReplyToRequest
from src.infrastructure.llm.message_view import written_label, written_stamp

pytestmark = pytest.mark.unit

MESSAGE = "00000000-0000-4000-8000-0000000000a1"


def test_request_is_strict() -> None:
    """Only version 1 and a message id, as the browser sends them, are a request."""
    request = ReplyToRequest.model_validate({"version": 1, "message_id": MESSAGE})
    assert request.message_id == MESSAGE
    for forged in (
        {"version": 1, "message_id": MESSAGE, "text": "a quote the browser wrote"},
        {"version": "1", "message_id": MESSAGE},
        {"version": 2, "message_id": MESSAGE},
        {"version": True, "message_id": MESSAGE},
        {"version": 1, "message_id": "not-a-uuid"},
        {"version": 1},
    ):
        with pytest.raises(ValidationError):
            ReplyToRequest.model_validate(forged)


def test_written_label_matches_the_stamp() -> None:
    """The label a quoted message is dated with is the stamp's own words."""
    moment = datetime(2026, 12, 11, 8, 2, tzinfo=UTC)
    zone = ZoneInfo("Europe/Paris")
    assert written_label(moment, zone) == "Fri 11 Dec 2026, 09:02"
    assert written_stamp(moment, zone) == f"[{written_label(moment, zone)}] "

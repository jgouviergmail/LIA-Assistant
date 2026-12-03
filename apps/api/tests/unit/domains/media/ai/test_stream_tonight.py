"""Stream shares the deterministic picks and a single paid curator pass."""

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.media.ai import tonight
from src.domains.media.ai.answers import PickReason, TonightReasons
from src.domains.media.schemas import GuideState
from src.domains.media.stream_api import work_response
from src.domains.media.stream_tonight import StreamTonight, StreamTonightPick
from src.domains.media.tonight import TonightPicks
from tests.unit.domains.media.ai.conftest import DoorDoubles
from tests.unit.domains.media.test_stream_selection import STAMP, _work
from tests.unit.domains.media.tonight_doubles import PARIS

pytestmark = pytest.mark.unit


def stream_core() -> TonightPicks:
    """Neither legacy source answers, yet two regionally observed works are useful."""
    return TonightPicks(
        country="FR",
        zone=PARIS,
        tv_day=STAMP.date(),
        guide_state=GuideState.UNAVAILABLE,
        pool=None,
        broadcasts=[],
        cinema_state="unavailable",
        film=None,
        stream=StreamTonight(
            state="used",
            complete=False,
            fresh_until=STAMP + timedelta(hours=1),
            picks=tuple(
                StreamTonightPick(work=work_response(_work(42, kind)), source="kept")
                for kind in ("movie", "tv")
            ),
        ),
    )


async def test_two_stream_kinds_get_one_curator_call_and_their_own_reasons(
    monkeypatch: pytest.MonkeyPatch,
    doubles: DoorDoubles,
) -> None:
    monkeypatch.setattr(tonight, "read_tonight", AsyncMock(return_value=stream_core()))
    ask = AsyncMock(
        return_value=TonightReasons(
            reasons=[
                PickReason(pick=1, reason="Movie reason."),
                PickReason(pick=2, reason="Series reason."),
                PickReason(pick=3, reason="Invented pick."),
            ]
        )
    )
    monkeypatch.setattr(tonight, "ask_media_slot", ask)
    result = await tonight.tonight_for_me(
        user_id=uuid4(), language="fr", code="FR", favorites=[], now=STAMP
    )
    assert [pick.reason for pick in result.value.stream.picks] == [
        "Movie reason.",
        "Series reason.",
    ]
    assert not result.value.stream.complete
    ask.assert_awaited_once()
    prompt = ask.call_args.args[1]
    assert "movie:42" in prompt and "tv:42" in prompt
    assert "subscriber" not in prompt.lower()


async def test_cold_stream_and_failed_legacy_sources_never_ask_a_model(
    monkeypatch: pytest.MonkeyPatch,
    doubles: DoorDoubles,
) -> None:
    from dataclasses import replace

    monkeypatch.setattr(
        tonight,
        "read_tonight",
        AsyncMock(return_value=replace(stream_core(), stream=StreamTonight())),
    )
    ask = AsyncMock()
    monkeypatch.setattr(tonight, "ask_media_slot", ask)
    result = await tonight.tonight_for_me(
        user_id=uuid4(), language="fr", code="FR", favorites=[], now=STAMP
    )
    ask.assert_not_called()
    assert result.value.stream.state == "not_prepared" and result.usage is None

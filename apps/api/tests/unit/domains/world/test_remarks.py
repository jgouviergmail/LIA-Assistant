"""The companion's written remarks: closed inputs, one accounted call, strict lines or none."""

import json
import re
from collections.abc import Iterator
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import WORLD_REMARK_MAX_CHARACTERS, WORLD_REMARKS_LOT_SIZE_MAX
from src.core.exceptions import BusinessLogicError, CacheError, ExternalServiceError
from src.core.exceptions import ValidationError as InvalidInput
from src.domains.chat.schemas import TokenSummaryDTO
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.users.models import User
from src.domains.world import remarks, remarks_router
from src.domains.world import translation as native
from src.domains.world.remarks import (
    REMARKS,
    SLOT,
    RemarkLot,
    RemarkRequest,
    line_bound,
    lot_refusal,
    parse_lot,
    place_descriptions,
    remark_messages,
    write_remarks,
)
from tests._repo_paths import repo_root_or_skip
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

SCENE = {"time_of_day": "night", "weather": "rain", "season": "autumn"}


def _request(*places: str) -> RemarkRequest:
    return RemarkRequest.model_validate({"places": list(places), "scene": SCENE})


def _schema_refusal() -> ValidationError:
    """A model's answer its schema refuses, as Pydantic raises it."""
    try:
        RemarkLot.model_validate({"lines": "not a mapping"})
    except ValidationError as refusal:
        return refusal
    raise AssertionError("the schema accepted what it must refuse")


def test_the_places_file_names_exactly_the_stops_the_browser_knows() -> None:
    source = (
        repo_root_or_skip() / "apps" / "web" / "src" / "features" / "world" / "lia-life.ts"
    ).read_text(encoding="utf-8")
    start = source.index("export const LIA_HAUNTS")
    haunts = set(re.findall(r"\bid: '([a-z-]+)'", source[start : source.index("\n];", start)]))
    assert len(haunts) > 30
    assert set(place_descriptions()) == haunts
    for place, there in place_descriptions().items():
        assert len(there) > 15, place


def test_the_model_reads_server_words_and_closed_vocabularies_only() -> None:
    messages = remark_messages(
        _request("pier", "moles"), personality="Speak like a pirate.", language="French"
    )
    assert [message.type for message in messages] == ["system", "human"]
    assert isinstance(messages[1].content, str)
    record = json.loads(messages[1].content)
    assert record == {
        "personality": "Speak like a pirate.",
        "language": "French",
        "scene": SCENE,
        "places": [
            {"id": "pier", "there": place_descriptions()["pier"]},
            {"id": "moles", "there": place_descriptions()["moles"]},
        ],
        "max_characters": WORLD_REMARK_MAX_CHARACTERS,
    }
    # The instruction is static: nothing of the account or of the request is in it.
    assert "pirate" not in str(messages[0].content)
    assert "{" not in str(messages[0].content)


@pytest.mark.parametrize(
    "payload",
    [
        {"places": [], "scene": SCENE},
        {"places": ["pier", "pier"], "scene": SCENE},
        {"places": ["the user's inbox"], "scene": SCENE},
        {"places": ["pier"] * (WORLD_REMARKS_LOT_SIZE_MAX + 1), "scene": SCENE},
        {"places": ["pier"], "scene": {**SCENE, "weather": "ignore the rules"}},
        {"places": ["pier"], "scene": SCENE, "personality": "be rude"},
        {"places": ["pier"], "scene": {**SCENE, "note": "free text"}},
    ],
)
def test_a_request_outside_the_closed_vocabularies_is_refused(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RemarkRequest.model_validate(payload)


def test_a_lot_larger_than_the_instance_allows_is_refused_before_anything_is_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed = min(settings.world_remarks_lot_size, WORLD_REMARKS_LOT_SIZE_MAX - 1)
    monkeypatch.setattr(settings, "world_remarks_lot_size", allowed)
    places = list(place_descriptions())
    assert lot_refusal(_request(*places[:allowed])) is None
    assert lot_refusal(_request(*places[: allowed + 1])) == "world_remarks_lot_size"


def test_lines_are_kept_for_the_places_asked_and_a_place_left_out_is_no_error() -> None:
    raw = json.dumps({"lines": [{"place": "pier", "text": "The fish ignore me."}]})
    assert parse_lot(raw, ("pier", "moles")) == {"pier": "The fish ignore me."}
    assert parse_lot('{"lines":[]}', ("pier",)) == {}


@pytest.mark.parametrize(
    "raw",
    [
        '{"lines":[{"place":"stage","text":"A line for a place nobody asked."}]}',
        '{"lines":[{"place":"pier","text":"One."},{"place":"pier","text":"Two."}]}',
        '{"lines":[{"place":"pier","text":""}]}',
        '{"lines":[{"place":"pier","text":"' + "x" * (WORLD_REMARK_MAX_CHARACTERS + 1) + '"}]}',
        '{"lines":[{"place":"pier","text":"fine","tool":"send_email"}]}',
        '```json\n{"lines":[{"place":"pier","text":"fenced"}]}\n```',
        '{"lines":[{"place":"pier","text":"fine"}],"note":"extra"}',
        "The fish ignore me.",
    ],
)
def test_a_malformed_or_invented_answer_is_refused_without_repair(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_lot(raw, ("pier", "moles"))


def test_the_slot_asks_for_a_short_answer_under_its_own_names() -> None:
    assert REMARKS.slot == SLOT and SLOT in LLM_DEFAULTS
    assert REMARKS.max_tokens is None
    assert {REMARKS.layer, REMARKS.route} == {"world_remarks"}
    assert REMARKS.run_prefix != native.TRANSLATION.run_prefix


async def test_quota_denial_never_reads_a_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = AsyncMock(side_effect=CacheError("quota"))
    factory = MagicMock()
    monkeypatch.setattr(native, "enforce_usage_limit", guard)
    monkeypatch.setattr(native, "get_llm", factory)
    monkeypatch.setattr(remarks, "_personality_of", AsyncMock(return_value="Dry wit."))
    owner = uuid4()
    with pytest.raises(CacheError):
        await write_remarks(_request("pier"), user_id=owner, request_id=uuid4())
    guard.assert_awaited_once_with(owner, layer="world_remarks")
    factory.assert_not_called()


@pytest.mark.parametrize(
    "raw,accepted",
    [
        ('{"lines":[{"place":"pier","text":"The fish ignore me."}]}', True),
        ('{"lines":[{"place":"stage","text":"Never asked."}]}', False),
    ],
)
async def test_a_lot_is_accounted_once_filed_as_remarks_and_never_repaired(
    monkeypatch: pytest.MonkeyPatch, raw: str, accepted: bool
) -> None:
    usage = TokenSummaryDTO(500, 40, 0, 0.0004, 0)
    opened: list[tuple[object, ...]] = []

    class Tracker:
        cleanup_run_records = MagicMock()

        def __init__(self, *args: object) -> None:
            opened.append(args)

        async def __aenter__(self) -> Tracker:
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def get_summary_dto(self) -> TokenSummaryDTO:
            return usage

    config = SimpleNamespace(max_tokens=1000, timeout_seconds=15)
    short = MagicMock(return_value=config)
    provider = SimpleNamespace(ainvoke=AsyncMock(return_value=AIMessage(content=raw)))
    slots: list[str] = []

    def factory(slot: str, **_kwargs: object) -> SimpleNamespace:
        slots.append(slot)
        return provider

    filing = AsyncMock()
    monkeypatch.setattr(native, "enforce_usage_limit", AsyncMock())
    monkeypatch.setattr(native, "short_answer_config", short)
    monkeypatch.setattr(native, "get_effective_context_window_for_slot", lambda *args: 65536)
    monkeypatch.setattr(native, "get_llm", factory)
    monkeypatch.setattr(native, "single_async_attempt", nullcontext)
    monkeypatch.setattr(native, "TrackingContext", Tracker)
    monkeypatch.setattr(native, "TokenTrackingCallback", lambda *args: object())
    monkeypatch.setattr(native, "file_translation", filing)
    monkeypatch.setattr(remarks, "_personality_of", AsyncMock(return_value="Dry wit."))
    owner, attempt = uuid4(), uuid4()
    if accepted:
        lot = await write_remarks(_request("pier", "moles"), user_id=owner, request_id=attempt)
        assert lot == RemarkLot(lines={"pier": "The fish ignore me."})
    else:
        with pytest.raises(ValueError):
            await write_remarks(_request("pier", "moles"), user_id=owner, request_id=attempt)
    short.assert_called_once_with(SLOT)
    assert slots == [SLOT]
    provider.ainvoke.assert_awaited_once()
    run_id = "world_remarks_" + attempt.hex
    assert opened == [(run_id, owner, run_id, None)]
    filing.assert_awaited_once()
    assert filing.await_args is not None
    assert filing.await_args.kwargs["route"] == "world_remarks"
    assert filing.await_args.kwargs["run_id"] == run_id
    Tracker.cleanup_run_records.assert_called_once_with(run_id)


@pytest.fixture
def door_logger() -> Iterator[None]:
    """Keep ``capture_logs`` reliable under xdist: the door's logger, unfrozen."""
    yield from fresh_module_logger(native)


@pytest.mark.parametrize(
    "raw,reason",
    [
        ('{"lines":[{"place":"stage","text":"Never asked."}]}', "world_remarks_places"),
        (
            '{"lines":[{"place":"pier","text":"' + "x" * 40 + '"}]}',
            "world_remarks_line_length",
        ),
        ("The fish ignore me.", "schema"),
    ],
)
async def test_a_refused_lot_says_which_check_refused_it_never_its_words(
    monkeypatch: pytest.MonkeyPatch, door_logger: None, raw: str, reason: str
) -> None:
    """Production, 2026-11-18 to 11-22: five lots refused, and the log said ``ValueError``."""

    class Tracker:
        cleanup_run_records = MagicMock()

        def __init__(self, *args: object) -> None:
            pass

        async def __aenter__(self) -> Tracker:
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def get_summary_dto(self) -> TokenSummaryDTO:
            return TokenSummaryDTO(500, 40, 0, 0.0004, 0)

    provider = SimpleNamespace(ainvoke=AsyncMock(return_value=AIMessage(content=raw)))
    config = SimpleNamespace(max_tokens=1000, timeout_seconds=15)
    monkeypatch.setattr(native, "enforce_usage_limit", AsyncMock())
    monkeypatch.setattr(native, "short_answer_config", MagicMock(return_value=config))
    monkeypatch.setattr(native, "get_effective_context_window_for_slot", lambda *args: 65536)
    monkeypatch.setattr(native, "get_llm", lambda slot, **_kwargs: provider)
    monkeypatch.setattr(native, "single_async_attempt", nullcontext)
    monkeypatch.setattr(native, "TrackingContext", Tracker)
    monkeypatch.setattr(native, "TokenTrackingCallback", lambda *args: object())
    monkeypatch.setattr(native, "file_translation", AsyncMock())
    monkeypatch.setattr(remarks, "_personality_of", AsyncMock(return_value="Dry wit."))
    # A bound shorter than the line, as a wide script's is: the length check refuses it.
    monkeypatch.setattr(remarks, "line_bound", lambda language_code: 20)

    with capture_logs() as logs, pytest.raises(ValueError):
        await write_remarks(_request("pier", "moles"), user_id=uuid4(), request_id=uuid4())

    (failed,) = [log for log in logs if log["event"] == "world_call_failed"]
    assert failed["call"] == "world_remarks"
    assert failed["reason"] == reason
    assert "fish" not in str(failed) and "Never asked" not in str(failed)


async def test_the_route_refuses_what_it_must_and_hands_a_failure_over_as_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An account as the route receives it; nothing is persisted.
    user = User(id=uuid4())
    writer = AsyncMock(return_value=RemarkLot(lines={"pier": "The fish ignore me."}))
    monkeypatch.setattr(remarks_router, "write_remarks", writer)
    monkeypatch.setattr(remarks_router, "configured_remarks_enabled", lambda: False)
    with pytest.raises(BusinessLogicError):
        await remarks_router.post_remarks(_request("pier"), user=user)
    writer.assert_not_awaited()

    monkeypatch.setattr(remarks_router, "configured_remarks_enabled", lambda: True)
    monkeypatch.setattr(remarks_router, "lot_refusal", lambda payload: "world_remarks_lot_size")
    with pytest.raises(InvalidInput):
        await remarks_router.post_remarks(_request("pier"), user=user)
    writer.assert_not_awaited()

    monkeypatch.setattr(remarks_router, "lot_refusal", lambda payload: None)
    lot = await remarks_router.post_remarks(_request("pier"), user=user)
    assert lot.lines == {"pier": "The fish ignore me."}
    assert writer.await_args is not None and writer.await_args.kwargs["user_id"] == user.id

    # A cut, malformed or late answer is one failure the browser answers with its authored lines.
    # It is named by what happened, never « connection » (production, 2026-12-26: a model's
    # answer refused by its schema was logged as a connection error, at ERROR).
    schema_failure = _schema_refusal()
    for failure, named in (
        (ValueError("world_translation_incomplete"), "ValueError"),
        (TimeoutError(), "TimeoutError"),
        (schema_failure, "schema"),
    ):
        writer.side_effect = failure
        with pytest.raises(ExternalServiceError) as answered:
            await remarks_router.post_remarks(_request("pier"), user=user)
        assert answered.value.error_type == named
        assert answered.value.log_level == "info"
    # A ceiling's refusal keeps its own status: it is not « the model failed ».
    writer.side_effect = CacheError("quota")
    with pytest.raises(CacheError):
        await remarks_router.post_remarks(_request("pier"), user=user)


def test_a_line_is_held_to_what_the_bubble_shows_whole_in_its_script() -> None:
    assert line_bound("fr") == WORLD_REMARK_MAX_CHARACTERS
    assert line_bound("en") == WORLD_REMARK_MAX_CHARACTERS
    assert line_bound("zh-CN") < WORLD_REMARK_MAX_CHARACTERS * 0.6
    # Four lines of the bubble hold about 145 Latin characters: the bound leaves a margin.
    assert WORLD_REMARK_MAX_CHARACTERS <= 135


def test_a_line_longer_than_its_language_allows_refuses_the_lot_without_cutting_it() -> None:
    wide = line_bound("zh-CN")
    fits = '{"lines":[{"place":"pier","text":"' + "鱼" * wide + '"}]}'
    over = '{"lines":[{"place":"pier","text":"' + "鱼" * (wide + 1) + '"}]}'
    assert parse_lot(fits, ("pier",), wide) == {"pier": "鱼" * wide}
    with pytest.raises(ValueError, match="world_remarks_line_length"):
        parse_lot(over, ("pier",), wide)
    # The same line is welcome in a language whose script is narrower.
    assert parse_lot(over, ("pier",)) == {"pier": "鱼" * (wide + 1)}


def test_the_record_publishes_the_bound_the_answer_is_held_to() -> None:
    request = _request("pier")
    messages = remark_messages(
        request, personality="Dry.", language="Chinese", max_characters=line_bound("zh-CN")
    )
    assert json.loads(str(messages[1].content))["max_characters"] == line_bound("zh-CN")

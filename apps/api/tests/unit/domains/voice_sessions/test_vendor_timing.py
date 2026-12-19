"""Each request to a voice vendor's agents API is timed, by its route (latency lot, 2026-12-16)."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from structlog.testing import capture_logs

from src.domains.voice_sessions import vendor_timing
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient

pytestmark = pytest.mark.unit


def test_a_request_is_logged_by_its_route_never_its_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter([10.0, 10.3125])
    monkeypatch.setattr(vendor_timing.time, "monotonic", lambda: next(ticks))
    started = vendor_timing.time.monotonic()
    with capture_logs() as logs:
        vendor_timing.log_vendor_request(
            "fishaudio", "GET", "/agents/3f9a1c2b7d8e4f60a1b2c3d4e5f60718/live", 200, started
        )
    [line] = logs
    assert line["event"] == "voice_vendor_request_timed"
    assert line["vendor"] == "fishaudio"
    assert line["operation"] == "GET /agents/{hex_id}/live"
    assert (line["status_code"], line["duration_ms"]) == (200, 312)


async def test_the_fish_audio_client_times_every_request() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "a1"})

    client = FishAudioAgentsClient("k", transport=httpx.MockTransport(answer))
    with capture_logs() as logs:
        await client.get_agent("3f9a1c2b7d8e4f60a1b2c3d4e5f60718")
    timed = [entry for entry in logs if entry["event"] == "voice_vendor_request_timed"]
    assert len(timed) == 1
    assert timed[0]["vendor"] == "fishaudio" and timed[0]["status_code"] == 200
    assert "3f9a1c2b7d8e4f60a1b2c3d4e5f60718" not in str(timed[0])


async def test_a_request_lost_in_transit_is_timed_without_a_status() -> None:
    def cut(request: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("cut", request=request)

    client = FishAudioAgentsClient("k", transport=httpx.MockTransport(cut))
    with capture_logs() as logs, pytest.raises(httpx.RemoteProtocolError):
        await client.get_agent("a1")
    timed = [entry for entry in logs if entry["event"] == "voice_vendor_request_timed"]
    assert len(timed) == 1 and timed[0]["status_code"] is None


# -- a slow read is sent twice (2026-12-17) ------------------------------------------

HEDGE = 0.05
REQUEST = httpx.Request("GET", "https://vendor.test/tools/1")


@pytest.fixture(autouse=True)
def _short_hedge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vendor_timing, "VOICE_VENDOR_READ_HEDGE_AFTER_SECONDS", HEDGE)


class _Vendor:
    """Answers each sending after its own delay, or fails it; counts and sees cancels."""

    def __init__(self, *outcomes: tuple[float, int | type[Exception]]) -> None:
        self.outcomes = list(outcomes)
        self.sent = 0
        self.cancelled = 0

    async def send(self) -> httpx.Response:
        delay, outcome = self.outcomes[self.sent]
        self.sent += 1
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        if isinstance(outcome, int):
            return httpx.Response(outcome, request=REQUEST)
        raise outcome("lost", request=REQUEST)  # type: ignore[call-arg]


async def _send(vendor: _Vendor, method: str = "GET") -> httpx.Response:
    return await vendor_timing.send_to_vendor("fishaudio", method, "/tools/1", vendor.send)


async def test_a_read_answered_in_time_is_sent_once() -> None:
    vendor = _Vendor((0, 200))
    with capture_logs() as logs:
        assert (await _send(vendor)).status_code == 200
    assert vendor.sent == 1
    assert not [entry for entry in logs if entry["event"] == "voice_vendor_read_hedged"]


async def test_a_slow_read_is_sent_again_and_the_first_answer_wins() -> None:
    vendor = _Vendor((30, 200), (0, 201))
    with capture_logs() as logs:
        answer = await asyncio.wait_for(_send(vendor), timeout=5)
    assert (answer.status_code, vendor.sent, vendor.cancelled) == (201, 2, 1)
    [hedged] = [entry for entry in logs if entry["event"] == "voice_vendor_read_hedged"]
    assert (hedged["winner"], hedged["operation"]) == ("hedge", "GET /tools/{id}")
    # Each sending is timed: the one that answered, and the one cut short.
    timed = [entry for entry in logs if entry["event"] == "voice_vendor_request_timed"]
    assert sorted((str(entry["status_code"]), entry["cancelled"]) for entry in timed) == [
        ("201", False),
        ("None", True),
    ]


async def test_the_original_answering_first_after_the_hedge_still_wins() -> None:
    vendor = _Vendor((2 * HEDGE, 200), (30, 201))
    with capture_logs() as logs:
        answer = await asyncio.wait_for(_send(vendor), timeout=5)
    assert (answer.status_code, vendor.cancelled) == (200, 1)
    [hedged] = [entry for entry in logs if entry["event"] == "voice_vendor_read_hedged"]
    assert hedged["winner"] == "original"


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
async def test_a_write_is_sent_once_however_long_it_waits(method: str) -> None:
    vendor = _Vendor((4 * HEDGE, 200), (0, 201))
    assert (await _send(vendor, method)).status_code == 200
    assert vendor.sent == 1


async def test_a_read_that_fails_before_the_delay_is_said_and_not_resent() -> None:
    vendor = _Vendor((0, httpx.ConnectError), (0, 200))
    with pytest.raises(httpx.ConnectError):
        await _send(vendor)
    assert vendor.sent == 1


async def test_a_refusal_is_an_answer() -> None:
    vendor = _Vendor((30, 200), (0, 503))
    assert (await asyncio.wait_for(_send(vendor), timeout=5)).status_code == 503


async def test_an_original_lost_after_the_hedge_leaves_the_answer_to_the_other() -> None:
    vendor = _Vendor((2 * HEDGE, httpx.ReadTimeout), (4 * HEDGE, 200))
    assert (await asyncio.wait_for(_send(vendor), timeout=5)).status_code == 200


async def test_when_neither_answers_the_originals_failure_is_raised() -> None:
    vendor = _Vendor((2 * HEDGE, httpx.ReadTimeout), (0, httpx.ConnectError))
    with pytest.raises(httpx.ReadTimeout):
        await asyncio.wait_for(_send(vendor), timeout=5)


async def test_a_cancelled_caller_leaves_no_sending_behind() -> None:
    vendor = _Vendor((30, 200), (30, 200))
    task = asyncio.create_task(_send(vendor))
    while vendor.sent < 2:
        await asyncio.sleep(HEDGE / 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert vendor.cancelled == 2


async def test_the_fish_audio_client_sends_a_slow_read_twice() -> None:
    answered: list[int] = []

    async def vendor(request: httpx.Request) -> httpx.Response:
        answered.append(len(answered))
        if len(answered) == 1:
            await asyncio.sleep(30)
        return httpx.Response(200, json={"agent_id": "a1"})

    client = FishAudioAgentsClient("k", transport=httpx.MockTransport(vendor))
    agent = await asyncio.wait_for(client.get_agent("a1"), timeout=5)
    assert agent["agent_id"] == "a1" and len(answered) == 2

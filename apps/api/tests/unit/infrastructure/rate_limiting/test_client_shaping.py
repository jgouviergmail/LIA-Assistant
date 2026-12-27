"""The burst shaper of the API-key clients: the provider's window, learned when it says it.

Production, 2026-12-26: a person's Brave key on a one-per-second plan drew eight 429s,
two in the same second, because the clients counted their « per second » setting over
sixty seconds (1 200 calls admitted at once for 20/s). Brave states its windows on every
answer (``X-RateLimit-Policy: 1;w=1, 15000;w=2592000``).
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from src.core.constants import CLIENT_LEARNED_WINDOW_TTL_SECONDS
from src.infrastructure.rate_limiting import client_shaping
from src.infrastructure.rate_limiting.client_shaping import (
    CallWindow,
    learned_window,
    pace,
    policy_window,
    remember_window,
    window_from_policy,
)

pytestmark = pytest.mark.unit


class TestTheWindowOfASetting:
    @pytest.mark.parametrize(
        ("rate", "window"),
        [
            (20.0, CallWindow(20, 1)),
            (2.0, CallWindow(2, 1)),
            (1.0, CallWindow(1, 1)),
            (2.7, CallWindow(2, 1)),
            (0.9, CallWindow(1, 2)),
            (0.5, CallWindow(1, 2)),
            (0.3, CallWindow(1, 4)),
        ],
    )
    def test_a_rate_per_second_is_counted_over_seconds_never_over_a_minute(
        self, rate: float, window: CallWindow
    ) -> None:
        assert CallWindow.per_second(rate) == window

    def test_the_tighter_of_two_windows_is_the_one_with_the_lower_rate(self) -> None:
        setting = CallWindow(20, 1)

        assert setting.tighter(CallWindow(1, 1)) == CallWindow(1, 1)
        assert setting.tighter(CallWindow(100, 1)) == setting
        assert setting.tighter(None) == setting

    @pytest.mark.parametrize("raw", [None, "", "x/1", "0/1", "1/0", "1"])
    def test_a_remembered_window_that_cannot_be_read_is_none(self, raw: str | None) -> None:
        assert CallWindow.decoded(raw) is None

    def test_a_window_survives_its_own_encoding(self) -> None:
        window = CallWindow(3, 2)

        assert CallWindow.decoded(window.encoded()) == window
        assert CallWindow.decoded(window.encoded().encode()) == window


class TestWhatAProviderStates:
    @pytest.mark.parametrize(
        ("header", "window"),
        [
            ("1;w=1, 15000;w=2592000", CallWindow(1, 1)),
            ("15000;w=2592000, 20;w=1", CallWindow(20, 1)),
            ("100;w=60", CallWindow(100, 60)),
            ('"default";q=10;w=1', CallWindow(10, 1)),
            (" 5 ; w = 1 ", CallWindow(5, 1)),
        ],
    )
    def test_the_shortest_window_stated_is_the_one_that_paces(
        self, header: str, window: CallWindow
    ) -> None:
        assert window_from_policy(header) == window

    @pytest.mark.parametrize("header", [None, "", "abc", "10", "0;w=1", "10;w=0", "q=10"])
    def test_a_header_nobody_can_read_changes_nothing(self, header: str | None) -> None:
        assert window_from_policy(header) is None

    def test_both_spellings_of_the_header_are_read_whatever_their_case(self) -> None:
        brave = httpx.Headers({"X-RateLimit-Policy": "1;w=1, 15000;w=2592000"})
        ietf = httpx.Headers({"RateLimit-Policy": "10;w=1"})

        assert policy_window(brave) == CallWindow(1, 1)
        assert policy_window(ietf) == CallWindow(10, 1)
        assert policy_window(httpx.Headers({})) is None


class _Redis:
    def __init__(self) -> None:
        self.values: dict[str, tuple[str, int | None]] = {}

    async def get(self, key: str) -> str | None:
        value = self.values.get(key)
        return value[0] if value else None

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.values[key] = (value, ex)


class _Limiter:
    """A sliding window that refuses the first ``refusals`` probes, each for ``wait`` s."""

    def __init__(self, *, refusals: int = 0, wait: float = 0.01) -> None:
        self.redis = _Redis()
        self.refusals = refusals
        self.wait = wait
        self.probes: list[tuple[str, int, int]] = []

    async def acquire_slot(self, key: str, max_calls: int, window_seconds: int) -> float | None:
        self.probes.append((key, max_calls, window_seconds))
        if len(self.probes) <= self.refusals:
            return self.wait
        return None


@pytest.fixture
def limiter(monkeypatch: pytest.MonkeyPatch) -> _Limiter:
    shared = _Limiter()

    async def get_rate_limiter() -> Any:
        return shared

    monkeypatch.setattr(client_shaping, "get_rate_limiter", get_rate_limiter)
    return shared


class TestPacing:
    async def test_a_free_slot_is_taken_at_once(self, limiter: _Limiter) -> None:
        assert await pace("apikey:user:u:brave_search", CallWindow(1, 1), budget_seconds=1) is True
        assert limiter.probes == [("apikey:user:u:brave_search", 1, 1)]

    async def test_a_busy_window_is_waited_out_until_its_slot_frees(
        self, limiter: _Limiter
    ) -> None:
        limiter.refusals = 2

        assert await pace("k", CallWindow(1, 1), budget_seconds=1) is True
        assert len(limiter.probes) == 3

    async def test_a_spent_budget_lets_the_call_go_on_it_never_gates(
        self, limiter: _Limiter
    ) -> None:
        limiter.refusals = 10_000
        limiter.wait = 0.02

        assert await pace("k", CallWindow(1, 1), budget_seconds=0.05) is False

    async def test_what_a_provider_said_is_remembered_for_the_key_and_lapses(
        self, limiter: _Limiter
    ) -> None:
        await remember_window("apikey:user:u:brave_search", CallWindow(1, 1))

        assert await learned_window("apikey:user:u:brave_search") == CallWindow(1, 1)
        assert limiter.redis.values["apikey:user:u:brave_search:policy"][1] == (
            CLIENT_LEARNED_WINDOW_TTL_SECONDS
        )
        assert await learned_window("apikey:user:other:brave_search") is None

    async def test_a_window_that_cannot_be_remembered_is_no_harm(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def unavailable() -> Any:
            raise ConnectionError("redis down")

        monkeypatch.setattr(client_shaping, "get_rate_limiter", unavailable)

        await remember_window("k", CallWindow(1, 1))  # must not raise

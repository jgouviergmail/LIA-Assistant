"""Every door of a live opening is timed, phase by phase (latency lot 0, 2026-12-16).

The start, the wake and the reconnection each report their phases once: an
opening that reached the person is observed in ``live_opening_phase_seconds``,
a refused one is logged and never observed.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from prometheus_client import REGISTRY

from src.core.constants import LIVE_OPENING_STAGE_MAX_MS
from src.domains.live.errors import LiveRefusedError
from src.domains.live.schemas import LiveEndRequest, LiveOfferRequest, LiveOpeningTimings
from tests.unit.domains.live.test_service import (
    CLOSING,
    USER,
    _connector,
    _fake_provider,
    _offer_provider,
    _openai_connector,
    _record,
    _service,
)
from tests.unit.domains.live.test_standby import Harness
from tests.unit.domains.live.test_standby import _provider as _standby_provider
from tests.unit.domains.live.test_standby import _record as _standby_record

pytestmark = pytest.mark.unit


@contextmanager
def _closing_patches() -> Iterator[None]:
    """The closing's readers and writers, answered empty: only the opening stages matter here."""
    with ExitStack() as stack:
        for name, value in (
            ("session_run_ids", []),
            ("session_voice_rows", []),
            ("count_voice_turns", 0),
            ("aggregate_usage", None),
            ("record_decision", None),
            ("schedule_voice_learning", None),
        ):
            stack.enter_context(patch(f"{CLOSING}.{name}", AsyncMock(return_value=value)))
        yield


def _observed(path: str, phase: str, *, mode: str = "delegated") -> float:
    labels = {"provider": "gemini", "mode": mode, "path": path, "phase": phase}
    return REGISTRY.get_sample_value("live_opening_phase_seconds_count", labels) or 0.0


START_PHASES = ("admit", "retire", "reserve", "credential", "render", "claim", "mint", "finish")


async def test_a_start_observes_each_of_its_phases_once() -> None:
    service, _, _ = _service(_connector())
    phases = (*START_PHASES, "total", "agent_sync")
    before = {p: _observed("start", p) for p in phases}
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": _fake_provider()}):
        await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    for phase in (*START_PHASES, "total"):
        assert _observed("start", phase) - before[phase] == 1, phase
    # A provider that prepares no agent has no agent phase (a difference: the
    # registry is the worker's, shared with every test it ran before).
    assert _observed("start", "agent_sync") == before["agent_sync"]


async def test_a_refused_start_is_never_observed() -> None:
    service, _, _ = _service(_connector(), allowed=False)
    before = _observed("start", "total")
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": _fake_provider()}):
        with pytest.raises(LiveRefusedError):
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert _observed("start", "total") == before


async def test_a_reconnection_observes_its_phases() -> None:
    service, _, _ = _service(_connector(), record=_record(USER.id))
    before = {p: _observed("reconnect", p) for p in ("credential", "mint", "total")}
    with patch(
        "src.domains.live.providers.PROVIDERS", {"gemini_live": _fake_provider("auth_tokens/fresh")}
    ):
        await service.renew_credential(USER, "s" * 32, language="fr")
    for phase in ("credential", "mint", "total"):
        assert _observed("reconnect", phase) - before[phase] == 1, phase


async def test_an_offer_exchange_observes_its_phases() -> None:
    record = replace(
        _record(USER.id),
        provider="openai",
        model="gpt-live-1",
        nonce="nonce-" + "n" * 40,
        nonce_until=datetime.now(UTC) + timedelta(seconds=30),
    )
    service, _, _ = _service(_openai_connector(), record=record)
    payload = LiveOfferRequest(credential="nonce-" + "n" * 40, sdp="v=0 " + "o" * 20)
    labels = {"provider": "openai", "mode": record.mode, "path": "offer"}

    def observed(phase: str) -> float:
        sample = REGISTRY.get_sample_value(
            "live_opening_phase_seconds_count", {**labels, "phase": phase}
        )
        return sample or 0.0

    before = {p: observed(p) for p in ("credential", "offer_exchange", "total")}
    with patch("src.domains.live.providers.PROVIDERS", {"gpt_live": _offer_provider()}):
        await service.exchange_offer(USER, record.session_id, payload, language="fr")
    for phase in ("credential", "offer_exchange", "total"):
        assert observed(phase) - before[phase] == 1, phase


async def test_the_browser_s_opening_stages_are_observed_when_the_session_ends() -> None:
    record = _record(USER.id)
    service, _, _ = _service(_connector(), record=record)

    def stage(name: str) -> float:
        labels = {"provider": record.provider, "mode": record.mode, "stage": name}
        return REGISTRY.get_sample_value("live_client_opening_seconds_count", labels) or 0.0

    def stage_sum(name: str) -> float:
        labels = {"provider": record.provider, "mode": record.mode, "stage": name}
        return REGISTRY.get_sample_value("live_client_opening_seconds_sum", labels) or 0.0

    before = {s: (stage(s), stage_sum(s)) for s in ("minted", "media", "connected")}
    payload = LiveEndRequest(
        outcome="ended",
        opening=LiveOpeningTimings(minted_ms=2400, media_ms=2600, connected_ms=5100),
    )
    with _closing_patches():
        await service.end(USER, "s" * 32, payload, language="fr")
    for name, seconds in (("minted", 2.4), ("media", 2.6), ("connected", 5.1)):
        assert stage(name) - before[name][0] == 1, name
        assert stage_sum(name) - before[name][1] == pytest.approx(seconds), name


async def test_a_stage_the_browser_never_reached_is_not_observed() -> None:
    record = _record(USER.id)
    service, _, _ = _service(_connector(), record=record)
    labels = {"provider": record.provider, "mode": record.mode, "stage": "connected"}
    before = REGISTRY.get_sample_value("live_client_opening_seconds_count", labels) or 0.0
    payload = LiveEndRequest(outcome="error", opening=LiveOpeningTimings(minted_ms=900))
    with _closing_patches():
        await service.end(USER, "s" * 32, payload, language="fr")
    after = REGISTRY.get_sample_value("live_client_opening_seconds_count", labels) or 0.0
    assert after == before


def test_a_stage_off_its_bounds_is_dropped_never_refusing_the_end() -> None:
    # A diagnostic is secondary: a stuck tab's figure must never cost the closing
    # of the books (a refused end would leave the session to its expiry).
    timings = LiveOpeningTimings.model_validate(
        {"minted_ms": -1, "media_ms": "soon", "connected_ms": LIVE_OPENING_STAGE_MAX_MS + 1}
    )
    assert timings.model_dump() == {"minted_ms": None, "media_ms": None, "connected_ms": None}
    end = LiveEndRequest.model_validate(
        {"outcome": "ended", "opening": {"minted_ms": 800, "connected_ms": 10**9}}
    )
    assert end.opening is not None
    assert (end.opening.minted_ms, end.opening.connected_ms) == (800, None)


async def test_a_wake_observes_its_phases() -> None:
    harness = Harness(_standby_record())
    await harness.claim()
    await harness.standby()
    before = {p: _observed("wake", p) for p in ("render", "credential", "mint", "claim", "total")}
    await harness.wake(_standby_provider())
    for phase in ("render", "credential", "mint", "claim", "total"):
        assert _observed("wake", phase) - before[phase] == 1, phase

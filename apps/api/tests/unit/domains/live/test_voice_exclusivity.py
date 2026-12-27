"""One voice session at a time (owner rule 2026-12-16): Live's own doors.

Nothing starts while a Live session is awake or a phone call is in flight; a
session asleep holds no connection and is closed by the next start. A phone
call that begins between the early check and the claim is caught after the
claim, before any credential exists.

A device's key takes the slot (owner rule 2026-12-22): its start closes the
session the account holds, awake or asleep, wherever it runs. A phone call in
flight still refuses it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.domains.live.errors import LiveRefusedError
from src.domains.live.schemas import LiveEndRequest, LiveSessionStartResponse
from tests.unit.domains.live.test_opening_timing import _closing_patches
from tests.unit.domains.live.test_service import (
    MODULE,
    USER,
    _connector,
    _fake_provider,
    _now,
    _record,
    _service,
)
from tests.unit.domains.live.test_standby import USER as STANDBY_USER
from tests.unit.domains.live.test_standby import Harness
from tests.unit.domains.live.test_standby import _provider as _standby_provider
from tests.unit.domains.live.test_standby import _record as _standby_record

pytestmark = pytest.mark.unit


def _owning(service: object) -> Callable[[UUID], AbstractAsyncContextManager[object]]:
    """The closing's own session, replaced by the test's service and account."""

    @asynccontextmanager
    async def owned(_user_id: UUID) -> AsyncIterator[object]:
        yield (service, USER)

    return owned


START = "src.domains.live.session_start"
END = "src.domains.live.session_end"


async def test_an_awake_session_refuses_a_new_start_and_is_left_untouched() -> None:
    previous = _record(USER.id)
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    provider = _fake_provider()
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}):
        with pytest.raises(LiveRefusedError) as raised:
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert raised.value.code == "session_in_progress"
    service._supersede.assert_not_awaited()
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


def _device_provider() -> MagicMock:
    """A provider that names the wire a device's firmware declares."""
    provider = _fake_provider()
    provider.wires = {"websocket": "gemini-live"}
    return provider


async def _device_start(service: object) -> LiveSessionStartResponse:
    """A start that names the Audio Direct key opening it, as the Live door's does."""
    return await service.start(  # type: ignore[attr-defined]
        USER,
        language="fr",
        timezone="Europe/Paris",
        display_name="Alex",
        device_wires=("gemini-live",),
        external_grant_id=uuid4(),
    )


async def test_a_device_s_start_closes_an_awake_session_wherever_it_runs() -> None:
    # Owner rule 2026-12-22: a device has no page to offer « end this session » on, and a
    # session it lost track of (an opening whose answer never reached it) held it out until
    # the person reached LIA.
    previous = _record(USER.id)
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    store.claim_answers[:] = [True]
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": _device_provider()}):
        response = await _device_start(service)
    service._supersede.assert_awaited_once()
    assert service._supersede.call_args.args[1].session_id == previous.session_id
    assert response.session_id != previous.session_id
    assert store.claim.call_args.args[0].external_grant_id is not None


async def test_a_device_s_start_that_cannot_close_the_awake_session_is_refused() -> None:
    previous = _record(USER.id)
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    service._supersede = AsyncMock(return_value=False)  # type: ignore[method-assign]
    provider = _device_provider()
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}):
        with pytest.raises(LiveRefusedError) as raised:
            await _device_start(service)
    assert raised.value.code == "session_in_progress"
    service._supersede.assert_awaited_once()
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


async def test_a_start_while_the_last_session_closes_its_books_is_told_so() -> None:
    # A direct session's words leave as a chat turn after its end, and the slot is held
    # until that turn has joined: there is no session left to end. « In progress » offered
    # the page an end that answered « not found ».
    previous = _record(USER.id)
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    provider = _fake_provider()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{START}.live_session_closing", AsyncMock(return_value=True)),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert raised.value.code == "session_closing"
    assert raised.value.status_code == 409
    service._supersede.assert_not_awaited()
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


async def test_a_device_s_start_while_the_last_session_closes_ends_nothing_and_is_told_so() -> None:
    # Measured in production 2026-12-22: five starts of a device refused « in progress »
    # between 6 and 23 s after its own session had ended, while that session's words were
    # being relayed. The device took « already in a conversation » for the answer.
    previous = _record(USER.id)
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    provider = _device_provider()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{START}.live_session_closing", AsyncMock(return_value=True)),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await _device_start(service)
    assert raised.value.code == "session_closing"
    service._supersede.assert_not_awaited()
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


async def test_a_device_s_start_still_stands_aside_for_a_phone_call() -> None:
    # A call LIA placed is no listening session: a knock on the device does not hang it up.
    service, store, _ = _service(_connector())
    provider = _device_provider()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{START}.phone_call_in_progress", AsyncMock(return_value=True)),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await _device_start(service)
    assert raised.value.code == "phone_call_in_progress"
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


async def test_a_sleeping_session_is_closed_by_the_new_start() -> None:
    previous = replace(_record(USER.id), standby_since=_now())
    service, store, _ = _service(_connector(), claimed=False, record=previous)
    store.claim_answers[:] = [True]
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    with patch("src.domains.live.providers.PROVIDERS", {"gemini_live": _fake_provider()}):
        response = await service.start(
            USER, language="fr", timezone="Europe/Paris", display_name="Alex"
        )
    service._supersede.assert_awaited_once()
    assert response.session_id != previous.session_id


async def test_a_phone_call_in_flight_refuses_the_start_before_any_vendor_work() -> None:
    service, store, _ = _service(_connector())
    provider = _fake_provider()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{START}.phone_call_in_progress", AsyncMock(return_value=True)),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert raised.value.code == "phone_call_in_progress"
    assert raised.value.status_code == 409
    store.claim.assert_not_awaited()
    provider.mint.assert_not_awaited()


async def test_a_call_that_began_meanwhile_is_caught_after_the_claim_before_the_credential() -> (
    None
):
    # Claim, then check: whichever of the two doors claims second sees the first.
    service, store, _ = _service(_connector())
    provider = _fake_provider()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{START}.phone_call_in_progress", AsyncMock(side_effect=[False, True])),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert raised.value.code == "phone_call_in_progress"
    store.claim.assert_awaited_once()
    claimed = store.claim.call_args.args[0]
    store.release.assert_awaited_once_with(USER.id, claimed.token)
    provider.mint.assert_not_awaited()


async def test_a_wake_is_refused_while_a_phone_call_is_in_flight() -> None:
    harness = Harness(_standby_record())
    await harness.claim()
    await harness.standby()
    provider = _standby_provider()
    with patch("src.domains.live.standby.phone_call_in_progress", AsyncMock(return_value=True)):
        with pytest.raises(LiveRefusedError) as raised:
            await harness.wake(provider)
    assert raised.value.code == "phone_call_in_progress"
    provider.mint.assert_not_called()
    asleep = await harness.store.get(STANDBY_USER.id)
    assert asleep is not None and asleep.in_standby


async def test_a_rehearsal_claimed_while_a_call_began_is_released_and_refused() -> None:
    from src.domains.training import live_runtime

    record = _record(USER.id)
    store = AsyncMock()
    store.claim = AsyncMock(return_value=True)
    with patch.object(live_runtime, "phone_call_in_progress", AsyncMock(return_value=True)):
        with pytest.raises(LiveRefusedError) as raised:
            await live_runtime._claim_voice_slot(store, record, now=_now(), language="fr")
    assert raised.value.code == "phone_call_in_progress"
    store.release.assert_awaited_once_with(USER.id, record.token)


async def test_a_rehearsal_keeps_its_claim_when_no_call_is_in_flight() -> None:
    from src.domains.training import live_runtime

    record = _record(USER.id)
    store = AsyncMock()
    store.claim = AsyncMock(return_value=True)
    with patch.object(live_runtime, "phone_call_in_progress", AsyncMock(return_value=False)):
        await live_runtime._claim_voice_slot(store, record, now=_now(), language="fr")
    store.release.assert_not_awaited()


async def test_a_call_closes_a_sleeping_session_as_a_new_start_does() -> None:
    from src.domains.live import sleep_closing

    sleeping = replace(_record(USER.id), standby_since=_now())
    service, _, _ = _service(_connector(), record=sleeping)
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    with patch.object(sleep_closing, "_owned_service", _owning(service)):
        await sleep_closing.close_sleeping_session(USER.id)
    service._supersede.assert_awaited_once()
    assert service._supersede.call_args.args[1].session_id == sleeping.session_id


@pytest.mark.parametrize("asleep", [False, None])
async def test_a_call_leaves_an_awake_session_or_none_untouched(asleep: bool | None) -> None:
    from src.domains.live import sleep_closing

    record = None if asleep is None else _record(USER.id)
    service, _, _ = _service(_connector(), record=record)
    service._supersede = AsyncMock(return_value=True)  # type: ignore[method-assign]
    with patch.object(sleep_closing, "_owned_service", _owning(service)):
        await sleep_closing.close_sleeping_session(USER.id)
    service._supersede.assert_not_awaited()


async def test_a_closing_that_fails_never_reaches_the_call() -> None:
    from src.domains.live import sleep_closing

    sleeping = replace(_record(USER.id), standby_since=_now())
    service, _, _ = _service(_connector(), record=sleeping)
    service._supersede = AsyncMock(side_effect=ConnectionError("redis down"))  # type: ignore[method-assign]
    with patch.object(sleep_closing, "_owned_service", _owning(service)):
        await sleep_closing.close_sleeping_session(USER.id)  # logged, never raised


async def test_an_agent_preparation_lost_in_transit_releases_the_opening_never_quarantines() -> (
    None
):
    # Measured in dev 2026-12-16: a transport failure while the agent was prepared
    # quarantined the opening, and the account's Live stayed blocked until a restart.
    # The preparation is idempotent (the next one re-reads and repairs) and precedes
    # any credential: nothing billable can exist, so the opening is simply released.
    import httpx

    service, store, _ = _service(_connector())
    provider = _fake_provider()

    async def _lost_write(api_key: str, metadata: dict, inputs: object) -> dict:
        # A write whose answer was lost: an outcome genuinely unknown.
        raise httpx.RemoteProtocolError(
            "cut", request=httpx.Request("POST", "https://vendor.example/v1/agents/a1/publish")
        )

    # A real `sync_agent` makes the fake agent-bound (the runtime protocol reads the instance).
    provider.sync_agent = _lost_write
    quarantine = AsyncMock()
    with (
        patch("src.domains.live.providers.PROVIDERS", {"gemini_live": provider}),
        patch(f"{MODULE}.quarantine_uncertain", quarantine),
    ):
        with pytest.raises(LiveRefusedError) as raised:
            await service.start(USER, language="fr", timezone="Europe/Paris", display_name="Alex")
    assert raised.value.code == "provider_refused"
    quarantine.assert_not_awaited()
    store.claim.assert_not_awaited()


@pytest.mark.parametrize(
    ("record", "closing", "code"),
    [
        (None, False, "opening_unsettled"),
        ("awake", False, "session_in_progress"),
        # The session a device's start has just closed keeps the slot while its words are
        # relayed: the start that closed it is told to come back, whatever the cache holds.
        ("awake", True, "session_closing"),
        (None, True, "session_closing"),
    ],
)
async def test_an_occupied_reservation_says_what_holds_it(
    record: str | None, closing: bool, code: str
) -> None:
    # A reservation retained after a credential lost in transit holds the account
    # with NO session to end: the refusal says so, never « a session is under way ».
    from src.domains.live import binding

    held = _record(USER.id) if record else None
    service, _, _ = _service(_connector(), record=held)
    with (
        patch.object(
            binding.ConversationReservationRepository,
            "is_closing",
            AsyncMock(return_value=closing),
        ),
        pytest.raises(LiveRefusedError) as raised,
    ):
        await binding.refuse_occupied(service, USER, language="fr")
    assert raised.value.code == code


async def test_the_person_ends_the_session_the_account_holds_without_knowing_its_id() -> None:
    # « End this session »: the refused page does not know the id of the session
    # another tab or device holds.
    record = _record(USER.id)
    service, _, archive = _service(_connector(), record=record)
    published = AsyncMock(return_value=True)
    with _closing_patches(), patch(f"{END}.publish_to_user", published):
        response = await service.end_current(USER, language="fr")
    assert archive.call_args.kwargs["metadata"]["live_summary"]["outcome"] == "ended"
    assert response.duration_seconds >= 0


async def test_ending_when_the_account_holds_no_session_is_not_found() -> None:
    service, _, _ = _service(_connector(), record=None)
    with pytest.raises(LiveRefusedError) as raised:
        await service.end_current(USER, language="fr")
    assert raised.value.code == "session_not_found"


async def test_every_end_tells_the_person_s_open_pages_which_session_ended() -> None:
    # The page holding the provider connection cuts it at once, whoever ended it.
    record = _record(USER.id)
    service, _, _ = _service(_connector(), record=record)
    published = AsyncMock(return_value=True)
    with _closing_patches(), patch(f"{END}.publish_to_user", published):
        await service.end(USER, record.session_id, LiveEndRequest(outcome="ended"), language="fr")
    published.assert_awaited_once_with(
        USER.id, {"type": "live_session_ended", "session_id": record.session_id}
    )


async def test_a_channel_that_cannot_publish_never_costs_the_closing() -> None:
    record = _record(USER.id)
    service, store, _ = _service(_connector(), record=record)
    failing = AsyncMock(side_effect=ConnectionError("redis down"))
    with _closing_patches(), patch(f"{END}.publish_to_user", failing):
        response = await service.end(
            USER, record.session_id, LiveEndRequest(outcome="ended"), language="fr"
        )
    assert response.duration_seconds >= 0
    store.unregister_active.assert_awaited_once_with(record.session_id)

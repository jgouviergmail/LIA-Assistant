"""The Live door over HTTP: what a device opens, what it may drive, and how every refusal reads.

The Live service is replaced at its boundary: what this file proves is the door's own contract
(spec 2026-12-15 § 5.2-5.6), never the service's, which its own suites prove.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from src.core.config import settings
from src.core.constants import LIVE_DEVICE_WIRES_MAX
from src.core.conversation_selection import ConversationSelection
from src.core.dependencies import get_db
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.core.i18n_external_access import external_access_sentence
from src.core.i18n_live import get_live_phrases
from src.domains.agents.expressivity.activity import Activity
from src.domains.external_access import errors, live_door, live_router
from src.domains.external_access.authentication import refuse_key
from src.domains.external_access.principal import AudioDirectPrincipal
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.live import errors as live_errors
from src.domains.live.direct_mandate import browser_lines
from src.domains.live.schemas import (
    LiveCredentialResponse,
    LiveEndRequest,
    LiveExtendResponse,
    LiveRates,
    LiveToolCallResponse,
    LiveTurnRequest,
    LiveVendorBill,
)
from tests._routes import served_routes

pytestmark = pytest.mark.unit

GRANT = uuid.uuid4()
PRINCIPAL = AudioDirectPrincipal(
    user_id=uuid.uuid4(), grant_id=GRANT, language="fr", timezone="Pacific/Auckland"
)
USER = SimpleNamespace(
    id=PRINCIPAL.user_id,
    is_active=True,
    deleted_at=None,
    full_name="Alex",
    email="alex@example.test",
)
SESSION = "a" * 32
_BASE = "/assistant/live/sessions"
_HEADERS = {"Authorization": "Bearer lak_device"}


def _started(now: datetime) -> SimpleNamespace:
    return SimpleNamespace(
        connection="token",
        audio_transport="webrtc",
        credential="vendor-token",
        connect_deadline_at=now + timedelta(seconds=300),
        setup={"room": "r"},
        session_id=SESSION,
        provider="fishaudio",
        model="an-agent-id",
        expires_at=now + timedelta(minutes=10),
        session_max_minutes=10,
        turn_text_max_chars=2000,
        rates=None,
        session_budget_eur=None,
    )


class _App:
    def __init__(self) -> None:
        self.db = SimpleNamespace(get=AsyncMock(return_value=USER))
        self.service = MagicMock()
        for name in (
            "start",
            "run_tool",
            "archive_turn",
            "extend",
            "renew_credential",
            "end",
            "require_key_session",
        ):
            setattr(self.service, name, AsyncMock())
        # The key's windows and ceilings, and the door's resolution of a named discussion:
        # installed in place of the real ones by the ``app`` fixture.
        self.admission = AsyncMock()
        self.resolve = AsyncMock()
        app = FastAPI()
        app.include_router(live_router.router)
        app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(app)


@pytest.fixture
def app() -> Iterator[_App]:
    built = _App()
    with (
        patch.object(live_router, "authenticate_audio_key", AsyncMock(return_value=PRINCIPAL)),
        patch.object(live_router, "require_external_admission", built.admission),
        patch.object(live_door, "LiveService", MagicMock(return_value=built.service)),
        patch.object(live_door, "resolve_discussion", built.resolve),
    ):
        yield built


def _start(app: _App, **body: object) -> httpx2.Response:
    return app.client.post(_BASE, json={"provider": "fishaudio", **body}, headers=_HEADERS)


def _count(route: str, status_label: str) -> float:
    value = REGISTRY.get_sample_value(
        "external_access_requests_total", {"route": route, "status": status_label}
    )
    return value or 0.0


# -- the opening -----------------------------------------------------------------------------


def test_an_opening_is_direct_on_the_named_provider_with_relative_durations(app: _App) -> None:
    now = datetime.now(UTC)
    app.service.start.return_value = _started(now)
    before = _count("live_start", "ok")

    answer = _start(app)

    assert answer.status_code == 201
    assert answer.headers["x-lia-status"] == "ok" and answer.headers["cache-control"] == "no-store"
    body = answer.json()
    assert 298 <= body.pop("connect_within_seconds") <= 300
    assert 598 <= body.pop("expires_in_seconds") <= 600
    assert body == {
        "connection": "token",
        "audio_transport": "webrtc",
        "credential": "vendor-token",
        "setup": {"room": "r"},
        "session_id": SESSION,
        "provider": "fishaudio",
        "wire": "fishaudio-agent",
        "session_max_minutes": 10,
        "extension_minutes": settings.live_extension_minutes,
        "extension_prompt_seconds": settings.live_extension_prompt_seconds,
        "turn_text_max_chars": 2000,
        "lookup_failed_line": browser_lines()["lookup_failed"],
        # A vendor-billed session: the platform prices nothing of it, no ceiling is set.
        "rates": None,
        "session_budget_eur": None,
    }
    app.service.start.assert_awaited_once_with(
        USER,
        language="fr",
        timezone="Pacific/Auckland",
        display_name="Alex",
        mode="direct",
        selection=ConversationSelection(),
        provider_id="fishaudio",
        device_wires=None,
        external_grant_id=GRANT,
    )
    app.resolve.assert_not_awaited()
    assert _count("live_start", "ok") == before + 1


def test_a_wire_this_door_does_not_serve_a_device_is_left_aside(app: _App) -> None:
    # A firmware newer than its server may declare a wire the server never heard of, or one no
    # device joins (an exchanged offer's): the opening reads the names it serves, in the device's
    # order, so that a device ahead of its server still opens on what both speak.
    started = _started(datetime.now(UTC))
    started.provider, started.model, started.audio_transport = "gemini", "a-model", "websocket"
    app.service.start.return_value = started

    answer = app.client.post(
        _BASE,
        json={"wires": ["a-wire-of-tomorrow", "openai-live-rtc", "gemini-live", "fishaudio-agent"]},
        headers=_HEADERS,
    )

    assert answer.status_code == 201
    assert app.service.start.await_args.kwargs["device_wires"] == (
        "gemini-live",
        "fishaudio-agent",
    )


def test_a_device_speaking_no_wire_this_door_serves_is_told_its_model_is_unsupported(
    app: _App,
) -> None:
    # Nothing left once set aside: the service's own refusal (design 2026-12-17 § 3.2), after
    # the account's admission, never a malformed request.
    try:
        live_errors.raise_live_device_wire_unsupported("fr")
    except live_errors.LiveRefusedError as error:
        app.service.start.side_effect = error

    answer = app.client.post(_BASE, json={"wires": ["a-wire-of-tomorrow"]}, headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (409, "device_wire_unsupported")
    assert app.service.start.await_args.kwargs["device_wires"] == ()


def test_a_device_declaring_its_wires_opens_on_the_accounts_choice(app: _App) -> None:
    # The firmware names what it speaks, in its order; the account's Live choice decides the
    # provider (design 2026-12-17 § 3.2) and the answer names the wire it was opened on.
    started = _started(datetime.now(UTC))
    started.provider, started.model, started.audio_transport = "gemini", "a-model", "websocket"
    app.service.start.return_value = started

    answer = app.client.post(
        _BASE, json={"wires": ["fishaudio-agent", "gemini-live"]}, headers=_HEADERS
    )

    assert answer.status_code == 201
    assert answer.json()["wire"] == "gemini-live"
    kwargs = app.service.start.await_args.kwargs
    assert (kwargs["provider_id"], kwargs["device_wires"]) == (
        None,
        ("fishaudio-agent", "gemini-live"),
    )


def test_a_tariff_session_hands_the_device_its_rates_and_the_persons_ceiling(app: _App) -> None:
    # Design 2026-12-17 § 3.6: the device keeps the person's meter as the page does — it prices
    # the provider's usage reports and ends the session at the connector's ceiling.
    rates = LiveRates(
        pricing_unit="per_1m_tokens",
        input_unit_price=0.5,
        output_unit_price=2.0,
        audio_input_unit_price=3.0,
        audio_output_unit_price=12.0,
        cached_input_unit_price=0.05,
        usd_eur_rate=0.92,
    )
    started = _started(datetime.now(UTC))
    started.provider, started.model, started.audio_transport = "gemini", "a-model", "websocket"
    started.rates, started.session_budget_eur = rates, 1.5
    app.service.start.return_value = started

    answer = app.client.post(_BASE, json={"wires": ["gemini-live"]}, headers=_HEADERS)

    assert answer.status_code == 201
    body = answer.json()
    assert body["rates"] == rates.model_dump(mode="json")
    assert body["session_budget_eur"] == 1.5


def test_a_named_provider_and_declared_wires_open_that_connector_on_those_wires(
    app: _App,
) -> None:
    app.service.start.return_value = _started(datetime.now(UTC))

    answer = _start(app, wires=["fishaudio-agent"])

    assert answer.status_code == 201
    kwargs = app.service.start.await_args.kwargs
    assert (kwargs["provider_id"], kwargs["device_wires"]) == ("fishaudio", ("fishaudio-agent",))


def test_a_named_discussion_is_resolved_as_the_text_door_resolves_it(app: _App) -> None:
    app.service.start.return_value = _started(datetime.now(UTC))
    annex = uuid.uuid4()
    app.resolve.return_value = SimpleNamespace(ref=SimpleNamespace(id=annex, revision=3))

    assert _start(app, discussion="Kitchen", create=True).status_code == 201

    app.resolve.assert_awaited_once_with(
        PRINCIPAL.user_id, "Kitchen", create_if_missing=True, request_id=ANY
    )
    selection = app.service.start.await_args.kwargs["selection"]
    assert selection == ConversationSelection(conversation_id=annex, conversation_revision=3)


@pytest.mark.parametrize(
    ("raiser", "code", "status_code"),
    [
        (lambda: live_errors.raise_live_connector_missing("fr"), "connector_missing", 409),
        (lambda: live_errors.raise_live_session_in_progress("fr"), "session_in_progress", 409),
        (lambda: live_errors.raise_live_instance_busy("fr"), "instance_busy", 503),
        (lambda: live_errors.raise_live_mint_rate_limited("fr"), "mint_rate_limited", 429),
        (lambda: live_errors.raise_live_mode_unsupported("fr"), "mode_unsupported", 409),
        # A model on none of the wires the device declared (design 2026-12-17): counted by name.
        (
            lambda: live_errors.raise_live_device_wire_unsupported("fr"),
            "device_wire_unsupported",
            409,
        ),
        (
            lambda: live_errors.raise_live_agent_not_ready("fr", "unpublished"),
            "agent_unpublished",
            409,
        ),
        (lambda: live_errors.raise_live_provider_refused("fr", "nope"), "provider_refused", 422),
        # A reservation revoked while the provider was prepared (the service's translation).
        (lambda: live_errors.raise_live_session_not_found("fr"), "session_not_found", 404),
    ],
)
def test_the_live_services_refusals_leave_as_text_with_their_code(
    app: _App, raiser: Callable[[], object], code: str, status_code: int
) -> None:
    try:
        raiser()
    except live_errors.LiveRefusedError as error:
        app.service.start.side_effect = error
    refusals_before = REGISTRY.get_sample_value("external_access_refusals_total", {"code": code})

    answer = _start(app)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (status_code, code)
    assert answer.headers["x-lia-status"] == "error"
    assert answer.headers["content-type"].startswith("text/plain")
    assert answer.text == app.service.start.side_effect.detail["message"]
    if code != "provider_refused":
        assert answer.text == get_live_phrases("fr")[code]
    after = REGISTRY.get_sample_value("external_access_refusals_total", {"code": code})
    assert (after or 0) == (refusals_before or 0) + 1


@pytest.mark.parametrize(
    "lost",
    [ResourceConflictError("Conversation"), ResourceNotFoundError("Conversation")],
)
def test_a_discussion_changed_while_opening_is_said_as_such(app: _App, lost: Exception) -> None:
    # The reservation reads the discussion at the revision the door resolved: a reset since
    # answers a conflict, a deletion a not-found.
    app.service.start.side_effect = lost

    answer = _start(app)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (409, errors.DISCUSSION_CHANGED)
    assert answer.text == external_access_sentence(errors.DISCUSSION_CHANGED, "fr")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"provider": "openai"},
        {"provider": "nobody"},
        {"provider": "fishaudio", "mode": "delegated"},
        {"provider": "fishaudio", "create": "yes"},
        {"provider": "fishaudio", "discussion": "x" * 501},
        # Wires: a list of names, each once, a few at most (a name this door does not serve is
        # left aside, never refused: test_a_wire_this_door_does_not_serve_a_device_is_left_aside).
        {"wires": []},
        {"wires": "gemini-live"},
        {"wires": [1]},
        {"wires": ["gemini-live", "gemini-live"]},
        {"wires": ["nobody", "nobody"]},
        {"wires": ["gemini-live"] + ["fishaudio-agent"] * LIVE_DEVICE_WIRES_MAX},
    ],
)
def test_an_opening_a_device_cannot_join_is_refused_before_any_act(
    app: _App, body: dict[str, object]
) -> None:
    answer = app.client.post(_BASE, json=body, headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (422, errors.REQUEST_INVALID)
    assert answer.text == external_access_sentence(errors.REQUEST_INVALID, "fr")
    app.service.start.assert_not_awaited()


# -- admission and the operator's switches ---------------------------------------------------


def test_the_key_windows_and_ceilings_are_asked_at_the_opening_only(app: _App) -> None:
    now = datetime.now(UTC)
    app.service.start.return_value = _started(now)
    app.service.run_tool.return_value = LiveToolCallResponse(text="t", ok=True)
    app.service.extend.return_value = LiveExtendResponse(expires_at=now, extensions=1)
    app.service.end.return_value = SimpleNamespace(
        relay="empty", duration_seconds=1, vendor_bill=None
    )

    _start(app)
    app.client.post(f"{_BASE}/{SESSION}/tools", json={"name": "t"}, headers=_HEADERS)
    app.client.post(f"{_BASE}/{SESSION}/turns", json={"user_text": "hi"}, headers=_HEADERS)
    app.client.post(f"{_BASE}/{SESSION}/extend", headers=_HEADERS)
    app.client.post(f"{_BASE}/{SESSION}/end", json={"outcome": "ended"}, headers=_HEADERS)

    app.admission.assert_awaited_once_with(PRINCIPAL)


def test_an_admission_refusal_says_when_to_come_back(app: _App) -> None:
    def refused(*_: object, **__: object) -> None:
        errors.raise_external_access_refused(
            errors.RATE_LIMITED, 429, headers={"Retry-After": "60"}, limit=6, window_seconds=60
        )

    app.admission.side_effect = refused

    answer = _start(app)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (429, errors.RATE_LIMITED)
    assert answer.headers["retry-after"] == "60"
    app.service.start.assert_not_awaited()


@pytest.mark.parametrize("closed", [PlatformCapability.EXTERNAL_ACCESS, PlatformCapability.LIVE])
def test_a_closed_capability_reads_no_key(closed: PlatformCapability) -> None:
    # The door asks the operator's two capabilities as the plain-text door asks its own: in the
    # key's reading, before any secret is looked up.
    built = _App()

    async def enabled(capability: PlatformCapability) -> bool:
        return capability is not closed

    with (
        patch(
            "src.domains.external_access.authentication.is_capability_enabled",
            AsyncMock(side_effect=enabled),
        ),
        patch("src.domains.external_access.authentication.ExternalAccessRepository") as keys_read,
    ):
        answer = built.client.post(_BASE, json={"provider": "fishaudio"}, headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (
        403,
        errors.CAPABILITY_CLOSED,
    )
    keys_read.assert_not_called()
    built.service.start.assert_not_awaited()


@pytest.mark.parametrize(
    "gone",
    [
        None,
        SimpleNamespace(**{**vars(USER), "is_active": False}),
        SimpleNamespace(**{**vars(USER), "deleted_at": datetime(2026, 12, 16, tzinfo=UTC)}),
    ],
)
def test_an_account_gone_since_the_key_was_read_opens_nothing(
    app: _App, gone: SimpleNamespace | None
) -> None:
    # The same three facts as the key's resolution: the row, active, not deleted.
    app.db.get.return_value = gone

    answer = app.client.post(f"{_BASE}/{SESSION}/extend", headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (401, errors.KEY_REFUSED)
    app.service.require_key_session.assert_not_awaited()
    app.service.extend.assert_not_awaited()


def test_a_refused_key_answers_401_with_its_challenge() -> None:
    built = _App()

    def refused(_: object) -> None:
        refuse_key()

    with patch.object(live_router, "authenticate_audio_key", AsyncMock(side_effect=refused)):
        answer = built.client.post(f"{_BASE}/{SESSION}/extend", headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (401, errors.KEY_REFUSED)
    assert answer.headers["www-authenticate"] == "Bearer"


# -- driving the session ---------------------------------------------------------------------


def test_a_lookup_answers_its_text_and_the_kind_of_its_activity_only(app: _App) -> None:
    app.service.run_tool.return_value = LiveToolCallResponse(
        text="Two events tomorrow.",
        ok=True,
        activity=Activity(
            run_id="run-1",
            invocation_id="call-1",
            family="reading",
            intent="read",
            phase="finished",
            outcome="succeeded",
        ),
    )

    answer = app.client.post(
        f"{_BASE}/{SESSION}/tools",
        json={"name": "get_events_tool", "arguments": {"day": "tomorrow"}},
        headers=_HEADERS,
    )

    assert answer.status_code == 200 and answer.headers["x-lia-status"] == "ok"
    assert answer.json() == {
        "text": "Two events tomorrow.",
        "ok": True,
        "activity": {"family": "reading", "outcome": "succeeded"},
    }
    app.service.require_key_session.assert_awaited_once_with(USER, SESSION, GRANT, language="fr")
    payload = app.service.run_tool.await_args.args[2]
    assert (payload.name, payload.arguments) == ("get_events_tool", {"day": "tomorrow"})


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("tools", {"name": "t"}),
        ("turns", {"user_text": "hi"}),
        ("extend", None),
        ("credential", None),
        ("end", {"outcome": "ended"}),
    ],
)
def test_a_session_the_key_did_not_open_reads_session_not_found(
    app: _App, path: str, body: dict[str, object] | None
) -> None:
    def not_its_own(*_: object, **__: object) -> None:
        live_errors.raise_live_session_not_found("fr")

    app.service.require_key_session.side_effect = not_its_own

    answer = app.client.post(f"{_BASE}/{SESSION}/{path}", json=body, headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (404, "session_not_found")
    assert answer.text == get_live_phrases("fr")["session_not_found"]
    for act in (
        app.service.run_tool,
        app.service.archive_turn,
        app.service.extend,
        app.service.renew_credential,
    ):
        act.assert_not_awaited()
    app.service.end.assert_not_awaited()


def test_a_reconnection_is_handed_a_fresh_credential_for_the_keys_own_session(
    app: _App,
) -> None:
    # A wire that resumes on a new connection (Gemini's goAway) asks one credential per
    # connection, as the browser does (design 2026-12-17 § 3.4): relative, on the same setup.
    now = datetime.now(UTC)
    app.service.renew_credential.return_value = SimpleNamespace(
        connection="token",
        audio_transport="websocket",
        credential="fresh-token",
        connect_deadline_at=now + timedelta(seconds=300),
        setup={"setup": {"model": "m"}},
    )
    before = _count("live_credential", "ok")

    answer = app.client.post(f"{_BASE}/{SESSION}/credential", headers=_HEADERS)

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert 298 <= body.pop("connect_within_seconds") <= 300
    assert body == {
        "connection": "token",
        "audio_transport": "websocket",
        "credential": "fresh-token",
        "setup": {"setup": {"model": "m"}},
    }
    app.service.require_key_session.assert_awaited_once_with(USER, SESSION, GRANT, language="fr")
    app.service.renew_credential.assert_awaited_once_with(USER, SESSION, language="fr")
    assert _count("live_credential", "ok") == before + 1


def test_a_turn_is_kept_with_the_servers_own_timestamps(app: _App) -> None:
    before = datetime.now(UTC)
    answer = app.client.post(
        f"{_BASE}/{SESSION}/turns",
        json={"user_text": "What's on tomorrow?", "assistant_text": "Two events."},
        headers=_HEADERS,
    )
    after = datetime.now(UTC)

    assert answer.status_code == 204 and answer.headers["x-lia-status"] == "ok"
    kept = app.service.archive_turn.await_args.args[2]
    assert isinstance(kept, LiveTurnRequest)
    assert (kept.user_text, kept.assistant_text) == ("What's on tomorrow?", "Two events.")
    assert before <= kept.started_at == kept.ended_at <= after


def test_an_extension_answers_relative_seconds_and_a_credential_only_when_minted(
    app: _App,
) -> None:
    now = datetime.now(UTC)
    app.service.extend.return_value = LiveExtendResponse(
        expires_at=now + timedelta(minutes=15), extensions=1
    )

    plain = app.client.post(f"{_BASE}/{SESSION}/extend", headers=_HEADERS).json()

    assert 898 <= plain["expires_in_seconds"] <= 900 and plain["credential"] is None
    app.service.extend.return_value = LiveExtendResponse(
        expires_at=now + timedelta(minutes=15),
        extensions=2,
        credential=LiveCredentialResponse(
            credential="fresh",
            credential_expires_at=now + timedelta(minutes=15),
            connect_deadline_at=now + timedelta(seconds=60),
            connection="token",
            setup={"model": "m"},
        ),
    )

    reminted = app.client.post(f"{_BASE}/{SESSION}/extend", headers=_HEADERS).json()

    credential = reminted["credential"]
    assert 58 <= credential.pop("connect_within_seconds") <= 60
    assert credential == {
        "connection": "token",
        "audio_transport": "websocket",
        "credential": "fresh",
        "setup": {"model": "m"},
    }


def test_the_end_answers_the_words_fate_and_the_awake_time(app: _App) -> None:
    app.service.end.return_value = SimpleNamespace(
        relay="scheduled", duration_seconds=42, vendor_bill=None
    )

    answer = app.client.post(
        f"{_BASE}/{SESSION}/end",
        json={"outcome": "ended", "detail": "close 1000", "provider_conversation_id": "conv_1"},
        headers=_HEADERS,
    )

    assert answer.status_code == 200
    assert answer.json() == {"relay": "scheduled", "duration_seconds": 42, "vendor_bill": None}
    assert app.service.end.await_args.args[2] == LiveEndRequest(
        outcome="ended", detail="close 1000", provider_conversation_id="conv_1"
    )


def test_the_end_hands_the_vendors_own_bill_to_show_never_to_keep(app: _App) -> None:
    # Design 2026-12-17 § 3.6: a vendor-billed session's bill (ElevenLabs, the Fish agents),
    # read on the person's key, is SHOWN by the device as the page shows it; nothing records it.
    bill = LiveVendorBill(provider="elevenlabs", cost_usd=0.12, credits=840)
    app.service.end.return_value = SimpleNamespace(
        relay="scheduled", duration_seconds=90, vendor_bill=bill
    )

    answer = app.client.post(
        f"{_BASE}/{SESSION}/end",
        json={"outcome": "ended", "provider_conversation_id": "conv_2"},
        headers=_HEADERS,
    )

    assert answer.status_code == 200
    assert answer.json()["vendor_bill"] == bill.model_dump(mode="json")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("tools", {"name": "t", "extra": 1}),
        ("tools", {"name": ""}),
        ("turns", {"user_text": "a", "started_at": "2026-12-16T00:00:00Z"}),
        ("end", {"outcome": "ended", "audio_diagnostics": {}}),
        ("end", {"outcome": "vanished"}),
        ("end", {"outcome": "ended", "provider_conversation_id": "a b"}),
    ],
)
def test_a_malformed_body_is_refused_before_any_act(
    app: _App, path: str, body: dict[str, object]
) -> None:
    answer = app.client.post(f"{_BASE}/{SESSION}/{path}", json=body, headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (422, errors.REQUEST_INVALID)
    for act in (app.service.run_tool, app.service.archive_turn, app.service.end):
        act.assert_not_awaited()


def test_an_overlong_session_id_is_refused(app: _App) -> None:
    answer = app.client.post(f"{_BASE}/{'a' * 65}/extend", headers=_HEADERS)

    assert (answer.status_code, answer.headers["x-lia-error"]) == (422, errors.REQUEST_INVALID)
    app.service.extend.assert_not_awaited()


# -- the door's shape ------------------------------------------------------------------------


def _calls(dependant: Dependant) -> set[object]:
    """Everything a route depends on, followed down."""
    found: set[object] = set()
    for inner in dependant.dependencies:
        found |= {inner.call, *_calls(inner)}
    return found


def test_every_route_reads_the_key_first_and_is_labelled() -> None:
    # No route guard of the web's capability table: a device door asks its capabilities in the
    # key's reading (``authenticate_audio_key``), which every route depends on.
    assert not live_router.router.dependencies
    routes = served_routes(live_router.router)
    for route in routes:
        assert live_router.audio_principal in _calls(route.dependant), route.path
    endpoints = {getattr(route.endpoint, "__name__", "") for route in routes}
    assert endpoints == set(live_router._ROUTE_LABELS)

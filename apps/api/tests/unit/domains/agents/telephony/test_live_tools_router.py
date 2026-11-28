"""The call-back a vendor tool makes during an owner call (lot 7).

A public route with no session: it answers only for an ACTIVE OWNER call,
with the connector's derived token, for an allow-listed tool, within the
call's budget — and whatever it refuses reads as « not found », except a wrong
secret on a known call, which is a security event.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import Request

import src.domains.agents.telephony.live_tools as lmod
import src.domains.agents.telephony.live_tools_router as rmod
import src.domains.agents.telephony.voice_lookup as admission
from src.core.config import settings
from src.core.conversation_target import ConversationOrigin
from src.core.exceptions import ForbiddenError, ResourceNotFoundError
from src.domains.agents.telephony.live_tools import LiveToolSpec, result_lines
from src.domains.connectors.models import ConnectorType
from src.domains.conversations.return_target import ReturnTarget
from src.domains.telephony.live_tools import LiveToolAuth, LiveToolAuthOutcome
from src.domains.telephony.tool_wire import LIVE_TOOL_HEADER
from src.infrastructure.scheduler.out_of_turn_run import RunContext
from src.infrastructure.scheduler.voice_delegation import DelegationRequest, DelegationResult

#: A derived list small enough to read: two catalogue tools and the native
#: memories lookup (lot 8).
SPECS: tuple[LiveToolSpec, ...] = (
    LiveToolSpec("get_events_tool", "event", "event", ("query",)),
    LiveToolSpec("get_tasks_tool", "task", "task", ()),
    LiveToolSpec("recall_memories", "context", "memories", (), True),
)


def _request(body: dict[str, Any] | str, *, token: str = "tok") -> Request:
    raw = body if isinstance(body, str) else json.dumps(body)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/telephony/tools/get_events_tool",
        "headers": [(LIVE_TOOL_HEADER.lower().encode(), token.encode())],
        "query_string": b"",
    }
    payload = raw.encode()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request(scope, receive)


class _DB:
    """Every short session the route opens; ``events`` says when each opened and closed."""

    def __init__(self, user: object | None) -> None:
        self.user = user
        self.events: list[str] = []

    async def get(self, _model, _pk):  # noqa: ANN001
        return self.user


@contextmanager
def _sessions_of(db: _DB) -> Iterator[None]:
    """Serve ``db`` as each session the route opens, logging its life."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[_DB]:
        db.events.append("open")
        try:
            yield db
        finally:
            db.events.append("close")

    with patch.object(rmod, "get_db_context", _session):
        yield


async def _ask_lookup(tool_name: str, request: Request, *, db: _DB) -> dict[str, str]:
    """Call the lookup route, ``db`` standing for the sessions it opens."""
    with _sessions_of(db):
        return await rmod.live_tool_callback(tool_name, request)


async def _ask_delegation(request: Request, *, db: _DB) -> dict[str, str]:
    """Call the delegation route, ``db`` standing for the sessions it opens."""
    with _sessions_of(db):
        return await rmod.delegation_callback(request)


def _call() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), user_id=uuid4(), origin=None)


@pytest.fixture
def _wired(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {
        "auth": LiveToolAuth(
            LiveToolAuthOutcome.OK,
            call=_call(),
            connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        ),
        "budget": True,
        "ran": [],
        "available": SPECS,
    }
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", True)
    monkeypatch.setattr(lmod, "_SPECS", SPECS)

    async def _authorize(_db, *, call_id_raw, presented_token):  # noqa: ANN001
        state["seen"] = (call_id_raw, presented_token)
        return state["auth"]

    async def _budget(_redis, _call_id, *, limit, ttl_seconds):  # noqa: ANN001
        state["budget_args"] = (limit, ttl_seconds)
        return state["budget"]

    async def _redis() -> object:
        return object()

    async def _available(
        *, disabled_domains=frozenset(), user_id=None
    ) -> tuple[LiveToolSpec, ...]:  # noqa: ANN001
        state["disabled_domains"] = disabled_domains
        state["offered_to"] = user_id
        return tuple(s for s in state["available"] if s.domain not in disabled_domains)

    async def _run(spec, args, **kwargs):  # noqa: ANN001, ANN003
        state["ran"].append((spec.name, args, kwargs))
        return "2 events"

    monkeypatch.setattr(rmod, "authorize_live_tool_call", _authorize)
    monkeypatch.setattr(rmod, "consume_live_tool_budget", _budget)
    monkeypatch.setattr(rmod, "get_redis_cache", _redis)
    monkeypatch.setattr(rmod, "available_live_tools", _available)
    # The run is the shared admission's (ADR-301): the runner is bound there.
    monkeypatch.setattr(admission, "run_live_tool", _run)
    return state


def _user(disabled: list[str] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        full_name="Alex",
        email="a@example.com",
        language="fr",
        timezone="Europe/Paris",
        phone_disabled_domains=disabled or [],
    )


@pytest.mark.unit
async def test_a_valid_callback_runs_the_tool_and_answers_its_text(_wired: dict) -> None:
    call = _wired["auth"].call
    body = {"call_id": str(call.id), "query": "dentist", "max_results": 5}
    out = await _ask_lookup("get_events_tool", _request(body), db=_DB(_user()))
    assert out == {"result": "2 events"}
    assert _wired["seen"] == (str(call.id), "tok")
    name, args, kwargs = _wired["ran"][0]
    assert name == "get_events_tool"
    assert args == {"query": "dentist", "max_results": 5}  # the call id never reaches the tool
    assert kwargs["user_id"] == call.user_id and kwargs["language"] == "fr"
    # The lookup is filed on the phone's host: its surface, its run id, its call.
    assert kwargs["host"].surface == "phone_call"
    assert kwargs["host"].key == str(call.id)
    # The budget is the call's own: its counter dies with LIA's own notion of a
    # live call (the duration cap is the portal's, LIA does not know it).
    assert _wired["budget_args"] == (
        settings.telephony_live_tool_max_calls_per_call,
        settings.telephony_stale_call_timeout_minutes * 60,
    )


@pytest.mark.unit
async def test_the_route_hides_itself_while_the_flag_is_off(
    _wired: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", False)
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("get_events_tool", _request({"call_id": "x"}), db=_DB(None))
    assert "seen" not in _wired  # nothing was even looked up


@pytest.mark.unit
@pytest.mark.parametrize(
    "outcome", [LiveToolAuthOutcome.UNKNOWN_CALL, LiveToolAuthOutcome.NOT_CONFIGURED]
)
async def test_an_unknown_or_unconfigured_call_reads_as_not_found(
    _wired: dict, outcome: LiveToolAuthOutcome
) -> None:
    _wired["auth"] = LiveToolAuth(outcome)
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("get_events_tool", _request({"call_id": str(uuid4())}), db=_DB(None))
    assert _wired["ran"] == []


@pytest.mark.unit
async def test_a_wrong_secret_on_a_known_call_is_forbidden(_wired: dict) -> None:
    _wired["auth"] = LiveToolAuth(LiveToolAuthOutcome.BAD_SECRET)
    with pytest.raises(ForbiddenError):
        await _ask_lookup(
            "get_events_tool", _request({"call_id": str(uuid4())}, token="bad"), db=_DB(None)
        )


@pytest.mark.unit
async def test_a_tool_outside_the_allowlist_reads_as_not_found(_wired: dict) -> None:
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("send_email_tool", _request({"call_id": str(uuid4())}), db=_DB(_user()))
    assert _wired["ran"] == []


@pytest.mark.unit
async def test_a_tool_a_capability_switched_off_reads_as_not_found(_wired: dict) -> None:
    """The endpoint offers exactly what provisioning offers: a tool hidden by
    a capability switch is refused even if its vendor tool still exists."""
    _wired["available"] = tuple(s for s in SPECS if s.name != "get_events_tool")
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("get_events_tool", _request({"call_id": str(uuid4())}), db=_DB(_user()))


@pytest.mark.unit
async def test_a_domain_the_person_switched_off_reads_as_not_found(_wired: dict) -> None:
    """Lot 8: the person's own switches are read from THEIR row at every
    call-back — a tool still attached by a stale PATCH answers nothing on a
    domain switched off since."""
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup(
            "get_events_tool", _request({"call_id": str(uuid4())}), db=_DB(_user(["event"]))
        )
    assert _wired["disabled_domains"] == frozenset({"event"})
    assert _wired["ran"] == []
    # The memories lookup answers on its own route like any other tool.
    out = await _ask_lookup(
        "recall_memories", _request({"call_id": str(uuid4()), "query": "tea"}), db=_DB(_user())
    )
    assert out == {"result": "2 events"}
    assert _wired["ran"][-1][0] == "recall_memories"


@pytest.mark.unit
async def test_the_call_s_owner_names_whose_connectors_decide(_wired: dict) -> None:
    """RC2.1: a tool of a provider the account never connected is not offered."""
    call = _wired["auth"].call
    await _ask_lookup("get_events_tool", _request({"call_id": str(call.id)}), db=_DB(_user()))
    assert _wired["offered_to"] == call.user_id


@pytest.mark.unit
async def test_a_malformed_body_reads_as_not_found(_wired: dict) -> None:
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("get_events_tool", _request("not json"), db=_DB(None))


@pytest.mark.unit
async def test_an_exhausted_budget_answers_a_sentence_the_agent_can_say(_wired: dict) -> None:
    _wired["budget"] = False
    out = await _ask_lookup("get_events_tool", _request({"call_id": str(uuid4())}), db=_DB(_user()))
    assert out == {"result": result_lines()["budget_exhausted"]}
    assert _wired["ran"] == []


@pytest.mark.unit
async def test_a_call_whose_user_vanished_reads_as_not_found(_wired: dict) -> None:
    with pytest.raises(ResourceNotFoundError):
        await _ask_lookup("get_events_tool", _request({"call_id": str(uuid4())}), db=_DB(None))


# ---------------------------------------------------------------------------
# The Live mode's delegation call-back (ADR-301): the row's mode is the switch
# ---------------------------------------------------------------------------


def _delegation_request(body: dict[str, Any] | str, *, token: str = "tok") -> Request:
    request = _request(body, token=token)
    request.scope["path"] = "/telephony/tools/send_to_lia"
    return request


@pytest.fixture
def _delegation(_wired: dict, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    from src.infrastructure.scheduler.out_of_turn_run import RunContext
    from src.infrastructure.scheduler.voice_delegation import DelegationOutcome, DelegationResult

    call = _wired["auth"].call
    call.call_mode = "delegated"
    state: dict[str, Any] = {
        "result": DelegationResult(DelegationOutcome.ANSWERED, "C'est noté.", note="warm note"),
        "context": RunContext(
            user=object(),
            language="fr",
            timezone="Europe/Paris",
            display_name="Alex",
            display_mode="cards",
        ),
    }

    async def _context(_db, _user_id):  # noqa: ANN001
        return state["context"]

    async def _target(db, owner_id, origin, *, language):  # noqa: ANN001
        state["target_origin"] = origin
        return ReturnTarget(uuid4(), None)

    async def _delegate(request, *, context):  # noqa: ANN001
        state["delegated"] = (request, context)
        return state["result"]

    monkeypatch.setattr(rmod, "resolve_run_context", _context)
    monkeypatch.setattr(rmod, "return_target", _target)
    monkeypatch.setattr(rmod, "delegate", _delegate)
    monkeypatch.setattr(settings, "telephony_delegation_timeout_seconds", 90, raising=False)
    return state


@pytest.mark.unit
async def test_a_delegation_reaches_the_bridge_and_answers_with_its_note(
    _wired: dict, _delegation: dict
) -> None:
    call = _wired["auth"].call
    body = {"call_id": str(call.id), "request": "Rappelle-moi la banque demain"}
    out = await _ask_delegation(_delegation_request(body), db=_DB(_user()))
    assert out == {"result": "C'est noté.", "tone": "warm note"}
    request, context = _delegation["delegated"]
    assert request.request == "Rappelle-moi la banque demain"
    assert request.session.key == f"phone_call_{call.id.hex}"
    assert request.session.mode == "delegated"
    assert request.session.user_id == call.user_id
    # The bridge answers the inner margin BEFORE the vendor's own timeout.
    assert request.wait_seconds == 87.0
    assert request.request_id  # minted here: the vendor names none
    assert context is _delegation["context"]


@pytest.mark.unit
async def test_a_delegated_request_runs_in_the_discussion_the_call_was_placed_from(
    _wired: dict, _delegation: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production 2026-11-14: every Live request of a call ran in Main."""
    call = _wired["auth"].call
    annex = uuid4()
    call.origin = ConversationOrigin(annex, 8)

    async def _annex_target(db, owner_id, origin, *, language):  # noqa: ANN001
        _delegation["target_origin"] = origin
        return ReturnTarget(annex, 8)

    monkeypatch.setattr(rmod, "return_target", _annex_target)
    body = {"call_id": str(call.id), "request": "Rappelle-moi la banque demain"}
    await _ask_delegation(_delegation_request(body), db=_DB(_user()))

    assert _delegation["target_origin"] == ConversationOrigin(annex, 8)
    request, _context = _delegation["delegated"]
    assert request.session.turn_selection.conversation_id == annex
    assert request.session.turn_selection.conversation_revision == 8


@pytest.mark.unit
async def test_a_result_without_a_note_carries_no_tone_field(
    _wired: dict, _delegation: dict
) -> None:
    from src.infrastructure.scheduler.voice_delegation import DelegationOutcome, DelegationResult

    _delegation["result"] = DelegationResult(DelegationOutcome.TIMED_OUT, "still working")
    call = _wired["auth"].call
    out = await _ask_delegation(
        _delegation_request({"call_id": str(call.id), "request": "x"}), db=_DB(_user())
    )
    assert out == {"result": "still working"}


@pytest.mark.unit
async def test_a_direct_call_reads_as_not_found_on_the_delegation_route(
    _wired: dict, _delegation: dict
) -> None:
    """A stale attach must not let a DIRECT call's agent delegate."""
    call = _wired["auth"].call
    call.call_mode = "direct"
    with pytest.raises(ResourceNotFoundError):
        await _ask_delegation(
            _delegation_request({"call_id": str(call.id), "request": "x"}), db=_DB(_user())
        )
    assert "delegated" not in _delegation


@pytest.mark.unit
async def test_a_request_off_the_message_bound_reads_as_not_found(
    _wired: dict, _delegation: dict
) -> None:
    from src.core.constants import CHAT_MESSAGE_MAX_LENGTH

    call = _wired["auth"].call
    too_long = "x" * (CHAT_MESSAGE_MAX_LENGTH + 1)
    with pytest.raises(ResourceNotFoundError):
        await _ask_delegation(
            _delegation_request({"call_id": str(call.id), "request": too_long}), db=_DB(_user())
        )
    with pytest.raises(ResourceNotFoundError):
        await _ask_delegation(
            _delegation_request({"call_id": str(call.id), "request": 42}), db=_DB(_user())
        )
    assert "delegated" not in _delegation


@pytest.mark.unit
async def test_a_wrong_secret_on_the_delegation_route_is_forbidden(
    _wired: dict, _delegation: dict
) -> None:
    _wired["auth"] = LiveToolAuth(LiveToolAuthOutcome.BAD_SECRET)
    with pytest.raises(ForbiddenError):
        await _ask_delegation(
            _delegation_request({"call_id": str(uuid4()), "request": "x"}), db=_DB(_user())
        )


@pytest.mark.unit
async def test_the_delegation_route_needs_no_live_tools_flag(
    _wired: dict, _delegation: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mode on the row is the switch, not the lookups' flag."""
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", False)
    call = _wired["auth"].call
    out = await _ask_delegation(
        _delegation_request({"call_id": str(call.id), "request": "x"}), db=_DB(_user())
    )
    assert out["result"] == "C'est noté."


@pytest.mark.unit
async def test_a_call_that_spent_its_budget_hears_a_sentence_on_the_delegation_route(
    _wired: dict, _delegation: dict
) -> None:
    from src.domains.voice_sessions.mandate import bridge_lines

    _wired["budget"] = False
    call = _wired["auth"].call
    out = await _ask_delegation(
        _delegation_request({"call_id": str(call.id), "request": "x"}), db=_DB(_user())
    )
    assert out == {"result": bridge_lines()["budget_exhausted"]}
    assert "delegated" not in _delegation


@pytest.mark.unit
async def test_a_lookup_reaches_its_provider_with_no_session_open(
    _wired: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-304: the call and its owner are read, the session closes, then the lookup runs."""
    call = _wired["auth"].call
    db = _DB(_user())
    seen: list[list[str]] = []

    async def _run(spec: LiveToolSpec, args: dict[str, Any], **kwargs: object) -> str:
        del spec, args, kwargs
        seen.append(list(db.events))
        return "2 events"

    monkeypatch.setattr(admission, "run_live_tool", _run)
    out = await _ask_lookup("get_events_tool", _request({"call_id": str(call.id)}), db=db)
    assert out == {"result": "2 events"}
    assert seen == [["open", "close"]]


@pytest.mark.unit
async def test_a_delegated_turn_waits_with_no_session_open(
    _wired: dict, _delegation: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-304: neither the budget's Redis nor the delegated turn runs inside a session."""
    call = _wired["auth"].call
    db = _DB(_user())
    at_budget: list[list[str]] = []

    async def _budget(_redis: object, _call_id: UUID, *, limit: int, ttl_seconds: int) -> bool:
        del limit, ttl_seconds
        at_budget.append(list(db.events))
        return True

    async def _delegate(request: DelegationRequest, *, context: RunContext) -> DelegationResult:
        del request, context
        _delegation["events_at_turn"] = list(db.events)
        result: DelegationResult = _delegation["result"]
        return result

    monkeypatch.setattr(rmod, "consume_live_tool_budget", _budget)
    monkeypatch.setattr(rmod, "delegate", _delegate)
    body = {"call_id": str(call.id), "request": "Rappelle-moi la banque demain"}
    await _ask_delegation(_delegation_request(body), db=db)
    assert at_budget == [["open", "close"]]
    assert _delegation["events_at_turn"] == ["open", "close", "open", "close"]


@pytest.mark.unit
def test_neither_route_takes_a_request_session() -> None:
    """A request-scoped session would live as long as the response, waits included."""
    import inspect

    for route in (rmod.live_tool_callback, rmod.delegation_callback):
        assert "db" not in inspect.signature(route).parameters

"""Passive observation never changes the producer or inspects an inactive payload."""

import json
from collections.abc import Callable, Iterator
from uuid import UUID

import pytest

from src.core.constants import DEBUG_OBSERVATION_EVENT_BYTES
from src.core.conversation_execution import ExecutionKind, RunAdmission
from src.core.conversation_source import conversation_source_scope
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.debug_observation import (
    chat_observation_scope,
    install_observer,
    is_jev_scope,
    jev_observation_scope,
    observe,
    visible_jev_scope,
)
from src.core.run_authority import RunAuthority, current_run_authority, run_authority_scope

pytestmark = pytest.mark.unit


class Sink:
    """An independently counted consumer; it owns no business objects."""

    def __init__(self, active: bool, *, admin: bool = False) -> None:
        self.enabled = active
        self.admin = admin
        self.bodies: list[str] = []
        self.admin_only: list[bool] = []

    @property
    def listening(self) -> bool:
        return self.enabled

    def active(self, owner: str, scope: str, *, admin_only: bool = False) -> bool:
        return self.enabled and (self.admin or not admin_only)

    def capture(
        self,
        owner: str,
        scope: str,
        freeze: Callable[[], tuple[str, str, int]],
        *,
        admin_only: bool = False,
    ) -> bool:
        self.bodies.append(freeze()[0])
        self.admin_only.append(admin_only)
        return True


def admission() -> RunAdmission:
    """A real immutable coordinate; no request parameters supply its owner."""
    owner = UUID(int=1)
    return RunAdmission(
        UUID(int=2),
        ConversationRef(owner, UUID(int=3), ConversationKind.MAIN, 1, UUID(int=4)),
        ExecutionKind.GRAPH,
        "run",
        "stream",
        UUID(int=5),
        UUID(int=6),
        1,
        True,
    )


@pytest.fixture(autouse=True)
def reset_observer() -> Iterator[None]:
    install_observer(None)
    yield
    install_observer(None)


def test_hidden_factory_is_never_evaluated_even_during_a_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sink = Sink(False)
    install_observer(sink)
    monkeypatch.setattr(
        "src.core.debug_observation.current_invocation_source",
        lambda: pytest.fail("hidden source lookup"),
    )
    calls = 0

    def payload() -> dict[str, object]:
        nonlocal calls
        calls += 1
        raise AssertionError("Invisible diagnostic work")

    with run_authority_scope(RunAuthority(admission())):
        for _ in range(10000):
            assert not observe("tool", "search", payload)
    assert calls == 0
    assert sink.bodies == []


def test_broken_visibility_probe_never_fails_the_business_turn() -> None:
    class Unavailable(Sink):
        @property
        def listening(self) -> bool:
            raise RuntimeError("observer failure")

    install_observer(Unavailable(True))
    with run_authority_scope(RunAuthority(admission())):
        assert not observe("tool", "failed_probe", lambda: pytest.fail("unavailable projection"))


def test_opening_mid_turn_uses_the_business_origin_even_after_detaching_authority() -> None:
    sink = Sink(False)
    install_observer(sink)
    source = admission()
    with run_authority_scope(RunAuthority(source)):
        assert not observe("tool", "hidden", lambda: pytest.fail("hidden projection"))
        with run_authority_scope(None):
            assert current_run_authority() is None
            sink.enabled = True
            assert observe("extraction", "late", lambda: {}, run_id=source.run_id)
            assert not observe("extraction", "foreign", lambda: {}, run_id="another")
            sink.enabled = False
            assert not observe("tool", "closed", lambda: pytest.fail("closed projection"))
    assert len(sink.bodies) == 1
    fact = json.loads(sink.bodies[0])
    assert (fact["run_id"], fact["stream_id"]) == (source.run_id, source.stream_id)


def test_copy_is_immediate_scoped_and_has_a_stable_local_sequence() -> None:
    sink = Sink(True)
    install_observer(sink)
    value: dict[str, object] = {"facts": [1, 2]}
    with run_authority_scope(RunAuthority(admission())):
        assert observe("tool", "read", lambda: value, run_id="run")
        assert not observe("tool", "foreign", lambda: value, run_id="another")
        value["facts"] = [9]
        assert observe("summary", "end", lambda: value)
    first, second = [json.loads(body) for body in sink.bodies]
    assert first["data"]["facts"] == [1, 2]
    assert second["data"]["facts"] == [9]
    assert first["producer_id"] == second["producer_id"]
    assert (first["sequence"], second["sequence"]) == (1, 2)
    assert first["conversation_revision"] == 1
    assert not observe("tool", "outside", lambda: value)


def test_cycles_large_payloads_secrets_and_hostile_objects_are_bounded() -> None:
    sink = Sink(True)
    install_observer(sink)

    class Hostile:
        def __repr__(self) -> str:
            raise AssertionError("Never stringify arbitrary objects")

    cycle: dict[str, object] = {}
    cycle["self"] = cycle
    value = {
        "apiKey": "SECRET",
        "authorization": "SECRET",
        "code": "SCRIPT",
        "cycle": cycle,
        "opaque": Hostile(),
        "items": ["中" * 10000] * 10000,
    }
    with run_authority_scope(RunAuthority(admission())):
        assert observe("tool", "bounded", lambda: value)
    raw = sink.bodies[0]
    assert "SECRET" not in raw and "SCRIPT" not in raw
    assert len(raw.encode()) <= DEBUG_OBSERVATION_EVENT_BYTES
    fact = json.loads(raw)
    assert fact["availability"] == "partial"
    # Every loss is said where it happened, never a silent null.
    assert fact["data"]["code"] == {"__redacted__": "script"}
    assert fact["data"]["apiKey"] == {"__redacted__": "credential"}
    assert fact["data"]["opaque"] == {"__opaque__": "Hostile"}
    assert fact["data"]["cycle"] == {"self": {"__opaque__": "cycle"}}


def test_an_administrator_viewer_reads_scripts_on_an_administrator_only_fact() -> None:
    sink = Sink(True, admin=True)
    install_observer(sink)
    with run_authority_scope(RunAuthority(admission())):
        assert observe("tool", "script", lambda: {"code": "print(1)", "token": "SECRET"})
    fact = json.loads(sink.bodies[0])
    assert fact["data"] == {"code": "print(1)", "token": {"__redacted__": "credential"}}
    # Published for administrator leases only: a non-administrator can never receive it.
    assert sink.admin_only == [True]


class ViewSink(Sink):
    """Visible for the named scopes only, as a panel open on one discussion is."""

    def __init__(self, *scopes: str) -> None:
        super().__init__(True)
        self.scopes = set(scopes)

    def active(self, owner: str, scope: str, *, admin_only: bool = False) -> bool:
        return scope in self.scopes


def test_a_jev_call_belongs_to_the_discussion_whose_work_runs_it() -> None:
    """The JEV view follows its discussion: its turns, and what they launch after the answer."""
    owner = UUID(int=1)
    source = admission()
    view = jev_observation_scope(source.target.id, source.target.revision)
    install_observer(ViewSink(view))
    # Work bound to no discussion — a sweep, a meeting, the radio — belongs to none.
    assert visible_jev_scope(owner) is None
    with run_authority_scope(RunAuthority(source)):
        assert visible_jev_scope(owner) == view
        assert visible_jev_scope(str(owner)) == view
        # Never another account's view, whatever runs.
        assert visible_jev_scope(UUID(int=9)) is None
        with run_authority_scope(None):
            # What the turn launched after its answer keeps the turn's discussion.
            assert visible_jev_scope(owner) == view
    other = ConversationRef(owner, UUID(int=7), ConversationKind.MAIN, 1, UUID(int=8))
    with conversation_source_scope(other):
        # Another discussion of the same account: shown in its own view, not this one.
        assert visible_jev_scope(owner) is None
        install_observer(ViewSink(jev_observation_scope(other.id, other.revision)))
        assert visible_jev_scope(owner) == f"jev:{other.id}:{other.revision}"
    assert is_jev_scope(view)
    assert not is_jev_scope(chat_observation_scope(source.target))


def test_a_hidden_jev_view_reads_no_source() -> None:
    """Dormant: no visible scope means no lookup at all, as for every other producer."""
    install_observer(Sink(False))
    with run_authority_scope(RunAuthority(admission())):
        assert visible_jev_scope(UUID(int=1)) is None


def test_broken_projection_or_sink_cannot_escape_into_the_business_call() -> None:
    sink = Sink(True)
    install_observer(sink)

    def broken() -> dict[str, object]:
        raise RuntimeError("Private failure")

    with run_authority_scope(RunAuthority(admission())):
        assert not observe("snapshot", "failed", broken)

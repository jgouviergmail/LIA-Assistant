"""Every task type handed to a notification door is DECLARED in the registry (ADR-406).

The dispatcher turns a ``task_type`` into the event whose switches decide the push,
the toast and the banner. A task type nobody declared would be governed by nobody:
the dispatcher refuses one outside production, so the gap must be caught here, on
the code, before any run meets it.

The guard reads every call to a door (``dispatch``, ``send_proactive_notification``,
``dispatch_proactive_notification``) that names a ``task_type``. A literal or a module
constant is resolved; anything else must be listed below with the values it can carry,
or as a forwarder of its caller's value (whose own call is read). A listed site that no
longer exists is refused too: a stale entry is a guard that guards nothing.
"""

from __future__ import annotations

import ast
import importlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from src.domains.shared.notification_events import TASK_TYPE_EVENTS, TASK_TYPES_OUTSIDE_GRID

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_DOORS = frozenset({"dispatch", "send_proactive_notification", "dispatch_proactive_notification"})


def _proactive_task_types() -> set[str]:
    """The ``task_type`` every proactive task class declares (the runner forwards it)."""
    values: set[str] = set()
    for path in _SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ClassDef):
                continue
            for statement in node.body:
                if (
                    isinstance(statement, ast.AnnAssign)
                    and isinstance(statement.target, ast.Name)
                    and statement.target.id == "task_type"
                    and isinstance(statement.value, ast.Constant)
                    and isinstance(statement.value.value, str)
                ):
                    values.add(statement.value.value)
    return values


def _voice_origin_kinds() -> set[str]:
    from src.domains.voice_sessions import session

    return set(session._ORIGIN_KIND.values())


def _peer_event_task_types() -> set[str]:
    from src.domains.peers.constants import PEER_CONNECTION_TASK_TYPE, PEER_REQUEST_TASK_TYPE

    return {PEER_REQUEST_TASK_TYPE, PEER_CONNECTION_TASK_TYPE}


#: (module under src, the expression's source) → the values it can carry.
_DYNAMIC: dict[tuple[str, str], Callable[[], set[str]]] = {
    ("infrastructure/proactive/runner.py", "self.task.task_type"): _proactive_task_types,
    ("infrastructure/scheduler/voice_relay_notice.py", "session.origin_kind"): _voice_origin_kinds,
    ("domains/peers/notifications.py", "task_type"): _peer_event_task_types,
}

#: (module under src, the expression's source) → why its value is its caller's.
_FORWARDERS: dict[tuple[str, str], str] = {
    (
        "infrastructure/proactive/notification_sink.py",
        "task_type",
    ): "the proactive seam forwards what send_proactive_notification was given",
}


@dataclass(frozen=True)
class _Site:
    module: str
    line: int
    value: ast.expr

    @property
    def key(self) -> tuple[str, str]:
        return self.module, ast.unparse(self.value)


def _door_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    if isinstance(call.func, ast.Name):
        return call.func.id
    return None


def _sites_in(source: str, module: str) -> list[_Site]:
    sites: list[_Site] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or _door_name(node) not in _DOORS:
            continue
        for keyword in node.keywords:
            if keyword.arg == "task_type":
                sites.append(_Site(module, node.lineno, keyword.value))
    return sites


def _all_sites() -> list[_Site]:
    sites: list[_Site] = []
    for path in sorted(_SRC.rglob("*.py")):
        module = path.relative_to(_SRC).as_posix()
        sites.extend(_sites_in(path.read_text(encoding="utf-8"), module))
    return sites


def _module_constant(site: _Site) -> str | None:
    """The string a bare name holds at module level, or None (a local, a parameter)."""
    if not isinstance(site.value, ast.Name):
        return None
    dotted = "src." + site.module.removesuffix(".py").replace("/", ".")
    try:
        module = importlib.import_module(dotted)
    except ModuleNotFoundError:  # a synthetic fixture's module
        return None
    value = getattr(module, site.value.id, None)
    return value if isinstance(value, str) else None


def _values(site: _Site) -> set[str] | None:
    """What the site can hand the door; None when it cannot be resolved nor is listed."""
    if isinstance(site.value, ast.Constant) and isinstance(site.value.value, str):
        return {site.value.value}
    if site.key in _FORWARDERS:
        return set()
    if site.key in _DYNAMIC:
        return _DYNAMIC[site.key]()
    constant = _module_constant(site)
    return {constant} if constant is not None else None


def _undeclared(sites: list[_Site]) -> list[str]:
    declared = set(TASK_TYPE_EVENTS) | set(TASK_TYPES_OUTSIDE_GRID)
    problems: list[str] = []
    for site in sites:
        values = _values(site)
        where = f"{site.module}:{site.line} task_type={ast.unparse(site.value)}"
        if values is None:
            problems.append(f"{where} — unresolvable: list it in _DYNAMIC or _FORWARDERS")
            continue
        problems.extend(f"{where} — '{value}' is not declared" for value in values - declared)
    return problems


def test_every_task_type_handed_to_a_door_is_declared() -> None:
    assert _undeclared(_all_sites()) == []


def test_every_listed_site_still_exists() -> None:
    keys = {site.key for site in _all_sites()}

    assert set(_DYNAMIC) <= keys
    assert set(_FORWARDERS) <= keys


def test_the_guard_reads_the_real_doors() -> None:
    modules = {site.module for site in _all_sites()}

    # The runner, the seam's callers and a direct dispatcher caller are all seen.
    assert "infrastructure/proactive/runner.py" in modules
    assert "infrastructure/scheduler/weather_alerts_runs.py" in modules
    assert "infrastructure/scheduler/scheduled_action_notices.py" in modules
    assert {"heartbeat", "interest"} <= _proactive_task_types()


def test_the_guard_refuses_an_undeclared_literal_and_an_unresolvable_name() -> None:
    source = (
        "async def notify(dispatcher, kind):\n"
        "    await dispatcher.dispatch(task_type='never_declared')\n"
        "    await send_proactive_notification(task_type=kind)\n"
    )
    sites = _sites_in(source, "domains/example/never.py")

    assert [problem.split(" — ")[1] for problem in _undeclared(sites)] == [
        "'never_declared' is not declared",
        "unresolvable: list it in _DYNAMIC or _FORWARDERS",
    ]

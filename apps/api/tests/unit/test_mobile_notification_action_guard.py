"""The Android shell receives the action every push names for its tap.

Firebase builds a tapped notification's intent from the push's ``click_action``:
``new Intent(click_action)``, restricted to the app's package. An activity that
declares no filter for that action receives nothing — the person taps, the
notification disappears, and the app does not even open. No error reaches
anyone: the server sent, Firebase delivered, the tap resolved to nothing
(measured 2026-12-18 on the shell's merged manifest: ``unable to resolve
Intent { act=OPEN_CHAT … }``).

So every ``click_action`` the server writes is compared here with the actions
the shell's manifest overlay declares, and with the constant ``MainActivity``
dispatches on. The values are read from the server's SOURCE through its syntax
tree — a keyword ``click_action=…`` and a ``"click_action": …`` dict entry —
and a value the tree cannot read as a string fails the guard rather than
escaping it.

iOS has no counterpart to check: APNs carries no ``click_action``, and a tap
opens the app.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

ROOT = repo_root_or_skip()
SERVER_SOURCES = ROOT / "apps" / "api" / "src"
ANDROID = ROOT / "apps" / "mobile" / "native" / "android" / "app" / "src" / "main"
MANIFEST = ANDROID / "AndroidManifest.xml"
ACTIVITY = ANDROID / "java" / "com" / "lia" / "assistant" / "MainActivity.java"

FIELD = "click_action"


def _click_actions_in(tree: ast.AST, origin: str) -> set[str]:
    """Every value written to ``click_action`` in one module.

    Args:
        tree: The module's syntax tree.
        origin: Where the tree comes from, for the failure message.

    Returns:
        The string values found.

    Raises:
        AssertionError: When a ``click_action`` is given something other than a
            string literal, which this guard could not compare.
    """
    found: set[str] = set()
    written: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == FIELD:
            written.append(node.value)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == FIELD:
                    written.append(value)
    for value in written:
        assert isinstance(value, ast.Constant) and isinstance(value.value, str), (
            f"{origin}: {FIELD} is not a string literal — the Android manifest "
            "guard cannot compare it; write the literal or teach this guard the constant"
        )
        found.add(value.value)
    return found


def _server_click_actions() -> set[str]:
    """Every ``click_action`` the server writes into a push."""
    found: set[str] = set()
    for path in sorted(SERVER_SOURCES.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if FIELD not in source:
            continue
        found |= _click_actions_in(ast.parse(source), str(path.relative_to(ROOT)))
    return found


def _manifest_actions() -> set[str]:
    """Actions the shell's manifest overlay lets through to an activity."""
    source = MANIFEST.read_text(encoding="utf-8")
    return set(re.findall(r'<action android:name="([A-Za-z0-9_.]+)"\s*/>', source))


def _activity_action() -> str:
    """The action ``MainActivity`` dispatches a tap on."""
    source = ACTIVITY.read_text(encoding="utf-8")
    match = re.search(r'NOTIFICATION_ACTION = "([A-Za-z0-9_.]+)"', source)
    assert match, "MainActivity no longer declares NOTIFICATION_ACTION"
    return match.group(1)


def test_the_reader_finds_both_ways_of_writing_it() -> None:
    """A guard that reads nothing guards nothing: prove it on known shapes."""
    snippet = 'make(click_action="A")\npayload = {"click_action": "B", "other": "C"}\n'

    assert _click_actions_in(ast.parse(snippet), "snippet") == {"A", "B"}


def test_the_reader_refuses_a_value_it_cannot_compare() -> None:
    """A constant passed by name would otherwise slip past unread."""
    with pytest.raises(AssertionError, match="not a string literal"):
        _click_actions_in(ast.parse("make(click_action=ACTION)"), "snippet")


def test_the_server_names_a_tap_action() -> None:
    """The comparison below means something only if there is something to compare."""
    assert _server_click_actions(), f"no {FIELD} found under {SERVER_SOURCES}"


def test_the_manifest_lets_every_tap_action_through() -> None:
    """A push whose action no activity declares opens nothing when tapped."""
    missing = _server_click_actions() - _manifest_actions()

    assert missing == set(), (
        f"AndroidManifest declares no intent-filter for: {sorted(missing)} — "
        "tapping such a notification opens nothing"
    )


def test_the_activity_dispatches_the_action_the_server_names() -> None:
    """Delivered to the activity, the tap must also be recognised there."""
    assert _server_click_actions() == {_activity_action()}, (
        f"server writes {sorted(_server_click_actions())}, MainActivity dispatches "
        f"{_activity_action()!r}"
    )


def test_the_guard_reads_the_files_it_names() -> None:
    """Paths are the guard's own assumptions; a move must fail here, loudly."""
    for path in (SERVER_SOURCES, MANIFEST, ACTIVITY):
        assert Path(path).exists(), path

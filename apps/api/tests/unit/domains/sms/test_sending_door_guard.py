"""One door sends an SMS (spec 2026-11-18, § 5.4): nothing else writes a sent row or hands one over.

A second writer of an ``out`` row would skip the claim (caps, budget, activation, the watched
address); a second caller of the transport would send an e-mail no attempt records. Read as AST
CALLS, never names in text: a docstring mentioning ``hand_off`` is not a hand-off.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_DOOR = "domains/sms/sending.py"
#: Who may open the mailbox for sending: the door, and the settings fold that reads where it
#: would send (readiness and address, never a hand-off).
_MAILBOX_OPENERS = frozenset({_DOOR, "domains/sms/sending_settings.py"})


def _called(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else ""


def _offences(relative: str, source: str) -> list[str]:
    """What a module does that only the sending door may do."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = _called(node)
        if name == "SmsOutgoing" and relative != _DOOR:
            found.append(f"{relative}: writes a hand-off (SmsOutgoing)")
        if name == "hand_off" and relative != _DOOR:
            found.append(f"{relative}: hands an e-mail over")
        if name == "open_mailbox" and relative not in _MAILBOX_OPENERS:
            found.append(f"{relative}: opens the sending mailbox")
        if name == "SmsMessage" and relative != _DOOR:
            for keyword in node.keywords:
                value = keyword.value
                if keyword.arg == "direction" and not (
                    isinstance(value, ast.Constant) and value.value == "in"
                ):
                    found.append(f"{relative}: writes an SMS of another direction")
    return found


def _modules() -> dict[str, str]:
    return {
        path.relative_to(_SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in _SRC.rglob("*.py")
    }


def test_only_the_door_writes_a_sent_sms_or_hands_one_over() -> None:
    offences = [
        found for relative, source in _modules().items() for found in _offences(relative, source)
    ]
    assert not offences, offences


def test_the_door_is_what_it_says() -> None:
    door = (_SRC / _DOOR).read_text(encoding="utf-8")
    called = {_called(node) for node in ast.walk(ast.parse(door)) if isinstance(node, ast.Call)}
    assert {"SmsOutgoing", "SmsMessage", "hand_off", "open_mailbox"} <= called


@pytest.mark.parametrize(
    "source",
    [
        "SmsOutgoing(user_id=owner, state='queued')",
        "await hand_off(mailbox, line, text, code)",
        "async with open_mailbox(owner) as mailbox: pass",
        "SmsMessage(direction='out', user_id=owner)",
        "SmsMessage(direction=kind, user_id=owner)",
    ],
    ids=["hand-off-row", "transport", "mailbox", "sent-row", "unknown-direction"],
)
def test_the_guard_catches_a_second_door(source: str) -> None:
    wrapped = f"async def offender(owner, mailbox, line, text, code, kind):\n    {source}\n"
    assert _offences("domains/elsewhere.py", wrapped)


def test_a_received_row_and_a_mention_are_not_offences() -> None:
    harmless = '"""hand_off and SmsOutgoing are named here."""\nSmsMessage(direction="in")\n'
    assert not _offences("domains/sms/ingestion.py", harmless)

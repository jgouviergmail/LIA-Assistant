"""No SMS read escapes a DECLARATION of the direction it reads (SMS sending, 2026-11-18).

The archive holds what the person received AND what they sent. A reader of what ARRIVES — the
home card, the heartbeat's evidence, a mention's bookkeeping, the reception notice — must never
take a sent message for a received one. The repository's door (``message_query``) takes the
direction as a required keyword; this guard is about the modules that build their own ``select``
over ``SmsMessage``: each is declared in ``SMS_MESSAGE_READERS``, and one declared
``RECEIVED_ONLY`` carries the exclusion in its source.

Detection is by AST: ``SmsMessage.<column>`` as an attribute access is what a query looks like;
an annotation or a constructor call is not.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.domains.sms.message_readers import SMS_MESSAGE_READERS, SmsReading
from src.domains.sms.models import SmsMessage

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"

#: The modules that DEFINE the model and the door: the authority, not readers of it.
OWNERS = {"src.domains.sms.models", "src.domains.sms.repository"}

#: How a RECEIVED_ONLY module excludes sent rows: the repository's predicate, or the door's
#: keyword when it reads through ``message_query`` / the read service.
EXCLUSIONS = ("received_only(", 'direction="received"')


def _columns() -> set[str]:
    return {column.key for column in SmsMessage.__table__.columns}


def _reads_a_column(tree: ast.AST, columns: set[str]) -> bool:
    return any(
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "SmsMessage"
        and node.attr in columns
        for node in ast.walk(tree)
    )


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(SRC.parent).with_suffix("").parts)


def _readers() -> set[str]:
    columns = _columns()
    found: set[str] = set()
    for path in SRC.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "SmsMessage" not in source:
            continue
        name = _module_name(path)
        if name not in OWNERS and _reads_a_column(ast.parse(source), columns):
            found.add(name)
    return found


def test_no_reader_is_missing_from_the_declaration() -> None:
    undeclared = _readers() - set(SMS_MESSAGE_READERS)
    assert not undeclared, (
        f"SMS readers with no declared direction: {sorted(undeclared)} — "
        "add each to SMS_MESSAGE_READERS with its reason"
    )


def test_no_declaration_is_stale() -> None:
    stale = {
        module
        for module, reader in SMS_MESSAGE_READERS.items()
        if not reader.through_the_door and module not in _readers()
    }
    assert not stale, f"declared SMS readers that read nothing: {sorted(stale)}"


def test_every_declaration_carries_a_reason() -> None:
    for module, reader in SMS_MESSAGE_READERS.items():
        assert reader.reason.strip(), module


@pytest.mark.parametrize(
    "module",
    sorted(m for m, r in SMS_MESSAGE_READERS.items() if r.reading is SmsReading.RECEIVED_ONLY),
)
def test_received_only_means_received_only(module: str) -> None:
    source = (SRC.parent / Path(*module.split("."))).with_suffix(".py").read_text(encoding="utf-8")
    assert any(
        spelling in source for spelling in EXCLUSIONS
    ), f"{module} is declared RECEIVED_ONLY but carries no exclusion ({' or '.join(EXCLUSIONS)})"


def test_the_detector_sees_a_query() -> None:
    columns = _columns()
    assert _reads_a_column(ast.parse("stmt = select(SmsMessage.direction)"), columns)
    assert not _reads_a_column(ast.parse("def f(m: SmsMessage) -> None: ..."), columns)
    assert not _reads_a_column(ast.parse("row = SmsMessage(direction='in')"), columns)

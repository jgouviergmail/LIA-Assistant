"""A sealed value leaves the archive opened or withheld, never as ciphertext (ADR-145).

The archive is the person's data in readable form: a column the server seals at rest
leaves it decrypted through its door, or stays out when it is secret material. Two
guards hold the builder to it:

- by NAME: every column of an exported table whose name says it is sealed
  (``…encrypted…``, ``…_sealed``) is declared in ``_DECRYPTED_COLUMNS``,
  ``_OPENED_COLUMNS`` or ``_REDACTED_COLUMNS``;
- by the WRITE: every ``encrypt_data(...)`` whose result is visibly bound to a name (a
  keyword, a dict key, an attribute or subscript assignment) binds it to a name that says
  so, or the binding is declared below with where it lands. A value returned by a helper
  or kept in a local variable is outside what an AST can follow; the name guard is the
  net there.

Measured 2026-12-16: the SMS command address (v6.0.0) left every archive as ciphertext.
"""

import ast
import functools
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest

from src.core.security.utils import encrypt_data
from src.domains.account_export.builder import (
    _DECRYPTED_COLUMNS,
    _OPENED_COLUMNS,
    _REDACTED_COLUMNS,
    _row_to_dict,
    exportable_tables,
)
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import Base

import_all_models()

SRC_DIR = Path(__file__).parents[4] / "src"

#: A name that says its value is sealed: Fernet's ``…_encrypted``/``encrypted_…``, the
#: vault's ``…_sealed``.
SEALED_NAME = re.compile(r"encrypted|_sealed$")


@dataclass(frozen=True)
class Column:
    """A sealed value stored in a column whose name does not say so."""

    table: str
    column: str


@dataclass(frozen=True)
class NotAColumn:
    """A sealed value that is never a stored column."""

    why: str


#: Visible bindings of a sealed value to a name that does not say it is sealed, by
#: (module under ``src/``, name). Each says where the value lands; nothing else may.
PLAIN_SEALED_BINDINGS: dict[tuple[str, str], Column | NotAColumn] = {
    ("domains/telephony/service.py", "callee_phone"): Column("phone_calls", "callee_phone"),
    ("domains/media/ai/requests.py", "request_digest"): Column(
        "media_ai_requests", "request_digest"
    ),
    ("domains/media/ai/requests.py", "config_digest"): Column("media_ai_requests", "config_digest"),
    ("domains/scheduled_actions/webhook_repository.py", "body"): Column(
        "routine_webhook_deliveries", "body"
    ),
    ("domains/news/discovery_receipts.py", "receipt"): NotAColumn(
        "a signed proof handed to the page and read back with its request, never stored"
    ),
    ("infrastructure/mcp/oauth_flow.py", "code_verifier"): NotAColumn(
        "the OAuth state kept in Redis for one authorization, single use"
    ),
    ("infrastructure/mcp/oauth_flow.py", "client_secret"): NotAColumn(
        "the OAuth state kept in Redis for one authorization, single use"
    ),
}


def _declared(table: str) -> frozenset[str]:
    """The columns of a table the builder opens or withholds."""
    return (
        _DECRYPTED_COLUMNS.get(table, frozenset())
        | frozenset(_OPENED_COLUMNS.get(table, {}))
        | _REDACTED_COLUMNS.get(table, frozenset())
    )


def _is_sealing(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    return name == "encrypt_data"


def _bound_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str | None:
    """The name a sealed value is visibly bound to, or None when no AST can see it."""
    parent = parents.get(node)
    while isinstance(parent, ast.IfExp):  # ``encrypt_data(x) if x else None``
        node, parent = parent, parents.get(parent)
    if isinstance(parent, ast.keyword):
        return parent.arg
    if isinstance(parent, ast.Dict):
        for key, value in zip(parent.keys, parent.values, strict=True):
            if value is node and isinstance(key, ast.Constant) and isinstance(key.value, str):
                return key.value
        return None
    if isinstance(parent, ast.Assign | ast.AnnAssign) and parent.value is node:
        targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
        for target in targets:
            if isinstance(target, ast.Attribute):
                return target.attr
            if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                return str(target.slice.value)
    return None


def sealed_bindings(source: str) -> list[tuple[int, str]]:
    """Every ``encrypt_data`` result visibly bound to a name, with its line."""
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    found = []
    for node in ast.walk(tree):
        if _is_sealing(node):
            name = _bound_name(node, parents)
            if name is not None:
                found.append((node.lineno, name))
    return found


@functools.cache
def _plain_bindings() -> dict[tuple[str, str], list[int]]:
    plain: dict[tuple[str, str], list[int]] = {}
    for path in sorted(SRC_DIR.rglob("*.py")):
        module = path.relative_to(SRC_DIR).as_posix()
        for line, name in sealed_bindings(path.read_text(encoding="utf-8")):
            if not SEALED_NAME.search(name):
                plain.setdefault((module, name), []).append(line)
    return plain


@pytest.mark.unit
class TestSealedColumnsLeaveReadable:
    def test_every_sealed_column_of_an_exported_table_is_opened_or_withheld(self) -> None:
        left_sealed = sorted(
            f"{table}.{column.name}"
            for table in exportable_tables()
            for column in Base.metadata.tables[table].c
            if SEALED_NAME.search(column.name) and column.name not in _declared(table)
        )
        assert not left_sealed, (
            f"Sealed columns an archive would carry as ciphertext: {left_sealed} — declare "
            "each in builder._DECRYPTED_COLUMNS / _OPENED_COLUMNS (the person's data, "
            "readable) or _REDACTED_COLUMNS (secret material)."
        )

    def test_a_sealed_value_is_bound_to_a_name_that_says_so(self) -> None:
        undeclared = {
            f"{module}: {name} (line {lines[0]})"
            for (module, name), lines in _plain_bindings().items()
            if (module, name) not in PLAIN_SEALED_BINDINGS
        }
        assert not undeclared, (
            f"encrypt_data() results bound to a name that does not say it is sealed: "
            f"{sorted(undeclared)} — name the column ``…_encrypted``, or declare the binding "
            "in PLAIN_SEALED_BINDINGS with where it lands."
        )

    def test_no_declared_plain_binding_is_stale(self) -> None:
        stale = set(PLAIN_SEALED_BINDINGS) - set(_plain_bindings())
        assert not stale, f"Declared plain sealed bindings no source writes: {sorted(stale)}"

    def test_a_plain_sealed_column_of_an_exported_table_is_opened_or_withheld(self) -> None:
        exported = set(exportable_tables())
        unhandled = sorted(
            f"{target.table}.{target.column}"
            for target in PLAIN_SEALED_BINDINGS.values()
            if isinstance(target, Column)
            and target.table in exported
            and target.column not in _declared(target.table)
        )
        missing = sorted(
            f"{target.table}.{target.column}"
            for target in PLAIN_SEALED_BINDINGS.values()
            if isinstance(target, Column)
            and (
                target.table not in Base.metadata.tables
                or target.column not in Base.metadata.tables[target.table].c
            )
        )
        assert not missing, f"Declared sealed columns the metadata does not hold: {missing}"
        assert not unhandled, f"Plain-named sealed columns left as ciphertext: {unhandled}"

    def test_the_binding_reader_sees_every_visible_form(self) -> None:
        """The guard fails on a plain binding, whatever form makes it visible."""
        source = (
            "row.note = encrypt_data(text)\n"
            "Model(label_encrypted=encrypt_data(x), title=encrypt_data(y))\n"
            'values = {"secret": encrypt_data(z) if z else None}\n'
            'payload["token"] = security.encrypt_data(t)\n'
            "kept = encrypt_data(w)\n"
            "return_value = helper(encrypt_data(v))\n"
        )
        names = {name for _, name in sealed_bindings(source)}
        assert names == {"note", "label_encrypted", "title", "secret", "token"}
        assert {name for name in names if not SEALED_NAME.search(name)} == {
            "note",
            "title",
            "secret",
            "token",
        }


@pytest.mark.unit
class TestSmsSendingSettingsLeaveReadable:
    def test_the_command_address_leaves_readable_and_the_pending_code_never(self) -> None:
        owner = uuid4()
        row = type(
            "Row",
            (),
            {
                "_mapping": {
                    "id": uuid4(),
                    "user_id": owner,
                    "enabled": True,
                    "code_encrypted": encrypt_data("483920"),
                    "destination_digest": "a" * 64,
                    "destination_encrypted": encrypt_data("person@example.org"),
                    "pending_destination_encrypted": encrypt_data("new@example.org"),
                    "pending_code_digest": "b" * 64,
                    "pending_attempts": 1,
                }
            },
        )()

        exported = _row_to_dict("sms_sending_settings", row, owner)

        assert exported["destination_encrypted"] == "person@example.org"
        assert exported["pending_destination_encrypted"] == "new@example.org"
        for withheld in ("code_encrypted", "destination_digest", "pending_code_digest"):
            assert withheld not in exported
        assert exported["pending_attempts"] == 1

"""Every claim of the action register names its line (ADR-263).

A claim built without a label is recorded, then read as the generic wording with the
row's raw tool name in it: the SMS settings wrote ``Action « draft:application_action »
exécutée`` for every change a person made there (reported 2026-12-03). The register is
the legal trace of what LIA did, so a line nobody can read is a defect of the record,
not of its display. This guard reads every ``ClaimRequest(...)`` call under ``src`` and
refuses one that passes no ``label``, or passes ``None``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC_DIR = Path(__file__).resolve().parents[5] / "src"


def _claims_without_label(tree: ast.AST) -> list[int]:
    """Line numbers of the ``ClaimRequest(...)`` calls that name no line."""
    missing: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name != "ClaimRequest":
            continue
        label = next((kw for kw in node.keywords if kw.arg == "label"), None)
        unpacked = any(kw.arg is None for kw in node.keywords)
        if label is None and not unpacked:
            missing.append(node.lineno)
        elif (
            label is not None
            and isinstance(label.value, ast.Constant)
            and label.value.value is None
        ):
            missing.append(node.lineno)
    return missing


def test_the_guard_sees_a_claim_without_its_label() -> None:
    """Proven on fixtures: a guard that runs for no case guards nothing."""
    bare = ast.parse("ClaimRequest(user_id=u, tool_name='draft:x')")
    explicit_none = ast.parse("schemas.ClaimRequest(user_id=u, label=None)")
    named = ast.parse("ClaimRequest(user_id=u, label=build_effect_label('x', {}))")
    assert _claims_without_label(bare) == [1]
    assert _claims_without_label(explicit_none) == [1]
    assert _claims_without_label(named) == []


def test_every_claim_under_src_names_its_line() -> None:
    claims = 0
    violations: list[str] = []
    for path in sorted(SRC_DIR.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "ClaimRequest(" not in source:
            continue
        tree = ast.parse(source, filename=str(path))
        claims += source.count("ClaimRequest(")
        violations.extend(
            f"src/{path.relative_to(SRC_DIR).as_posix()}:{line}"
            for line in _claims_without_label(tree)
        )
    assert claims > 0, "No ClaimRequest call found: the scan is broken."
    assert not violations, (
        "A register line built without a label reads as a raw tool name. "
        "Pass label=build_effect_label(<tool>, <arguments>):\n  - " + "\n  - ".join(violations)
    )

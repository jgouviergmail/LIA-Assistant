"""ONE door from a connector and a model to the provider that runs it (ADR-300 amendment).

A connector may open a model on another wire than its own provider's (the Fish Audio
connector's Realtime API model, 2026-12-17): a module reading the registry by
connector type alone would hand that model the agents' wire — its billing, its agent
preparation, its transport. Only ``providers/__init__`` reads ``PROVIDERS``; everything
else asks ``live_provider_of`` (a session's wire) or ``connector_provider`` (the
connector's own id and brand). Read by the AST, proven on a failing fixture.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_REGISTRY_MODULE = "src.domains.live.providers"
_DOOR = _SRC / "domains" / "live" / "providers" / "__init__.py"


def registry_readers(source: str) -> list[int]:
    """The lines of ``source`` that import the registry or read it as an attribute."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == _REGISTRY_MODULE:
            if any(alias.name == "PROVIDERS" for alias in node.names):
                lines.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "PROVIDERS":
            lines.append(node.lineno)
    return lines


def test_no_module_reads_the_registry_but_the_door() -> None:
    offenders = {
        str(path.relative_to(_SRC)): found
        for path in sorted(_SRC.rglob("*.py"))
        if path != _DOOR and (found := registry_readers(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_the_guard_sees_an_import_and_an_attribute_read() -> None:
    fixture = (
        "from src.domains.live.providers import PROVIDERS, provider_by_id\n"
        "import src.domains.live.providers as providers\n"
        "provider = providers.PROVIDERS['gemini_live']\n"
    )
    assert registry_readers(fixture) == [1, 3]
    # Its doors pass.
    assert registry_readers("from src.domains.live.providers import live_provider_of\n") == []

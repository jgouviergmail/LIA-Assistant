"""Every accounting of its own names who files its run in the decision register.

ADR-263 amendment 2026-09-27. Joining the ledger to the decision register by run on dev
(2026-09-27, twelve days) found runs nobody filed: 47 radio sessions, 5 article
translations, 84 journal consolidations — each surface found by reading one
family of run ids at a time, which is not a method. The list is the guard: a
module that opens an accounting of its own (``TrackingContext`` or
``out_of_turn_spend``) is DECLARED — with the modules that file its run's row,
each checked to call a decision door — or with a written reason its run is not
a turn. A call is read from the AST, so an example in a docstring is not one.

ADR-263 amendment 2026-11-25: a run the PERSON pays for opens no accounting, so
that list never saw it — the private rehearsals' voice connections ran unfiled.
Such a run has its own opener, the door minting the provider's credential on the
person's key (``LiveService._mint``), and its own declaration, held the same way.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

import pytest

from src.domains.agents.effects.decision_filers import (
    DECISION_FILERS,
    NOT_A_TURN,
    VOICE_CONNECTION_FILERS,
)

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[5] / "src"
OPENERS = frozenset({"TrackingContext", "out_of_turn_spend"})
#: The one door a provider's voice credential leaves by, on the person's own key.
VOICE_OPENERS = frozenset({"_mint"})
DOORS = frozenset({"record_decision", "record_decision_once", "decision_recorder"})


def _calls_in(source: str) -> frozenset[str]:
    """The names a module CALLS — a function's, or a method's last attribute."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return frozenset(names)


@cache
def _called(relative: str) -> frozenset[str]:
    return _calls_in((SRC / relative).read_text(encoding="utf-8"))


def _modules_calling(openers: frozenset[str]) -> set[str]:
    found: set[str] = set()
    for path in SRC.rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        if _called(relative) & openers:
            found.add(relative)
    return found


def test_a_call_is_read_from_the_tree_never_from_the_text() -> None:
    """The guard on a fixture: it sees a call and a method call, never a mention."""
    module = '''
"""Mentions TrackingContext(...) and service._mint(...) in prose only."""
from somewhere import out_of_turn_spend, record_decision  # imported, never called here

def defined_not_called() -> None:
    async def _mint() -> None: ...
    credential = service._mint
'''
    assert _calls_in(module) == frozenset()
    assert _calls_in("credential = await service._mint(provider)") == {"_mint"}
    assert _calls_in("async with out_of_turn_spend(run, owner, route): ...") == {
        "out_of_turn_spend"
    }


def test_every_module_opening_an_accounting_is_declared_once() -> None:
    declared = set(DECISION_FILERS) | set(NOT_A_TURN)
    assert not set(DECISION_FILERS) & set(NOT_A_TURN), "declared twice"
    openers = _modules_calling(OPENERS)
    assert openers - declared == set(), "an accounting nobody said who files"
    assert declared - openers == set(), "a declaration for a module that opens none"


@pytest.mark.parametrize("module", sorted(DECISION_FILERS))
def test_every_named_filer_calls_a_decision_door(module: str) -> None:
    filers = DECISION_FILERS[module]
    assert filers, "a declaration naming no filer certifies a gap"
    for filer in filers:
        assert _called(filer) & DOORS, f"{filer} files nothing in the decision register"


@pytest.mark.parametrize("module", sorted(NOT_A_TURN))
def test_every_run_that_is_not_a_turn_says_why(module: str) -> None:
    assert len(NOT_A_TURN[module].split()) >= 12, "a reason, not a label"


def test_every_module_opening_a_voice_connection_on_the_persons_key_is_declared() -> None:
    openers = _modules_calling(VOICE_OPENERS)
    assert openers, "the door is gone or renamed: this guard would hold nothing"
    declared = set(VOICE_CONNECTION_FILERS)
    assert openers - declared == set(), "a voice connection nobody said who files"
    assert declared - openers == set(), "a declaration for a module that opens none"


@pytest.mark.parametrize("module", sorted(VOICE_CONNECTION_FILERS))
def test_every_named_voice_filer_calls_a_decision_door(module: str) -> None:
    filers = VOICE_CONNECTION_FILERS[module]
    assert filers, "a declaration naming no filer certifies a gap"
    for filer in filers:
        assert _called(filer) & DOORS, f"{filer} files nothing in the decision register"

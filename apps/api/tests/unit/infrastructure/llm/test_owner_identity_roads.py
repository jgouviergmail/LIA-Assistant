"""Every module that calls a model says what it is told of who the person is (ADR-412).

On 2026-12-08 a proactive discussion told the account owner that a friend had sent them
the landing page THEY had sent: no model call about the person was told who the person
was. Which calls must be told cannot be read from a file — the block may reach a prompt
through a builder two modules away — so it is declared (``OWNER_IDENTITY_ROADS``), keyed
like ``LLM_SPEND_ROADS``, and this guard holds the declaration complete and true:

- every module that calls a model declares a road, and no declaration outlives one;
- a ``STATED`` road names builders, and each of them renders the block;
- a ``PROJECTED`` road names the module holding its projection;
- an ``OUTWARD`` or ``UNNEEDED`` module never renders the block itself;
- no module renders the block unless a ``STATED`` road names it;
- every reason is long enough to be checked against the module it describes;
- who the person is never enters the graph state, so never a checkpoint: the
  checkpoints are not encrypted, and the phone number is encrypted at rest in ``users``.

Each check is a pure function proved on a failing fixture: a guard that runs for no
failing case guards nothing.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path

import pytest

from src.infrastructure.llm.identity_roads import (
    OWNER_IDENTITY_ROADS,
    IdentityDeclaration,
    IdentityRoad,
)
from src.infrastructure.llm.spend_roads import LLM_SPEND_ROADS

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
#: The renderer itself.
_RENDERER = "owner_identity_block"
_RENDERER_HOME = "infrastructure/owner_identity.py"
#: The fewest words a reason may take and still be checked.
_REASON_MIN_WORDS = 8
#: The key the identity would take in a graph state, which it must never take.
_STATE_KEY = "owner_identity"


@cache
def _tree(relative: str) -> ast.AST | None:
    path = _SRC / relative
    if not path.is_file():
        return None
    return ast.parse(path.read_text(encoding="utf-8"))


def _calls(tree: ast.AST, name: str) -> bool:
    """Whether a tree CALLS ``name`` (an AST call, never a mention)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if called == name:
                return True
    return False


def _renders(relative: str) -> bool:
    tree = _tree(relative)
    return tree is not None and _calls(tree, _RENDERER)


def _exists(relative: str) -> bool:
    return (_SRC / relative).is_file()


@cache
def _renderers() -> frozenset[str]:
    """Every module of ``src`` that calls the renderer, but its own home."""
    found = set()
    for path in _SRC.rglob("*.py"):
        relative = path.relative_to(_SRC).as_posix()
        if relative != _RENDERER_HOME and _renders(relative):
            found.add(relative)
    return frozenset(found)


def _road_defects(
    roads: Mapping[str, IdentityDeclaration],
    renders: Callable[[str], bool],
    exists: Callable[[str], bool],
) -> list[str]:
    """What a declaration says that its modules do not do."""
    defects = []
    for module, declared in roads.items():
        if declared.road in {IdentityRoad.STATED, IdentityRoad.PROJECTED} and not declared.via:
            defects.append(f"{module}: a {declared.road.value} road names no module")
        defects.extend(f"{module}: {via} does not exist" for via in declared.via if not exists(via))
        if declared.road is IdentityRoad.STATED:
            defects.extend(
                f"{module}: {via} never renders the block"
                for via in declared.via
                if exists(via) and not renders(via)
            )
        if declared.road in {IdentityRoad.OUTWARD, IdentityRoad.UNNEEDED} and renders(module):
            defects.append(f"{module}: a {declared.road.value} module renders the block")
        if len(declared.reason.split()) < _REASON_MIN_WORDS:
            defects.append(f"{module}: a reason too thin to be checked")
    return defects


def _orphan_renderers(
    roads: Mapping[str, IdentityDeclaration], renderers: frozenset[str]
) -> set[str]:
    """Modules that render the block though no stated road names them."""
    named = {
        via
        for declared in roads.values()
        if declared.road is IdentityRoad.STATED
        for via in declared.via
    }
    return set(renderers) - named


def _touches_state_key(tree: ast.AST) -> bool:
    """Whether a tree reads or writes ``x[...]`` / ``x.get(...)`` under the identity's key."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            key = node.slice
            if isinstance(key, ast.Constant) and key.value == _STATE_KEY:
                return True
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "attr", None) == "get"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == _STATE_KEY
        ):
            return True
    return False


class TestEveryModelCallSaysWhatItIsToldOfThePerson:
    def test_every_model_calling_module_declares_a_road(self) -> None:
        assert set(OWNER_IDENTITY_ROADS) == set(LLM_SPEND_ROADS), (
            f"undeclared: {sorted(set(LLM_SPEND_ROADS) - set(OWNER_IDENTITY_ROADS))}; "
            f"stale: {sorted(set(OWNER_IDENTITY_ROADS) - set(LLM_SPEND_ROADS))}"
        )

    def test_every_declaration_is_what_its_modules_do(self) -> None:
        defects = _road_defects(OWNER_IDENTITY_ROADS, _renders, _exists)
        assert not defects, "\n".join(defects)

    def test_no_module_renders_the_block_unless_a_stated_road_names_it(self) -> None:
        orphans = _orphan_renderers(OWNER_IDENTITY_ROADS, _renderers())
        assert not orphans, f"rendering the block with no stated road naming it: {orphans}"

    def test_who_the_person_is_never_enters_a_checkpoint(self) -> None:
        """The run's context carries it (``runtime_owner_identity``), read for each run."""
        from src.domains.agents.models import MessagesState

        keys = MessagesState.__required_keys__ | MessagesState.__optional_keys__
        assert _STATE_KEY not in keys, "the graph state declares the identity: checkpointed"
        touching = set()
        for path in _SRC.rglob("*.py"):
            relative = path.relative_to(_SRC).as_posix()
            tree = _tree(relative)
            if tree is not None and _touches_state_key(tree):
                touching.add(relative)
        assert not touching, f"keyed by the identity's state key: {touching}"


class TestAFalseDeclarationIsRefused:
    """Each check, on the failing case it exists for."""

    _REASON = "a reason written long enough to be checked against its module"

    def _declared(self, road: IdentityRoad, via: tuple[str, ...] = ()) -> IdentityDeclaration:
        return IdentityDeclaration(road, self._REASON, via)

    def test_a_stated_road_whose_builder_never_renders(self) -> None:
        roads = {"m.py": self._declared(IdentityRoad.STATED, ("builder.py",))}
        assert _road_defects(roads, lambda _: False, lambda _: True)

    def test_a_road_naming_no_module_or_a_missing_one(self) -> None:
        bare = {"m.py": self._declared(IdentityRoad.PROJECTED)}
        missing = {"m.py": self._declared(IdentityRoad.PROJECTED, ("gone.py",))}
        assert _road_defects(bare, lambda _: False, lambda _: True)
        assert _road_defects(missing, lambda _: False, lambda _: False)

    @pytest.mark.parametrize("road", [IdentityRoad.OUTWARD, IdentityRoad.UNNEEDED])
    def test_an_outward_or_unneeded_module_that_renders(self, road: IdentityRoad) -> None:
        roads = {"m.py": self._declared(road)}
        assert _road_defects(roads, lambda module: module == "m.py", lambda _: True)

    def test_a_thin_reason(self) -> None:
        roads = {"m.py": IdentityDeclaration(IdentityRoad.UNNEEDED, "no identity")}
        assert _road_defects(roads, lambda _: False, lambda _: True)

    def test_a_renderer_no_road_names(self) -> None:
        roads = {"m.py": self._declared(IdentityRoad.STATED, ("builder.py",))}
        assert _orphan_renderers(roads, frozenset({"builder.py", "elsewhere.py"})) == {
            "elsewhere.py"
        }

    def test_the_identity_keyed_into_a_state(self) -> None:
        read = ast.parse('state.get("owner_identity")')
        subscript = ast.parse('value = state["owner_identity"]')
        written = ast.parse('state["owner_identity"] = identity')
        other = ast.parse('state["user_language"] = language')
        assert _touches_state_key(read) and _touches_state_key(subscript)
        assert _touches_state_key(written) and not _touches_state_key(other)

    def test_a_true_declaration_passes(self) -> None:
        roads = {
            "m.py": self._declared(IdentityRoad.STATED, ("builder.py",)),
            "w.py": self._declared(IdentityRoad.OUTWARD),
        }
        assert not _road_defects(roads, lambda module: module == "builder.py", lambda _: True)

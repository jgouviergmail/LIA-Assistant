"""Record the real drafts the tests build, into ``real_drafts.json``.

The tests of the application operations build, through the production
preparation, the envelopes a person is really asked to approve. A declared card
is held to them (``test_declarations_are_tight``), so they are kept as a
corpus: per operation, the few envelopes that together say everything the
recorded ones say (which paths hold a value, which change, which closed value
they hold).

This is a pytest plugin, run on demand, in ONE process (no ``-n``), from
``apps/api``. The unit contract tests, then the integration tests on a real
database (which build the envelopes no unit test can)::

    python -m pytest tests/unit/domains/agents/application -o addopts="" \
        --ignore=tests/unit/domains/agents/application/cards \
        -p tests.unit.domains.agents.application.cards.record_real_drafts -q
    python -m pytest tests/integration -k application -o addopts="" --no-cov \
        -p tests.unit.domains.agents.application.cards.record_real_drafts -q

It listens at ONE door, the factory every envelope is built by
(``build_action_content``), and keeps the envelopes whose card reads. It never
listens where a card is rendered: the card tests render envelopes they reshaped
themselves, and a declaration proved on drafts its own tests made would prove
nothing — which is also why the card tests are left out of a recording. A run
ADDS to the corpus beside this file (delete the file to rebuild it from
nothing) and drops what today's application no longer accepts. Nothing is
recorded during a normal run.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from uuid import UUID

    from pydantic import BaseModel, JsonValue

    from src.domains.agents.application.draft_models import ApplicationActionDraftContent
    from src.domains.agents.application.operation_spec import ApplicationOperationSpec

CORPUS: Final = Path(__file__).with_name("real_drafts.json")

#: How many envelopes one operation keeps at most.
SHAPES_PER_OPERATION: Final = 5
#: Past this size an envelope is kept only when its operation has no smaller one
#: (a stress test's thousand sessions teach a card nothing a dozen do not).
ENVELOPE_MAX_CHARS: Final = 6000

#: A closed value, as an envelope spells one: its spelling is part of the shape
#: (a card says « blocked » and « active » differently), a free text's is not.
_CLOSED_VALUE: Final = re.compile(r"[a-z][a-z0-9_]{0,31}")

_RECORDED: dict[str, dict[str, str]] = {}
_READS: list[Callable[[dict[str, object]], bool]] = []


def _leaves(value: object, path: str = "") -> dict[str, object]:
    """Every leaf of an envelope side by its path (lists of things field by field)."""
    if isinstance(value, Mapping):
        found: dict[str, object] = {}
        for key, item in value.items():
            found.update(_leaves(item, f"{path}.{key}" if path else str(key)))
        return found
    if isinstance(value, list) and value and all(isinstance(item, Mapping) for item in value):
        fields: dict[str, list[object]] = {}
        for item in value:
            for sub, leaf in _leaves(item, f"{path}[*]").items():
                fields.setdefault(sub, []).append(leaf)
        return dict(fields)
    return {path: value}


def _said(where: str, value: object) -> str:
    """What one leaf teaches a card: that it holds a value (which closed one), or nothing.

    A side that names a leaf to say nothing is there is a shape of its own: a
    card may read it (« nothing learned yet »).
    """
    if value in (None, "", [], {}):
        return f"{where}:nothing"
    if isinstance(value, bool):
        return f"{where}={str(value).lower()}"
    if isinstance(value, int | float):
        return f"{where}:{'zero' if value == 0 else 'positive' if value > 0 else 'negative'}"
    if isinstance(value, str) and _CLOSED_VALUE.fullmatch(value):
        return f"{where}={value}"
    return where


def shape_of(content: Mapping[str, object]) -> str:
    """What makes two envelopes of one operation teach a card the same thing.

    Args:
        content: A draft's content.

    Returns:
        A signature: the leaves each side — and the command, which a card reads
        too — holds a value for (a closed value by its spelling, a number by
        its sign), and the paths that differ.
    """
    before, after = _leaves(content.get("before")), _leaves(content.get("after"))
    command = _leaves(content.get("intent"))
    held = {
        _said(f"{side}:{path}", value)
        for side, leaves in (("before", before), ("after", after), ("command", command))
        for path, value in leaves.items()
    }
    changed = {
        f"changed:{path}"
        for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    }
    return json.dumps(sorted(held | changed))


def record(content: object) -> None:
    """Keep one real envelope, the smallest of its shape.

    Args:
        content: What a test built at the factory, or handed to the card's door.
    """
    if not isinstance(content, dict) or not all(reads(content) for reads in _READS):
        return
    text = json.dumps(content, ensure_ascii=False, sort_keys=True)
    shapes = _RECORDED.setdefault(str(content["operation_id"]), {})
    shape = shape_of(content)
    if shape not in shapes or len(text) < len(shapes[shape]):
        shapes[shape] = text


def _covering(shapes: Mapping[str, str]) -> list[str]:
    """The fewest envelopes that together say everything these shapes say (greedy)."""
    said = {shape: set(json.loads(shape)) for shape in shapes}
    chosen: list[str] = []
    covered: set[str] = set()
    while len(chosen) < SHAPES_PER_OPERATION:
        left = [shape for shape in said if shape not in chosen]
        if not left:
            break
        best = max(left, key=lambda shape: (len(said[shape] - covered), -len(shapes[shape]), shape))
        if not said[best] - covered:
            break
        chosen.append(best)
        covered |= said[best]
    return sorted((shapes[shape] for shape in chosen), key=lambda text: (len(text), text))


def kept(recorded: Mapping[str, Mapping[str, str]]) -> dict[str, list[str]]:
    """The corpus as it is written: per operation, its covering envelopes, as JSON.

    Args:
        recorded: Per operation, the smallest envelope (as JSON) of each shape.

    Returns:
        Per operation, in order, the envelopes kept.
    """
    corpus: dict[str, list[str]] = {}
    for operation, shapes in sorted(recorded.items()):
        bounded = {shape: text for shape, text in shapes.items() if len(text) <= ENVELOPE_MAX_CHARS}
        if not bounded:
            smallest = min(shapes, key=lambda shape: (len(shapes[shape]), shape))
            bounded = {smallest: shapes[smallest]}
        corpus[operation] = _covering(bounded)
    return corpus


def written(corpus: Mapping[str, list[str]]) -> str:
    """The corpus file: one operation per block, one envelope per line."""
    blocks = [
        f' "{operation}": [\n' + ",\n".join(f"  {text}" for text in envelopes) + "\n ]"
        for operation, envelopes in corpus.items()
    ]
    return "{\n" + ",\n".join(blocks) + "\n}\n"


def _rebind(original: object, replacement: object) -> None:
    """Point every module that already imported ``original`` at ``replacement``."""
    for module in list(sys.modules.values()):
        for name, value in list(getattr(module, "__dict__", {}).items()):
            if value is original:
                setattr(module, name, replacement)


def pytest_configure(config: pytest.Config) -> None:
    from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
    from src.domains.agents.application import action_preparation, draft_rendering
    from src.domains.agents.drafts.card_spec import Note

    door = draft_rendering.render_application_preview
    factory = action_preparation.build_action_content
    labels = DRAFT_PREVIEW_LABELS["fr"]
    unavailable = [Note(labels["application_unavailable"])]

    def reads(content: dict[str, object]) -> bool:
        """Whether today's application draws this envelope's card (a forged one is refused)."""
        try:
            return door(content, labels, lambda value: value or "") != unavailable
        except Exception:  # noqa: BLE001 - an envelope the door cannot read is no real draft
            return False

    _READS[:] = [reads]
    if CORPUS.exists():
        # A run adds to what is kept, and drops what the application no longer accepts.
        for envelopes in json.loads(CORPUS.read_text(encoding="utf-8")).values():
            for envelope in envelopes:
                record(envelope)

    def recording_factory(
        actor_id: UUID,
        spec: ApplicationOperationSpec,
        intent: BaseModel,
        before: dict[str, JsonValue],
        after: dict[str, JsonValue],
        *,
        command_id: UUID | None = None,
    ) -> ApplicationActionDraftContent:
        envelope = factory(actor_id, spec, intent, before, after, command_id=command_id)
        record(envelope.model_dump(mode="json"))
        return envelope

    _rebind(factory, recording_factory)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _RECORDED:
        CORPUS.write_text(written(kept(_RECORDED)), encoding="utf-8", newline="\n")

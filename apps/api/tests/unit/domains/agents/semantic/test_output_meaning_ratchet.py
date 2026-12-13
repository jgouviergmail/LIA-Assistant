"""Shrink-only: no new typed output without a meaning, on the whole catalogue (ADR-335).

ADR-335 amendment 2026-12-06. A typed output means what the ontology relates from
its owner — a card's entity, a copy's class-typed container, the tool's
``result_class``. The boot already refuses an output of a type a role accepts with
no meaning; the other typed outputs without one (aggregates, activity figures,
mailbox settings) are listed in ``output_meaning_baseline.json``, and the list only
shrinks: a new output must say what it means, and one that gains a meaning leaves.

Measured on the catalogue every gate open, as the boot step mounts it: the default
settings leave whole families out (Media, Peers, Telephony, Diagnostics).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit.infrastructure.startup.test_boot_step_every_gate_open import catalogue_gates

pytestmark = pytest.mark.unit

API_ROOT = Path(__file__).resolve().parents[5]
BASELINE = Path(__file__).with_name("output_meaning_baseline.json")
_MARK = "MEANINGLESS|"
_CENSUS = """
import asyncio, json
from unittest.mock import AsyncMock, MagicMock, patch
from src.infrastructure.startup import agents as boot_step
with patch("src.domains.agents.context.get_tool_context_store", AsyncMock(return_value=None)):
    registry = asyncio.run(boot_step.init_agent_registry(None, MagicMock()))
from src.domains.agents.semantic.ontology_links import loaded_ontology
from src.domains.agents.semantic.semantic_type import is_semantic_pivot
from src.domains.agents.semantic.source_grounding import output_meaning
ontology = loaded_ontology()
def is_class(name):
    definition = ontology.get(name)
    return definition is not None and bool(definition.properties)
rows = sorted(
    f"{manifest.name}:{output.path}:{output.semantic_type}"
    for manifest in registry.list_tool_manifests() if manifest.mcp_origin is None
    for output in manifest.outputs
    if output.semantic_type and is_semantic_pivot(output.semantic_type)
    and not is_class(output.semantic_type)
    and output_meaning(manifest, output, ontology) is None
)
print("MEANINGLESS|" + json.dumps(rows))
"""


@pytest.fixture(scope="module")
def meaningless() -> set[str]:
    """Typed outputs without meaning on the catalogue every gate open, fresh process."""
    gates = sorted(catalogue_gates())
    completed = subprocess.run(
        [sys.executable, "-c", _CENSUS],
        cwd=API_ROOT,
        env={**os.environ, **{gate.upper(): "true" for gate in gates}},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    line = next((row for row in completed.stdout.splitlines() if row.startswith(_MARK)), None)
    assert line is not None, (completed.stdout + completed.stderr)[-3000:]
    return set(json.loads(line.removeprefix(_MARK)))


def test_no_new_typed_output_without_a_meaning(meaningless: set[str]) -> None:
    baseline = set(json.loads(BASELINE.read_text(encoding="utf-8"))["outputs"])
    added = sorted(meaningless - baseline)
    assert not added, (
        "These typed outputs mean nothing the ontology relates: type their container "
        "with its class (collection_output(..., of=...)), declare the tool's result_class, "
        f"or type them Text when they carry no value a role could take: {added}"
    )


def test_an_output_that_gained_a_meaning_leaves_the_list(meaningless: set[str]) -> None:
    baseline = set(json.loads(BASELINE.read_text(encoding="utf-8"))["outputs"])
    stale = sorted(baseline - meaningless)
    assert not stale, f"Remove from output_meaning_baseline.json (they mean something now): {stale}"

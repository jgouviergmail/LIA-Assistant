"""A recorded model spend names the slot it was made for.

``token_usage_logs.llm_type`` is what the statistics group a spend by. A recorder that
does not pass it files its spend under « no slot »: measured on a development instance
on 2026-12-10, 10 742 of the 31 719 rows of the last thirty days carried none, among
them every memory, interest and open-loop extraction.

The spend has two recording doors, ``TrackingContext.record_node_tokens`` and
``track_proactive_tokens``. This guard reads every call of either under ``src`` (AST,
never a name search) and refuses one that passes no ``llm_type``, unless its module is:

- **exempt**, with the reason no slot exists for it (an embedding is not a chat slot);
- **owed**: a recorder not migrated yet, with the exact number of calls it still owes.
  The list is shrink-only: a module that names its slot leaves it, and a new recorder
  cannot join it.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[2] / "src"
DOORS = frozenset({"record_node_tokens", "track_proactive_tokens"})

#: Modules whose calls have no slot to name, each with the reason.
EXEMPT: dict[str, str] = {
    "infrastructure/llm/embedding_context.py": (
        "an embedding call: no chat slot exists for it, its node name says the operation"
    ),
}

#: Recorders that still file their spend with no slot: module → calls owed. Shrink-only.
OWED: dict[str, int] = {
    "domains/agents/graphs/base_agent_builder.py": 1,
    "domains/briefing/llm.py": 1,
    "domains/heartbeat/billing.py": 1,
    "domains/interests/telling.py": 1,
    "domains/meetings/costs.py": 1,
    "domains/meetings/regeneration.py": 1,
    "domains/psyche/billing.py": 1,
    "domains/telephony/synthesis_usage.py": 1,
    "domains/user_mcp/description_generation.py": 1,
    "infrastructure/proactive/runner.py": 1,
    "infrastructure/proactive/tracking.py": 1,
    "infrastructure/scheduler/interest_subject_clustering.py": 1,
    "infrastructure/scheduler/peer_message_delivery.py": 1,
    "infrastructure/scheduler/reminder_billing.py": 1,
}


def _door(call: ast.Call) -> str | None:
    """The recording door a call reaches, or None."""
    target = call.func
    name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
    return name if name in DOORS else None


def _names_its_slot(call: ast.Call) -> bool:
    """Whether a call passes ``llm_type``, or forwards keywords that may carry it."""
    return any(keyword.arg in ("llm_type", None) for keyword in call.keywords)


def slotless_calls(source: str) -> list[int]:
    """Lines of the calls of a recording door that pass no slot.

    Args:
        source: A module's source.

    Returns:
        The line of each such call, in order.
    """
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and _door(node) and not _names_its_slot(node)
    ]


def _measured() -> Counter[str]:
    found: Counter[str] = Counter()
    for path in sorted(SRC.rglob("*.py")):
        calls = slotless_calls(path.read_text(encoding="utf-8"))
        if calls:
            found[path.relative_to(SRC).as_posix()] = len(calls)
    return found


class TestTheGuardReadsCalls:
    def test_a_call_with_no_slot_is_found_whatever_its_receiver(self) -> None:
        source = (
            "async def run(tracker):\n"
            "    await tracker.record_node_tokens(node_name='x', model_name='m')\n"
            "    await track_proactive_tokens(user_id=1, task_type='t')\n"
            "    await tracking.track_proactive_tokens(user_id=1, task_type='t')\n"
        )
        assert slotless_calls(source) == [2, 3, 4]

    def test_a_call_naming_or_forwarding_its_slot_is_not(self) -> None:
        source = (
            "async def run(tracker, options):\n"
            "    await tracker.record_node_tokens(node_name='x', llm_type='memory_extraction')\n"
            "    await track_proactive_tokens(user_id=1, llm_type=slot)\n"
            "    await tracker.record_node_tokens(node_name='x', **options)\n"
        )
        assert slotless_calls(source) == []

    def test_a_name_in_a_comment_or_a_string_is_no_call(self) -> None:
        source = (
            "# tracker.record_node_tokens(node_name='x')\n"
            "DOC = 'call track_proactive_tokens(user_id=1)'\n"
            "def record_node_tokens(self, node_name): ...\n"
        )
        assert slotless_calls(source) == []


class TestEveryRecordedSpendNamesItsSlot:
    def test_no_recorder_files_a_spend_without_its_slot(self) -> None:
        measured = _measured()
        new = {
            module: count
            for module, count in measured.items()
            if module not in EXEMPT and count > OWED.get(module, 0)
        }
        assert not new, (
            f"recorder(s) filing a model spend with no slot: {new} — pass llm_type (the "
            "LLM_TYPES_REGISTRY key the call was made for) to record_node_tokens / "
            "track_proactive_tokens; never extend OWED"
        )

    def test_the_owed_list_only_shrinks(self) -> None:
        measured = _measured()
        stale = {
            module: (owed, measured.get(module, 0))
            for module, owed in OWED.items()
            if measured.get(module, 0) < owed
        }
        assert not stale, (
            f"recorder(s) now naming their slot: {stale} (owed, measured) — lower or "
            "remove their entry in OWED"
        )

    def test_an_exemption_names_a_module_that_still_records(self) -> None:
        measured = _measured()
        idle = sorted(module for module in EXEMPT if module not in measured)
        assert not idle, f"exempt module(s) with no slotless call left: {idle}"
        assert not set(EXEMPT) & set(OWED)

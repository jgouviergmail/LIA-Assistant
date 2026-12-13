"""What the journal keeps of a run, written and read back (ADR-408).

``GateVerdict.content`` writes it; ``RunContent`` reads it for the
administration, and ``outcome_text`` reads the same stored form for the person.
A field added on one side only would be lost between a run and its journal.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.agents.devops.outcome_text import commands_of
from src.domains.devops.verdict import GateVerdict, RunContent, read_content

pytestmark = pytest.mark.unit

_VERDICT: dict[str, Any] = {
    "t": "verdict",
    "status": "failed",
    "error_code": "timeout",
    "report": "Stopped before the end.",
    "session_id": "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01",
    "commands": [
        {"command": "docker ps", "description": "List the containers", "outcome": "ran"},
        {"command": "docker restart lia-api-prod", "description": "Restart", "outcome": "refused"},
        {"command": "sudo poweroff", "description": "", "outcome": "refused"},
    ],
    "denied": [
        {
            "command": "docker restart lia-api-prod",
            "description": "Restart",
            "approvable": True,
            "rule": None,
            "why": None,
        },
        {
            "command": "sudo poweroff",
            "description": "",
            "approvable": False,
            "rule": "host-power-off",
            "why": "Powering the host off is never approvable.",
        },
    ],
    "refused_tools": ["WebFetch"],
    "duration_ms": 300_000,
    "cli_version": "2.1.287",
    "model": "m",
    "stderr_tail": "warning: slow network",
    "selftest": {"passed": False, "checks": {"hard_refused": True}, "not_attempted": ["uptime"]},
}


def test_what_a_verdict_stores_is_read_back_whole() -> None:
    stored = GateVerdict.model_validate(_VERDICT).content()

    content = read_content(stored)

    assert content is not None and content.model_dump(mode="json") == stored
    assert set(stored) == set(RunContent.model_fields), "a stored field nobody reads back"
    assert content.report == "Stopped before the end."
    assert [entry.outcome for entry in content.commands] == ["ran", "refused", "refused"]
    assert content.refused_tools == ("WebFetch",) and content.stderr_tail == "warning: slow network"
    assert content.selftest is not None and content.selftest.not_attempted == ("uptime",)


def test_a_run_with_no_verdict_reads_as_an_empty_content() -> None:
    content = read_content({})

    assert content == RunContent()
    assert content is not None
    assert (content.report, content.commands, content.denied, content.selftest) == (
        "",
        (),
        (),
        None,
    )


def test_a_stored_content_of_another_shape_is_said_unreadable_never_read_as_empty() -> None:
    """A journal row another build wrote must open — and say its words cannot be read,
    which is not « this run returned nothing »."""
    assert read_content({"commands": "docker ps", "denied": [{"approvable": "perhaps"}]}) is None


def test_the_person_and_the_administration_read_the_same_refused_commands() -> None:
    stored = GateVerdict.model_validate(_VERDICT).content()

    content = read_content(stored)

    assert content is not None
    for approvable in (True, False):
        by_key = [entry["command"] for entry in commands_of(stored, approvable=approvable)]
        typed = [entry.command for entry in content.denied if entry.approvable is approvable]
        assert by_key == typed and by_key

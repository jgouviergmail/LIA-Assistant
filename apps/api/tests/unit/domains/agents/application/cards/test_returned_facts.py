"""What an act RETURNS is read on its result card, as its view declares (ADR-410).

A confirmed psyche summary is paid for and written: when a turn did nothing but
the confirmed act, its result card IS the answer, so a summary the card does not
read is never seen. The application channel is ``CARD`` (``drafts/result_channel``):
everything to read is a declared field — of the act, or of what it returned. Only
what a view declares is said, and on a success alone: a returned token never is.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from src.core.i18n import language_scope
from src.domains.agents.application.outcomes import (
    ApplicationExecutionOutcome,
    ApplicationPhase,
)
from src.domains.agents.drafts.card_spec import Block, PreviewLine, Row
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.drafts.result_renderer import describe_execution_result
from src.domains.agents.services.draft_execution_result import DraftExecutionResult
from tests.unit.domains.agents.application.cards.drafts import recorded

pytestmark = pytest.mark.unit

SUMMARY = "Je me sens **posée** ces jours-ci.\n\nMon énergie remonte."


def _lines(
    operation: str, values: Mapping[str, object], *, success: bool = True
) -> tuple[PreviewLine, ...]:
    """The result card's lines of one confirmed operation that returned ``values``."""
    outcome = ApplicationExecutionOutcome.model_validate(
        {
            "success": success,
            "phase": ApplicationPhase.COMMITTED if success else ApplicationPhase.CONFLICT,
            "committed": success,
            "values": dict(values),
            "error_code": None if success else "CONFLICT",
        }
    ).model_dump(mode="json")
    record = DraftExecutionResult(
        success,
        "draft-1",
        "application_action",
        DraftAction.CONFIRM.value,
        result_data=outcome,
        error=None if success else "Ce n'est plus d'actualité.",
        user_language="fr",
        draft_content=recorded(operation),
    )
    with language_scope("fr"):
        spec = describe_execution_result(record.to_agent_result())
    assert spec is not None
    return spec.lines


def _said(lines: tuple[PreviewLine, ...]) -> list[tuple[str, str]]:
    said: list[tuple[str, str]] = []
    for line in lines:
        if isinstance(line, Row):
            said.append((line.label, str(line.value)))
        elif isinstance(line, Block):
            said.append((line.label, line.text))
    return said


def test_a_summary_written_is_read_whole_without_its_marks() -> None:
    values = {"psyche_summary": {"summary": SUMMARY, "state_present": True, "language": "fr"}}
    said = dict(_said(_lines("psyche.summary", values)))
    assert said["Résumé"] == "Je me sens posée ces jours-ci.\n\nMon énergie remonte."


@pytest.mark.parametrize(
    ("success", "count", "rows"),
    [
        (True, 4, [("Test de connexion", "Connexion réussie"), ("Outils", "4")]),
        (False, 0, [("Test de connexion", "Échec de la connexion")]),
    ],
    ids=["reached", "refused"],
)
def test_a_connection_test_says_its_verdict_and_what_it_found(
    success: bool, count: int, rows: list[tuple[str, str]]
) -> None:
    values = {
        "personal_mcp_connection": {
            "server_id": "0b6f3c52-7a1e-4d2f-9c8b-5e4a3d2c1b0a",
            "connection_success": success,
            "status": "active" if success else "error",
            "tool_count": count,
            "domain_description": None,
            "last_connected_at": None,
            "error_kind": None if success else "TIMEOUT",
        }
    }
    said = _said(_lines("personal_mcp.connection.test", values))
    assert said[-len(rows) :] == rows
    assert "TIMEOUT" not in str(said), "an error's code is never a card's words"


def test_a_consolidation_counts_the_changes_it_made() -> None:
    values = {"journal_consolidation": {"actions_applied": 3, "status": "success"}}
    said = dict(_said(_lines("journals.consolidate", values)))
    assert said["Modifications apportées"] == "3"


def test_a_returned_value_it_cannot_read_never_takes_the_facts_with_it() -> None:
    """An unreadable summary is left out; what the person confirmed is still listed."""
    values = {"psyche_summary": {"summary": 42, "state_present": True, "language": "fr"}}
    said = dict(_said(_lines("psyche.summary", values)))
    assert "Résumé" not in said
    assert said["Langue"]


def test_what_a_failed_act_returned_is_never_read() -> None:
    values = {"psyche_summary": {"summary": SUMMARY, "state_present": True, "language": "fr"}}
    said = dict(_said(_lines("psyche.summary", values, success=False)))
    assert "Résumé" not in said


def test_a_returned_secret_no_view_declares_is_never_read() -> None:
    token = "lia_sms_0123456789abcdef"  # gitleaks:allow — a token nobody issued
    values = {"ingestion_token": {"token": token, "name": "iPhone"}}
    lines = _lines("sms_token.create", values)
    assert token not in str(lines)

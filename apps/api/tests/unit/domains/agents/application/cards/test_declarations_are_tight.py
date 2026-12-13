"""A declared card is held to real drafts: nothing declared that no draft needs.

A view is data, and data rots silently: a fact whose path nothing holds says
nothing and nobody sees it, a hidden path the envelope no longer carries keeps
a stale excuse. Every declaration is therefore read against the real drafts
its operation brings (``corpus.real_drafts``):

- a declared operation brings at least one real draft, and its card reads;
- every fact is said by at least one of them;
- every consequence is warned of by at least one of them;
- every hidden path is needed by at least one of them (without it, the change
  it covers would be owed), and a removal declares none.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.core.i18n import Language
from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS, get_draft_preview_labels
from src.domains.agents.application.cards.engine import read_card
from src.domains.agents.application.cards.model import CardContext, CardReading, Nature, View
from src.domains.agents.application.cards.registry import OPERATION_VIEWS
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.drafts.card_spec import Note
from src.domains.agents.drafts.dates import draft_datetime_formatter
from tests.unit.domains.agents.application.cards.corpus import real_drafts
from tests.unit.domains.agents.application.cards.drafts import READER_ZONE

pytestmark = pytest.mark.unit

DRAFTS = real_drafts()
CONTEXT = CardContext(
    labels=get_draft_preview_labels("fr"),
    format_dt=draft_datetime_formatter(READER_ZONE, "fr"),
    language="fr",
    timezone=READER_ZONE,
)
DECLARED = sorted(OPERATION_VIEWS)
DETAILED = sorted(operation for operation, view in OPERATION_VIEWS.items() if not view.flat)


def _readings(operation: str, view: View) -> list[CardReading]:
    """What a view reads from every real draft of its operation."""
    readings = []
    for draft in DRAFTS[operation]:
        before, after, command = draft["before"], draft["after"], draft["intent"]
        assert isinstance(before, dict) and isinstance(after, dict) and isinstance(command, dict)
        readings.append(read_card(view, before, after, CONTEXT, command=command))
    return readings


def test_every_declared_operation_brings_a_real_draft() -> None:
    assert [operation for operation in DECLARED if not DRAFTS.get(operation)] == []


@pytest.mark.parametrize("operation", DECLARED)
@pytest.mark.parametrize("language", list(DRAFT_PREVIEW_LABELS))
def test_the_card_of_every_real_draft_reads_in_every_language(
    operation: str, language: Language
) -> None:
    unavailable = Note(DRAFT_PREVIEW_LABELS[language]["application_unavailable"])
    format_dt = draft_datetime_formatter(READER_ZONE, language)
    for draft in DRAFTS[operation]:
        lines = render_application_preview(draft, DRAFT_PREVIEW_LABELS[language], format_dt)
        assert unavailable not in lines and len(lines) >= 2


@pytest.mark.parametrize("operation", DETAILED)
def test_every_declared_fact_is_said_by_some_real_draft(operation: str) -> None:
    view = OPERATION_VIEWS[operation]
    for fact in view.facts:
        alone = replace(view, facts=(fact,), consequences=())
        said = [reading.lines for reading in _readings(operation, alone)]
        assert any(said), f"{operation}: no real draft says the fact at {fact.path}"


@pytest.mark.parametrize("operation", DECLARED)
def test_every_consequence_is_warned_of_by_some_real_draft(operation: str) -> None:
    view = OPERATION_VIEWS[operation]
    for consequence in view.consequences:
        alone = replace(view, consequences=(consequence,))
        warned = [reading.consequences for reading in _readings(operation, alone)]
        assert any(
            warned
        ), f"{operation}: no real draft triggers {consequence.label} at {consequence.path}"


@pytest.mark.parametrize("operation", DETAILED)
def test_every_hidden_path_is_needed_by_some_real_draft(operation: str) -> None:
    view = OPERATION_VIEWS[operation]
    if view.nature is Nature.DELETE:
        assert not view.hidden, "a removal names what goes: it has nothing to account for"
        return
    for path in view.hidden:
        without = replace(view, hidden={k: v for k, v in view.hidden.items() if k != path})
        owed = [reading.unaccounted for reading in _readings(operation, without)]
        assert any(owed), f"{operation}: no real draft needs {path} hidden"

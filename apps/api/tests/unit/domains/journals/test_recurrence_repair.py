"""A recurrence keeps the lines that can prove the rule and drops the earlier ones.

ADR-079 amendment 2026-12-22 (b). Measured that day, on one run of eighteen: a pass
confirmed a note of the pass before by citing its new line BESIDE the three lines the
note came from. The whole action was refused for the three, and the new line — a true
recurrence — was lost with them: the note never reached the bar.

A line said before the rule was written is a real line of the person, merely too old to
prove it: it is dropped and what remains is recorded (a repair, ADR-184). A line the
block never showed stays a refusal — nothing certifies a reading of nothing — and so
does a recurrence none of whose lines came after the rule.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from src.domains.journals.consolidation_output import MaintenanceOutput, parse_maintenance_output
from src.domains.journals.maintenance_actions import (
    admit_maintenance,
    repair_maintenance,
    validate_maintenance,
)
from src.domains.journals.models import JournalEntry
from src.domains.journals.recurrence import CitedExchange

pytestmark = pytest.mark.unit

WRITTEN = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


def _entry(*, level: str = "L0") -> JournalEntry:
    """An active entry written at ``WRITTEN`` (never persisted)."""
    content = "Observed: asked where a figure came from before quoting it (three discussions)."
    return JournalEntry(
        id=uuid4(),
        user_id=uuid4(),
        theme="user_observations",
        title="Sources before figures",
        content=content,
        mood="reflective",
        status="active",
        source="consolidation",
        char_count=len(content),
        level=level,
        confidence="low",
        evidence_count=0,
        contradiction_count=0,
        injection_count=0,
        revision=1,
        created_at=WRITTEN,
    )


def _said(hours_after_the_rule: float) -> CitedExchange:
    """A line of the person said that long after (or, negative, before) the rule was written."""
    return CitedExchange(uuid4(), WRITTEN + timedelta(hours=hours_after_the_rule), fresh=True)


#: What one pass's block showed: three lines the note came from, two said since.
BLOCK = {"x1": _said(-30), "x2": _said(-20), "x3": _said(-2), "x4": _said(5), "x5": _said(9)}


def _parse(*actions: dict[str, object]) -> MaintenanceOutput:
    output = parse_maintenance_output(json.dumps({"actions": list(actions)}))
    assert output.valid, output.error
    return output


def _recurrence(
    entry: JournalEntry, refs: list[str], *, outcome: str = "evidence", **fields: object
) -> dict[str, object]:
    return {
        "action": "update",
        "entry_id": str(entry.id),
        "recurrence_outcome": outcome,
        "recurrence_refs": refs,
        **fields,
    }


class TestARecurrenceKeepsWhatCanProveTheRule:
    def test_the_lines_a_note_came_from_are_dropped_and_the_later_one_recorded(self) -> None:
        """The measured case, as the model wrote it."""
        note = _entry()
        output = _parse(_recurrence(note, ["x1", "x3", "x2", "x4"]))

        repaired = repair_maintenance(output, [note], cited=BLOCK)

        [action] = repaired.actions
        assert (action.recurrence_refs, action.recurrence_outcome) == (["x4"], "evidence")
        validate_maintenance(repaired, [note], 800, cited=BLOCK)

    def test_the_lines_kept_stay_in_the_order_the_model_cited_them(self) -> None:
        note = _entry()
        output = _parse(_recurrence(note, ["x5", "x1", "x4"]))

        repaired = repair_maintenance(output, [note], cited=BLOCK)

        assert repaired.actions[0].recurrence_refs == ["x5", "x4"]

    def test_a_line_said_at_the_instant_the_rule_was_written_proves_nothing(self) -> None:
        note = _entry()
        block = {"x1": _said(0), "x2": _said(0.001)}
        output = _parse(_recurrence(note, ["x1", "x2"]))

        repaired = repair_maintenance(output, [note], cited=block)

        assert repaired.actions[0].recurrence_refs == ["x2"]

    def test_a_contradiction_is_read_the_same_way(self) -> None:
        rule = _entry(level="L1")
        output = _parse(_recurrence(rule, ["x2", "x5"], outcome="contradiction"))

        repaired = repair_maintenance(output, [rule], cited=BLOCK)

        [action] = repaired.actions
        assert (action.recurrence_refs, action.recurrence_outcome) == (["x5"], "contradiction")

    def test_what_the_action_asks_beside_its_lines_is_kept(self) -> None:
        rule = _entry(level="L1")
        output = _parse(_recurrence(rule, ["x3", "x4", "x5"], confidence="high"))

        repaired = repair_maintenance(output, [rule], cited=BLOCK)

        [action] = repaired.actions
        assert action.recurrence_refs == ["x4", "x5"]
        assert action.confidence is not None and action.confidence.value == "high"

    def test_the_other_actions_of_the_batch_are_untouched(self) -> None:
        note, rule = _entry(), _entry(level="L1")
        output = _parse(
            _recurrence(note, ["x1", "x4"]),
            {"action": "update", "entry_id": str(rule.id), "title": "A clearer title"},
        )

        repaired = repair_maintenance(output, [note, rule], cited=BLOCK)

        assert repaired.actions[0].recurrence_refs == ["x4"]
        assert repaired.actions[1] == output.actions[1]


class TestWhatStaysARefusal:
    def test_a_recurrence_none_of_whose_lines_came_after_the_rule(self) -> None:
        note, rule = _entry(), _entry(level="L1")
        output = _parse(
            _recurrence(note, ["x1", "x2", "x3"]),
            {"action": "update", "entry_id": str(rule.id), "title": "A clearer title"},
        )

        assert repair_maintenance(output, [note, rule], cited=BLOCK) is output
        with pytest.raises(ValueError, match="before it was written"):
            validate_maintenance(output, [note, rule], 800, cited=BLOCK)
        admitted = admit_maintenance(output, [note, rule], 800, cited=BLOCK)
        assert [action.entry_id for action in admitted.actions] == [str(rule.id)]

    def test_a_recurrence_citing_a_line_the_block_never_showed(self) -> None:
        """Dropping the unknown line would record a reading nothing certifies."""
        note = _entry()
        output = _parse(_recurrence(note, ["x1", "x4", "x9"]))

        assert repair_maintenance(output, [note], cited=BLOCK) is output
        with pytest.raises(ValueError, match="did not show"):
            validate_maintenance(output, [note], 800, cited=BLOCK)

    def test_an_earlier_line_nobody_left_out_is_still_refused_by_the_validation(self) -> None:
        """A caller that skips the repair records no line said before the rule."""
        note = _entry()
        output = _parse(_recurrence(note, ["x1", "x4"]))

        with pytest.raises(ValueError, match="before it was written"):
            validate_maintenance(output, [note], 800, cited=BLOCK)

    def test_a_recurrence_on_an_entry_the_journal_does_not_hold(self) -> None:
        note = _entry()
        output = _parse(_recurrence(_entry(), ["x1", "x4"]))

        assert repair_maintenance(output, [note], cited=BLOCK) is output
        with pytest.raises(ValueError, match="unknown maintenance entry"):
            validate_maintenance(output, [note], 800, cited=BLOCK)


class TestWhatNeedsNoRepair:
    def test_a_recurrence_whose_every_line_came_after_the_rule(self) -> None:
        note = _entry()
        output = _parse(_recurrence(note, ["x4", "x5"]))

        assert repair_maintenance(output, [note], cited=BLOCK) is output

    def test_a_pass_that_showed_no_block_repairs_nothing(self) -> None:
        """No reference exists to read: the refusal says so, as before."""
        note = _entry()
        output = _parse(_recurrence(note, ["x1", "x4"]))

        assert repair_maintenance(output, [note]) is output
        with pytest.raises(ValueError, match="did not show"):
            validate_maintenance(output, [note], 800)


class TestTheRepairIsSaid:
    def test_it_is_counted_under_its_own_name_without_a_word_of_the_journal(self) -> None:
        note = _entry()
        output = _parse(_recurrence(note, ["x1", "x2", "x4"]))

        with capture_logs() as logs:
            repair_maintenance(output, [note], cited=BLOCK)

        [line] = [
            log for log in logs if log["event"] == "journal_maintenance_abstractions_repaired"
        ]
        assert (line["repaired"], line["earlier_lines_dropped"]) == (1, 1)
        assert "figure" not in json.dumps(line, default=str).lower()

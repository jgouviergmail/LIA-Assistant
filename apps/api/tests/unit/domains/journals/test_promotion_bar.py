"""An observation becomes a directive on recorded evidence, never on an impression.

ADR-079 amendment 2026-12-22 (b). Measured that day with the real consolidation: one
pass after writing three observations, it promoted two of them to directives — one with
no new line of the person at all. A directive is injected into the very next turns, and
nothing but the model's judgement stood between a note and a rule.

What these tests pin, without a model:

- the consolidation promotes an observation only when its current words hold a recorded
  confirmation and no contradiction, or when it is the person's own correction;
- a promotion that ground does not carry is HELD — level and words stay — and the rest
  of the action applies;
- directive words written on an observation with no promotion asked are held the same
  way, whatever its evidence: a promotion is asked by its level (measured on three
  models, the same day);
- the validation refuses what the repair holds, so no caller can skip the bar;
- the prompt publishes the bar the service enforces, and the entry header says which
  observation is the person's own correction.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from src.domains.journals.cold_review import WRITTEN_AS_A_DIRECTIVE
from src.domains.journals.consolidation_entries import format_all_entries
from src.domains.journals.consolidation_output import MaintenanceOutput, parse_maintenance_output
from src.domains.journals.maintenance_actions import (
    admit_maintenance,
    repair_maintenance,
    validate_maintenance,
)
from src.domains.journals.models import JournalEntry
from src.domains.journals.prompt_builders import render_consolidation_prompt

pytestmark = pytest.mark.unit

WRITTEN = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
DIRECTIVE = "WHEN comparing options -> DO draw a table BECAUSE the person asked again."


def _entry(
    *,
    level: str = "L0",
    source: str = "consolidation",
    contradiction_count: int = 0,
    content: str = "Observed: asked for the comparison as a table (two discussions).",
) -> JournalEntry:
    """An active entry as the journal holds it (never persisted)."""
    return JournalEntry(
        id=uuid4(),
        user_id=uuid4(),
        theme="user_observations",
        title="Tables for comparisons",
        content=content,
        mood="reflective",
        status="active",
        source=source,
        char_count=len(content),
        level=level,
        confidence="medium",
        evidence_count=0,
        contradiction_count=contradiction_count,
        injection_count=0,
        revision=1,
        created_at=WRITTEN,
    )


def _parse(*actions: dict[str, object]) -> MaintenanceOutput:
    output = parse_maintenance_output(json.dumps({"actions": list(actions)}))
    assert output.valid, output.error
    return output


def _promotion(entry: JournalEntry, **fields: object) -> dict[str, object]:
    return {
        "action": "update",
        "entry_id": str(entry.id),
        "level": "L1",
        "title": "Tables when comparing",
        "content": DIRECTIVE,
        **fields,
    }


class TestAPromotionRestsOnRecordedEvidence:
    def test_an_observation_nobody_confirmed_keeps_its_level_and_its_words(self) -> None:
        note = _entry()
        output = _parse(_promotion(note, mood="curious"))

        repaired = repair_maintenance(output, [note], certified={})

        [action] = repaired.actions
        assert (action.level, action.content, action.title) == (None, None, None)
        # The rest of the action is the model's to ask.
        assert action.mood is not None and action.mood.value == "curious"
        validate_maintenance(repaired, [note], 800, certified={})

    def test_an_observation_confirmed_once_is_promoted_as_proposed(self) -> None:
        note = _entry()
        output = _parse(_promotion(note))
        certified = {str(note.id): 1}

        repaired = repair_maintenance(output, [note], certified=certified)

        assert repaired is output
        validate_maintenance(repaired, [note], 800, certified=certified)

    def test_a_confirmation_of_another_entry_carries_nothing(self) -> None:
        note, other = _entry(), _entry()
        output = _parse(_promotion(note))

        repaired = repair_maintenance(output, [note, other], certified={str(other.id): 3})

        assert repaired.actions[0].level is None

    def test_a_contradicted_observation_is_not_promoted_whatever_confirmed_it(self) -> None:
        note = _entry(contradiction_count=1)
        output = _parse(_promotion(note))

        repaired = repair_maintenance(output, [note], certified={str(note.id): 2})

        assert repaired.actions[0].level is None and repaired.actions[0].content is None

    def test_the_persons_own_correction_needs_no_recurrence(self) -> None:
        """Its ground is what the person wrote; the source is the server's, never a model's."""
        correction = _entry(source="user_correction")
        output = _parse(_promotion(correction))

        repaired = repair_maintenance(output, [correction], certified={})

        assert repaired is output
        validate_maintenance(repaired, [correction], 800, certified={})

    @pytest.mark.parametrize("source", ["conversation", "consolidation", "manual"])
    def test_no_other_origin_dispenses_an_observation_from_the_bar(self, source: str) -> None:
        note = _entry(source=source)
        output = _parse(_promotion(note))

        repaired = repair_maintenance(output, [note], certified={})

        assert repaired.actions[0].level is None

    def test_a_directive_is_not_an_observation_being_promoted(self) -> None:
        rule = _entry(level="L1", content="WHEN planning -> DO offer two options.")
        other = _entry(level="L1", content="WHEN reporting -> DO cite the source.")
        output = _parse(
            {"action": "update", "entry_id": str(rule.id), "level": "L1", "content": DIRECTIVE},
            {"action": "update", "entry_id": str(other.id), "mood": "curious"},
        )

        assert repair_maintenance(output, [rule, other], certified={}) is output

    def test_a_demotion_is_free(self) -> None:
        rule = _entry(level="L1", content="WHEN planning -> DO offer two options.")
        output = _parse({"action": "update", "entry_id": str(rule.id), "level": "L0"})

        assert repair_maintenance(output, [rule], certified={}) is output
        validate_maintenance(output, [rule], 800, certified={})

    def test_an_observation_rewritten_at_its_level_is_not_a_promotion(self) -> None:
        note = _entry()
        output = _parse(
            {"action": "update", "entry_id": str(note.id), "content": "Observed: asks for tables."}
        )

        assert repair_maintenance(output, [note], certified={}) is output


def _rewrite(entry: JournalEntry, **fields: object) -> dict[str, object]:
    """Directive words on an entry, with no level asked."""
    return {
        "action": "update",
        "entry_id": str(entry.id),
        "title": "Tables when comparing",
        "content": DIRECTIVE,
        **fields,
    }


class TestDirectiveWordsWaitForThePromotion:
    """A directive written on an observation is a promotion that did not say its name.

    Measured 2026-12-22 on three models, eighteen runs: in three of them a pass rewrote
    unconfirmed observations as `WHEN -> DO` directives and left their level alone — ten
    entries. The bar held the level a model asked for, never the words it wrote.
    """

    def test_asked_without_the_level_they_leave_the_observation_as_it_was(self) -> None:
        note = _entry()
        output = _parse(_rewrite(note, mood="curious"))

        repaired = repair_maintenance(output, [note], certified={})

        [action] = repaired.actions
        assert (action.level, action.content, action.title) == (None, None, None)
        # The rest of the action is the model's to ask.
        assert action.mood is not None and action.mood.value == "curious"
        validate_maintenance(repaired, [note], 800, certified={})

    def test_naming_the_level_of_an_observation_frees_nothing(self) -> None:
        note = _entry()
        output = _parse(_rewrite(note, level="L0"))

        repaired = repair_maintenance(output, [note], certified={})

        assert (repaired.actions[0].content, repaired.actions[0].title) == (None, None)

    def test_recorded_evidence_carries_a_promotion_that_is_asked_never_words_alone(self) -> None:
        """The evidence makes the promotion possible; asking for it stays the model's act."""
        note = _entry()
        certified = {str(note.id): 3}

        rewritten = repair_maintenance(_parse(_rewrite(note)), [note], certified=certified)
        promoted = _parse(_promotion(note))

        assert rewritten.actions[0].content is None
        assert repair_maintenance(promoted, [note], certified=certified) is promoted

    def test_the_persons_own_correction_keeps_its_words_until_it_is_promoted(self) -> None:
        correction = _entry(source="user_correction", content="Stop asking a question back.")
        output = _parse(_rewrite(correction))

        repaired = repair_maintenance(output, [correction], certified={})

        assert repaired.actions[0].content is None

    def test_the_words_an_observation_already_holds_are_no_rewrite(self) -> None:
        """An entry written as a directive before the rule keeps what it says."""
        legacy = _entry(content=DIRECTIVE)
        output = _parse(
            {"action": "update", "entry_id": str(legacy.id), "content": DIRECTIVE, "title": "New"}
        )

        assert repair_maintenance(output, [legacy], certified={}) is output
        validate_maintenance(output, [legacy], 800, certified={})

    def test_a_directive_is_rewritten_as_before(self) -> None:
        rule = _entry(level="L1", content="WHEN planning -> DO offer two options.")
        output = _parse({"action": "update", "entry_id": str(rule.id), "content": DIRECTIVE})

        assert repair_maintenance(output, [rule], certified={}) is output
        validate_maintenance(output, [rule], 800, certified={})

    def test_an_abstraction_its_supports_cannot_carry_leaves_the_observation_whole(self) -> None:
        """The level repair kept the level and let the words through: both stay now."""
        note = _entry()
        output = _parse(
            {"action": "update", "entry_id": str(note.id), "level": "L2", "content": DIRECTIVE}
        )

        repaired = repair_maintenance(output, [note], certified={})

        assert (repaired.actions[0].level, repaired.actions[0].content) == (None, None)
        validate_maintenance(repaired, [note], 800, certified={})

    def test_it_is_counted_under_its_own_name_without_a_word_of_the_journal(self) -> None:
        note = _entry()
        output = _parse(_rewrite(note))

        with capture_logs() as logs:
            repair_maintenance(output, [note], certified={})

        [line] = [
            log for log in logs if log["event"] == "journal_maintenance_abstractions_repaired"
        ]
        assert (line["repaired"], line["observation_words_kept"], line["promotion_held"]) == (
            1,
            1,
            0,
        )
        assert "table" not in json.dumps(line, default=str).lower()


class TestWhatAHeldPromotionLeaves:
    def test_the_other_actions_of_the_batch_are_untouched(self) -> None:
        note, rule = _entry(), _entry(level="L1", content="WHEN planning -> DO offer two options.")
        output = _parse(
            _promotion(note),
            {"action": "update", "entry_id": str(rule.id), "title": "Two options"},
        )

        repaired = repair_maintenance(output, [note, rule], certified={})

        assert repaired.actions[0].level is None
        assert repaired.actions[1] == output.actions[1]

    def test_it_is_counted_and_logged_without_a_word_of_the_journal(self) -> None:
        note = _entry()
        output = _parse(_promotion(note))

        with capture_logs() as logs:
            repair_maintenance(output, [note], certified={})

        [line] = [
            log for log in logs if log["event"] == "journal_maintenance_abstractions_repaired"
        ]
        assert (line["repaired"], line["promotion_held"]) == (1, 1)
        assert "table" not in json.dumps(line, default=str).lower()


class TestTheValidationRefusesWhatTheRepairHolds:
    """A caller that skips the repair meets the same bar, as a refusal."""

    def test_an_unearned_promotion_is_refused_by_the_validation(self) -> None:
        note = _entry()
        output = _parse(_promotion(note))

        with pytest.raises(ValueError, match="recorded confirmation"):
            validate_maintenance(output, [note], 800, certified={})

    def test_the_admission_drops_it_alone_and_keeps_the_rest(self) -> None:
        note, rule = _entry(), _entry(level="L1", content="WHEN planning -> DO offer two options.")
        output = _parse(
            _promotion(note),
            {"action": "update", "entry_id": str(rule.id), "title": "Two options"},
        )

        admitted = admit_maintenance(output, [note, rule], 800, certified={})

        assert [action.entry_id for action in admitted.actions] == [str(rule.id)]
        [refused] = admitted.rejected_actions
        assert refused["action_index"] == 0 and "recorded confirmation" in refused["reason"]

    def test_nothing_certified_is_what_a_caller_that_names_nothing_gets(self) -> None:
        """Forgetting the certified map holds every promotion: closed, never open."""
        note = _entry()
        output = _parse(_promotion(note))

        assert repair_maintenance(output, [note]).actions[0].level is None

    def test_directive_words_on_an_observation_are_refused_by_the_validation(self) -> None:
        note = _entry()
        output = _parse(_rewrite(note))

        with pytest.raises(ValueError, match="by its promotion"):
            validate_maintenance(output, [note], 800, certified={str(note.id): 3})

    def test_the_admission_drops_such_a_rewrite_alone_and_keeps_the_rest(self) -> None:
        note, rule = _entry(), _entry(level="L1", content="WHEN planning -> DO offer two options.")
        output = _parse(
            _rewrite(note),
            {"action": "update", "entry_id": str(rule.id), "title": "Two options"},
        )

        admitted = admit_maintenance(output, [note, rule], 800, certified={})

        assert [action.entry_id for action in admitted.actions] == [str(rule.id)]
        [refused] = admitted.rejected_actions
        assert refused == {"action_index": 0, "reason": WRITTEN_AS_A_DIRECTIVE}


def _prompt(promotion_evidence_min: int) -> str:
    return render_consolidation_prompt(
        "STEP 5: `ev` of at least {promotion_evidence_min}.",
        "",
        all_entries="No entries to review.",
        current_chars=120,
        max_chars=30000,
        size_warning="",
        current_datetime="2026-12-22 03:00 UTC",
        conversation_history_section="",
        usage_patterns_section="",
        language_name="French",
        max_entry_chars=345,
        size_management_instruction="within limit",
        health_signals_section="",
        personality_code=None,
        portrait_sources={},
        portrait_full_tokens=900,
        portrait_brief_tokens=120,
        promotion_evidence_min=promotion_evidence_min,
    )


class TestTheBarIsPublishedToWhoProposes:
    def test_the_prompt_reads_the_number_the_service_enforces(self) -> None:
        """A number written in prose would outlive the constant it states (ADR-184)."""
        assert "`ev` of at least 2." in _prompt(2)
        assert "`ev` of at least 5." in _prompt(5)

    def test_the_persons_correction_is_marked_in_its_header_and_no_other_entry(self) -> None:
        correction = _entry(source="user_correction")
        note = _entry()

        rendered = format_all_entries([correction, note])

        by_entry = {block.split(" | ", 1)[0].strip(): block for block in rendered.split("[id=")[1:]}
        assert "| source=user_correction" in by_entry[str(correction.id)]
        assert "source=" not in by_entry[str(note.id)]

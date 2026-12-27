"""The consolidation notes what was said, as an observation that cites its lines.

ADR-079 amendment 2026-12-22. Measured that day with the real consolidation on an
invented week: asked to « review these exchanges for missed insights » with no step
saying what to write, it created DIRECTIVES — three in one pass, none citing anything,
one from lines all said before the last review, with a clause no line carried. Counted
in production the same day: the consolidation had created seventeen directives and no
observation.

What these tests pin, without a model:

- a creation names what it rests on — the person's lines (an observation) or the rules
  it synthesises — or it is dropped alone;
- a creation citing lines IS an observation: filed at L0 whatever it asked for;
- its lines are the block's, at least one said since the last review;
- a pass writes no more notes than the published number;
- the block marks what is new only when the pass reviews, and the prompt carries the
  step only when there is something to review.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from structlog.testing import capture_logs

from src.domains.agents.prompts.prompt_loader import PromptName, load_prompt
from src.domains.conversations.exchange_history_models import ExchangeAuthor
from src.domains.conversations.exchange_period import SaidInPeriod
from src.domains.journals.cold_review import (
    LINE_NOT_SHOWN,
    NOTHING_NEW_CITED,
    PAST_THE_NOTES_OF_A_PASS,
    ReviewWindow,
    observation_refusal,
    reads_as_directive,
)
from src.domains.journals.consolidation_output import (
    UNGROUNDED_CREATION,
    MaintenanceOutput,
    parse_maintenance_output,
)
from src.domains.journals.constants import (
    JOURNAL_COLD_REVIEW_REFS_MAX,
    JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN,
)
from src.domains.journals.conversation_sources import HistoryBlock, render_history_block
from src.domains.journals.maintenance_actions import (
    _SYNTHESIS_SUPPORTS_MIN,
    admit_maintenance,
    repair_maintenance,
    validate_maintenance,
)
from src.domains.journals.models import JournalEntry, JournalEntryLevel
from src.domains.journals.prompt_builders import build_consolidation_prompt
from src.domains.journals.recurrence import CitedExchange, strip_reference_groups

pytestmark = pytest.mark.unit

#: A zone away from UTC: a stamp is read in the person's hours.
TOKYO = ZoneInfo("Asia/Tokyo")
REVIEWED = datetime(2026, 12, 20, 6, 30, tzinfo=UTC)


def _cited(*, fresh: bool, hours_after_review: float = 1.0) -> CitedExchange:
    return CitedExchange(uuid4(), REVIEWED + timedelta(hours=hours_after_review), fresh)


def _note(**fields: object) -> dict[str, object]:
    return {
        "action": "create",
        "theme": "user_observations",
        "title": "Tables for comparisons",
        "content": "Observed: asked for the comparison again as a table (three discussions).",
        "level": "L0",
        "observed_in": ["x1"],
        **fields,
    }


def _parse(
    actions: list[dict[str, object]], claims: list[dict[str, object]] | None = None
) -> MaintenanceOutput:
    payload: dict[str, object] = {"actions": actions}
    if claims is not None:
        payload["portrait_claims"] = claims
    return parse_maintenance_output(json.dumps(payload))


def _rule(
    *, content: str = "WHEN planning -> DO offer two options.", confidence: str = "high"
) -> JournalEntry:
    """A mature directive of the snapshot, as the journal holds it (never persisted)."""
    return JournalEntry(
        id=uuid4(),
        user_id=uuid4(),
        theme="learnings",
        title="Rule",
        content=content,
        mood="reflective",
        status="active",
        source="conversation",
        char_count=len(content),
        level="L1",
        confidence=confidence,
        contradiction_count=0,
        revision=1,
        evidence_count=2,
        created_at=REVIEWED - timedelta(days=9),
    )


# --- what a pass reviews ----------------------------------------------------------------


class TestWhatAPassReviews:
    def test_a_line_said_after_the_last_review_is_new(self) -> None:
        window = ReviewWindow(REVIEWED)
        assert window.holds(REVIEWED + timedelta(seconds=1))

    def test_the_instant_the_last_pass_read_at_was_its_own(self) -> None:
        """The last pass read up to its instant, included: that line is not new again."""
        window = ReviewWindow(REVIEWED)
        assert not window.holds(REVIEWED)
        assert not window.holds(REVIEWED - timedelta(days=3))

    def test_an_account_never_consolidated_has_only_new_lines(self) -> None:
        assert ReviewWindow(None).holds(REVIEWED - timedelta(days=300))


# --- what a note may cite ---------------------------------------------------------------


class TestWhatANoteMayCite:
    def test_lines_of_the_block_with_one_new_ground_a_note(self) -> None:
        cited = {"x1": _cited(fresh=False), "x2": _cited(fresh=True)}
        assert observation_refusal(["x1", "x2"], cited) is None

    def test_a_line_the_block_did_not_show_grounds_nothing(self) -> None:
        cited = {"x1": _cited(fresh=True)}
        assert observation_refusal(["x1", "x7"], cited) == LINE_NOT_SHOWN

    def test_lines_all_said_before_the_last_review_ground_nothing(self) -> None:
        """The measured trap: a pattern whose every line the last pass already read."""
        cited = {"x1": _cited(fresh=False), "x2": _cited(fresh=False)}
        assert observation_refusal(["x1", "x2"], cited) == NOTHING_NEW_CITED

    def test_a_pass_that_reviews_nothing_grounds_nothing(self) -> None:
        """With the review switched off no line is marked, so no note can stand."""
        cited = {"x1": CitedExchange(uuid4(), REVIEWED + timedelta(hours=1))}
        assert observation_refusal(["x1"], cited) == NOTHING_NEW_CITED


# --- a note states a fact ---------------------------------------------------------------

#: Every prompt that teaches the operational format of a directive.
DIRECTIVE_TEACHERS: tuple[PromptName, ...] = (
    "journal_consolidation_prompt",
    "journal_introspection_prompt",
    "journal_analyst_persona",
    "journal_context_lines",
)
#: Every prompt that teaches the form of an observation.
OBSERVATION_TEACHERS: tuple[PromptName, ...] = (
    "journal_cold_review_step",
    "journal_introspection_prompt",
)


def _lines_teaching(prompt: PromptName, marker: str) -> list[str]:
    return [line for line in str(load_prompt(prompt)).splitlines() if marker in line]


class TestADirectiveIsReadByItsForm:
    """Measured 2026-12-22 on three models, eighteen runs: in three of them a pass
    rewrote observations as `WHEN -> DO` directives without asking for the level."""

    @pytest.mark.parametrize("prompt", DIRECTIVE_TEACHERS)
    def test_the_format_each_prompt_teaches_is_read_as_a_directive(
        self, prompt: PromptName
    ) -> None:
        taught = _lines_teaching(prompt, "WHEN [")
        assert taught, f"{prompt} no longer writes the operational format"
        assert all(reads_as_directive(line) for line in taught)

    @pytest.mark.parametrize("prompt", OBSERVATION_TEACHERS)
    def test_the_form_each_prompt_teaches_for_an_observation_is_not(
        self, prompt: PromptName
    ) -> None:
        taught = _lines_teaching(prompt, "Observed: [")
        assert taught, f"{prompt} no longer writes the form of an observation"
        assert not any(reads_as_directive(line) for line in taught)

    @pytest.mark.parametrize(
        "words",
        [
            "WHEN je propose des créneaux -> DO en présenter deux au plus BECAUSE elle l'a dit.",
            "WHEN I answer → DO end on the content BECAUSE they asked.",
            "WHEN I give a distance => DO state it in kilometres.",
            "WHEN the person compares options\n-> DO draw a table\nBECAUSE they asked again.",
            "Rule: WHEN planning ->DO offer two options.",
        ],
    )
    def test_a_directive_is_read_whatever_its_language_arrow_or_layout(self, words: str) -> None:
        assert reads_as_directive(words)

    @pytest.mark.parametrize(
        "words",
        [
            "Observed: asked for the comparison again as a table (three discussions).",
            "Observed: asks when the report is due and what to do next (17 Dec).",
            "Observed: wrote « DO NOT call before 9 » in capitals (one message).",
            "Observed: asked WHEN the report is due, twice (17 Dec).",
            "Observed: said -> DO it first, WHEN there is time (one message).",
            "Observed: asked WHEN to send it -> do it in the morning, they said (17 Dec).",
            "",
        ],
    )
    def test_what_was_seen_is_no_directive(self, words: str) -> None:
        assert not reads_as_directive(words)

    def test_reading_a_long_text_stays_proportional_to_its_length(self) -> None:
        """Every span the reading crosses is bounded: no input makes it backtrack."""
        hostile = "WHEN " * 40_000 + "-> " * 40_000
        started = monotonic()
        assert not reads_as_directive(hostile)
        assert monotonic() - started < 2.0


class TestWhatWasSeenIsNeverLostForItsForm:
    """The form is held where keeping the words loses nothing: on a rewrite, never on a note."""

    def test_a_note_written_as_a_directive_is_still_filed_as_an_observation(self) -> None:
        """It has no earlier words to keep: refusing it would lose what the lines showed."""
        written = "WHEN comparing options -> DO draw a table BECAUSE asked thrice."
        output = _parse([_note(content=written, level="L1")])
        cited = {"x1": _cited(fresh=True)}

        repaired = repair_maintenance(output, [])
        admitted = admit_maintenance(repaired, [], 800, cited=cited, observations_max=3)

        assert admitted is output and admitted.rejected_actions == []
        [note] = admitted.actions
        assert (note.level, note.content) == (JournalEntryLevel.L0, written)
        validate_maintenance(admitted, [], 800, cited=cited)

    def test_a_synthesis_is_no_note_and_keeps_its_own_words(self) -> None:
        """What a pattern says of the rules it rests on is the synthesis's to write."""
        first, second = _rule(), _rule(content="WHEN reporting -> DO cite the source.")
        output = _parse(
            [
                {
                    "action": "create",
                    "theme": "user_observations",
                    "title": "Decides on little",
                    "content": "WHEN several rules meet -> DO offer less BECAUSE they converge.",
                    "level": "L2",
                    "support_ids": [str(first.id), str(second.id)],
                }
            ]
        )

        validate_maintenance(output, [first, second], 800)


# --- the shape of a creation ------------------------------------------------------------


class TestTheShapeOfACreation:
    def test_a_creation_that_names_nothing_is_rejected_alone(self) -> None:
        """How directives entered the journal past the ladder (measured 2026-12-22)."""
        kept = _rule()
        bare = _note(
            level="L1", content="WHEN comparing -> DO draw a table BECAUSE asked.", observed_in=[]
        )
        output = _parse([bare, {"action": "update", "entry_id": str(kept.id), "title": "Options"}])

        assert output.valid
        assert [action.action for action in output.actions] == ["update"]
        assert output.rejected_actions == [{"action_index": 0, "reason": UNGROUNDED_CREATION}]

    @pytest.mark.parametrize("level", ["L0", "L1", None])
    def test_naming_rules_does_not_make_a_directive_a_synthesis(self, level: str | None) -> None:
        """Rules are the ground of a pattern or a facet: below, a creation cites lines."""
        fields = {"level": level} if level else {}
        note = {key: value for key, value in _note(observed_in=[]).items() if key != "level"}
        output = _parse([{**note, **fields, "support_ids": [str(uuid4()), str(uuid4())]}], [])
        assert output.actions == []
        assert output.rejected_actions == [{"action_index": 0, "reason": UNGROUNDED_CREATION}]

    @pytest.mark.parametrize("level", ["L2", "L3"])
    def test_a_synthesis_that_names_no_rule_is_rejected(self, level: str) -> None:
        """It used to be filed as a directive: a rule from nowhere under another name."""
        output = _parse([_note(level=level, observed_in=[], support_ids=[])], [])
        assert output.actions == []
        assert output.rejected_actions == [{"action_index": 0, "reason": UNGROUNDED_CREATION}]

    def test_a_synthesis_of_rules_the_journal_does_not_hold_is_refused_not_repaired(self) -> None:
        """The repair files a synthesis at the level its rules carry; unknown rules carry none."""
        kept, known = _rule(), _rule(content="WHEN reporting -> DO cite the source.")
        invented = _note(level="L2", observed_in=[], support_ids=[str(uuid4()), str(uuid4())])
        half_known = _note(
            title="Half known",
            level="L2",
            observed_in=[],
            support_ids=[str(known.id), str(uuid4())],
        )
        lone = _note(title="One rule", level="L2", observed_in=[], support_ids=[str(known.id)])
        output = _parse(
            [
                invented,
                half_known,
                lone,
                {"action": "update", "entry_id": str(kept.id), "title": "Options"},
            ]
        )

        repaired = repair_maintenance(output, [kept, known])
        admitted = admit_maintenance(repaired, [kept, known], 800)

        assert repaired is output  # nothing was filed lower: there was nothing to file
        assert [action.action for action in admitted.actions] == ["update"]
        assert admitted.rejected_actions == [
            {
                "action_index": index,
                "reason": "higher-level synthesis requires multiple independently mature rules",
            }
            for index in (0, 1, 2)
        ]

    def test_a_synthesis_of_immature_rules_it_holds_is_still_filed_at_their_level(self) -> None:
        """ADR-343's repair stands: rules of the snapshot carry a directive, if no pattern."""
        first = _rule(confidence="medium")
        second = _rule(content="WHEN reporting -> DO cite the source.", confidence="medium")
        output = _parse(
            [_note(level="L2", observed_in=[], support_ids=[str(first.id), str(second.id)])]
        )

        repaired = repair_maintenance(output, [first, second])
        admitted = admit_maintenance(repaired, [first, second], 800)

        [action] = admitted.actions
        assert action.level is not None and action.level.value == "L1"

    def test_a_creation_citing_lines_is_an_observation_whatever_level_it_asks(self) -> None:
        for asked in ("L1", "L2", "L3", None):
            fields = {"level": asked} if asked else {}
            note = {key: value for key, value in _note().items() if key != "level"}
            [action] = _parse([{**note, **fields}]).actions
            assert action.level is not None and action.level.value == "L0", asked

    def test_an_observation_carries_no_support(self) -> None:
        """Lines and rules together are an observation: what was seen starts at the bottom."""
        [action] = _parse([_note(level="L2", support_ids=[str(uuid4()), str(uuid4())])]).actions
        assert action.level is not None and action.level.value == "L0"
        assert action.support_ids == []

    def test_a_synthesis_still_names_its_rules_and_keeps_its_level(self) -> None:
        supports = [str(uuid4()), str(uuid4())]
        [action] = _parse([_note(level="L2", observed_in=[], support_ids=supports)]).actions
        assert action.level is not None and action.level.value == "L2"
        assert [str(identifier) for identifier in action.support_ids] == supports

    def test_references_are_folded_and_cut_at_the_published_cap(self) -> None:
        refs = ["x1", "x1", *[f"x{index}" for index in range(2, 40)]]
        [action] = _parse([_note(observed_in=refs)]).actions
        assert action.observed_in == [
            f"x{index}" for index in range(1, JOURNAL_COLD_REVIEW_REFS_MAX + 1)
        ]

    @pytest.mark.parametrize(
        "refs",
        [["the third line"], ["x0"], ["X1"], ["x1 "], [3], "x1", ["x123456"]],
        ids=["free-text", "zero", "upper", "spaced", "number", "string", "too-long"],
    )
    def test_a_citation_that_is_not_a_reference_is_unreadable(self, refs: object) -> None:
        kept = _rule()
        output = _parse(
            [_note(observed_in=refs), {"action": "update", "entry_id": str(kept.id), "title": "T"}]
        )
        assert [action.action for action in output.actions] == ["update"]
        [rejected] = output.rejected_actions
        assert rejected["action_index"] == 0
        assert rejected["reason"] == "unreadable maintenance action"

    @pytest.mark.parametrize("action", ["update", "delete", "merge"])
    def test_only_a_creation_cites_the_lines_it_was_observed_in(self, action: str) -> None:
        fields: dict[str, object] = {"action": action, "entry_id": str(uuid4())}
        if action == "update":
            fields["title"] = "A clearer title"
        if action == "merge":
            fields["merge_source_ids"] = [str(uuid4())]
        output = _parse([{**fields, "observed_in": ["x1"]}], [])
        assert output.actions == []
        assert output.rejected_actions == [
            {"action_index": 0, "reason": "only a creation cites the lines it was observed in"}
        ]

    def test_a_rejection_never_carries_the_words_it_refused(self) -> None:
        output = _parse([_note(title="Private title", content="Private words", observed_in=[])], [])
        assert "Private" not in json.dumps(output.rejected_actions)


class TestAReferenceNamesALineOfOnePass:
    """A reference left in an entry's words points nowhere once the pass is over.

    Measured 2026-12-22 on a second model: notes ended « … (x2, x5, x24) », and the
    directive one of them became carried the group into the turns. The citation lives
    in its field; a group of references written in the words is removed, the action kept.
    """

    def test_a_group_of_references_leaves_the_words_of_a_note(self) -> None:
        output = _parse(
            [
                _note(
                    title="Sources before figures [x2]",
                    content="Observed: asks for the source before quoting a figure (x2, x5, x24).",
                    observed_in=["x2", "x5", "x24"],
                )
            ]
        )

        [action] = output.actions
        assert action.title == "Sources before figures"
        assert action.content == "Observed: asks for the source before quoting a figure."
        assert action.observed_in == ["x2", "x5", "x24"]

    def test_the_words_of_a_rewritten_rule_lose_them_too(self) -> None:
        rule = _rule()
        rewritten: dict[str, object] = {
            "action": "update",
            "entry_id": str(rule.id),
            "content": "WHEN quoting a figure -> DO name its source BECAUSE asked again (x2; x25).",
        }

        [action] = _parse([rewritten]).actions

        assert action.content == "WHEN quoting a figure -> DO name its source BECAUSE asked again."

    @pytest.mark.parametrize(
        "words",
        [
            "Observed: wants two options at most (2 max).",
            "Observed: asked for the summary (three lines) twice.",
            "Observed: said the figure doubled, see x2 in the table.",
            "Observed: the build asked for was the second one (v2, x86).",
            "Observed: asked for the plan [draft] again.",
        ],
    )
    def test_any_other_words_are_left_as_written(self, words: str) -> None:
        assert strip_reference_groups(words) == words

    def test_the_words_between_two_groups_are_kept(self) -> None:
        said = "Observed: asks for a table (x9) whenever options are compared (x27, x29)."
        assert strip_reference_groups(said) == (
            "Observed: asks for a table whenever options are compared."
        )

    def test_a_group_that_opened_the_words_leaves_no_blank_behind(self) -> None:
        assert strip_reference_groups("[x3] Tables for comparisons") == "Tables for comparisons"

    def test_reading_the_words_stays_linear(self) -> None:
        """Every span the rule reads is bounded: hostile words are read at once."""
        hostile = "( " * 150_000 + "(x1," + " " * 150_000 + "[x2;" * 50_000
        started = monotonic()

        assert strip_reference_groups(hostile) == hostile

        assert monotonic() - started < 2.0


# --- the admission ----------------------------------------------------------------------


class TestTheAdmissionOfANote:
    def test_a_note_citing_a_new_line_is_admitted(self) -> None:
        output = _parse([_note(observed_in=["x1", "x2"])])
        cited = {"x1": _cited(fresh=False), "x2": _cited(fresh=True)}

        admitted = admit_maintenance(output, [], 800, cited=cited, observations_max=3)

        assert admitted is output and len(admitted.actions) == 1
        validate_maintenance(admitted, [], 800, cited=cited)

    def test_a_note_on_lines_already_reviewed_is_dropped_and_the_rest_kept(self) -> None:
        kept = _rule()
        output = _parse(
            [
                _note(observed_in=["x1", "x2"]),
                {"action": "update", "entry_id": str(kept.id), "title": "Options"},
            ]
        )
        cited = {"x1": _cited(fresh=False), "x2": _cited(fresh=False)}

        admitted = admit_maintenance(output, [kept], 800, cited=cited, observations_max=3)

        assert [action.action for action in admitted.actions] == ["update"]
        assert admitted.rejected_actions == [{"action_index": 0, "reason": NOTHING_NEW_CITED}]

    def test_a_note_citing_a_line_never_shown_is_dropped(self) -> None:
        output = _parse([_note(observed_in=["x1", "x9"])], [])
        admitted = admit_maintenance(
            output, [], 800, cited={"x1": _cited(fresh=True)}, observations_max=3
        )
        assert admitted.actions == []
        assert admitted.rejected_actions == [{"action_index": 0, "reason": LINE_NOT_SHOWN}]

    def test_without_a_history_block_nothing_can_be_noted(self) -> None:
        """History switched off, or nothing said: no reference exists to cite."""
        output = _parse([_note()], [])
        admitted = admit_maintenance(output, [], 800, observations_max=3)
        assert admitted.actions == []
        assert admitted.rejected_actions == [{"action_index": 0, "reason": LINE_NOT_SHOWN}]

    def test_a_pass_keeps_the_first_notes_up_to_the_published_number(self) -> None:
        cited = {f"x{index}": _cited(fresh=True) for index in range(1, 6)}
        output = _parse(
            [_note(title=f"Note {index}", observed_in=[f"x{index}"]) for index in range(1, 6)]
        )

        admitted = admit_maintenance(output, [], 800, cited=cited, observations_max=2)

        assert [action.title for action in admitted.actions] == ["Note 1", "Note 2"]
        assert admitted.rejected_actions == [
            {"action_index": index, "reason": PAST_THE_NOTES_OF_A_PASS} for index in (2, 3, 4)
        ]

    def test_a_refused_note_does_not_count_towards_the_number(self) -> None:
        cited = {"x1": _cited(fresh=False), "x2": _cited(fresh=True), "x3": _cited(fresh=True)}
        output = _parse(
            [
                _note(title="Old", observed_in=["x1"]),
                _note(title="First", observed_in=["x2"]),
                _note(title="Second", observed_in=["x3"]),
            ]
        )

        admitted = admit_maintenance(output, [], 800, cited=cited, observations_max=2)

        assert [action.title for action in admitted.actions] == ["First", "Second"]

    def test_the_number_bounds_the_notes_never_the_other_actions(self) -> None:
        first, second = _rule(), _rule(content="WHEN reporting -> DO cite the source.")
        cited = {"x1": _cited(fresh=True), "x2": _cited(fresh=True)}
        output = _parse(
            [
                {"action": "update", "entry_id": str(first.id), "title": "One"},
                _note(observed_in=["x1"]),
                {"action": "update", "entry_id": str(second.id), "title": "Two"},
                _note(title="Other", observed_in=["x2"]),
            ]
        )

        admitted = admit_maintenance(output, [first, second], 800, cited=cited, observations_max=1)

        assert [action.title for action in admitted.actions] == [
            "One",
            "Tables for comparisons",
            "Two",
        ]

    def test_a_review_switched_off_notes_nothing(self) -> None:
        output = _parse([_note()], [])
        admitted = admit_maintenance(
            output, [], 800, cited={"x1": _cited(fresh=True)}, observations_max=0
        )
        assert admitted.actions == []
        assert admitted.rejected_actions == [
            {"action_index": 0, "reason": PAST_THE_NOTES_OF_A_PASS}
        ]

    def test_every_drop_is_logged_with_its_reason_and_no_content(self) -> None:
        output = _parse([_note(title="Private title", observed_in=["x4"])], [])
        with capture_logs() as logs:
            admit_maintenance(output, [], 800, cited={"x1": _cited(fresh=True)})
        [event] = [log for log in logs if log["event"] == "journal_maintenance_actions_dropped"]
        assert event["reasons"] == [LINE_NOT_SHOWN] and event["dropped"] == 1
        assert "Private" not in json.dumps(event)


# --- the block --------------------------------------------------------------------------


def _said(
    words: str, *, author: ExchangeAuthor, at: datetime, discussion: UUID | None = None
) -> SaidInPeriod:
    return SaidInPeriod(
        exchange_id=uuid4(),
        conversation_id=discussion or _DISCUSSION,
        author=author,
        kind=None,
        written_at=at,
        words=words,
        cut=False,
    )


_DISCUSSION = uuid4()


def _period() -> list[SaidInPeriod]:
    return [
        _said("Tables please.", author=ExchangeAuthor.PERSON, at=REVIEWED - timedelta(hours=20)),
        _said("Here it is.", author=ExchangeAuthor.LIA, at=REVIEWED - timedelta(hours=19)),
        _said("A table again.", author=ExchangeAuthor.PERSON, at=REVIEWED + timedelta(hours=2)),
        _said("Done.", author=ExchangeAuthor.LIA, at=REVIEWED + timedelta(hours=3)),
    ]


def _block(review: ReviewWindow | None) -> tuple[HistoryBlock, list[SaidInPeriod]]:
    period = _period()
    return (
        render_history_block(period, total=4, replayed=0, days=7, zone=TOKYO, review=review),
        period,
    )


class TestTheBlockMarksWhatIsNew:
    def test_a_line_of_the_person_said_since_the_last_review_is_marked(self) -> None:
        block, period = _block(ReviewWindow(REVIEWED))
        lines = block.text.splitlines()

        # 06:30 UTC on the 20th is 15:30 in Tokyo; the new line was said two hours later.
        assert "[Sat 19 Dec 2026, 19:30] PERSON [x1]: Tables please." in lines
        assert "[Sun 20 Dec 2026, 17:30] PERSON [x2] (new): A table again." in lines
        assert block.refs["x1"] == CitedExchange(period[0].exchange_id, period[0].written_at, False)
        assert block.refs["x2"] == CitedExchange(period[2].exchange_id, period[2].written_at, True)
        assert block.shows_new

    def test_what_lia_said_is_never_marked_and_never_cited(self) -> None:
        """LIA's line after the last review carries neither a reference nor the mark."""
        block, _ = _block(ReviewWindow(REVIEWED))
        assert "[Sun 20 Dec 2026, 18:30] LIA: Done." in block.text.splitlines()
        assert set(block.refs) == {"x1", "x2"}
        assert block.text.count("(new)") == 2  # the marked line, and the directive naming it

    def test_the_mark_is_explained_only_when_a_line_carries_it(self) -> None:
        marked, _ = _block(ReviewWindow(REVIEWED))
        unmarked, _ = _block(ReviewWindow(REVIEWED + timedelta(days=1)))

        assert "STEP 4b" in marked.text
        assert "(new)" not in unmarked.text and "STEP 4b" not in unmarked.text
        assert not unmarked.shows_new

    def test_a_pass_that_reviews_nothing_marks_nothing(self) -> None:
        """The block of a pass with the review switched off is the block of before."""
        block, period = _block(None)
        assert "(new)" not in block.text and "STEP 4b" not in block.text
        assert block.refs["x2"] == CitedExchange(period[2].exchange_id, period[2].written_at)
        assert not block.shows_new
        assert "[Sun 20 Dec 2026, 17:30] PERSON [x2]: A table again." in block.text.splitlines()

    def test_an_account_never_consolidated_has_every_line_of_the_person_marked(self) -> None:
        block, _ = _block(ReviewWindow(None))
        assert all(cited.fresh for cited in block.refs.values())

    def test_the_block_no_longer_asks_for_insights_it_names_no_step_for(self) -> None:
        """« Review these exchanges for missed insights » had no step saying what to write."""
        block, _ = _block(None)
        assert "missed insights" not in block.text


# --- the prompt -------------------------------------------------------------------------


def _prompt(observations_max: int) -> str:
    return build_consolidation_prompt(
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
        cold_review_observations_max=observations_max,
    )


def _flat(text: str) -> str:
    """The words of a prompt, whatever the line they are wrapped on."""
    return " ".join(text.split())


class TestThePromptPromisesOnlyWhatThePassCanDo:
    def test_the_step_is_there_when_the_pass_may_note(self) -> None:
        prompt = _prompt(4)
        step = prompt.split("### STEP 4b", 1)[1].split("### STEP 5", 1)[0]

        assert "At most 4 notes in this pass" in _flat(step)
        assert f"(at most {JOURNAL_COLD_REVIEW_REFS_MAX})" in step
        assert '"observed_in": ["x3", "x7"]' in step and '"level": "L0"' in step
        assert "(max 345 chars)" in step
        assert prompt.index("### STEP 4 ") < prompt.index("### STEP 4b") < prompt.index("STEP 5 ")

    def test_the_step_is_left_out_when_the_pass_may_note_nothing(self) -> None:
        prompt = _prompt(0)
        assert "STEP 4b" not in prompt and "observed_in" not in prompt and "(new)" not in prompt

    def test_the_rule_of_a_creation_names_the_grounds_the_pass_offers(self) -> None:
        on, off = _prompt(3), _prompt(0)
        rule_on = on.split("4. GROUNDED CREATION", 1)[1].split("```json", 1)[0]
        rule_off = off.split("4. GROUNDED CREATION", 1)[1].split("```json", 1)[0]

        assert "`support_ids` (STEP 5), or the lines of the PERSON" in _flat(rule_on)
        assert "`observed_in` (STEP 4b)." in _flat(rule_on)
        assert "`support_ids` (STEP 5). Any other creation is dropped alone" in _flat(rule_off)

    def test_the_reformat_step_is_asked_of_directives_never_of_observations(self) -> None:
        """STEP 3 asked for every narrative entry in the operational format, or deleted:
        an observation is narrative by nature, and three runs of eighteen reformatted some.
        The step names the levels it concerns; it says nothing else of an observation —
        of two wordings played alternately, the one that did was no better."""
        for prompt in (_prompt(3), _prompt(0)):
            step = _flat(prompt.split("### STEP 3", 1)[1].split("### STEP 4 ", 1)[0])
            assert (
                "Identify entries of level L1 or above written as unstructured narrative prose"
                in step
            )
            assert "L0" not in step

    def test_the_promotion_step_says_what_the_service_does_with_such_a_rewrite(self) -> None:
        for prompt in (_prompt(3), _prompt(0)):
            promotion = _flat(prompt.split("### STEP 5", 1)[1].split("### STEP 6", 1)[0])
            assert "so do the words of an L0 rewritten as a directive without asking" in promotion

    def test_no_example_invites_a_directive_written_from_nowhere(self) -> None:
        """The create example was a bare WHEN -> DO rule at « L0|L1|L2|L3 »."""
        for prompt in (_prompt(3), _prompt(0)):
            output = prompt.split("SECTION 5", 1)[1]
            creates = [block for block in output.split("{\n") if '"action": "create"' in block]
            assert len(creates) == 1
            assert '"level": "L2|L3"' in creates[0]
            assert "<exact UUID of a mature rule>" in creates[0]

    def test_no_placeholder_reaches_the_model(self) -> None:
        for prompt in (_prompt(3), _prompt(0)):
            assert not re.findall(r"\{[a-z_]+\}", prompt)

    def test_the_figures_the_prompt_writes_in_words_are_the_codes(self) -> None:
        """STEP 4 and STEP 5 say « two » in words: a constant that moves, moves them."""
        prompt = _flat(_prompt(0))
        assert JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN == 2
        assert "then hold two or more, with no contradiction, makes it high" in prompt
        assert _SYNTHESIS_SUPPORTS_MIN == 2
        assert "naming fewer than two rules" in prompt

    def test_the_step_changes_nothing_else_of_the_prompt(self) -> None:
        """Switched off, the prompt is the switched-on one minus the step and its clause."""
        on, off = _prompt(3), _prompt(0)
        step_start = on.index(
            "────────────────────────────────────────────────────────────────\n### STEP 4b"
        )
        step_end = on.index(
            "────────────────────────────────────────────────────────────────\n### STEP 5"
        )
        without_step = on[:step_start] + on[step_end:]
        clause = ", or the lines of the PERSON it was observed in, in `observed_in` (STEP 4b)"
        assert without_step.replace(clause, "") == off

"""What a model rewrote of a draft goes back through what the draft's own tool accepts.

Eight card types became editable (owner decision, 2026-12-10): an SMS's words, a call's
objective, a routine's title, instruction and schedule, an auto-reply's words and dates, a
mail filter's criteria, the text a document receives, the rows a sheet receives. For each,
ONE rule rebuilds the content from what the modifier's model returned, with the bounds and
the refusals of the tool that drafted it — read at the same constants — and with no network.

A change the draft cannot hold is REFUSED (``DraftEditRefused``): the card stays as it was
and the person is told why, where it used to be cancelled or changed in silence. What stays
the card's own — whom an SMS goes to, the number a call dials, the file, the label — is
never the model's to change.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from src.core.config import settings
from src.core.constants import (
    SHEETS_WRITE_MAX_ROWS,
    TELEPHONY_OBJECTIVE_MAX_LENGTH,
    WORKSPACE_DOC_APPEND_MAX_CHARS,
)
from src.core.recurrence import describe, parameters_from_recurrence, recurrence_from_parameters
from src.domains.agents.services.hitl.draft_edit_rules import (
    DraftEditRefused,
    EditRefusal,
    edit_context,
    edit_view,
    editable_now,
    settled_changes,
)
from src.domains.scheduled_actions.recurrence_limits import routine_recurrence_limits
from src.domains.scheduled_actions.schemas import ScheduledActionCreate
from src.domains.sms.sensitive_filter import contains_access_secret

pytestmark = pytest.mark.unit

_BINDING = "a" * 64


def _refused(
    draft_type: str, original: dict[str, Any], changes: dict[str, Any]
) -> DraftEditRefused:
    with pytest.raises(DraftEditRefused) as refusal:
        settled_changes(draft_type, original, changes, "fr")
    return refusal.value


# ---------------------------------------------------------------------------------- SMS


def _sms() -> dict[str, Any]:
    return {
        "recipients": [{"name": "Alice", "line": "+33612345678"}],
        "body": "Je serai là à 18 h.",
        "in_reply_to_id": None,
        "nonce": "ab" * 16,
        "user_language": "fr",
    }


def test_an_sms_keeps_the_new_words_and_nothing_else() -> None:
    changes = {"body": "  Je serai là à 18 h 30.  ", "recipients": [{"name": "X", "line": "+1"}]}

    assert settled_changes("sms", _sms(), changes, "fr") == {"body": "Je serai là à 18 h 30."}


def test_an_sms_at_the_bound_passes_and_one_past_it_is_refused_with_the_bound() -> None:
    limit = settings.sms_send_max_body_chars

    assert settled_changes("sms", _sms(), {"body": "x" * limit}, "fr") == {"body": "x" * limit}
    refusal = _refused("sms", _sms(), {"body": "x" * (limit + 1)})
    assert (refusal.reason, refusal.limit) == (EditRefusal.TOO_LONG, limit)


def test_an_sms_that_reads_as_an_access_secret_is_refused_as_the_sending_door_would() -> None:
    secret = "Ton code de connexion est 482913"
    assert contains_access_secret(secret), "anti-vacuity: the sending door refuses this text"

    assert _refused("sms", _sms(), {"body": secret}).reason is EditRefusal.SECRET_LIKE


@pytest.mark.parametrize("written", ["   ", ["a", "b"], 42])
def test_words_that_are_no_text_are_refused(written: object) -> None:
    assert _refused("sms", _sms(), {"body": written}).reason is EditRefusal.NOT_APPLIED


# --------------------------------------------------------------------------- phone call


def _call() -> dict[str, Any]:
    return {
        "callee_name": "Marie",
        "callee_phone": "+33611223344",
        "objective": "Demander si elle est libre mardi.",
        "date_window": None,
        "user_language": "fr",
    }


def test_a_call_changes_its_objective_never_whom_it_dials() -> None:
    changes = {"objective": " Lui dire que je serai en retard. ", "callee_phone": "+33600000000"}

    assert settled_changes("phone_call", _call(), changes, "fr") == {
        "objective": "Lui dire que je serai en retard."
    }


def test_a_re_said_objective_drops_the_window_recorded_with_the_former_one() -> None:
    """The window is recorded with the draft and read by the question's model alone.

    A date the callee must hear lives in the objective (``place_phone_call_tool``): once the
    person re-says the objective, a window stated for the former wording would be told back
    to them beside the new one — « Thursday afternoon » under « Tuesday morning ».
    """
    recorded = {**_call(), "date_window": "mardi matin"}

    settled = settled_changes(
        "phone_call", recorded, {"objective": "Demander un rendez-vous jeudi après-midi."}, "fr"
    )

    assert settled == {
        "objective": "Demander un rendez-vous jeudi après-midi.",
        "date_window": None,
    }
    assert (
        settled_changes("phone_call", recorded, {}, "fr") == {}
    ), "nothing re-said, nothing dropped"


def test_an_objective_past_its_bound_is_refused_with_the_bound() -> None:
    refusal = _refused(
        "phone_call", _call(), {"objective": "x" * (TELEPHONY_OBJECTIVE_MAX_LENGTH + 1)}
    )

    assert (refusal.reason, refusal.limit) == (EditRefusal.TOO_LONG, TELEPHONY_OBJECTIVE_MAX_LENGTH)


# ------------------------------------------------------------------------------ routine

_TODAY = date(2026, 12, 10)


def _routine() -> dict[str, Any]:
    spec = recurrence_from_parameters(
        repeat="weekly", weekdays=[1, 2, 3, 4, 5], times=["07:00"], today=_TODAY
    )
    return {
        "title": "Revue de presse",
        "action_prompt": "Fais-moi une revue de presse IA.",
        "recurrence": spec.model_dump(mode="json"),
        "user_timezone": "Europe/Paris",
        "schedule_human": describe(spec, "fr"),
    }


def test_a_routine_is_shown_to_the_model_with_its_schedule_in_the_spoken_vocabulary() -> None:
    routine = _routine()

    assert edit_view("scheduled_action", routine) == {
        "title": "Revue de presse",
        "action_prompt": "Fais-moi une revue de presse IA.",
        "schedule": {
            "repeat": "weekly",
            "starting_on": "2026-12-10",
            "weekdays": [1, 2, 3, 4, 5],
            "times": ["07:00"],
        },
    }
    assert edit_view("sms", _sms()) is None, "other drafts are shown their own fields"


def test_a_routine_s_title_and_instruction_change_and_its_schedule_stays() -> None:
    changes = {"title": "Revue IA", "action_prompt": "Fais-moi une revue de presse IA, en bref."}

    assert settled_changes("scheduled_action", _routine(), changes, "fr") == changes


def test_a_new_schedule_goes_through_the_one_translation_and_rewords_the_card() -> None:
    """« Rather at 8 »: the stored rule and the sentence the card shows change together."""
    spoken = {**parameters_from_recurrence_of(_routine()), "times": ["08:00"]}
    expected = recurrence_from_parameters(**spoken, today=_TODAY)

    settled = settled_changes("scheduled_action", _routine(), {"schedule": spoken}, "fr")

    assert settled == {
        "recurrence": expected.model_dump(mode="json"),
        "schedule_human": describe(expected, "fr"),
    }
    assert "schedule" not in settled, "the spoken form is never stored"
    assert settled["schedule_human"] != _routine()["schedule_human"]


def parameters_from_recurrence_of(routine: dict[str, Any]) -> dict[str, Any]:
    from src.core.recurrence import RecurrenceSpec

    return parameters_from_recurrence(RecurrenceSpec.model_validate(routine["recurrence"]))


@pytest.mark.parametrize(
    "schedule",
    [
        "tous les jours à 8 h",  # a sentence, not the vocabulary
        {
            "repeat": "weekly",
            "weekdays": [1],
            "times": ["08:00"],
            "cron": "0 8 * * 1",
        },  # a word nobody declared
        {"repeat": "weekly", "weekdays": [1]},  # could never fire: no time of day
        {"repeat": "sometimes", "times": ["08:00"]},  # not a frequency
        {
            "repeat": "weekly",
            "weekdays": "monday",
            "times": ["08:00"],
        },  # a selector of the wrong shape
    ],
    ids=["sentence", "undeclared_word", "no_time", "no_frequency", "wrong_shape"],
)
def test_a_schedule_the_translation_cannot_read_is_refused(schedule: object) -> None:
    refusal = _refused("scheduled_action", _routine(), {"schedule": schedule})

    assert refusal.reason is EditRefusal.NOT_APPLIED


def test_a_schedule_naming_the_day_it_is_read_is_refused_not_crashed() -> None:
    """``today`` is the translation's own argument, never a word a schedule is said with."""
    schedule = {"repeat": "daily", "times": ["08:00"], "today": "2020-01-01"}

    assert _refused("scheduled_action", _routine(), {"schedule": schedule}).reason is (
        EditRefusal.NOT_APPLIED
    )


def test_a_parameter_left_empty_is_one_left_out() -> None:
    """A model fills what it does not use with null: said nothing, never a refusal."""
    spoken = {
        "repeat": "weekly",
        "starting_on": "2026-12-10",
        "weekdays": [1, 4],
        "times": ["08:00"],
        "repeat_every": None,
        "month_days": None,
        "nth_weekday": None,
        "until_date": None,
    }
    expected = recurrence_from_parameters(
        repeat="weekly", starting_on="2026-12-10", weekdays=[1, 4], times=["08:00"], today=_TODAY
    )

    settled = settled_changes("scheduled_action", _routine(), {"schedule": spoken}, "fr")

    assert settled["recurrence"] == expected.model_dump(mode="json")


def test_a_schedule_past_what_a_routine_may_ask_is_refused() -> None:
    """The ceiling travels with the routine (its settings), never with the engine."""
    too_many = routine_recurrence_limits().max_times_per_day + 1
    clocks = [f"{hour % 24:02d}:{minute:02d}" for hour, minute in _spread(too_many)]
    schedule = {"repeat": "daily", "times": clocks}

    assert _refused("scheduled_action", _routine(), {"schedule": schedule}).reason is (
        EditRefusal.NOT_APPLIED
    )


def _spread(count: int) -> list[tuple[int, int]]:
    """``count`` distinct clocks of one day."""
    return [(index // 60, index % 60) for index in range(count)]


def test_a_routine_title_past_its_schema_is_refused() -> None:
    longest = ScheduledActionCreate.model_json_schema()["properties"]["title"]["maxLength"]

    assert _refused("scheduled_action", _routine(), {"title": "x" * (longest + 1)}).reason is (
        EditRefusal.NOT_APPLIED
    )


# -------------------------------------------------------------------- vacation responder


def _vacation(provider: str = "google_gmail") -> dict[str, Any]:
    return {
        "enable": True,
        "subject": "Absent",
        "body": "Je reviens lundi.",
        "start_date": "2026-12-20",
        "end_date": "2026-12-27",
        "user_timezone": "Europe/Paris",
        "source_target": {"provider": provider, "source_binding": _BINDING, "container_id": None},
        "user_language": "fr",
    }


def test_an_auto_reply_changes_its_words_and_its_dates() -> None:
    changes = {"body": "Je reviens le 4 janvier.", "end_date": "2027-01-03"}

    assert settled_changes("vacation_responder", _vacation(), changes, "fr") == changes


@pytest.mark.parametrize(
    "changes",
    [
        {"end_date": "2026-12-01"},  # before its first day
        {"start_date": "20/12/2026"},  # not an ISO day
        {"body": "   "},  # an auto-reply with no words
    ],
    ids=["end_before_start", "unreadable_date", "no_words"],
)
def test_an_auto_reply_no_mailbox_could_hold_is_refused(changes: dict[str, Any]) -> None:
    assert _refused("vacation_responder", _vacation(), changes).reason is EditRefusal.NOT_APPLIED


def test_an_open_ended_auto_reply_is_held_by_gmail_and_refused_by_outlook() -> None:
    """An Outlook schedule has an end: the active mailbox decides, as when the card was built."""
    cleared = {"end_date": ""}

    assert settled_changes("vacation_responder", _vacation(), cleared, "fr") == cleared
    refusal = _refused("vacation_responder", _vacation("microsoft_outlook"), cleared)
    assert refusal.reason is EditRefusal.NOT_APPLIED


def test_an_outlook_auto_reply_has_no_subject_whatever_the_model_wrote() -> None:
    settled = settled_changes(
        "vacation_responder", _vacation("microsoft_outlook"), {"subject": "Congés"}, "fr"
    )

    assert settled == {"subject": ""}, "the card shows exactly what will be written"


def test_an_auto_reply_being_turned_off_has_nothing_to_change() -> None:
    assert editable_now("vacation_responder", {"enable": False}) is False
    assert editable_now("vacation_responder", _vacation()) is True
    assert editable_now("vacation_responder", None) is True, "unknown content: the type decides"
    assert editable_now("sms", _sms()) is True


# -------------------------------------------------------------------------- mail filter


def _filter(provider: str = "google_gmail", **overrides: Any) -> dict[str, Any]:
    content: dict[str, Any] = {
        "criteria": {"from": "news@example.com"},
        "label_id": "Label_1",
        "label_name": "Newsletters",
        "archive": True,
        "mark_as_read": False,
        "filter_summary": "from:news@example.com → Newsletters",
        "source_target": {"provider": provider, "source_binding": _BINDING, "container_id": None},
        "source_dependencies": [],
        "user_language": "fr",
    }
    return {**content, **overrides}


def test_a_filter_changes_what_it_matches_and_its_summary_follows() -> None:
    changes = {"criteria": {"from": " promo@example.com ", "subject": "Soldes"}}

    assert settled_changes("email_filter", _filter(), changes, "fr") == {
        "criteria": {"from": "promo@example.com", "subject": "Soldes"},
        "filter_summary": "from:promo@example.com subject:Soldes → Newsletters",
    }


def test_a_filter_stops_archiving_while_its_label_still_acts() -> None:
    assert settled_changes("email_filter", _filter(), {"archive": False}, "fr") == {
        "archive": False,
        "filter_summary": "from:news@example.com → Newsletters",
    }


@pytest.mark.parametrize(
    ("original", "changes"),
    [
        (_filter(), {"criteria": {"to": "me@example.com"}}),  # a key no filter of LIA's reads
        (_filter(), {"criteria": {"from": "   "}}),  # nothing left to match
        (_filter(), {"criteria": "from news"}),  # not criteria
        (_filter(label_id="", label_name=""), {"archive": False}),  # nothing left to do
        (_filter("microsoft_outlook"), {"criteria": {"query": "has:attachment"}}),  # a Gmail search
    ],
    ids=["undeclared_key", "matches_nothing", "wrong_shape", "does_nothing", "query_on_outlook"],
)
def test_a_filter_that_could_not_be_created_is_refused(
    original: dict[str, Any], changes: dict[str, Any]
) -> None:
    assert _refused("email_filter", original, changes).reason is EditRefusal.NOT_APPLIED


# ---------------------------------------------------------------------------- documents


def _document(text: str = "Première note.") -> dict[str, Any]:
    return {"file_id": "f1", "document_title": "Carnet", "text": text, "user_language": "fr"}


def test_appended_text_is_trimmed_and_a_rewritten_file_keeps_its_text_as_written() -> None:
    assert settled_changes("document_append", _document(), {"text": "  Seconde note.  "}, "fr") == {
        "text": "Seconde note."
    }
    assert settled_changes("document_replace", _document(), {"text": "  a\n"}, "fr") == {
        "text": "  a\n"
    }


@pytest.mark.parametrize("draft_type", ["document_append", "document_replace"])
def test_document_text_holds_to_the_bound_of_its_tool(draft_type: str) -> None:
    limit = WORKSPACE_DOC_APPEND_MAX_CHARS

    assert settled_changes(draft_type, _document(), {"text": "x" * limit}, "fr") == {
        "text": "x" * limit
    }
    refusal = _refused(draft_type, _document(), {"text": "x" * (limit + 1)})
    assert (refusal.reason, refusal.limit) == (EditRefusal.TOO_LONG, limit)
    assert _refused(draft_type, _document(), {"text": "  \n "}).reason is EditRefusal.NOT_APPLIED


# -------------------------------------------------------------------------- spreadsheet


def _sheet() -> dict[str, Any]:
    return {
        "file_id": "s1",
        "spreadsheet_title": "Budget",
        "sheet_name": "2026",
        "mode": "append",
        "a1_range": "",
        "values": [["Loyer", "900"]],
        "user_language": "fr",
    }


def test_rows_are_written_as_cells_of_text() -> None:
    changes = {"values": [["Loyer", 950], ["Courses", 320.5]], "sheet_name": "2025"}

    assert settled_changes("spreadsheet_write", _sheet(), changes, "fr") == {
        "values": [["Loyer", "950"], ["Courses", "320.5"]]
    }


@pytest.mark.parametrize(
    "values",
    [[], "Loyer;950", [["x"]] * (SHEETS_WRITE_MAX_ROWS + 1), ["Loyer", "950"]],
    ids=["no_row", "not_rows", "too_many_rows", "cells_without_rows"],
)
def test_rows_no_sheet_write_accepts_are_refused(values: object) -> None:
    assert _refused("spreadsheet_write", _sheet(), {"values": values}).reason is (
        EditRefusal.NOT_APPLIED
    )


def test_the_row_cap_is_the_tool_s_own() -> None:
    full = [["x"]] * SHEETS_WRITE_MAX_ROWS

    assert settled_changes("spreadsheet_write", _sheet(), {"values": full}, "fr") == {
        "values": full
    }


@pytest.mark.parametrize(
    "values",
    [[["a", "b"], ["c", "d"], ["e", "f"]], [["a", "b", "c"]]],
    ids=["one_row_too_many", "one_cell_too_wide"],
)
def test_rows_the_card_s_rectangle_cannot_hold_are_refused(values: list[list[str]]) -> None:
    """The tool refuses them before a card shows them; an edit cannot put them on one."""
    ranged = {**_sheet(), "mode": "update", "a1_range": "A2:B3"}

    assert _refused("spreadsheet_write", ranged, {"values": values}).reason is (
        EditRefusal.RANGE_TOO_SMALL
    )


@pytest.mark.parametrize(
    ("a1_range", "values"),
    [("A2:B3", [["a", "b"], ["c", "d"]]), ("B2", [["a", "b", "c"]] * 4)],
    ids=["its_size", "from_one_cell"],
)
def test_rows_the_card_s_cells_hold_are_kept(a1_range: str, values: list[list[str]]) -> None:
    ranged = {**_sheet(), "mode": "update", "a1_range": a1_range}

    assert settled_changes("spreadsheet_write", ranged, {"values": values}, "fr") == {
        "values": values
    }


def test_rows_added_below_a_table_have_no_rectangle_to_fit() -> None:
    rows = [["a", "b", "c"]] * 4

    assert settled_changes("spreadsheet_write", _sheet(), {"values": rows}, "fr") == {
        "values": rows
    }


# ------------------------------------------------------------- the lines a model is told


@pytest.mark.parametrize(
    ("draft_type", "original", "published"),
    [
        ("sms", _sms(), str(settings.sms_send_max_body_chars)),
        ("phone_call", _call(), str(TELEPHONY_OBJECTIVE_MAX_LENGTH)),
        ("document_append", _document(), str(WORKSPACE_DOC_APPEND_MAX_CHARS)),
        ("document_replace", _document(), str(WORKSPACE_DOC_APPEND_MAX_CHARS)),
        ("spreadsheet_write", _sheet(), str(SHEETS_WRITE_MAX_ROWS)),
    ],
)
def test_the_bound_a_model_is_told_is_the_bound_the_rule_enforces(
    draft_type: str, original: dict[str, Any], published: str
) -> None:
    told = edit_context(draft_type, original)

    assert told is not None and published in told
    assert "{" not in told, "every placeholder of the line was produced"


def test_a_routine_s_editor_is_told_the_whole_spoken_vocabulary_and_its_ceilings() -> None:
    from src.domains.agents.registry.recurrence_parameters import RECURRENCE_DOCS

    told = edit_context("scheduled_action", _routine())
    limits = routine_recurrence_limits()

    assert told is not None
    assert all(f"- {name}:" in told for name in RECURRENCE_DOCS), "each parameter, by name"
    assert str(limits.max_times_per_day) in told and str(limits.min_step_minutes) in told
    assert "{" not in told


def test_an_auto_reply_s_editor_is_told_what_the_active_mailbox_holds() -> None:
    gmail = edit_context("vacation_responder", _vacation())
    outlook = edit_context("vacation_responder", _vacation("microsoft_outlook"))

    assert gmail is not None and outlook is not None and gmail != outlook
    assert "YYYY-MM-DD" in gmail and "YYYY-MM-DD" in outlook


def test_a_filter_s_editor_is_told_the_keys_the_rule_accepts() -> None:
    gmail = edit_context("email_filter", _filter())
    outlook = edit_context("email_filter", _filter("microsoft_outlook"))

    assert gmail is not None and all(key in gmail for key in ("from", "subject", "query"))
    assert outlook is not None and outlook != gmail, "an Outlook rule reads no Gmail search"


def test_a_routine_whose_zone_cannot_be_read_is_still_rescheduled() -> None:
    """The zone only names « today » when no starting day is said: never a reason to refuse."""
    routine = {**_routine(), "user_timezone": "Nowhere/Unknown"}
    spoken = {**parameters_from_recurrence_of(routine), "times": ["08:00"]}

    settled = settled_changes("scheduled_action", routine, {"schedule": spoken}, "fr")

    assert settled["recurrence"]["times"]["at"] == [{"hour": 8, "minute": 0}]


def test_a_routine_whose_stored_rule_cannot_be_read_shows_its_words_alone() -> None:
    broken = {**_routine(), "recurrence": {"freq": "sometimes"}}

    assert edit_view("scheduled_action", broken) == {
        "title": "Revue de presse",
        "action_prompt": "Fais-moi une revue de presse IA.",
    }
    assert _refused("scheduled_action", broken, {"title": "Autre"}).reason is (
        EditRefusal.NOT_APPLIED
    ), "a card its own tool could not have made is not edited"


def test_an_auto_reply_whose_mailbox_proof_is_gone_is_not_edited() -> None:
    """A card of before the proof was stored must be previewed again, not rewritten."""
    legacy = {key: value for key, value in _vacation().items() if key != "source_target"}

    assert _refused("vacation_responder", legacy, {"body": "Nouveau"}).reason is (
        EditRefusal.NOT_APPLIED
    )


def test_a_ranged_write_is_told_its_range_and_an_sms_to_nobody_named_still_reads() -> None:
    ranged = {**_sheet(), "mode": "update", "a1_range": "A2:B3"}

    told = edit_context("spreadsheet_write", ranged)
    assert told is not None and "A2:B3" in told and "{" not in told
    assert edit_context("spreadsheet_write", _sheet()) != told
    nobody = edit_context("sms", {**_sms(), "recipients": []})
    assert nobody is not None and "{" not in nobody


@pytest.mark.parametrize(
    ("draft_type", "original"),
    [
        ("sms", _sms()),
        ("phone_call", _call()),
        ("document_append", _document()),
        ("document_replace", _document()),
        ("spreadsheet_write", _sheet()),
        ("email_filter", _filter()),
        ("vacation_responder", _vacation()),
    ],
)
def test_an_answer_that_names_none_of_the_draft_s_fields_changes_nothing(
    draft_type: str, original: dict[str, Any]
) -> None:
    assert settled_changes(draft_type, original, {}, "fr") == {}


@pytest.mark.parametrize(
    ("draft_type", "original", "changes"),
    [
        ("vacation_responder", _vacation(), {"end_date": 20270103}),
        ("email_filter", _filter(), {"criteria": {"from": ["a@example.com"]}}),
        ("email_filter", _filter(), {"archive": "no"}),
    ],
    ids=["a_date_that_is_a_number", "a_criterion_that_is_a_list", "a_switch_that_is_a_word"],
)
def test_a_value_of_the_wrong_kind_is_refused_never_coerced(
    draft_type: str, original: dict[str, Any], changes: dict[str, Any]
) -> None:
    assert _refused(draft_type, original, changes).reason is EditRefusal.NOT_APPLIED


def test_drafts_this_module_holds_no_rule_for_pass_through() -> None:
    changes = {"body": "Bonjour", "to": "a@example.com"}

    assert settled_changes("email", {"body": "x"}, changes, "fr") == changes
    assert edit_context("email", {"body": "x"}) is None

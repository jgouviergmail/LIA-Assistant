"""Provider DTO projections retain longitudinal meaning and discard unrelated payload trees."""

from datetime import UTC, date, datetime

import pytest

from src.domains.connectors.clients.normalizers.microsoft_calendar_normalizer import (
    normalize_graph_event,
)
from src.domains.connectors.discussion_projections import (
    calendar_evidence,
    contact_evidence,
    email_evidence,
    task_evidence,
)
from src.domains.proactive_discussions.contextualization.patterns import qualify_pattern

pytestmark = pytest.mark.unit
NOW = datetime(2026, 10, 20, 10, tzinfo=UTC)


def test_graph_monthly_declaration_keeps_its_native_schema_without_inventing_an_rrule() -> None:
    raw = {
        "id": "graph-monthly",
        "summary": "Fictional monthly appointment",
        "start": {"dateTime": "2026-10-21T09:00:00Z"},
        "end": {"dateTime": "2026-10-21T10:00:00Z"},
        "recurrence_pattern": {
            "pattern": {"type": "absoluteMonthly", "interval": 1, "dayOfMonth": 21},
            "range": {"type": "noEnd", "startDate": "2026-01-21"},
        },
    }
    fact = calendar_evidence(raw, account="fictional-graph", now=NOW, chars=4000)
    assert fact.native_recurrence is not None and fact.recurrence_rule is None
    pattern = qualify_pattern((fact,), coverage=(), timezone="UTC")
    assert pattern.basis == "declared" and pattern.frequency == "monthly"


def test_moved_calendar_exception_keeps_original_instant_and_never_claims_attendance() -> None:
    item = calendar_evidence(
        {
            "id": "instance-new",
            "summary": "Fictional doctor appointment",
            "recurringEventId": "series-1",
            "originalStartTime": {"dateTime": "2026-10-19T09:00:00+02:00"},
            "start": {"dateTime": "2026-10-20T10:00:00+02:00"},
            "end": {"dateTime": "2026-10-20T11:00:00+02:00"},
            "recurrence": ["RRULE:FREQ=MONTHLY"],
            "status": "confirmed",
            "payload": {"secret": "never include"},
        },
        account="google:fictional-account:calendar-1",
        now=NOW,
        chars=4000,
    )
    assert item.series_id == "series-1" and item.original_start == datetime(
        2026, 10, 19, 7, tzinfo=UTC
    )
    assert item.assertion == "planned" and item.occurrence_state == "scheduled"
    assert item.recurrence_rule == "RRULE:FREQ=MONTHLY" and "secret" not in item.excerpt


def test_all_day_calendar_and_task_due_are_civil_dates_without_fabricated_midnight_events() -> None:
    event = calendar_evidence(
        {
            "id": "day",
            "summary": "Fictional trip",
            "start": {"date": "2026-10-21"},
            "end": {"date": "2026-10-22"},
        },
        account="fictional",
        now=NOW,
        chars=4000,
    )
    task = task_evidence(
        {
            "id": "task",
            "title": "Fictional task",
            "due": "2026-10-21T00:00:00Z",
            "status": "completed",
        },
        account="fictional",
        now=NOW,
        chars=4000,
    )
    assert event.planned_date == date(2026, 10, 21) and event.occurred_at is None
    assert task.planned_date == date(2026, 10, 21) and task.occurred_at is None
    assert task.occurrence_state == "reported_complete" and task.assertion == "reported"


def test_email_only_projects_readable_content_without_smtp_or_attachments() -> None:
    item = email_evidence(
        {
            "id": "mail",
            "subject": "Fictional recital",
            "from": "Alice <fictional@example.test>",
            "internalDate": "1792483200000",
            "body": "The recital starts Friday",
            "snippet": "Recital",
            "payload": {"body": {"data": "base64-secret"}},
            "attachments": [{"secret": "attachment"}],
        },
        account="fictional",
        now=NOW,
        chars=4000,
    )
    assert (
        "recital starts Friday" in item.excerpt
        and "base64" not in item.excerpt
        and "attachment" not in item.excerpt
    )
    assert item.assertion == "reported" and item.recorded_at is not None


def test_contacts_preserve_partial_birthday_and_do_not_merge_homonyms() -> None:
    data = {
        "resourceName": "people/1",
        "names": [{"displayName": "Fictional Alice"}],
        "birthdays": [{"date": {"month": 10, "day": 24}}],
        "photos": [{"url": "private-image"}],
    }
    first = contact_evidence(data, account="fictional", now=NOW, chars=4000)
    second = contact_evidence(
        {**data, "resourceName": "people/2"}, account="fictional", now=NOW, chars=4000
    )
    assert first.subject_id != second.subject_id and "private-image" not in first.excerpt
    assert '"month":10' in first.excerpt and first.occurred_at is None


_MAIL = {
    "id": "18c2f0a9d1e4",
    "subject": "Roof quote",
    "from": "Paul Martin <paul@example.com>",
    "to": "jane@example.org",
    "date": "Mon, 09 Nov 2026 08:12:00 +0000",
    "internalDate": "1794211920000",
    "body": "Can you confirm before Friday?",
    "snippet": "Can you confirm before Friday?",
}


def test_a_mail_its_mailbox_marks_nothing_of_keeps_the_version_it_had() -> None:
    """A fact admitted before the mark was read (ADR-379) is still read again at its version."""
    item = email_evidence(_MAIL, account="fictional", now=NOW, chars=4000)

    assert item.version == "a6fd227d26f58e511f8bec377e43fb6cafc701ab9d9d1974acf87564e411106f"
    assert "reply_state" not in item.excerpt


def test_what_the_mailbox_marks_is_told_ahead_of_the_text_an_excerpt_cuts() -> None:
    answered = {
        **_MAIL,
        "body": "word " * 2000,
        "reply_state": "answered on 2026-11-09T13:40+00:00",
    }

    item = email_evidence(answered, account="fictional", now=NOW, chars=400)

    assert item.excerpt_truncated
    assert '"reply_state":"answered on 2026-11-09T13:40+00:00"' in item.excerpt


def test_a_mail_answered_since_it_was_read_is_another_fact() -> None:
    before = email_evidence(_MAIL, account="fictional", now=NOW, chars=4000)
    after = email_evidence(
        {**_MAIL, "reply_state": "answered"}, account="fictional", now=NOW, chars=4000
    )

    assert after.version != before.version


def test_a_marked_mail_says_how_its_mark_reads_and_an_unmarked_one_says_nothing() -> None:
    """A discussion model is told what the mark settles where it reads the fact (ADR-284)."""
    marked = email_evidence(
        {**_MAIL, "reply_state": "answered"}, account="fictional", now=NOW, chars=4000
    )
    plain = email_evidence(_MAIL, account="fictional", now=NOW, chars=4000)

    assert marked.usage_nuance is not None and "already replied" in marked.usage_nuance
    assert plain.usage_nuance is None


def test_a_mail_the_person_sent_says_so_ahead_of_the_text_an_excerpt_cuts() -> None:
    """On 2026-12-08 a discussion told the owner a friend had sent them what THEY had sent:
    nothing in the fact said whose it was (ADR-412)."""
    sent = {**_MAIL, "body": "word " * 2000, "mail_authorship": "sent_by_owner"}

    item = email_evidence(sent, account="fictional", now=NOW, chars=400)

    assert item.excerpt_truncated
    assert '"mail_authorship":"sent_by_owner"' in item.excerpt
    assert item.usage_nuance is not None and "wrote and sent" in item.usage_nuance


def test_a_mail_the_person_sent_is_another_fact_than_one_they_received() -> None:
    received = email_evidence(_MAIL, account="fictional", now=NOW, chars=4000)
    sent = email_evidence(
        {**_MAIL, "mail_authorship": "sent_by_owner"}, account="fictional", now=NOW, chars=4000
    )

    assert sent.version != received.version
    assert received.usage_nuance is None


def test_a_note_the_person_sent_themself_is_still_one_they_wrote_and_sent() -> None:
    """A message to oneself is written and sent by the person: the nuance holds for it too."""
    note = email_evidence(
        {**_MAIL, "mail_authorship": "sent_to_self"}, account="fictional", now=NOW, chars=4000
    )

    assert note.usage_nuance is not None and "wrote and sent" in note.usage_nuance


def test_a_sent_mail_the_mailbox_also_marks_says_both() -> None:
    both = email_evidence(
        {**_MAIL, "mail_authorship": "sent_by_owner", "reply_state": "answered"},
        account="fictional",
        now=NOW,
        chars=4000,
    )

    assert both.usage_nuance is not None
    assert "wrote and sent" in both.usage_nuance and "already replied" in both.usage_nuance


def _meeting(**people: object) -> dict[str, object]:
    return {
        "id": "review",
        "summary": "Fictional design review",
        "start": {"dateTime": "2026-12-10T10:00:00+01:00"},
        "end": {"dateTime": "2026-12-10T11:00:00+01:00"},
        **people,
    }


@pytest.mark.parametrize(
    ("people", "says"),
    [
        # ADR-412: the person organising it, on any calendar (Google's word, iCloud's mark).
        ({"organizer": {"email": "robin@example.test", "self": True}}, "organises this event"),
        (
            {
                "organizer": {"email": "sam@example.net"},
                "attendees": [{"email": "robin@example.test", "self": True}],
            },
            "invited to this event",
        ),
    ],
)
def test_an_event_says_which_side_the_person_is_on(people: dict[str, object], says: str) -> None:
    item = calendar_evidence(_meeting(**people), account="fictional", now=NOW, chars=4000)

    assert item.usage_nuance is not None and says in item.usage_nuance
    assert '"self":true' in item.excerpt


def _graph_event(**fields: object) -> dict[str, object]:
    """An event as Graph answers the client's request: wall times beside their zone."""
    return normalize_graph_event(
        {
            "id": "review",
            "subject": "Fictional design review",
            "start": {"dateTime": "2026-12-10T09:00:00.0000000", "timeZone": "UTC"},
            "end": {"dateTime": "2026-12-10T10:00:00.0000000", "timeZone": "UTC"},
            "organizer": {"emailAddress": {"address": "sam@example.net", "name": "Sam"}},
            "createdDateTime": "2026-11-30T08:15:00.1234567Z",
            **fields,
        }
    )


def test_an_outlook_event_is_evidence_at_the_instant_its_zone_says() -> None:
    """Refused as Graph wrote it, every Outlook event closed its calendar page."""
    item = calendar_evidence(_graph_event(), account="fictional", now=NOW, chars=4000)

    assert item.occurred_at == datetime(2026, 12, 10, 9, tzinfo=UTC)
    assert item.interval_end == datetime(2026, 12, 10, 10, tzinfo=UTC)


def test_a_wall_time_naming_no_zone_is_never_placed_by_guess() -> None:
    with pytest.raises(ValueError, match="timezone"):
        calendar_evidence(
            _meeting(start={"dateTime": "2026-12-10T09:00:00"}, end={"date": "2026-12-11"}),
            account="fictional",
            now=NOW,
            chars=4000,
        )


def test_an_outlook_invitation_says_which_side_the_person_is_on() -> None:
    """Graph marks no attendee: it states the person's answer, read by the same door."""
    event = _graph_event(
        attendees=[
            {
                "emailAddress": {"address": "robin.work@example.test", "name": "Robin"},
                "status": {"response": "accepted"},
            }
        ],
        isOrganizer=False,
        responseStatus={"response": "tentativelyAccepted"},
    )

    item = calendar_evidence(event, account="fictional", now=NOW, chars=4000)

    assert item.usage_nuance is not None and "invited to this event" in item.usage_nuance
    assert '"myResponse":"tentative"' in item.excerpt


def test_an_outlook_event_the_person_organises_says_so() -> None:
    item = calendar_evidence(
        _graph_event(isOrganizer=True), account="fictional", now=NOW, chars=4000
    )

    assert item.usage_nuance is not None and "organises this event" in item.usage_nuance
    assert "myResponse" not in item.excerpt


def test_a_calendar_that_states_no_answer_keeps_its_excerpt_unchanged() -> None:
    """Google's and iCloud's records gain no field: their evidence keeps its version."""
    item = calendar_evidence(
        _meeting(attendees=[{"email": "robin@example.test", "self": True}]),
        account="fictional",
        now=NOW,
        chars=4000,
    )

    assert "myResponse" not in item.excerpt


def test_the_organiser_is_kept_and_an_event_nobody_marks_says_nothing() -> None:
    item = calendar_evidence(
        _meeting(organizer={"email": "sam@example.net", "displayName": "Sam"}),
        account="fictional",
        now=NOW,
        chars=4000,
    )

    assert '"organizer":{"email":"sam@example.net"' in item.excerpt
    assert item.usage_nuance is None

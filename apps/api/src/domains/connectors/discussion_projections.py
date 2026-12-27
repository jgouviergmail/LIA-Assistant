"""Typed, readable provider projections: dates and record states retain their native meaning."""

from collections.abc import Mapping
from datetime import UTC, datetime
from datetime import date as CivilDate
from typing import Annotated
from urllib.parse import quote, unquote

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.mail_authorship import owner_sent, read_mail_authorship
from src.core.time_parsing import parse_provider_datetime, parse_rfc3339
from src.domains.connectors.clients.calendar_answers import own_answer
from src.domains.shared.discussion_lines import evidence_lines
from src.domains.shared.discussion_sources import (
    DiscussionEvidence,
    GraphRecurrence,
    SourceKey,
    semantic_version,
)


class ProviderValue(BaseModel):
    """The base of a provider projection: frozen, unknown provider fields ignored."""

    model_config = ConfigDict(extra="ignore", frozen=True)


class EventMoment(ProviderValue):
    """A calendar instant or civil date, with its time zone, as the provider sent it."""

    dateTime: AwareDatetime | None = None
    date: CivilDate | None = None
    timeZone: str | None = None

    @field_validator("date", mode="before")
    @classmethod
    def civil_date(cls, value: object) -> object:
        """Refuse an all-day date that arrives as a datetime or a timestamp string."""
        if isinstance(value, datetime) or (isinstance(value, str) and len(value) != 10):
            raise ValueError("calendar civil date must remain a date")
        return value

    @model_validator(mode="before")
    @classmethod
    def placed_on_its_zone(cls, value: object) -> object:
        """Place a wall time written beside its zone on that zone's clock (ADR-380).

        Graph writes ``dateTime`` without an offset and names its zone apart (UTC unless a
        client asks for another); Google and CalDAV write the offset. Refused as it came,
        every Outlook event closed its whole calendar page as malformed. The reading is the
        providers' one door (``parse_provider_datetime``), which also refuses an hour the
        zone skips or repeats. A time already carrying its offset is left as written (its
        evidence keeps its version), and a time naming no zone is never placed by guess.
        """
        if not isinstance(value, Mapping):
            return value
        written, zone = value.get("dateTime"), value.get("timeZone")
        if not (isinstance(written, str) and isinstance(zone, str) and zone):
            return value
        if parse_rfc3339(written) is not None:
            return value
        instant = parse_provider_datetime(value)
        return value if instant is None else {**value, "dateTime": instant}


class EventPerson(ProviderValue):
    """An attendee: address, name, response, and whether it is the account itself."""

    email: str = ""
    displayName: str = ""
    responseStatus: str = ""
    self: bool = False


class CalendarRecord(ProviderValue):
    """A calendar event in the providers' normalised shape."""

    id: Annotated[str, Field(min_length=1, max_length=256)]
    summary: str = ""
    description: str = ""
    start: EventMoment
    end: EventMoment
    originalStartTime: EventMoment | None = None
    recurringEventId: str | None = None
    recurrence: tuple[str, ...] = ()
    recurrence_pattern: GraphRecurrence | None = None
    status: str = "confirmed"
    #: Who organises it, ``self`` when it is the person (ADR-412).
    organizer: EventPerson | None = None
    attendees: tuple[EventPerson, ...] = ()
    #: The person's own answer where the calendar states it instead of marking their
    #: attendee ``self`` (Graph); absent from the excerpt when no calendar states it.
    myResponse: str | None = Field(default=None, exclude_if=lambda value: value is None)
    created: AwareDatetime | None = None


def provider_reference(
    source: SourceKey, account: str, identifier: str, *, occurrence: str = ""
) -> str:
    """Build a reference to a provider object, scoped to its source account.

    The account is hashed, the identifier percent-encoded, and an occurrence (a
    moved recurring instance) suffixed by its hash, so two accounts or two
    occurrences never share a reference.

    Args:
        source: The source.
        account: The source account.
        identifier: The provider's identifier.
        occurrence: The occurrence's original start, for a recurring instance.

    Returns:
        The reference.
    """
    scope = semantic_version((account,))[:16]
    suffix = f"#{semantic_version((occurrence,))[:16]}" if occurrence else ""
    return f"{source.value}:{scope}:{quote(identifier, safe='')}{suffix}"


def provider_identifier(reference: str, source: SourceKey, account: str) -> str:
    """Recover the provider identifier a reference names, for this source account only.

    Args:
        reference: The reference.
        source: The source it must belong to.
        account: The source account it must belong to.

    Returns:
        The provider's identifier.

    Raises:
        ValueError: The reference belongs to another source or account.
    """
    prefix, scope, identifier = reference.split(":", 2)
    if prefix != source.value or scope != semantic_version((account,))[:16]:
        raise ValueError("provider reference belongs to another source account")
    return unquote(identifier.split("#", 1)[0])


def _calendar_nuance(record: CalendarRecord) -> str | None:
    """Which side of the event the person is on (ADR-412), when a calendar says it.

    Whether they are invited is read through the one door every provider's answer goes
    through (``own_answer``): Google and iCloud mark the person's attendee ``self``,
    Graph states their answer (``myResponse``) and marks no attendee.
    """
    lines = evidence_lines()
    if record.organizer is not None and record.organizer.self:
        return lines["calendar_organiser_nuance"]
    if own_answer(record.model_dump()) is not None:
        return lines["calendar_attendee_nuance"]
    return None


def calendar_evidence(
    raw: object, *, account: str, now: datetime, chars: int
) -> DiscussionEvidence:
    """Project a calendar event into planned evidence, keeping native dates and recurrence.

    Args:
        raw: The provider record.
        account: The source account it came from.
        now: The read's clock.
        chars: The excerpt's length bound.

    Returns:
        The evidence; a cancelled event is a cancelled occurrence.
    """
    record = CalendarRecord.model_validate(raw)
    original = record.originalStartTime
    origin = original.model_dump_json() if original else ""
    text = record.model_dump_json()
    return DiscussionEvidence(
        reference=provider_reference(SourceKey.CALENDAR, account, record.id, occurrence=origin),
        source=SourceKey.CALENDAR,
        source_account=account,
        object_id=record.id,
        version=semantic_version((text,)),
        observed_at=now,
        recorded_at=record.created,
        occurred_at=record.start.dateTime,
        planned_date=record.start.date,
        interval_start=record.start.dateTime if record.end.dateTime is not None else None,
        interval_end=record.end.dateTime if record.start.dateTime is not None else None,
        original_start=original.dateTime if original else None,
        original_date=original.date if original else None,
        series_id=record.recurringEventId,
        native_recurrence=record.recurrence_pattern,
        recurrence_rule=next(
            (rule for rule in record.recurrence if rule.startswith("RRULE:")), None
        ),
        assertion="planned",
        occurrence_state="cancelled" if record.status == "cancelled" else "scheduled",
        category="calendar_schedule",
        usage_nuance=_calendar_nuance(record),
        excerpt=text[:chars],
        excerpt_truncated=len(text) > chars,
    )


class EmailRecord(ProviderValue):
    """An e-mail in the providers' normalised shape."""

    id: Annotated[str, Field(min_length=1, max_length=256)]
    subject: str = ""
    from_: str = Field(default="", alias="from")
    #: Whether the person wrote it themself (ADR-412): ahead of the body an excerpt may cut,
    #: and stated for the person's own mail alone, so a received fact keeps its version.
    mail_authorship: str = ""
    to: str = ""
    date: str = ""
    internalDate: str | None = None
    #: What the mailbox itself marks of the message (ADR-379): ahead of the body, which
    #: an excerpt may cut.
    reply_state: str = ""
    body: str = ""
    snippet: str = ""


def _email_nuance(record: EmailRecord) -> str | None:
    """How the fact reads: the person wrote and sent it, the mailbox marks it answered."""
    lines = evidence_lines()
    said = [
        lines[key]
        for key, holds in (
            ("email_sent_nuance", owner_sent(read_mail_authorship(record.mail_authorship))),
            ("email_answered_nuance", bool(record.reply_state)),
        )
        if holds
    ]
    return " ".join(said) or None


def email_evidence(raw: object, *, account: str, now: datetime, chars: int) -> DiscussionEvidence:
    """Project an e-mail into reported evidence, dated by its internal timestamp.

    What its mailbox marks of it is part of the fact — a mail answered since it was read
    is another version — and a mail nothing is marked of keeps the text, so the
    version, it had before the mark was read. A marked mail says how its mark reads
    (its usage nuance). Whether the person wrote it is part of the fact too (ADR-412),
    stated for their own mail alone: a received mail keeps the version it had.

    Args:
        raw: The provider record.
        account: The source account it came from.
        now: The read's clock.
        chars: The excerpt's length bound.

    Returns:
        The evidence.
    """
    record = EmailRecord.model_validate(raw)
    silent = {name for name in ("reply_state", "mail_authorship") if not getattr(record, name)}
    text = record.model_dump_json(by_alias=True, exclude=silent or None)
    recorded = (
        datetime.fromtimestamp(int(record.internalDate) / 1000, UTC)
        if record.internalDate and record.internalDate.isdigit()
        else None
    )
    return DiscussionEvidence(
        reference=provider_reference(SourceKey.EMAILS, account, record.id),
        source=SourceKey.EMAILS,
        source_account=account,
        object_id=record.id,
        version=semantic_version((text,)),
        observed_at=now,
        recorded_at=recorded,
        assertion="reported",
        category="email_message",
        usage_nuance=_email_nuance(record),
        excerpt=text[:chars],
        excerpt_truncated=len(text) > chars,
    )


class ContactName(ProviderValue):
    """A contact's name parts."""

    displayName: str = ""
    givenName: str = ""
    familyName: str = ""


class ContactValue(ProviderValue):
    """A contact's address or number, with its label."""

    value: str = ""
    type: str = ""


class ContactOrganization(ProviderValue):
    """A contact's organisation, title and department."""

    name: str = ""
    title: str = ""
    department: str = ""


class BirthdayDate(ProviderValue):
    """A birthday's month and day, and its year when known."""

    year: int | None = None
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)


class ContactBirthday(ProviderValue):
    """A contact's birthday."""

    date: BirthdayDate


class ContactRecord(ProviderValue):
    """A contact in the providers' normalised shape."""

    resourceName: Annotated[str, Field(min_length=1, max_length=256)]
    names: tuple[ContactName, ...] = ()
    emailAddresses: tuple[ContactValue, ...] = ()
    phoneNumbers: tuple[ContactValue, ...] = ()
    organizations: tuple[ContactOrganization, ...] = ()
    birthdays: tuple[ContactBirthday, ...] = ()
    biographies: tuple[ContactValue, ...] = ()


def contact_evidence(raw: object, *, account: str, now: datetime, chars: int) -> DiscussionEvidence:
    """Project a contact into reported evidence about one subject: the contact.

    Args:
        raw: The provider record.
        account: The source account it came from.
        now: The read's clock.
        chars: The excerpt's length bound.

    Returns:
        The evidence.
    """
    record = ContactRecord.model_validate(raw)
    text = record.model_dump_json()
    return DiscussionEvidence(
        reference=provider_reference(SourceKey.CONTACTS, account, record.resourceName),
        source=SourceKey.CONTACTS,
        source_account=account,
        object_id=record.resourceName,
        subject_id=f"contact:{semantic_version((account,record.resourceName))}",
        version=semantic_version((text,)),
        observed_at=now,
        assertion="reported",
        category="contact_record",
        excerpt=text[:chars],
        excerpt_truncated=len(text) > chars,
    )


class TaskRecord(ProviderValue):
    """A task in the providers' normalised shape."""

    id: Annotated[str, Field(min_length=1, max_length=256)]
    title: str = ""
    notes: str = ""
    status: str = "needsAction"
    due: str | None = None
    completed: str | None = None
    deleted: bool = False
    hidden: bool = False
    recurrence_pattern: GraphRecurrence | None = None


def task_evidence(raw: object, *, account: str, now: datetime, chars: int) -> DiscussionEvidence:
    """Project a task into planned evidence, or reported once its status says completed.

    A completed status is the provider's record, never proof the person did it.

    Args:
        raw: The provider record.
        account: The source account it came from.
        now: The read's clock.
        chars: The excerpt's length bound.

    Returns:
        The evidence.
    """
    record = TaskRecord.model_validate(raw)
    text = record.model_dump_json()
    due = CivilDate.fromisoformat(record.due[:10]) if record.due else None
    complete = record.status == "completed"
    return DiscussionEvidence(
        reference=provider_reference(SourceKey.TASKS, account, record.id),
        source=SourceKey.TASKS,
        source_account=account,
        object_id=record.id,
        version=semantic_version((text,)),
        observed_at=now,
        planned_date=due,
        assertion="reported" if complete else "planned",
        occurrence_state="reported_complete" if complete else "scheduled",
        category="task_record",
        native_recurrence=record.recurrence_pattern,
        usage_nuance=evidence_lines()["task_nuance"],
        excerpt=text[:chars],
        excerpt_truncated=len(text) > chars,
    )

"""Exercise real source adapters against bounded native-client seams, without provider calls."""

from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from src.domains.connectors import discussion_sources as connector_discussion_sources
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.calendar_access import CalendarAccess
from src.domains.connectors.clients.normalizers.microsoft_calendar_normalizer import (
    normalize_graph_event,
)
from src.domains.connectors.discussion_sources import (
    CalendarDiscussionSource,
    ContactDiscussionSource,
    EmailDiscussionSource,
    TaskDiscussionSource,
)
from src.domains.connectors.models import ConnectorType
from src.domains.shared.discussion_sources import (
    ReadOperation,
    ResearchRequest,
    SourceKey,
    SourceReadRequest,
)
from tests.helpers.lia_own_mail import (
    LIA_MAILBOX,
    from_lia,
    install_lia_addresses,
    to_lia_alone,
)
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit


async def test_expanded_occurrences_load_one_parent_declaration_without_parent_private_body(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def listing(**_: object) -> dict[str, object]:
        return {
            "items": [
                {
                    "id": f"instance-{index}",
                    "summary": "Fictional appointment",
                    "recurringEventId": "parent-1",
                    "originalStartTime": {"dateTime": original},
                    "start": {"dateTime": start},
                    "end": {"dateTime": end},
                }
                for index, original, start, end in [
                    (1, "2026-09-20T09:00:00Z", "2026-10-19T09:00:00Z", "2026-10-19T10:00:00Z"),
                    (2, "2026-10-20T09:00:00Z", "2026-10-21T09:00:00Z", "2026-10-21T10:00:00Z"),
                ]
            ]
        }

    async def parent(identifier: str, **_: object) -> dict[str, object]:
        calls.append(identifier)
        return {
            "id": "parent-1",
            "recurrence": ["RRULE:FREQ=MONTHLY"],
            "description": "Private parent body must stay out",
        }

    monkeypatch.setattr(native_clients, "list_events", listing)
    monkeypatch.setattr(native_clients, "get_event", parent, raising=False)
    result = await CalendarDiscussionSource().read(request(SourceKey.CALENDAR))
    assert calls == ["parent-1"]
    assert all(
        item.recurrence_rule == "RRULE:FREQ=MONTHLY" and item.supports for item in result.items
    )
    assert "Private parent body" not in result.model_dump_json()


async def test_an_outlook_calendar_page_is_read_never_refused(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph writes its wall times beside their zone: refused as written, one Outlook event
    closed the whole page as malformed, and a discussion never saw an Outlook calendar."""

    async def listing(**kwargs: object) -> dict[str, object]:
        return {
            "items": [
                normalize_graph_event(
                    {
                        "id": "outlook-1",
                        "subject": "Fictional appointment",
                        "start": {"dateTime": "2026-10-21T09:00:00.0000000", "timeZone": "UTC"},
                        "end": {"dateTime": "2026-10-21T10:00:00.0000000", "timeZone": "UTC"},
                        "createdDateTime": "2026-10-01T08:00:00.1234567Z",
                    }
                )
            ]
        }

    monkeypatch.setattr(native_clients, "list_events", listing)

    result = await CalendarDiscussionSource().read(request(SourceKey.CALENDAR))

    assert result.status == "ok"
    assert [item.occurred_at for item in result.items] == [datetime(2026, 10, 21, 9, tzinfo=UTC)]


NOW = datetime(2026, 10, 20, 10, tzinfo=UTC)


def request(
    source: SourceKey, *, operation: ReadOperation = "recent", query: str | None = None
) -> SourceReadRequest:
    return SourceReadRequest(
        owner_id=UUID(int=1),
        run_id=UUID(int=2),
        policy_revision=0,
        request=ResearchRequest(source=source, operation=operation, query=query),
        now=NOW,
        window_start=NOW - timedelta(days=3),
        window_end=NOW + timedelta(days=7),
        allowed_sources=(source,),
        item_limit=2,
        item_max_chars=4000,
        call_limit=8,
        timeout_seconds=10,
    )


class NativeClient:
    #: A mailbox whose listing already carries each message whole (Gmail, IMAP).
    SEARCH_HITS_ARE_WHOLE = True

    async def list_events(
        self, *, max_results: int, time_min: str, **_: object
    ) -> dict[str, object]:
        assert max_results <= 3 and time_min == request(SourceKey.CALENDAR).window_start.isoformat()
        return {
            "items": [
                {
                    "id": "event",
                    "summary": "Fictional recital",
                    "start": {"dateTime": "2026-10-21T10:00:00Z"},
                    "end": {"dateTime": "2026-10-21T11:00:00Z"},
                }
            ],
            "nextPageToken": "opaque-page",
        }

    async def search_emails(
        self, *, use_cache: bool, headers_only: bool, **_: object
    ) -> dict[str, object]:
        assert use_cache is False and headers_only is False
        return {
            "messages": [{"id": "mail", "subject": "Fictional", "body": "Actual readable content"}],
            "next_page_token": None,
        }

    async def list_task_lists(self, max_results: int) -> dict[str, object]:
        return {"items": [{"id": "list", "title": "Fictional list"}]}

    async def list_tasks(
        self, task_list_id: str, *, show_completed: bool, show_hidden: bool, **_: object
    ) -> dict[str, object]:
        assert task_list_id == "list"
        assert show_completed is True and show_hidden is False
        return {
            "items": [
                {
                    "id": "task",
                    "title": "Fictional",
                    "status": "needsAction",
                    "due": "2026-10-21T00:00:00Z",
                }
            ]
        }

    async def search_contacts(
        self, *, query: str, use_cache: bool, **_: object
    ) -> dict[str, object]:
        assert query == "Alice" and use_cache is False
        return {
            "results": [
                {
                    "person": {
                        "resourceName": "people/alice",
                        "names": [{"displayName": "Fictional Alice"}],
                    }
                }
            ]
        }


@pytest.fixture
def native_clients(monkeypatch: pytest.MonkeyPatch) -> NativeClient:
    client = NativeClient()

    @asynccontextmanager
    async def open_calendar(owner: UUID, **_: object) -> AsyncIterator[CalendarAccess]:
        yield CalendarAccess(
            client=client, calendar_id="primary", connector_type=ConnectorType.GOOGLE_CALENDAR
        )

    @asynccontextmanager
    async def open_client(category: str, owner: UUID, **_: object) -> AsyncIterator[ActiveClient]:
        yield ActiveClient(
            client=client,
            connector_type={
                "email": ConnectorType.GOOGLE_GMAIL,
                "tasks": ConnectorType.GOOGLE_TASKS,
                "contacts": ConnectorType.GOOGLE_CONTACTS,
            }[category],
            preferred_name=None,
        )

    async def authority(
        owner: UUID, kind: ConnectorType, opened: object, *, container: str = ""
    ) -> str:
        return f"{kind.value}:fictional-account:{container}"

    async def authorities(
        owner: UUID, kind: ConnectorType, opened: object, containers: Iterable[str]
    ) -> dict[str, str]:
        return {name: f"{kind.value}:fictional-account:{name}" for name in containers}

    monkeypatch.setattr(
        "src.domains.connectors.discussion_sources.open_active_calendar", open_calendar
    )
    monkeypatch.setattr("src.domains.connectors.discussion_sources.open_active_client", open_client)
    monkeypatch.setattr(
        "src.domains.connectors.discussion_sources.require_reader_authority", authority
    )
    monkeypatch.setattr(
        "src.domains.connectors.discussion_tasks.require_reader_authorities", authorities
    )
    install_owner_identity(monkeypatch, connector_discussion_sources, FICTIONAL_OWNER)
    return client


async def test_calendar_retains_partial_coverage(native_clients: NativeClient) -> None:
    result = await CalendarDiscussionSource().read(request(SourceKey.CALENDAR))
    assert result.items[0].assertion == "planned" and not result.complete
    assert result.status == "truncated"


async def test_a_calendar_cut_without_a_token_is_still_said(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph and CalDAV carry no page token: the door's ``truncated`` says the cut."""

    async def listing(**_: object) -> dict[str, object]:
        return {
            "items": [
                {
                    "id": "event",
                    "summary": "Fictional recital",
                    "start": {"dateTime": "2026-10-21T10:00:00Z"},
                    "end": {"dateTime": "2026-10-21T11:00:00Z"},
                }
            ],
            "truncated": True,
        }

    monkeypatch.setattr(native_clients, "list_events", listing)
    result = await CalendarDiscussionSource().read(request(SourceKey.CALENDAR))
    assert result.status == "truncated"


async def test_email_task_and_contact_reads_use_native_shapes_without_implicit_sources(
    native_clients: NativeClient,
) -> None:
    mail = await EmailDiscussionSource().read(request(SourceKey.EMAILS))
    tasks = await TaskDiscussionSource().read(request(SourceKey.TASKS))
    contacts = await ContactDiscussionSource().read(
        request(SourceKey.CONTACTS, operation="search", query="Alice")
    )
    assert "Actual readable content" in mail.items[0].excerpt
    assert tasks.items[0].planned_date == date(2026, 10, 21)
    assert "Fictional Alice" in contacts.items[0].excerpt


async def test_mail_page_exposes_its_real_opaque_continuation(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def search(**_: object) -> dict[str, object]:
        return {
            "messages": [{"id": "fixture", "subject": "Fictional page"}],
            "next_page_token": "native-opaque-cursor",
        }

    monkeypatch.setattr(native_clients, "search_emails", search, raising=False)
    result = await EmailDiscussionSource().read(request(SourceKey.EMAILS))
    assert result.cursor == "native-opaque-cursor" and not result.complete


async def test_lia_s_own_sms_command_email_is_never_evidence(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 2026-11-18, § 5.5: its subject is the sending code; a discussion's model reads it."""
    from src.domains.shared.sms_command_mail import mint_code

    async def search(**_: object) -> dict[str, object]:
        return {
            "messages": [
                {
                    "id": "command",
                    "subject": mint_code(),
                    "from": "Me <me@example.org>",
                    "to": "me@example.org",
                    "body": "+33612345678\nOn se voit ?",
                },
                {"id": "mail", "subject": "Fictional", "body": "Actual readable content"},
            ],
            "next_page_token": None,
        }

    monkeypatch.setattr(native_clients, "search_emails", search, raising=False)
    result = await EmailDiscussionSource().read(request(SourceKey.EMAILS))
    assert [item.excerpt for item in result.items if "+336" in item.excerpt] == []
    assert len(result.items) == 1


async def test_what_lia_exchanged_with_the_person_by_e_mail_is_never_evidence(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 2026-12-23, § 10: LIA's answer, and the request it answers, are a conversation it
    already had; brought back as evidence, a discussion would open on LIA's own e-mail."""
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)

    async def search(**_: object) -> dict[str, object]:
        return {
            "messages": [
                from_lia({"id": "answer", "subject": "Re: Rappel", "body": "C'est noté."}),
                to_lia_alone({"id": "request", "subject": "Rappel", "body": "Rappelle-moi."}),
                {
                    "id": "shared",
                    "labelIds": ["SENT"],
                    "from": "Robin <robin@example.test>",
                    "to": f"{LIA_MAILBOX}, Sam <sam@example.net>",
                    "subject": "Devis",
                    "body": "Sam, voici le devis.",
                },
            ],
            "next_page_token": None,
        }

    monkeypatch.setattr(native_clients, "search_emails", search, raising=False)

    result = await EmailDiscussionSource().read(request(SourceKey.EMAILS))

    # What also reached somebody else is mail the person sent them: still evidence.
    assert [item.excerpt for item in result.items if "noté" in item.excerpt] == []
    assert [item.excerpt for item in result.items if "Rappelle-moi" in item.excerpt] == []
    assert len(result.items) == 1 and "voici le devis" in result.items[0].excerpt
    assert asked == [request(SourceKey.EMAILS).owner_id]


async def test_the_persons_own_mail_says_so_and_their_drafts_are_never_evidence(
    native_clients: NativeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gmail's window search covers the Sent folder (ADR-379 §15): the person's own mail is
    evidence, told as theirs; a draft is words never sent, no fact at all (ADR-412)."""

    async def search(**_: object) -> dict[str, object]:
        return {
            "messages": [
                {
                    "id": "sent",
                    "labelIds": ["SENT"],
                    "from": "Robin <robin@example.test>",
                    "to": "Sam <sam@example.net>",
                    "subject": "Landing page",
                    "body": "Here it is, shall we call?",
                },
                {
                    "id": "draft",
                    "labelIds": ["DRAFT"],
                    "from": "Robin <robin@example.test>",
                    "subject": "Unsent",
                    "body": "Words never sent",
                },
                {
                    "id": "received",
                    "labelIds": ["INBOX"],
                    "from": "Sam <sam@example.net>",
                    "subject": "Re: Landing page",
                    "body": "Sure",
                },
            ],
            "next_page_token": None,
        }

    monkeypatch.setattr(native_clients, "search_emails", search, raising=False)
    result = await EmailDiscussionSource().read(request(SourceKey.EMAILS))

    by_id = {item.object_id: item for item in result.items}
    assert set(by_id) == {"sent", "received"}
    assert '"mail_authorship":"sent_by_owner"' in by_id["sent"].excerpt
    assert "mail_authorship" not in by_id["received"].excerpt

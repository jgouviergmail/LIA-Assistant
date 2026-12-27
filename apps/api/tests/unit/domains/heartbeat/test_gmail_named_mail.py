"""What a Gmail history names, and what the heartbeat opens of it.

Measured on a real mailbox on 2026-12-26: of the 250 messages a week of « new inbox mail »
named, 65 answered 404, and every one of them was a DRAFT. A mail app saves a reply while it
is written; each save is a new message that deletes the one before, and Gmail lists them all
among the changes of the inbox's threads. The heartbeat opened each, logged an error per
refusal, and counted it among the messages it looks at: ten saves hid the mail behind them.

What it announces is mail still in the INBOX (owner's rule, 2026-12-27): a message the person,
or a rule of theirs, archived, filed, trashed or reported as spam was put away, unread or not.
It takes nobody's place and wakes nobody, while a mail watch (« tell me when Marie replies »)
still sees it: the watch reads the same delta, so the rule holds at the verdict and at the
announcement, never in the reading.

The real Gmail client runs here, over a mailbox that answers as Gmail does, and a push goes
through the sweep that serves it. Outlook and iCloud have no such history: their unread mail
is listed whole from the inbox's own folder, and nothing is opened.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from types import SimpleNamespace
from typing import Any, Self
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import PUSH_WAKE_MAIL_MAX_MESSAGES
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.normalizers.email_normalizer import parse_imap_query
from src.domains.connectors.clients.normalizers.graph_mail_query import graph_mail_query
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.heartbeat import mail_context
from src.domains.push_channels.wake import WakePayload
from src.infrastructure.scheduler import heartbeat_wake_sweep as sweep
from tests.helpers.gmail_mailbox import GmailMailbox
from tests.helpers.mail_providers import Mail, open_mailbox
from tests.helpers.owner_identity import install_owner_identity

pytestmark = pytest.mark.unit

_ACCOUNT = SimpleNamespace(
    id=uuid4(),
    timezone="Europe/Paris",
    email="me@example.org",
    heartbeat_enabled=True,
    heartbeat_disabled_sources=[],
)
_ARRIVED = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)

Road = Callable[[GoogleGmailClient, str], Awaitable[list[str]]]


@pytest.fixture(params=[False, True], ids=["history-of-now", "history-of-arrival"])
def mailbox(request: pytest.FixtureRequest) -> GmailMailbox:
    """The rule holds whichever labels a history record states."""
    return GmailMailbox(address="me@example.org", history_states_arrival=request.param)


@pytest.fixture
async def client(
    mailbox: GmailMailbox, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoogleGmailClient]:
    """The person's own Gmail client on that mailbox, out of Redis."""
    credentials = ConnectorCredentials(
        access_token="token", refresh_token="refresh", expires_at=datetime.now(UTC) + timedelta(1)
    )
    gmail = GoogleGmailClient(_ACCOUNT.id, credentials, MagicMock())
    monkeypatch.setattr(gmail, "_rate_limit", AsyncMock())
    monkeypatch.setattr(gmail, "_is_circuit_breaker_enabled", lambda: False)
    monkeypatch.setattr(gmail, "_get_retry_delay", lambda *_: 0.0)
    # No page kept from another test: every one comes from the mailbox.
    monkeypatch.setattr(gmail, "_mail_cache_scope", AsyncMock(return_value=None))
    # Where each mail stands is another question, asked apart (ADR-379).
    monkeypatch.setattr(gmail, "conversations_of", AsyncMock(return_value={}))
    async with httpx.AsyncClient(transport=mailbox.transport()) as http:
        gmail._http_client = http
        yield gmail


class _DayOfTheMail(datetime):
    """The present of a listing: the day the mailbox's messages arrived."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(datetime(2026, 12, 26, 18, 0, tzinfo=UTC).timestamp(), tz)


async def _announced(
    client: GoogleGmailClient, anchor: str | None, wake: WakePayload | None = None
) -> list[str]:
    """The subjects a decision is given, by the history since ``anchor`` or by the wake."""
    with pytest.MonkeyPatch.context() as patched:
        redis = AsyncMock(get=AsyncMock(return_value=anchor))
        patched.setattr(
            "src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=redis)
        )
        patched.setattr(mail_context, "datetime", _DayOfTheMail)
        install_owner_identity(patched, mail_context)
        listed = await mail_context.unread_mail_summaries(
            client, _ACCOUNT.id, _ACCOUNT, settings, wake
        )
    return [row["subject"] for row in listed or []]


async def _a_tick(client: GoogleGmailClient, anchor: str) -> list[str]:
    """What a tick announces of the history since ``anchor``."""
    return await _announced(client, anchor)


async def _a_first_tick(client: GoogleGmailClient, _anchor: str) -> list[str]:
    """What a tick announces when no anchor is kept: it searches the mailbox."""
    return await _announced(client, None)


@dataclass
class _Push:
    """What one push did: its outcome, what it announced, what the mail watches were shown."""

    outcome: str = ""
    announced: list[str] = field(default_factory=list)
    shown_to_watches: list[str] = field(default_factory=list)


class _Connectors:
    """The account's Gmail credentials, read in a session of their own."""

    @asynccontextmanager
    async def unit_of_work(self) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(get_connector_credentials=AsyncMock(return_value=object()))


async def _served(client: GoogleGmailClient, anchor: str, *, watched: bool = False) -> _Push:
    """Serve a push through the sweep, from the history since ``anchor`` to the announcement.

    Args:
        client: The person's Gmail client.
        anchor: The history id the heartbeat consumed last.
        watched: Whether the account holds a mail watch.
    """
    push = _Push()

    async def announce(payload: WakePayload) -> str:
        push.announced = await _announced(client, anchor, payload)
        return "notified"

    async def arm(_user_id: object, messages: Sequence[dict[str, Any]]) -> int:
        push.shown_to_watches = [message["subject"] for message in messages]
        return 0

    class Opened(GoogleGmailClient):
        """The sweep opens a client of its own: it is handed the test's."""

        def __new__(cls, *_: object) -> GoogleGmailClient:  # type: ignore[misc]
            return client

    watches = "src.domains.scheduled_actions.mail_watches"
    redis = AsyncMock(get=AsyncMock(return_value=anchor), set=AsyncMock(return_value=True))
    rules = SimpleNamespace(
        push_wake_payload_ttl_seconds=3600,
        push_wake_cooldown_minutes=20,
        push_wake_mail_require_labels=[],
        push_wake_mail_exclude_labels=[],
        push_wake_mail_exclude_list_mail=False,
    )
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(sweep, "settings", rules)
        patched.setattr(sweep, "get_redis_cache", AsyncMock(return_value=redis))
        patched.setattr(sweep, "_load_user", AsyncMock(return_value=_ACCOUNT))
        patched.setattr(sweep, "record_surface_consultations", MagicMock())
        patched.setattr(sweep, "_serve_heartbeat", announce)
        patched.setattr(f"{watches}.has_mail_watches", AsyncMock(return_value=watched))
        patched.setattr(f"{watches}.arm_mail_watches", arm)
        patched.setattr(
            "src.domains.connectors.session_scope.DetachedConnectorService", _Connectors
        )
        patched.setattr(
            "src.domains.connectors.clients.google_gmail_client.GoogleGmailClient", Opened
        )
        # The test owns the client: the sweep closes one it opened for itself.
        patched.setattr(client, "close", AsyncMock())
        push.outcome = await sweep._serve_one(
            redis,
            WakePayload(
                user_id=_ACCOUNT.id, provider="google_gmail", enqueued_at=datetime.now(UTC)
            ),
        )
    return push


async def _a_push(client: GoogleGmailClient, anchor: str) -> list[str]:
    """What a push announces of the history since ``anchor``."""
    return (await _served(client, anchor)).announced


_ON_BOTH_ROADS = pytest.mark.parametrize("road", [_a_tick, _a_push])
_ON_EVERY_ROAD = pytest.mark.parametrize("road", [_a_tick, _a_push, _a_first_tick])
_WHEREVER_IT_WENT = pytest.mark.parametrize(
    "place", [(), ("Label_7",), ("TRASH",), ("SPAM",)], ids=["archived", "filed", "trash", "spam"]
)


def _receive(
    mailbox: GmailMailbox, message_id: str, *, labels: Sequence[str] = ("INBOX", "UNREAD")
) -> None:
    """A message arrives, the latest of them all, named by its subject."""
    mailbox.receive(
        message_id,
        [("From", "Paul <paul@example.org>"), ("To", mailbox.address), ("Subject", message_id)],
        at=_ARRIVED + timedelta(minutes=int(mailbox.history_id) - 100),
        labels=labels,
    )


def _errors(logs: list[Any]) -> list[str]:
    return [line["event"] for line in logs if line["log_level"] in {"error", "critical"}]


@_ON_BOTH_ROADS
async def test_the_saves_of_a_reply_being_written_hide_no_mail_and_are_never_opened(
    road: Road, mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    saves = [f"save-{rank}" for rank in range(PUSH_WAKE_MAIL_MAX_MESSAGES + 5)]
    for before, save in zip([None, *saves], saves, strict=False):
        mailbox.save_draft(save, replacing=before)

    with capture_logs() as logs:
        told = await road(client, anchor)

    assert told == ["Devis"]
    assert mailbox.calls("get") == 1
    assert _errors(logs) == []


@_ON_BOTH_ROADS
async def test_a_mail_deleted_before_it_is_opened_is_an_answer_not_an_error(
    road: Road, mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    """More of them than a decision looks at, and the mail that arrived before is still told."""
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    for rank in range(PUSH_WAKE_MAIL_MAX_MESSAGES + 5):
        _receive(mailbox, f"deleted-{rank}")
        mailbox.fail(f"get:deleted-{rank}", 404)

    with capture_logs() as logs:
        told = await road(client, anchor)

    assert told == ["Devis"]
    assert _errors(logs) == []


@_ON_BOTH_ROADS
async def test_any_other_refusal_keeps_its_error_and_its_place(
    road: Road, mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    _receive(mailbox, "refused")
    mailbox.fail("get:refused", 403)

    with capture_logs() as logs:
        told = await road(client, anchor)

    assert told == ["Devis"]
    refused = next(line for line in logs if line["event"] == "api_client_error")
    assert (refused["log_level"], refused["status_code"]) == ("error", 403)


@_ON_EVERY_ROAD
@_WHEREVER_IT_WENT
async def test_mail_put_away_unopened_is_never_announced(
    road: Road, place: tuple[str, ...], mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    _receive(mailbox, "Facture")
    mailbox.take_out_of_the_inbox("Facture", *place)

    assert await road(client, anchor) == ["Devis"]


@_ON_EVERY_ROAD
async def test_mail_a_rule_filed_as_it_arrived_is_never_announced(
    road: Road, mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    _receive(mailbox, "Facture", labels=("UNREAD", "Label_7"))

    assert await road(client, anchor) == ["Devis"]


@_ON_EVERY_ROAD
async def test_mail_put_away_takes_the_place_of_no_mail_still_in_the_inbox(
    road: Road, mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    """More of it than a decision looks at, all arrived since the mail still waiting."""
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    for rank in range(PUSH_WAKE_MAIL_MAX_MESSAGES + 5):
        _receive(mailbox, f"put away {rank}")
        mailbox.take_out_of_the_inbox(f"put away {rank}")

    assert await road(client, anchor) == ["Devis"]


@_ON_EVERY_ROAD
@pytest.mark.parametrize(
    "labels",
    [("INBOX", "UNREAD", "CATEGORY_UPDATES"), ("INBOX", "UNREAD", "SENT")],
    ids=["under a tab of the inbox", "sent to oneself"],
)
async def test_mail_of_the_inbox_is_announced_whatever_else_it_carries(
    road: Road, labels: tuple[str, ...], mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis", labels=labels)

    assert await road(client, anchor) == ["Devis"]


@_WHEREVER_IT_WENT
async def test_a_push_whose_every_message_left_the_inbox_wakes_nobody(
    place: tuple[str, ...], mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    for subject in ("Devis", "Facture"):
        _receive(mailbox, subject)
        mailbox.take_out_of_the_inbox(subject, *place)

    push = await _served(client, anchor)

    assert (push.outcome, push.announced) == ("no_signal", [])


@_WHEREVER_IT_WENT
async def test_a_mail_watch_still_sees_the_mail_put_away(
    place: tuple[str, ...], mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    """« Tell me when Marie replies » is about her reply, not about where it is kept."""
    anchor = mailbox.history_id
    _receive(mailbox, "put away since")
    mailbox.take_out_of_the_inbox("put away since", *place)
    _receive(mailbox, "filed by a rule", labels=("UNREAD", "Label_7"))

    push = await _served(client, anchor, watched=True)

    assert push.shown_to_watches == ["filed by a rule", "put away since"]
    assert push.outcome == "no_signal"


async def test_a_mail_watch_sees_the_mail_put_away_beside_the_mail_announced(
    mailbox: GmailMailbox, client: GoogleGmailClient
) -> None:
    anchor = mailbox.history_id
    _receive(mailbox, "Devis")
    _receive(mailbox, "Facture")
    mailbox.take_out_of_the_inbox("Facture")

    push = await _served(client, anchor, watched=True)

    assert push.shown_to_watches == ["Facture", "Devis"]
    assert (push.outcome, push.announced) == ("notified", ["Devis"])
    # One delta, one read of each message, for the watch and for the announcement.
    assert (mailbox.calls("history"), mailbox.calls("get")) == (1, 2)


class _DayOfTheOthers(datetime):
    """The present of the other providers' listing: the day their messages arrived."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(datetime(2026, 12, 8, 18, 0, tzinfo=UTC).timestamp(), tz)


@pytest.mark.parametrize("provider", ["microsoft", "apple"])
async def test_the_other_providers_name_no_message_a_decision_would_open(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No history, so no message named earlier: the listing itself carries each one. Outlook
    never says of a message that it is in the inbox: only the folder asked for says it, and
    its silence sets nothing aside."""
    client, _server = open_mailbox(provider, [Mail("Devis"), Mail("Facture")], monkeypatch)
    opened = AsyncMock()
    monkeypatch.setattr(client, "get_message", opened)
    monkeypatch.setattr(mail_context, "datetime", _DayOfTheOthers)
    install_owner_identity(monkeypatch, mail_context)

    told = await mail_context.unread_mail_summaries(client, _ACCOUNT.id, _ACCOUNT, settings, None)

    assert [row["subject"] for row in told or []] == ["Devis", "Facture"]
    opened.assert_not_awaited()


def test_the_other_providers_are_asked_what_they_were_asked_before_the_inbox_was_named() -> None:
    """Both read the inbox's folder for a search that names none: naming it changes nothing."""
    before, now = "is:unread after:2026/12/26", "is:unread in:inbox after:2026/12/26"

    graph = [graph_mail_query(query) for query in (before, now)]
    assert graph[0].folder == graph[1].folder == "inbox"
    assert (graph[0].params, graph[0].folder_name) == (graph[1].params, graph[1].folder_name)

    imap = [parse_imap_query(query) for query in (before, now)]
    assert str(imap[0].criteria) == str(imap[1].criteria)
    # No folder is the INBOX for the client (``apple_imap.search_folder``).
    assert (imap[0].folder, imap[1].folder) == (None, "inbox")

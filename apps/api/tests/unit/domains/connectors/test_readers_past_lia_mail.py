"""Every reader of the person's mailbox finds their mail behind what LIA exchanged with them.

« My last 3 e-mails » answered one (2026-12-25): the chat listed three, set two of LIA's own
aside, and had nothing left to show. Every surface that lists the mailbox for a model did the
same: the briefing, the heartbeat, a person's 360° view, a contact's card, the radio. Found one
surface at a time, the next one forgets again; so the family is run whole, each reader through
its own entry point, on the three clients LIA ships, over a mailbox where LIA wrote last.

The list is held complete by the registry (``connectors/mail_listers``): a module that lists the
mailbox and sets mail aside is run here, or says there why it pages the mailbox itself.

Nor does what LIA wrote stand for somebody's reply: copied on a mail to a friend, it answers the
person in the same conversation, and every surface that tells where a sent mail stands is run on it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from types import ModuleType, SimpleNamespace
from typing import Any, Final, Self
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import (
    ROUTINE_WATCH_MAX_ITEMS,
    TOOL_ASSIST_CONTACT_MESSAGES_MAX,
    WORKBENCH_CONTACT_HISTORY_ITEMS,
)
from src.core.mail_reply_state import REPLY_STATE_KEY
from src.domains.agents.emails import writing_style
from src.domains.agents.tools.emails_tools import GetEmailsTool
from src.domains.briefing import fetchers
from src.domains.briefing.awaited_mail import fetch_awaited_mail
from src.domains.connectors import active_client
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.connectors.clients.protocols import EmailClientProtocol
from src.domains.connectors.mail_listers import MAIL_LISTERS, CommandMail, OwnMail
from src.domains.connectors.models import ConnectorType
from src.domains.heartbeat import mail_context
from src.domains.radio.personal import MAX_PER_SOURCE, PersonalSource
from src.domains.radio.readers import sent_mail
from src.domains.relations.overview import fallback
from src.domains.relations.providers import emails as exchanged
from src.domains.shared.sms_command_mail import mint_code
from src.domains.tool_assists import contact_card
from src.domains.tool_assists.door import AssistRun
from src.domains.workbench import contacts_history, mail_reading
from src.domains.workbench.schemas.mail import MessageRef, ReplyMarksRequest
from tests.helpers.lia_own_mail import LIA_MAILBOX, install_lia_addresses
from tests.helpers.mail_providers import ME, PROVIDERS, Mail, open_mailbox, subjects
from tests.helpers.owner_identity import install_owner_identity
from tests.helpers.watched_mailbox import serve_checks

pytestmark = pytest.mark.unit

_PAUL: Final = "paul@example.org"
#: The day every message of the bench is dated.
_DAY: Final = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
#: More of LIA's e-mails than any reader looks at: filtered after its page, none is left.
_LIA_WROTE: Final = 25

Read = Callable[[EmailClientProtocol, pytest.MonkeyPatch], Awaitable[list[str]]]


def _opens(
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    client: EmailClientProtocol,
    door: str = "open_active_client",
) -> None:
    """The module's door to the person's mailbox opens this one."""

    @asynccontextmanager
    async def opened(*_: object, **__: object) -> AsyncIterator[ActiveClient]:
        yield ActiveClient(
            client=client, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    monkeypatch.setattr(module, door, opened)


async def _the_chat(client: EmailClientProtocol, _: pytest.MonkeyPatch) -> list[str]:
    result = await GetEmailsTool().execute_api_call(
        client, uuid4(), query="in:inbox", max_results=5, detail="metadata"
    )
    return subjects(result["emails"])


async def _the_briefing(client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    _opens(monkeypatch, active_client, client)
    install_owner_identity(monkeypatch, fetchers)
    card = await fetchers.fetch_mails(
        user=SimpleNamespace(id=uuid4()),
        user_tz=ZoneInfo("Europe/Paris"),
        language="en",
        qualify_items=False,
    )
    return [item.subject for item in card.items]


async def _a_routine_s_check(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """Every provider owes a check that many; one that lists a page at once hands more."""
    serve_checks(monkeypatch, client, now=_DAY)
    awaited = await fetch_awaited_mail(user=SimpleNamespace(id=uuid4()), query="Paul")
    return [mail.subject for mail in awaited][:ROUTINE_WATCH_MAX_ITEMS]


class _BenchClock(datetime):
    """The clock of a reader that asks for the present: the bench's own day."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(_DAY.timestamp(), tz)


async def _the_heartbeat(client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """By its search: what a tick reads when no Gmail delta names the new mail."""
    monkeypatch.setattr(mail_context, "datetime", _BenchClock)
    no_delta = AsyncMock(return_value=None)
    monkeypatch.setattr("src.domains.heartbeat.gmail_delta.delta_messages_or_none", no_delta)
    install_owner_identity(monkeypatch, mail_context)
    account = SimpleNamespace(timezone="Europe/Paris")
    listed = await mail_context.unread_mail_summaries(client, uuid4(), account, settings, None)
    return subjects(listed or [])


async def _the_writing_style(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    _opens(monkeypatch, writing_style, client)
    sent = await writing_style._read_sent(uuid4(), 5, None)
    assert isinstance(sent, list)
    return subjects(sent)


async def _the_radio(client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    _opens(monkeypatch, sent_mail, client)
    drafts = await sent_mail.read_sent_mail(uuid4(), now=_DAY, tz=UTC)
    return [draft.text.split('"')[1] for draft in drafts]


async def _a_person_by_name(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    _opens(monkeypatch, fallback, client, "open_category_client")
    install_owner_identity(monkeypatch, fallback)
    return subjects(await fallback.fetch_recent_emails(uuid4(), "Paul") or [])


async def _a_person_by_address(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    _opens(monkeypatch, exchanged, client, "open_category_client")
    monkeypatch.setattr(exchanged, "qualify_rows", AsyncMock(return_value={}))
    found = await exchanged.fetch_exchanged_emails(
        uuid4(), addresses=[_PAUL], limit=5, window_days=30, now=_DAY
    )
    return [email.subject for email in found]


async def _a_contact_s_card(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    _opens(monkeypatch, contact_card, client, "open_tool_client")
    monkeypatch.setattr(contact_card, "words_as_shown", AsyncMock(return_value="Paul"))
    run = AssistRun(
        user_id=uuid4(), language="en", config=RunnableConfig(callbacks=[]), sections=("mail",)
    )
    return [exchange.subject for exchange in await contact_card._latest_from(run, _PAUL)]


async def _a_contact_s_history(client: EmailClientProtocol, _: pytest.MonkeyPatch) -> list[str]:
    return [email.subject for email, _message in await contacts_history._exchanged(client, [_PAUL])]


@dataclass(frozen=True, slots=True)
class _Reader:
    """One surface that lists the person's mailbox and sets mail aside.

    Attributes:
        read: Runs it on an open mailbox; the subjects it tells, in its order.
        tells: How many messages it tells.
        searches: How many searches it makes.
        sent: Whether it reads the Sent folder.
        shows_own: Whether it shows what LIA sent, and leaves out its SMS commands alone.
    """

    read: Read
    tells: int
    searches: int = 1
    sent: bool = False
    shows_own: bool = False


_READERS: Final[dict[str, _Reader]] = {
    "domains/agents/tools/emails_tools.py": _Reader(_the_chat, tells=5),
    "domains/briefing/fetchers.py": _Reader(_the_briefing, tells=settings.briefing_max_mails_items),
    # A watch is looked for in the inbox, then in every folder.
    "domains/briefing/awaited_mail.py": _Reader(
        _a_routine_s_check, tells=ROUTINE_WATCH_MAX_ITEMS, searches=2
    ),
    "domains/heartbeat/mail_context.py": _Reader(
        _the_heartbeat, tells=settings.heartbeat_context_emails_max
    ),
    "domains/agents/emails/writing_style.py": _Reader(_the_writing_style, tells=5, sent=True),
    "domains/radio/readers/sent_mail.py": _Reader(
        _the_radio, tells=MAX_PER_SOURCE[PersonalSource.SENT_MAILS], sent=True
    ),
    "domains/relations/overview/fallback.py": _Reader(
        _a_person_by_name, tells=fallback._RECENT_EMAILS_LIMIT
    ),
    # A person is searched by what they sent, what was sent to them, and with them in copy.
    "domains/relations/providers/emails.py": _Reader(_a_person_by_address, tells=5, searches=3),
    "domains/tool_assists/contact_card.py": _Reader(
        _a_contact_s_card, tells=TOOL_ASSIST_CONTACT_MESSAGES_MAX
    ),
    "domains/workbench/contacts_history.py": _Reader(
        _a_contact_s_history, tells=WORKBENCH_CONTACT_HISTORY_ITEMS, searches=3, shows_own=True
    ),
}

_ON_EVERY_PROVIDER = [
    pytest.param(module, provider, id=f"{module.rsplit('/', 1)[-1]}-{provider}")
    for module in _READERS
    for provider in PROVIDERS
]


def _theirs(reader: _Reader) -> list[Mail]:
    """More of the person's own mail than the reader tells, the newest first."""
    names = [f"mail {rank}" for rank in range(reader.tells + 3)]
    if reader.sent:
        return [Mail(name, sender=ME, to=f"Paul <{_PAUL}>", sent=True) for name in names]
    return [Mail(name, sender=f"Paul <{_PAUL}>") for name in names]


def _set_aside(reader: _Reader) -> Mail:
    """What the reader leaves out: LIA's e-mail, the person's to LIA, or an SMS command."""
    if reader.shows_own:
        return Mail(mint_code(), sender=ME, to=ME)
    if reader.sent:
        return Mail("Rappel", sender=ME, to=LIA_MAILBOX, sent=True)
    return Mail("Re: Rappel", sender=f"LIA <{LIA_MAILBOX}>")


@pytest.mark.parametrize(("module", "provider"), _ON_EVERY_PROVIDER)
async def test_what_lia_wrote_last_takes_the_place_of_nobody_s_mail(
    module: str, provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = _READERS[module]
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    theirs = _theirs(reader)
    mails = [*[_set_aside(reader)] * _LIA_WROTE, *theirs]
    client, _server = open_mailbox(provider, mails, monkeypatch)

    told = await reader.read(client, monkeypatch)

    assert told == [mail.subject for mail in theirs[: reader.tells]]


@pytest.mark.parametrize(("module", "provider"), _ON_EVERY_PROVIDER)
async def test_a_mailbox_lia_never_wrote_to_is_listed_once_per_search(
    module: str, provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading past LIA's mail costs nothing where there is none (ADR-414)."""
    reader = _READERS[module]
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    client, server = open_mailbox(provider, _theirs(reader), monkeypatch)

    told = await reader.read(client, monkeypatch)

    assert len(told) == reader.tells
    assert server.listings == reader.searches


@pytest.mark.parametrize("provider", ["google", "microsoft"])
async def test_a_search_of_every_folder_leaves_out_what_the_person_wrote_to_lia(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """« The mails about Rome » reads the Sent folder too, where their request to LIA sits.

    iCloud is not run: it reads the inbox alone, whatever the search names (ADR-287).
    """
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    asked_lia = Mail("Rome: find me a hotel", sender=ME, to=LIA_MAILBOX, sent=True)
    theirs = [Mail("Rome: the hotel"), Mail("Rome: my answer", sender=ME, to=_PAUL, sent=True)]
    client, server = open_mailbox(provider, [*[asked_lia] * _LIA_WROTE, *theirs], monkeypatch)

    result = await GetEmailsTool().execute_api_call(
        client, uuid4(), query="Rome in:anywhere", max_results=2, detail="metadata"
    )

    assert subjects(result["emails"]) == ["Rome: the hotel", "Rome: my answer"]
    # A folder keeps its id: asked once, however many pages are read (ADR-414).
    assert len(server.folders) == len(set(server.folders))


def test_every_lister_that_sets_mail_aside_is_run_here() -> None:
    """A surface nobody runs over a mailbox LIA wrote to is the next one to answer one of three."""
    sets_aside = {
        module
        for module, lister in MAIL_LISTERS.items()
        if CommandMail.DROPPED is lister.command_mail or OwnMail.DROPPED is lister.own_mail
    }
    pages_itself = {module for module, lister in MAIL_LISTERS.items() if lister.own_pages}

    assert set(_READERS) == sets_aside - pages_itself


async def _the_chat_says(client: EmailClientProtocol, _: pytest.MonkeyPatch) -> object:
    result = await GetEmailsTool().execute_api_call(
        client, uuid4(), query="in:sent", max_results=1, detail="metadata"
    )
    return result["emails"][0][REPLY_STATE_KEY]["status"]


async def _a_person_by_name_says(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> object:
    _opens(monkeypatch, fallback, client, "open_category_client")
    install_owner_identity(monkeypatch, fallback)
    return await fallback.fetch_recent_emails(uuid4(), "Paul")


async def _a_person_by_address_says(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> object:
    _opens(monkeypatch, exchanged, client, "open_category_client")
    monkeypatch.setattr(exchanged, "qualify_rows", AsyncMock(return_value={}))
    [email] = await exchanged.fetch_exchanged_emails(
        uuid4(), addresses=[_PAUL], limit=5, window_days=30, now=_DAY
    )
    return email.reply_state


async def _a_contact_s_history_says(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> object:
    _opens(monkeypatch, contacts_history, client, "open_tool_client")
    history = await contacts_history._mail_with(uuid4(), ZoneInfo("Europe/Paris"), [_PAUL])
    return [row.reply for row in (*history.received, *history.sent)]


async def _the_mail_screen_says(
    client: EmailClientProtocol, monkeypatch: pytest.MonkeyPatch
) -> object:
    _opens(monkeypatch, mail_reading, client, "open_tool_client")
    asked = ReplyMarksRequest(messages=[MessageRef(id="m1", thread_id="m1")])
    return await mail_reading.read_reply_marks(uuid4(), ZoneInfo("Europe/Paris"), asked)


#: Every surface that tells where a mail the person SENT stands, and what it says of one.
_SAYS: Final[dict[str, Callable[..., Awaitable[object]]]] = {
    "the chat": _the_chat_says,
    "a person by name": _a_person_by_name_says,
    "a person by address": _a_person_by_address_says,
    "a contact's history": _a_contact_s_history_says,
    "the mail screen": _the_mail_screen_says,
}


def _answered_by(writer: str) -> Callable[..., Awaitable[dict[str, Conversation]]]:
    """Each mail asked, sent to Paul with LIA in copy, then one message ``writer`` wrote."""

    async def conversations_of(
        messages: Sequence[Mapping[str, Any]], _max_messages: int
    ) -> dict[str, Conversation]:
        def held(thread: str) -> Conversation:
            sent = {
                "id": thread,
                "threadId": thread,
                "labelIds": ["SENT"],
                "from": ME,
                "to": _PAUL,
                "cc": LIA_MAILBOX,
                "internalDate": "1789493085929",
            }
            after = {
                "id": f"{thread}-after",
                "threadId": thread,
                "labelIds": ["INBOX"],
                "from": writer,
                "to": ME,
                "internalDate": "1789493985929",
            }
            return Conversation(messages=(sent, after))

        return {str(message["threadId"]): held(str(message["threadId"])) for message in messages}

    return conversations_of


@pytest.mark.parametrize("surface", _SAYS)
async def test_only_the_friend_s_reply_is_told_as_a_reply(
    surface: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    client, _server = open_mailbox(
        "google", [Mail("Devis", sender=ME, to=_PAUL, sent=True)], monkeypatch
    )
    told: dict[str, bool] = {}
    for writer in (_PAUL, LIA_MAILBOX):
        monkeypatch.setattr(client, "conversations_of", _answered_by(writer))
        said = str(await _SAYS[surface](client, monkeypatch))
        # The status itself, or the words a model reads of it (``reply_state_fields``).
        told[writer] = "reply received" in said.replace("_", " ")

    assert told == {_PAUL: True, LIA_MAILBOX: False}

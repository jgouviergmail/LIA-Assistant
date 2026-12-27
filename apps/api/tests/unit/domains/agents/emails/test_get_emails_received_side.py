"""« My 5 latest received e-mails » are five, a note the person sent themselves included.

On 2026-12-26 the chat answered four: the fifth was a note the owner had sent themself,
which Gmail keeps once, labelled ``SENT`` and ``INBOX``. The owner's rules since: the number
asked is the number shown; a message they send themselves is one they want seen, never set
aside; only what was exchanged with LIA's mailbox is. So a search of the person's received
mail never writes ``-in:sent`` (it dropped the note): the tool hands the door the person
whose received side it asks for, and the door passes over only what they sent to others
alone, reading on to the number asked.
"""

from __future__ import annotations

from typing import Final
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools.emails_tools import GetEmailsTool
from src.infrastructure.owner_identity import OwnerIdentity
from tests.helpers.lia_own_mail import install_lia_addresses
from tests.helpers.mail_providers import ME, PROVIDERS, Mail, open_mailbox, subjects
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = [pytest.mark.unit]

_OWNER: Final = OwnerIdentity.build(
    full_name="Jeanne Fictional",
    login_email=ME,
    account_addresses=(),
    phone_number=None,
    phone_verified=False,
)


def _mailbox(provider: str) -> list[Mail]:
    """A note to oneself, a reply sent to Paul alone, then three messages received.

    Gmail keeps the note once, marked sent; Outlook and iCloud file a copy in the inbox.
    """
    return [
        Mail("note", sender=f"Jeanne <{ME}>", to=ME, sent=provider == "google"),
        Mail("reply", sender=f"Jeanne <{ME}>", to="Paul <paul@example.org>", sent=True),
        Mail("a"),
        Mail("b"),
        Mail("c"),
    ]


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_received_mail_keeps_the_note_to_oneself_and_the_number_asked(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model that writes « not the sent ones » asks for the received side: the note stays,
    the reply to Paul is passed over, and three are answered."""
    install_lia_addresses(monkeypatch)
    client, _server = open_mailbox(provider, _mailbox(provider), monkeypatch)
    tool = GetEmailsTool()
    tool.runtime = make_tool_runtime(owner_identity=_OWNER)

    result = await tool.execute_api_call(
        client, uuid4(), query="-in:sent", max_results=3, detail="metadata", use_cache=False
    )

    assert subjects(result["emails"]) == ["note", "a", "b"]
    assert "-in:sent" not in result["query"]
    assert result["emails"][0]["mail_authorship"] == "sent_to_self"


async def test_a_page_at_the_ceiling_says_one_request_serves_no_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« My 30 latest e-mails » reach the tool as the ceiling (the planner brings a number
    inside its published bound): the answer must say the page is the most one request
    serves, never that these are all the e-mails there are."""
    install_lia_addresses(monkeypatch)
    ceiling = settings.emails_tool_default_max_results
    client, _server = open_mailbox(
        "google", [Mail(str(rank)) for rank in range(ceiling + 5)], monkeypatch
    )
    tool = GetEmailsTool()

    result = await tool.execute_api_call(
        client, uuid4(), query="in:inbox", max_results=ceiling, detail="metadata", use_cache=False
    )

    message = tool.format_registry_response(result).message
    assert len(result["emails"]) == ceiling
    assert f"at most {ceiling} e-mails per request" in message
    assert "never say there is no other" in message


async def test_a_page_short_of_the_ceiling_says_nothing_of_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_lia_addresses(monkeypatch)
    client, _server = open_mailbox("google", [Mail(str(rank)) for rank in range(8)], monkeypatch)
    tool = GetEmailsTool()

    result = await tool.execute_api_call(
        client, uuid4(), query="in:inbox", max_results=5, detail="metadata", use_cache=False
    )

    assert "per request" not in tool.format_registry_response(result).message


def test_the_answer_keeps_a_note_to_oneself_among_received_mail() -> None:
    """The answer chooses its records AFTER the count: told only who wrote it, the production
    model left the note out of « my 5 latest received e-mails » 6 times in 6, and 0 times in
    6 once its selection rule says it (bench of 2026-12-26). The rule sits beside the one
    that narrows a selection to the request's own criteria."""
    prompt = load_prompt("response_system_prompt_base")
    narrowing = "- Retain strictly the items matching the specified parameters"
    rule = (
        "- A message the account owner sent to themselves reached their own inbox: it is e-mail"
        " they received, and a listing of received e-mails keeps it."
    )
    assert rule in prompt
    assert prompt.index(narrowing) < prompt.index(rule)


async def test_a_search_naming_a_folder_reads_it_as_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A folder the query names is read as written: nothing of the person's is set aside."""
    install_lia_addresses(monkeypatch)
    client, _server = open_mailbox("google", _mailbox("google"), monkeypatch)
    tool = GetEmailsTool()
    tool.runtime = make_tool_runtime(owner_identity=_OWNER)

    result = await tool.execute_api_call(
        client, uuid4(), query="in:sent", max_results=3, detail="metadata", use_cache=False
    )

    assert subjects(result["emails"]) == ["note", "reply"]

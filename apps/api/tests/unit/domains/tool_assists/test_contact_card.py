"""What LIA finds for a contact's card (ADR-372, lot 10).

A value reaches the page only if the message it cites says it, and only if the card lacks it: what
refuses invention is structural. The whole message is read, its signature included. A photographed
card is redrawn first, and what the model reads is held to what the editor can take.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from src.core.constants import (
    EMAIL_HTML_TEXT_MAX_CHARS,
    TOOL_ASSIST_CARD_MAX_SIDE,
    TOOL_ASSIST_CONTACT_MESSAGES_MAX,
    TOOL_ASSIST_CONTACT_VALUE_MAX_CHARS,
)
from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.contact_photos import ContactPhoto
from src.domains.connectors.clients.normalizers import html_text
from src.domains.tool_assists import contact_card
from src.domains.tool_assists.contact_card import (
    CardDraft,
    Exchange,
    FoundValue,
    FoundValues,
    WordsDraft,
    complete_contact,
    contact_from_card,
    contact_from_words,
    proposed_contact,
    proposed_contact_from_words,
    proposed_values,
    said_in,
)
from src.domains.tool_assists.door import AssistRun
from src.domains.workbench.schemas.contacts import Contact, ContactAddress, ContactValue
from tests.helpers.lia_own_mail import LIA_MAILBOX, from_lia, install_lia_addresses

pytestmark = pytest.mark.unit

SIGNED = "Hello,\n\nThanks.\n\nAna Silva\nSales lead, Acme Ltd\n+33 6 12 34 56 78\nwww.acme.example"
BARE: dict[str, Any] = {
    "id": "c1",
    "name": "Ana Silva",
    "given_name": None,
    "family_name": None,
    "email": "ana@acme.example",
    "phone": None,
    "organization": None,
    "name_key": "ana silva",
    "emails": [ContactValue(value="ana@acme.example", type=None)],
    "phones": [],
    "addresses": [],
    "notes": None,
}


def _contact(**fields: Any) -> Contact:
    return Contact(**{**BARE, **fields})


def _exchange(words: str = SIGNED, message_id: str = "m1") -> Exchange:
    return Exchange(message_id=message_id, subject="Budget", received=None, words=words)


def _found(field: str, value: str, message: int = 1) -> FoundValue:
    return FoundValue(field=field, value=value, message=message)


def _run() -> AssistRun:
    return AssistRun(
        user_id=uuid4(),
        language="fr",
        config=RunnableConfig(callbacks=[]),
        sections=("contacts", "mail"),
    )


def _code(refused: pytest.ExceptionInfo[BaseAPIException]) -> str:
    detail = refused.value.detail
    assert isinstance(detail, dict)
    return str(detail["code"])


@pytest.mark.parametrize(
    ("field", "value", "held"),
    [
        ("phone", "+33612345678", True),
        ("phone", "06 12 34 56 78", False),
        ("job_title", "sales LEAD,  Acme", True),
        ("organization", "Other Ltd", False),
    ],
)
def test_a_value_is_said_by_its_digits_or_word_for_word(field: str, value: str, held: bool) -> None:
    assert said_in(field, value, SIGNED) is held


def test_what_a_message_says_and_the_card_lacks_keeps_its_source() -> None:
    draft = FoundValues(
        values=[_found("phone", "+33 6 12 34 56 78"), _found("organization", "Acme Ltd")]
    )

    values = proposed_values(draft, _contact(), [_exchange()])

    assert [(value.field, value.value, value.message_id) for value in values] == [
        ("phone", "+33 6 12 34 56 78", "m1"),
        ("organization", "Acme Ltd", "m1"),
    ]
    assert values[0].subject == "Budget"


def test_a_value_no_message_says_never_reaches_the_page() -> None:
    draft = FoundValues(values=[_found("phone", "+33 1 99 99 99 99"), _found("website", "acme.ai")])

    assert proposed_values(draft, _contact(), [_exchange()]) == []


def test_a_value_citing_no_message_is_dropped() -> None:
    draft = FoundValues(
        values=[_found("organization", "Acme Ltd", 0), _found("organization", "Acme Ltd", 9)]
    )

    assert proposed_values(draft, _contact(), [_exchange()]) == []


def test_what_the_card_holds_is_never_replaced() -> None:
    contact = _contact(
        organization="Old Ltd",
        phones=[ContactValue(value="06 12 34 56 78", type=None)],
        addresses=[ContactAddress(formatted="1 rue X", type=None)],
    )
    draft = FoundValues(
        values=[
            _found("organization", "Acme Ltd"),
            _found("phone", "33612345678"),
            _found("address", "Sales lead"),
        ]
    )

    assert [
        value.value
        for value in proposed_values(draft, contact, [_exchange("Acme Ltd 33612345678 Sales lead")])
    ] == ["33612345678"]


def test_a_field_nobody_defined_is_dropped() -> None:
    draft = FoundValues(values=[_found("salary", "Acme Ltd")])

    assert proposed_values(draft, _contact(), [_exchange()]) == []


def test_the_same_value_twice_is_proposed_once() -> None:
    draft = FoundValues(
        values=[_found("phone", "+33 6 12 34 56 78"), _found("phone", "+33612345678")]
    )

    assert len(proposed_values(draft, _contact(), [_exchange()])) == 1


def test_a_value_past_its_bound_is_dropped() -> None:
    long = "x" * (TOOL_ASSIST_CONTACT_VALUE_MAX_CHARS + 1)
    draft = FoundValues(values=[_found("organization", long)])

    assert proposed_values(draft, _contact(), [_exchange(long)]) == []


class _Mailbox:
    """The provider, with an HTML body that holds the signature."""

    SEARCH_HITS_ARE_WHOLE = True

    def __init__(self, hits: int = 2, html: str | None = "<p>Thanks</p><p>Acme Ltd</p>") -> None:
        self.hits = hits
        self.html = html
        self.query = ""
        self.size = 0

    async def search_emails(
        self,
        query: str,
        *,
        max_results: int,
        use_cache: bool,
        headers_only: bool,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        self.query, self.size = query, max_results
        return {"messages": [{"id": f"m{index}"} for index in range(self.hits)]}

    async def get_message(self, message_id: str, *, use_cache: bool) -> dict[str, Any]:
        return {
            "id": message_id,
            "subject": "Budget",
            "internalDate": "1793000000000",
            "body": "Thanks",
        }

    async def get_message_html(self, message_id: str) -> str | None:
        return self.html


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> _Mailbox:
    box = _Mailbox()

    @asynccontextmanager
    async def opened(tool: object, user_id: UUID) -> AsyncIterator[Any]:
        class _Open:
            client = box

        yield _Open()

    async def read(user_id: UUID, contact_id: str) -> Contact:
        return _contact()

    monkeypatch.setattr(contact_card, "open_tool_client", opened)
    monkeypatch.setattr(contact_card, "read_contact", read)
    return box


def _answers(monkeypatch: pytest.MonkeyPatch, answer: BaseModel) -> list[str]:
    prompts: list[str] = []

    async def ask(run: AssistRun, prompt: str, schema: type[Any]) -> BaseModel:
        prompts.append(prompt)
        return answer

    monkeypatch.setattr(contact_card, "ask_slot", ask)
    return prompts


async def test_the_latest_messages_are_read_whole_under_its_address(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts = _answers(monkeypatch, FoundValues(values=[_found("organization", "Acme Ltd")]))
    run = _run()

    values = await complete_contact(run, "c1")

    assert [value.value for value in values] == ["Acme Ltd"]
    assert mailbox.query == "from:ana@acme.example"
    assert mailbox.size == TOOL_ASSIST_CONTACT_MESSAGES_MAX
    assert "Acme Ltd" in prompts[0]
    assert "Message 2:" in prompts[0]
    assert "<external_content" in prompts[0]
    assert run.read_sections == {"contacts", "mail"}


async def test_what_the_card_holds_is_not_asked_of_the_model(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def read(user_id: UUID, contact_id: str) -> Contact:
        return _contact(organization="Acme Ltd")

    monkeypatch.setattr(contact_card, "read_contact", read)
    prompts = _answers(monkeypatch, FoundValues(values=[_found("phone", "Thanks")]))

    with pytest.raises(BaseAPIException):
        await complete_contact(_run(), "c1")

    wanted = prompts[0].split("Wanted:")[-1].split("\n")[0]
    assert "organization" not in wanted
    assert "phone" in wanted


async def test_a_message_with_no_html_is_read_as_text(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    mailbox.html = None
    prompts = _answers(monkeypatch, FoundValues(values=[]))

    with pytest.raises(BaseAPIException):
        await complete_contact(_run(), "c1")

    assert "Thanks" in prompts[0]


async def test_a_vast_html_is_bounded_before_it_is_parsed(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    parsed: list[int] = []

    def to_text(html: str) -> str:
        parsed.append(len(html))
        return "Acme Ltd"

    monkeypatch.setattr(html_text, "html_to_text", to_text)
    mailbox.html = "x" * (EMAIL_HTML_TEXT_MAX_CHARS + 10)
    _answers(monkeypatch, FoundValues(values=[_found("organization", "Acme Ltd")]))

    await complete_contact(_run(), "c1")

    assert parsed == [EMAIL_HTML_TEXT_MAX_CHARS] * mailbox.hits


async def test_a_contact_with_no_address_has_nothing_to_look_under(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def read(user_id: UUID, contact_id: str) -> Contact:
        return _contact(emails=[])

    monkeypatch.setattr(contact_card, "read_contact", read)

    run = _run()

    with pytest.raises(BaseAPIException) as refused:
        await complete_contact(run, "c1")

    assert _code(refused) == "assist_empty"
    assert run.read_sections == {"contacts"}


async def test_nobody_wrote_or_nothing_to_add_is_a_refusal(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    mailbox.hits = 0
    prompts = _answers(monkeypatch, FoundValues(values=[]))

    with pytest.raises(BaseAPIException) as refused:
        await complete_contact(_run(), "c1")

    assert _code(refused) == "assist_not_found"
    assert prompts == []


def test_a_card_keeps_only_what_the_editor_can_take() -> None:
    proposal = proposed_contact(
        CardDraft(
            found=True,
            given_name=" Ana ",
            family_name="Silva",
            emails=["ana@acme.example", "not an address"],
            phones=["+33 6 12 34 56 78", "fax"],
        )
    )

    assert proposal.given_name == "Ana"
    assert proposal.emails == ["ana@acme.example"]
    assert proposal.phones == ["+33 6 12 34 56 78"]


@pytest.mark.parametrize(
    "draft",
    [CardDraft(found=False, given_name="Ana"), CardDraft(found=True, website="acme.example")],
)
def test_a_picture_that_is_no_card_or_names_nobody_is_a_refusal(draft: CardDraft) -> None:
    with pytest.raises(BaseAPIException) as refused:
        proposed_contact(draft)

    assert _code(refused) == "assist_not_found"


async def test_a_card_is_redrawn_before_a_model_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def redraw(data: bytes, max_side: int) -> ContactPhoto:
        seen.update(data=data, side=max_side)
        return ContactPhoto(b"redrawn", "image/jpeg")

    async def ask(run: AssistRun, prompt: str, image: bytes, schema: type[Any]) -> CardDraft:
        seen.update(image=image, prompt=prompt)
        return CardDraft(found=True, family_name="Silva")

    monkeypatch.setattr(contact_card, "prepared_photo", redraw)
    monkeypatch.setattr(contact_card, "ask_slot_on_image", ask)

    proposal = await contact_from_card(_run(), b"raw photo")

    assert proposal.family_name == "Silva"
    assert seen["data"] == b"raw photo"
    assert seen["side"] == TOOL_ASSIST_CARD_MAX_SIDE
    assert seen["image"] == b"redrawn"


# --- A contact said in a sentence (owner, 2026-11-07) --------------------------------------------

SAID = (
    "Inès Martin, architecte chez Acme, ines@acme.fr, 06 12 34 56 78, 12 rue de la Paix 75002 Paris"
)


def test_a_sentence_fills_the_form_with_what_it_says() -> None:
    proposal = proposed_contact_from_words(
        WordsDraft(
            found=True,
            given_name="Inès",
            family_name="Martin",
            organization="Acme",
            job_title="architecte",
            emails=["ines@acme.fr"],
            phones=["06 12 34 56 78"],
            address="12 rue de la Paix\n75002 Paris",
        ),
        SAID,
    )

    assert (proposal.given_name, proposal.family_name) == ("Inès", "Martin")
    assert (proposal.organization, proposal.job_title) == ("Acme", "architecte")
    assert proposal.emails == ["ines@acme.fr"]
    assert proposal.phones == ["06 12 34 56 78"]
    # Its lines are the model's; its words are the sentence's.
    assert proposal.address == "12 rue de la Paix\n75002 Paris"


def test_a_value_the_sentence_does_not_hold_never_reaches_the_form() -> None:
    proposal = proposed_contact_from_words(
        WordsDraft(
            found=True,
            given_name="Inès",
            organization="Acme Corporation",
            emails=["contact@acme.fr"],
            phones=["01 99 99 99 99"],
            website="acme.fr",
        ),
        SAID,
    )

    assert proposal.given_name == "Inès"
    assert (proposal.organization, proposal.emails, proposal.phones) == ("", [], [])
    # Every word of it is said (« acme », « fr »): a site is held by its words, not invented.
    assert proposal.website == "acme.fr"


def test_a_dictated_address_is_held_by_the_words_said() -> None:
    proposal = proposed_contact_from_words(
        WordsDraft(found=True, given_name="Ines", emails=["ines@acme.fr"]),
        "Ines, son adresse c'est ines arobase acme point fr",
    )

    assert proposal.emails == ["ines@acme.fr"]


def test_accents_are_no_invention() -> None:
    proposal = proposed_contact_from_words(
        WordsDraft(found=True, given_name="Inès", family_name="Lefèvre"), "ines lefevre"
    )

    assert (proposal.given_name, proposal.family_name) == ("Inès", "Lefèvre")


@pytest.mark.parametrize(
    "draft",
    [
        WordsDraft(found=False, given_name="Inès"),
        WordsDraft(found=True, given_name="Paul"),
        WordsDraft(found=True, website="acme.fr"),
    ],
)
def test_words_that_name_nobody_said_are_a_refusal(draft: WordsDraft) -> None:
    with pytest.raises(BaseAPIException) as refused:
        proposed_contact_from_words(draft, SAID)

    assert _code(refused) == "assist_not_found"


async def test_the_sentence_reaches_the_model_and_the_form_is_held_to_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    async def ask(run: AssistRun, prompt: str, schema: type[Any]) -> WordsDraft:
        seen.update(prompt=prompt, schema=schema)
        return WordsDraft(found=True, given_name="Inès", phones=["06 00 00 00 00"])

    monkeypatch.setattr(contact_card, "ask_slot", ask)

    proposal = await contact_from_words(_run(), SAID)

    assert SAID in seen["prompt"]
    assert seen["schema"] is WordsDraft
    assert (proposal.given_name, proposal.phones) == ("Inès", [])


async def test_lia_s_own_sms_command_email_never_reaches_the_model(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 2026-11-18, § 5.5: its subject is the sending code; this assist is a model."""
    from src.domains.shared.sms_command_mail import mint_code

    code = mint_code()
    read: list[str] = []
    listed = mailbox.search_emails

    async def search(query: str, **kwargs: Any) -> dict[str, Any]:
        page = await listed(query, **kwargs)
        command = {"id": "command", "subject": code, "from": "Me <ana@acme.example>"}
        return {"messages": [{**command, "to": "ana@acme.example"}, *page["messages"]]}

    fetch = mailbox.get_message

    async def get_message(message_id: str, *, use_cache: bool) -> dict[str, Any]:
        read.append(message_id)
        return await fetch(message_id, use_cache=use_cache)

    monkeypatch.setattr(mailbox, "search_emails", search)
    monkeypatch.setattr(mailbox, "get_message", get_message)
    prompts = _answers(monkeypatch, FoundValues(values=[_found("organization", "Acme Ltd")]))

    await complete_contact(_run(), "c1")

    assert "command" not in read and code not in prompts[0]


async def test_an_e_mail_lia_sent_from_its_own_mailbox_never_reaches_the_model(
    mailbox: _Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 2026-12-23, § 10: a contact filed for LIA's own mailbox lists LIA's e-mails, and
    this assist is a model: LIA's words hold no signature of anyone's."""
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    read: list[str] = []
    listed = mailbox.search_emails

    async def search(query: str, **kwargs: Any) -> dict[str, Any]:
        page = await listed(query, **kwargs)
        own = from_lia({"id": "own", "subject": "Rappel"}, to="ana@acme.example")
        return {"messages": [own, *page["messages"]]}

    fetch = mailbox.get_message

    async def get_message(message_id: str, *, use_cache: bool) -> dict[str, Any]:
        read.append(message_id)
        return await fetch(message_id, use_cache=use_cache)

    monkeypatch.setattr(mailbox, "search_emails", search)
    monkeypatch.setattr(mailbox, "get_message", get_message)
    _answers(monkeypatch, FoundValues(values=[_found("organization", "Acme Ltd")]))
    run = _run()

    await complete_contact(run, "c1")

    assert "own" not in read and read
    assert asked == [run.user_id]

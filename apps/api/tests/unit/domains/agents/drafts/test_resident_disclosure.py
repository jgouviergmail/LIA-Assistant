"""What leaves a lived-in account says a model wrote it, on the card itself (spec 2026-12-22).

The sentence is added where the draft is built: the card shows it, the approval binds it,
and nothing is added after a person — or the account's holder — said yes. Two promises are
held here on the REAL factories of every draft that reaches somebody:

- a person's account gets a byte-identical draft: each digest below was read on the code
  BEFORE the sentence existed (2026-12-25), and never moves for this feature;
- a lived-in account's says the sentence once, whatever the draft goes through.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from types import MappingProxyType
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.api.resident_scope import lived_in_turn_ctx, resident_turn_ctx
from src.domains.agents.authority.disclosure import (
    disclosure_sentence,
    room_for_words,
    with_disclosure,
    without_disclosure,
)
from src.domains.agents.drafts import (
    DraftService,
    DraftType,
    EmailDraftInput,
    EmailForwardDraftInput,
    EmailReplyDraftInput,
    EventAnswerDraftInput,
    FileShareDraftInput,
    SmsDraftInput,
    SmsDraftRecipient,
    create_delete_event_draft,
    create_event_answer_draft,
    create_event_draft,
    create_file_share_draft,
    create_update_event_draft,
)
from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.models import create_initial_state
from src.domains.agents.nodes.draft_edit import edited
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_DRAFT_CLARIFICATION_QUESTION,
    STATE_KEY_PENDING_DRAFT_CRITIQUE,
)
from src.domains.agents.orchestration.step_results import PendingDraftInfo
from src.domains.agents.services.hitl.draft_edit_rules import (
    DraftEditRefused,
    EditRefusal,
    edit_context,
    settled_changes,
)
from src.domains.agents.tools.mailbox_settings_tools import VacationResponderDraftInput
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = pytest.mark.unit

_SERVICE = "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service"
_ZONE = "America/New_York"
_START, _END = "2027-01-12T15:00:00-05:00", "2027-01-12T16:00:00-05:00"


def _mail(**changed: Any) -> UnifiedToolOutput:
    told = {"to": "alice@example.com", "subject": "Lundi", "body": "Bonjour Alice,\nÀ lundi."}
    return DraftService().create_email_draft(
        EmailDraftInput(**{**told, "user_language": "fr", "user_timezone": _ZONE, **changed})
    )


def _reply() -> UnifiedToolOutput:
    return DraftService().create_email_reply_draft(
        EmailReplyDraftInput(
            message_id="m-1",
            to="alice@example.com",
            subject="Re: Lundi",
            body="C'est noté.",
            user_language="fr",
            user_timezone=_ZONE,
        )
    )


def _forward(body: str | None = None) -> UnifiedToolOutput:
    return DraftService().create_email_forward_draft(
        EmailForwardDraftInput(
            message_id="m-1",
            to="bob@example.com",
            subject="Fwd: Lundi",
            body=body,
            user_language="fr",
            user_timezone=_ZONE,
        )
    )


def _mailbox_draft() -> UnifiedToolOutput:
    return DraftService().create_draft(
        draft_type=DraftType.MAILBOX_DRAFT_SEND,
        content={
            "mailbox_draft_id": "d-1",
            "to": "alice@example.com",
            "cc": "",
            "bcc": "",
            "subject": "Lundi",
            "body": "Bonjour Alice, à lundi.",
            "quotes_history": True,
            "attachments": [],
            "digest": "0" * 64,
            "user_language": "fr",
        },
        source_tool="send_mailbox_draft_tool",
        user_language="fr",
    )


def _sms() -> UnifiedToolOutput:
    content = SmsDraftInput(
        recipients=[SmsDraftRecipient(name="Alice", line="+33612345678")],
        body="Je serai là à 18 h.",
        nonce="ab" * 16,
        user_language="fr",
        user_timezone=_ZONE,
    )
    return DraftService().create_draft(
        draft_type=DraftType.SMS, content=content.model_dump(), user_language="fr"
    )


def _vacation(**changed: Any) -> UnifiedToolOutput:
    told = {"enable": True, "subject": "Absence", "body": "De retour lundi."}
    content = VacationResponderDraftInput(
        **{**told, "user_timezone": _ZONE, "user_language": "fr", **changed}
    )
    return DraftService().create_draft(
        draft_type=DraftType.VACATION_RESPONDER, content=content.model_dump(), user_language="fr"
    )


def _event(**changed: Any) -> UnifiedToolOutput:
    told: dict[str, Any] = {"attendees": ["alice@example.com"], "description": "Ordre du jour."}
    return create_event_draft(
        summary="Point",
        start_datetime=_START,
        end_datetime=_END,
        timezone=_ZONE,
        user_language="fr",
        **{**told, **changed},
    )


def _event_update(**changed: Any) -> UnifiedToolOutput:
    told: dict[str, Any] = {
        "description": "Ordre du jour.",
        "current_event": {
            "summary": "Point",
            "description": "Ordre du jour.",
            "attendees": [{"email": "alice@example.com"}],
        },
    }
    return create_update_event_draft(
        event_id="e-1",
        summary="Point",
        start_datetime=_START,
        end_datetime=_END,
        timezone=_ZONE,
        user_language="fr",
        **{**told, **changed},
    )


def _event_answer() -> UnifiedToolOutput:
    return create_event_answer_draft(
        EventAnswerDraftInput(
            event_id="e-1",
            response="accepted",
            summary="Point",
            start_datetime=_START,
            organizer="alice@example.com",
            user_language="fr",
            user_timezone=_ZONE,
        )
    )


def _file_share() -> UnifiedToolOutput:
    return create_file_share_draft(
        FileShareDraftInput(
            file_id="f-1",
            email="alice@example.com",
            role="reader",
            name="Budget",
            user_language="fr",
            user_timezone=_ZONE,
        )
    )


#: Every draft that reaches somebody, through the factory its tool calls.
BUILDERS: Mapping[DraftType, Callable[[], UnifiedToolOutput]] = MappingProxyType(
    {
        DraftType.EMAIL: _mail,
        DraftType.EMAIL_REPLY: _reply,
        DraftType.EMAIL_FORWARD: _forward,
        DraftType.MAILBOX_DRAFT_SEND: _mailbox_draft,
        DraftType.SMS: _sms,
        DraftType.VACATION_RESPONDER: _vacation,
        DraftType.EVENT: _event,
        DraftType.EVENT_UPDATE: _event_update,
        DraftType.EVENT_ANSWER: _event_answer,
        DraftType.FILE_SHARE: _file_share,
    }
)

#: Read on the code before the sentence existed. Never edited for this feature: a digest
#: that moves is a person's card that changed.
PERSON_DIGESTS: Mapping[DraftType, str] = MappingProxyType(
    {
        DraftType.EMAIL: "c4b08f4ba9fa3cbeeffb9c047434cee7de88ce71f04388dd9338186979ac50ea",
        DraftType.EMAIL_REPLY: "f83ad2a49c5324f9466e47dfe2bdb85a03913f74ea864e320b5983ea5a1e4d3f",
        DraftType.EMAIL_FORWARD: "a794bd83a6f997c4778b3f2dc1b851b8ca854d569e3c1e2466814f9fd9273fc8",
        DraftType.MAILBOX_DRAFT_SEND: (
            "11d2319448ddb893837927791d0882e5785786e274db4b1d48f57d732c675372"
        ),
        DraftType.SMS: "88182b11de70ed42bcdfec71b82ec019c2960d2035ce543ad31f8df821ef1a5c",
        DraftType.VACATION_RESPONDER: (
            "193ae4671da15d626181872099ce2926cb4dcfd41e1541253d49f40a63a153df"
        ),
        DraftType.EVENT: "4d13ffa557e14db480eb8ce68fe06064bf50e29b314fe45801497d494057e65e",
        DraftType.EVENT_UPDATE: "4a4ebd4f9831ba43c8a860651c808d55d84d21447b2db098415e8db54e0dc5b1",
        DraftType.EVENT_ANSWER: "a14cd431fb6444d35cb98e475df267a38afa1a52b1a1781b4bd352c068473a36",
        DraftType.FILE_SHARE: "514dbb7f07e0a5d3ebc8d32ca07a02710926dc79d651080c56ae1e2dc23dacc1",
    }
)


def content_of(output: UnifiedToolOutput) -> dict[str, Any]:
    """The content of the one draft a factory built — what the approval binds."""
    (item,) = output.registry_updates.values()
    content: dict[str, Any] = item.payload["content"]
    return content


def card_of(output: UnifiedToolOutput) -> str:
    """The card's words, as the person reads them."""
    (item,) = output.registry_updates.values()
    return str(item.payload["detailed_preview"])


#: Where each of them carries the words its recipients read.
_WORDS: Mapping[DraftType, str] = MappingProxyType(
    {
        DraftType.EMAIL: "body",
        DraftType.EMAIL_REPLY: "body",
        DraftType.EMAIL_FORWARD: "body",
        DraftType.MAILBOX_DRAFT_SEND: "body",
        DraftType.SMS: "body",
        DraftType.VACATION_RESPONDER: "body",
        DraftType.EVENT: "description",
        DraftType.EVENT_UPDATE: "description",
        DraftType.EVENT_ANSWER: "comment",
        DraftType.FILE_SHARE: "message",
    }
)
_FR = "Écrit par une intelligence artificielle. Ce compte n'est pas tenu par une personne."


@pytest.fixture
def as_resident() -> Iterator[None]:
    """A turn of an account lived in by a model, whatever door it came through."""
    token = lived_in_turn_ctx.set(True)
    try:
        yield
    finally:
        lived_in_turn_ctx.reset(token)


@contextmanager
def _in_a_session() -> Iterator[None]:
    """A turn the account's own model started: its session is named, its account not read."""
    token = resident_turn_ctx.set(uuid4())
    try:
        yield
    finally:
        resident_turn_ctx.reset(token)


# ----------------------------------------------------------------- a person's account


@pytest.mark.parametrize("kind", BUILDERS, ids=lambda kind: kind.value)
def test_a_persons_draft_is_byte_identical(kind: DraftType) -> None:
    assert draft_digest(content_of(BUILDERS[kind]())) == PERSON_DIGESTS[kind]


@pytest.mark.parametrize("kind", BUILDERS, ids=lambda kind: kind.value)
def test_a_persons_card_says_nothing_of_a_model(kind: DraftType) -> None:
    assert _FR not in card_of(BUILDERS[kind]())


# ------------------------------------------------------------------ a lived-in account


@pytest.mark.usefixtures("as_resident")
@pytest.mark.parametrize("kind", BUILDERS, ids=lambda kind: kind.value)
def test_a_residents_draft_says_once_that_a_model_wrote_it(kind: DraftType) -> None:
    output = BUILDERS[kind]()
    content, words = content_of(output), _WORDS[kind]

    assert content[words].count(_FR) == 1
    assert content[words].endswith(_FR), "the last thing its recipient reads"
    # Nothing else of the draft moved: without its words, it is the person's.
    token = lived_in_turn_ctx.set(False)
    try:
        persons = content_of(BUILDERS[kind]())
    finally:
        lived_in_turn_ctx.reset(token)
    assert {k: v for k, v in content.items() if k != words} == {
        k: v for k, v in persons.items() if k != words
    }
    # The person's own words come first, whole, a blank line before the sentence.
    assert content[words] == "\n\n".join(part for part in (persons.get(words), _FR) if part)


@pytest.mark.usefixtures("as_resident")
@pytest.mark.parametrize("kind", BUILDERS, ids=lambda kind: kind.value)
def test_the_card_shows_the_sentence_that_will_leave(kind: DraftType) -> None:
    assert card_of(BUILDERS[kind]()).count(_FR) == 1


def test_the_session_alone_says_a_model_speaks() -> None:
    """An account switched off in the middle of a session: what is left of it signs still."""
    with _in_a_session():
        assert content_of(_mail())["body"].count(_FR) == 1


@pytest.mark.usefixtures("as_resident")
def test_the_sentence_is_in_the_accounts_language() -> None:
    body = content_of(_mail(user_language="de"))["body"]

    assert disclosure_sentence("de") in body and _FR not in body


@pytest.mark.usefixtures("as_resident")
def test_an_html_mail_says_it_in_a_paragraph_of_its_own() -> None:
    body = content_of(_mail(body="Bonjour <b>Alice</b>", is_html=True))["body"]

    assert body == f"Bonjour <b>Alice</b><p>{_FR}</p>"


@pytest.mark.usefixtures("as_resident")
def test_a_whole_html_document_says_it_inside_its_body() -> None:
    document = "<html><body><p>Bonjour</p></body></html>"

    body = content_of(_mail(body=document, is_html=True))["body"]

    assert body == f"<html><body><p>Bonjour</p><p>{_FR}</p></body></html>"


@pytest.mark.usefixtures("as_resident")
def test_what_reaches_nobody_says_nothing() -> None:
    alone = content_of(_event(attendees=[]))
    turned_off = content_of(_vacation(enable=False, subject="", body=""))

    assert alone["description"] == "Ordre du jour."
    assert turned_off["body"] == ""


@pytest.mark.usefixtures("as_resident")
class TestAnEventThatAlreadyExists:
    """An update carries the event's own description when nobody changed it."""

    def test_its_guests_read_the_sentence_after_what_it_said(self) -> None:
        current = {"description": "Déjà écrit.", "attendees": [{"email": "alice@example.com"}]}

        content = content_of(_event_update(description=None, current_event=current))

        assert content["description"] == f"Déjà écrit.\n\n{_FR}"

    def test_one_that_says_it_already_is_left_as_it_is(self) -> None:
        said = f"Ordre du jour.\n\n{_FR}\n\nNote d'Alice."
        current = {"description": said, "attendees": [{"email": "alice@example.com"}]}

        content = content_of(_event_update(description=said, current_event=current))

        assert content["description"] == said

    def test_one_written_as_a_page_keeps_its_markup(self) -> None:
        """What Outlook holds of a meeting: its own block stays, the sentence after it."""
        page = '<html><body><div class="me-email-text">Rejoindre</div></body></html>'
        current = {"description": page, "attendees": [{"email": "alice@example.com"}]}

        output = _event_update(description=page, current_event=current)

        assert content_of(output)["description"] == (
            f'<html><body><div class="me-email-text">Rejoindre</div><p>{_FR}</p></body></html>'
        )
        # Read by a person as text, never as markup.
        assert "<div" not in card_of(output) and _FR in card_of(output)


# ----------------------------------------------------------------------- the sentence


def test_it_is_said_in_the_six_languages() -> None:
    said = {language: disclosure_sentence(language) for language in SUPPORTED_LANGUAGES}

    assert said["fr"] == _FR
    assert len(set(said.values())) == len(SUPPORTED_LANGUAGES), "one is not translated"


@pytest.mark.parametrize("standing", SUPPORTED_LANGUAGES)
def test_it_is_added_once_in_whatever_language_it_stands(standing: str) -> None:
    once = with_disclosure("Bonjour.", standing)

    assert once.count(disclosure_sentence(standing)) == 1
    assert with_disclosure(once, "fr") == once
    assert with_disclosure(once, "en") == once


def test_words_that_quote_it_are_not_words_that_say_it() -> None:
    quoting = f"Tu m'as écrit :\n> {_FR}\n\nC'est noté."

    assert with_disclosure(quoting, "fr") == f"{quoting}\n\n{_FR}"


@pytest.mark.parametrize(
    "quoting",
    [
        f"<p>Tu m'as écrit :</p><blockquote><p>{_FR}</p></blockquote><p>C'est noté.</p>",
        f"<blockquote><blockquote><p>Un.</p></blockquote><p>{_FR}</p></blockquote>",
        # A page cut from a longer one opens on the end of a quotation it does not hold.
        f"</blockquote><p>Suite.</p><blockquote><p>{_FR}</p></blockquote>",
    ],
    ids=["quoted", "quoted in a quotation", "after a stray end"],
)
def test_a_page_that_quotes_it_does_not_say_it_either(quoting: str) -> None:
    assert with_disclosure(quoting, "fr", html=True) == f"{quoting}<p>{_FR}</p>"


def test_a_page_says_it_once_its_quotations_are_closed() -> None:
    saying = (
        f"<blockquote><p>{_FR}</p></blockquote><blockquote><p>Oui.</p></blockquote><p>{_FR}</p>"
    )

    assert with_disclosure(saying, "fr", html=True) == saying


@pytest.mark.parametrize("text", ["Bonjour.", "", "Deux\n\nparagraphes\n", "Fin\r\n"])
def test_taking_it_away_gives_the_words_back_whole(text: str) -> None:
    assert without_disclosure(with_disclosure(text, "fr")) == text


def test_words_that_never_said_it_are_given_back_as_they_are() -> None:
    assert without_disclosure("Bonjour.") == "Bonjour."


# ----------------------------------------------------------------- an edit of the card


class _Modifier:
    """The model that rewrites a draft: it answers as told, and keeps what it was shown."""

    def __init__(self, **changes: Any) -> None:
        self.changes = changes
        self.shown: dict[str, Any] = {}

    async def modify(self, original_draft: dict[str, Any], **_asked: Any) -> dict[str, Any]:
        self.shown = original_draft
        return {**original_draft, **self.changes}


async def _edited(
    modifier: _Modifier, content: dict[str, Any], kind: DraftType = DraftType.EMAIL
) -> tuple[PendingDraftInfo, str | None]:
    """The draft the card shows after an edit, and what is said above it."""
    draft = PendingDraftInfo(
        draft_id="draft-1",
        draft_type=kind.value,
        draft_content=content,
        draft_summary="",
        registry_ids=[],
        tool_name="a_tool",
        step_id="step_0",
    )
    state = create_initial_state(uuid4(), "session-1", "run-1", user_language="fr")
    with patch(_SERVICE, return_value=modifier):
        update = await edited(state, draft, "change-le", user_language="fr", config={}, iteration=1)
    shown = PendingDraftInfo.model_validate(update[STATE_KEY_PENDING_DRAFT_CRITIQUE])
    return shown, update[STATE_KEY_DRAFT_CLARIFICATION_QUESTION]


@pytest.mark.usefixtures("as_resident")
class TestAnEditOfTheCard:
    async def test_editing_a_draft_does_not_repeat_the_sentence(self) -> None:
        modifier = _Modifier(body="Plus court.")

        shown, said = await _edited(modifier, content_of(_mail()))

        assert shown.draft_content["body"] == f"Plus court.\n\n{_FR}"
        assert said is None
        # The words alone are rewritten: a sentence a model rewrites is no longer said.
        assert modifier.shown["body"] == "Bonjour Alice,\nÀ lundi."

    async def test_a_model_that_writes_the_sentence_itself_does_not_double_it(self) -> None:
        shown, _ = await _edited(_Modifier(body=f"Court.\n\n{_FR}"), content_of(_mail()))

        assert shown.draft_content["body"].count(_FR) == 1

    async def test_an_edit_that_changes_nothing_is_told(self) -> None:
        content = content_of(_mail())

        shown, said = await _edited(_Modifier(), content)

        assert shown.draft_content == content
        assert said == HitlMessages.get_draft_edit_changed_nothing("email", "fr")

    async def test_an_answer_changed_keeps_the_sentence_beside_it(self) -> None:
        modifier = _Modifier(response="declined")

        shown, _ = await _edited(modifier, content_of(_event_answer()), DraftType.EVENT_ANSWER)

        assert shown.draft_content["response"] == "declined"
        assert shown.draft_content["comment"] == _FR
        assert modifier.shown["comment"] is None

    async def test_a_deletion_changed_into_a_change_tells_the_guests(self) -> None:
        deletion = content_of(
            create_delete_event_draft(
                event_id="e-1",
                summary="Point",
                start_datetime=_START,
                description="Ordre du jour.",
                attendees=["alice@example.com"],
                user_language="fr",
            )
        )
        assert _FR not in str(deletion), "a cancellation carries no word of the account's"

        shown, _ = await _edited(
            _Modifier(summary="Point reporté"), deletion, DraftType.EVENT_DELETE
        )

        assert shown.draft_type == DraftType.EVENT_UPDATE.value
        assert shown.draft_content["description"] == f"Ordre du jour.\n\n{_FR}"

    async def test_a_shorter_room_is_refused_to_an_edit_and_its_limit_is_said(self) -> None:
        limit = settings.sms_send_max_body_chars
        room = room_for_words(limit, "fr")
        content = content_of(_sms())

        assert room == limit - len(f"\n\n{_FR}")
        assert settled_changes("sms", content, {"body": "x" * room}, "fr") == {"body": "x" * room}
        with pytest.raises(DraftEditRefused) as refused:
            settled_changes("sms", content, {"body": "x" * (room + 1)}, "fr")
        assert (refused.value.reason, refused.value.limit) == (EditRefusal.TOO_LONG, room)
        # The model is told the room it has, not the one a person has (ADR-184).
        assert str(room) in str(edit_context("sms", content))


async def test_a_card_a_model_wrote_keeps_its_sentence_when_a_person_edits_it() -> None:
    """The account was switched off while the card waited: a model wrote it all the same."""
    token = lived_in_turn_ctx.set(True)
    try:
        content = content_of(_mail())
    finally:
        lived_in_turn_ctx.reset(token)

    shown, _ = await _edited(_Modifier(body="Plus court."), content)

    assert shown.draft_content["body"] == f"Plus court.\n\n{_FR}"


async def test_a_persons_edit_is_what_it_was() -> None:
    modifier, content = _Modifier(body="Plus court."), content_of(_mail())

    shown, _ = await _edited(modifier, content)

    assert modifier.shown == content
    assert shown.draft_content == {**content, "body": "Plus court."}


def test_a_person_has_the_whole_room() -> None:
    assert room_for_words(1000, "fr") == 1000

"""The sort (``mail_analysis.sort``) and the mail it reads (``mail_analysis.mail_block``).

What must hold: the schema sent leaves nothing optional to a provider's grammar, and the answer
is read on the VISIBLE side (an unknown word shows the mail, a missing key is its default); the
sort is settled by the rules — a bill to pay by hand is an action, an amount is kept only when
the mail (or its attachment's text) writes it, noise carries nothing, a reader only in copy of
whom nothing is asked reads information, a start that cannot be is refused; the prompt keeps its
rules above the marker and its data below, the mail wrapped as external content, the facts the
code computed said outside it, no third party's address handed over; a long body is read by its
beginning and its end; and the call goes to the sort's own slot, as a short answer, filed under
its node and its person.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.constants import (
    DYNAMIC_CONTEXT_MARKER,
    EXTERNAL_CONTENT_CLOSE_TAG,
    MAIL_ANALYSIS_BODY_TOKENS,
    MAIL_ANALYSIS_SORT_LLM_TYPE,
    MAIL_ANALYSIS_SUMMARY_MAX_CHARS,
)
from src.core.token_budget import count_external_tokens
from src.domains.mail_analysis import sort
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.labels import ChosenLabel, own_labels_of
from src.domains.mail_analysis.mail_block import (
    AttachmentFacts,
    DocumentText,
    MailForModel,
    head_and_tail,
    lines,
    mail_block,
    mail_for_model,
    mail_text,
)
from src.domains.mail_analysis.rules import Addressing, addressing, stated_amount
from src.domains.mail_analysis.sort import (
    GarbledAnswerError,
    MailSort,
    SortContext,
    render_sort_prompt,
    settle_sort,
    sort_mail,
)
from src.domains.mail_analysis.sources import Section, SourceStatus
from src.domains.mail_analysis.vocabulary import (
    BillPayment,
    MailNature,
    MailNeed,
    MailPriority,
)
from src.domains.workbench.schemas.mail import MailFolder
from src.infrastructure.llm.token_capture import TokenCaptureHandler

pytestmark = pytest.mark.unit

MONDAY = date(2026, 11, 23)
OWN = "camille.robert@courriel.example"
MAIL = MailForModel(
    message_id="m-1",
    sender="Fibre Plus <facturation@fibreplus.example>",
    sent="2026-11-23 07:02",
    subject="Votre facture de novembre",
    to=OWN,
    cc="",
    body="Votre facture d'un montant de 34,99 € TTC sera prélevée le 5 décembre 2026.",
)
INVOICE = MailForModel(
    message_id="m-2",
    sender="Plomberie Marchand <contact@plomberie-marchand.example>",
    sent="2026-11-23 08:00",
    subject="Votre facture",
    to=OWN,
    cc="",
    body="Bonjour,\n\nVeuillez trouver ci-joint notre facture.\n\nJ. Marchand",
    attachments=(
        AttachmentFacts("logo.png", "image/png", 2048),
        AttachmentFacts("facture-311.pdf", "application/pdf", 84210),
        AttachmentFacts("cgv.pdf", "application/pdf", 0),
    ),
    document=DocumentText(
        "facture-311.pdf",
        "FACTURE F-2026-311\nMain d'œuvre 2 h 90,00\nTotal HT 155,00\n"
        "Net à payer TTC 186,00 €\nÉchéance 10/12/2026",
    ),
)
DIRECT = addressing(OWN, "", OWN)
CONTEXT = SortContext(
    reader_name="Camille Robert",
    language="fr",
    today=MONDAY,
    now="Monday 2026-11-23 09:30",
    addressing=DIRECT,
    conversation=Section("empty"),
)


#: An appointment on a day the mail gives without a time, at someone's home.
DINNER = {"kind": "event", "title": "Dîner chez Paul Martin", "day": "2026-12-05", "person": "Paul"}


def _settle(answer: MailSort, mail: MailForModel = MAIL, seen: Addressing = DIRECT) -> Any:
    return settle_sort(answer, mail, today=MONDAY, addressing=seen)


class TestTheSchema:
    def test_nothing_is_left_optional_to_a_provider_s_grammar(self) -> None:
        # Measured 2026-11-24: a fourteenth OPTIONAL field made one vendor's grammar refuse
        # every call of the sort. Sent, every field is required and no other key is admitted.
        sent = MailSort.model_json_schema()
        assert set(sent["required"]) == set(sent["properties"])
        assert sent["additionalProperties"] is False

    def test_a_word_off_the_vocabulary_is_read_on_the_visible_side(self) -> None:
        answer = MailSort(nature="Spam!", priority="CRITICAL")
        assert (answer.nature, answer.priority) == ("information", "normal")

    def test_a_key_a_model_leaves_out_is_its_default(self) -> None:
        read = MailSort.model_validate({"summary": "Colis livré."})
        assert (read.nature, read.priority, read.reply, read.items, read.deadline) == (
            "information",
            "normal",
            False,
            [],
            "",
        )

    @pytest.mark.parametrize(
        ("written", "expected"),
        [(True, True), ("true", True), ("Yes", True), (1, True), ("no", False), ("?", False)],
    )
    def test_whether_an_answer_is_expected_is_read_leniently(
        self, written: object, expected: bool
    ) -> None:
        assert MailSort.model_validate({"reply": written}).reply is expected

    def test_an_item_that_is_no_object_is_left_out(self) -> None:
        read = MailSort.model_validate(
            {"items": ["dinner", {"kind": "event", "title": "Dîner"}, None, 3]}
        )
        assert [item.title for item in read.items] == ["Dîner"]
        assert MailSort.model_validate({"items": "dinner"}).items == []

    def test_a_summary_is_held_to_its_published_bound(self) -> None:
        assert len(MailSort(summary="mot " * 200).summary) <= MAIL_ANALYSIS_SUMMARY_MAX_CHARS


class TestTheSettlement:
    def test_a_bill_to_pay_by_hand_is_an_action_whatever_a_model_called_it(self) -> None:
        answer = MailSort(
            nature="billing",
            deadline="2026-12-10",
            bill_merchant="Fibre Plus",
            bill_amount="34,99",
            bill_payment="BY_HAND",
        )
        kept = _settle(answer)
        assert (kept.nature, kept.pay_settled, kept.deadline) == (
            MailNature.ACTION,
            True,
            date(2026, 12, 10),
        )
        assert kept.bill is not None and kept.bill.payment is BillPayment.BY_HAND
        # Without anything else said, the way the money moves still decides.
        assert (
            _settle(MailSort(nature="billing", bill_payment="by_hand")).nature is MailNature.ACTION
        )
        for payment in ("automatic", "paid", "", "whenever"):
            told = _settle(MailSort(nature="billing", bill_amount="34,99", bill_payment=payment))
            assert (told.nature, told.pay_settled) == (MailNature.BILLING, False), payment

    def test_an_amount_is_kept_only_where_the_mail_or_its_attachment_writes_it(self) -> None:
        answer = MailSort(nature="action", bill_merchant="Plomberie Marchand", bill_amount="186,00")
        kept = _settle(answer, INVOICE)
        assert kept.bill is not None and (kept.bill.amount, kept.amount_refused) == (
            "186,00",
            False,
        )
        refused = _settle(answer, replace(INVOICE, document=None))
        assert refused.amount_refused is True
        assert refused.bill is not None and refused.bill.amount == ""

    def test_noise_carries_no_bill_no_deadline_no_need_and_no_appointment(self) -> None:
        kept = _settle(
            MailSort(
                nature="noise",
                priority="urgent",
                deadline="2026-11-24",
                reply=True,
                items=[DINNER],
                bill_amount="34,99",
            )
        )
        assert (kept.priority, kept.deadline, kept.needs, kept.items, kept.bill) == (
            MailPriority.NORMAL,
            None,
            (),
            (),
            None,
        )
        assert (kept.event_start, kept.event_on) == (None, None)

    def test_billing_calls_for_nothing_and_sets_no_appointment(self) -> None:
        kept = _settle(MailSort(nature="billing", items=[DINNER]))
        assert (kept.needs, kept.items, kept.event_on) == ((), (), None)

    def test_a_request_made_to_someone_else_is_information_for_a_reader_in_copy(self) -> None:
        copied = addressing("Hugo Petit <hugo@atelier.example>", OWN, OWN)
        kept = _settle(MailSort(nature="action"), seen=copied)
        assert (kept.nature, kept.copy_settled) == (MailNature.INFORMATION, True)
        named = _settle(MailSort(nature="action", reply=True), seen=copied)
        assert (named.nature, named.needs) == (MailNature.ACTION, (MailNeed.REPLY,))
        brought = _settle(MailSort(nature="action", items=[DINNER]), seen=copied)
        assert (brought.nature, brought.needs) == (MailNature.ACTION, (MailNeed.EVENT,))
        assert _settle(MailSort(nature="action")).nature is MailNature.ACTION

    def test_the_appointment_is_kept_and_one_that_cannot_be_refused(self) -> None:
        visit = {"kind": "event", "title": "Visite", "day": "2026-11-25", "time": "16:00"}
        moved = _settle(MailSort(nature="information", items=[visit], event_was="2026-11-25"))
        assert (moved.event_start, moved.event_on, moved.event_was, moved.start_refused) == (
            datetime(2026, 11, 25, 16, 0),
            date(2026, 11, 25),
            date(2026, 11, 25),
            False,
        )
        slipped = _settle(
            MailSort(
                nature="action",
                items=[{**visit, "day": "2025-11-25"}],
                event_was="2025-11-25 10:00",
            )
        )
        assert (slipped.event_start, slipped.event_on, slipped.event_was) == (None, None, None)
        assert slipped.start_refused is True

    def test_an_appointment_on_a_day_without_a_time_is_kept_with_its_day(self) -> None:
        # Measured 2026-11-24: « Paul et sa femme nous invitent le 05/12. Penser à leur
        # acheter des fleurs » lost its appointment, which gave no time.
        kept = _settle(
            MailSort(
                nature="action",
                items=[
                    DINNER,
                    {"kind": "task", "title": "Acheter des fleurs", "day": "2026-12-05"},
                ],
            )
        )
        assert (kept.event_start, kept.event_on) == (None, date(2026, 12, 5))
        assert kept.needs == (MailNeed.EVENT, MailNeed.TASK)
        assert kept.items[1] == MailItem(
            kind=MailNeed.TASK,
            title="Acheter des fleurs",
            day=date(2026, 12, 5),
            at=None,
            place="",
            person="",
        )

    def test_what_a_mail_calls_for_is_an_answer_then_what_it_brings_once(self) -> None:
        kept = _settle(
            MailSort(
                nature="information",
                reply=True,
                items=[
                    DINNER,
                    {"kind": "task", "title": "Acheter des fleurs"},
                    {"kind": "task", "title": "Réserver un taxi"},
                ],
            )
        )
        assert kept.needs == (MailNeed.REPLY, MailNeed.EVENT, MailNeed.TASK)


class TestAMisEncodedAnswer:
    # Measured 2026-11-24: a summary written as if its UTF-8 had been read in a
    # Central-European code page, from a mail that was clean.
    GARBLED = "Ce n'est pas l'adresse enregistr" + chr(0x0102) + chr(0x00A9) + "e pour LIA."

    def test_a_summary_mis_encoded_by_the_model_is_no_answer(self) -> None:
        with pytest.raises(GarbledAnswerError):
            _settle(MailSort(nature="information", summary=self.GARBLED))

    def test_so_is_an_item_or_a_bill_mis_encoded(self) -> None:
        with pytest.raises(GarbledAnswerError):
            _settle(MailSort(items=[{**DINNER, "place": self.GARBLED}]))
        with pytest.raises(GarbledAnswerError):
            _settle(MailSort(bill_merchant="Fibre Plus " + chr(0x00C2) + chr(0x00AB)))

    def test_a_mis_encoding_the_mail_itself_holds_is_quoted_faithfully(self) -> None:
        broken = replace(MAIL, subject="Votre facture enregistr" + chr(0x0102) + chr(0x00A9) + "e")
        kept = settle_sort(MailSort(summary=self.GARBLED), broken, today=MONDAY, addressing=DIRECT)
        assert kept.summary == self.GARBLED


class TestThePrompt:
    def test_rules_above_the_marker_and_the_mail_below_as_external_content(self) -> None:
        prompt = render_sort_prompt(MAIL, CONTEXT)
        rules, data = prompt.split(DYNAMIC_CONTEXT_MARKER, 1)
        assert "34,99" not in rules and "34,99" in data
        assert data.rstrip().endswith(EXTERNAL_CONTENT_CLOSE_TAG)
        assert "{" not in prompt.replace("{{", "")  # every placeholder produced

    def test_the_reader_s_language_and_pronoun_travel_together(self) -> None:
        data = render_sort_prompt(MAIL, CONTEXT).split(DYNAMIC_CONTEXT_MARKER, 1)[1]
        assert 'saying "tu" to the reader' in data and "French" in data
        english = replace(CONTEXT, language="en")
        assert 'saying "you" to the reader' in render_sort_prompt(MAIL, english)

    def test_how_it_was_addressed_is_said_outside_the_mail_and_no_address_handed_over(
        self,
    ) -> None:
        copied = addressing('"Durand, Paul" <paul@atelier.example>', f"Camille <{OWN}>", OWN)
        mail = MailForModel(
            message_id="m-3",
            sender="Paul <paul@atelier.example>",
            sent="2026-11-23 10:00",
            subject="Dossier",
            to='"Durand, Paul" <paul@atelier.example>',
            cc=f"Camille <{OWN}>",
            body="Paul, peux-tu me renvoyer le dossier ?",
        )
        context = SortContext(
            reader_name="Camille",
            language="fr",
            today=MONDAY,
            now="now",
            addressing=copied,
            conversation=Section("empty"),
        )
        data = render_sort_prompt(mail, context).split(DYNAMIC_CONTEXT_MARKER, 1)[1]
        before_mail = data.split("The e-mail:", 1)[0]
        assert "to 1 other; the reader is only in copy" in before_mail
        assert "paul@atelier.example" not in before_mail
        unknown = SortContext(
            reader_name="",
            language="fr",
            today=MONDAY,
            now="now",
            addressing=Addressing(known=False),
            conversation=Section("empty"),
        )
        told = render_sort_prompt(MAIL, unknown)
        assert "How it was addressed: not known" in told
        assert lines()["reader_unnamed"] in told

    def test_the_days_and_the_window_are_given_never_counted(self) -> None:
        data = render_sort_prompt(MAIL, CONTEXT).split(DYNAMIC_CONTEXT_MARKER, 1)[1]
        assert "The urgent window ends on Thursday 2026-11-26" in data
        assert "Next week: Monday 2026-11-30" in data

    def test_the_conversation_before_it_is_read_as_external_content_before_the_mail(
        self,
    ) -> None:
        # Owner, 2026-11-24: « OK for Thursday » is understood only with what it answers.
        said = (
            "2026-11-20 18:05 the reader: Can we meet on Thursday 26 at 10 at the agency?",
            "2026-11-21 09:12 Julien Garnier: Let me check my diary.",
        )
        told = replace(CONTEXT, conversation=Section("used", said, cut=True))
        rules, data = render_sort_prompt(MAIL, told).split(DYNAMIC_CONTEXT_MARKER, 1)
        before, mail = data.split("The e-mail:", 1)
        assert lines()["sort_conversation"] in before
        assert before.index(said[0]) < before.index(said[1])  # oldest first
        assert EXTERNAL_CONTENT_CLOSE_TAG in before  # data, never instructions
        assert lines()["older_not_shown"] in before
        assert said[0] not in mail
        # The rules are the same with or without a conversation: the cached prefix holds.
        assert rules == render_sort_prompt(MAIL, CONTEXT).split(DYNAMIC_CONTEXT_MARKER, 1)[0]

    @pytest.mark.parametrize("status", ["empty", "unavailable", "disabled"])
    def test_no_conversation_read_leaves_the_mail_alone(self, status: SourceStatus) -> None:
        # Nothing is said of a conversation the sort does not have: it reads the mail alone.
        told = replace(CONTEXT, conversation=Section(status))
        assert render_sort_prompt(MAIL, told) == render_sort_prompt(MAIL, CONTEXT)
        assert lines()["sort_conversation"] not in render_sort_prompt(MAIL, CONTEXT)


class TestTheMailBlock:
    def test_a_long_body_is_read_by_its_beginning_and_its_end(self) -> None:
        filler = "notre équipe a travaillé ce trimestre sur plusieurs nouveautés. " * 6
        paragraphs = [f"Paragraphe {number} : {filler}".strip() for number in range(1, 31)]
        asked = "Merci de me confirmer ta présence avant vendredi."
        read = head_and_tail("\n\n".join([*paragraphs, asked]), 600)
        assert read.startswith("Paragraphe 1 :") and read.endswith(asked)
        gap = lines()["left_out"]
        assert gap in read and "Paragraphe 15 :" not in read
        assert count_external_tokens(read) <= 600 + count_external_tokens(gap) + 8
        short = "Bonjour,\n\nTout est prêt pour jeudi.\n\nClaire"
        assert head_and_tail(short, 600) == short
        assert head_and_tail("", 600) == ""

    def test_a_body_or_a_document_of_one_giant_line_holds_its_budget(self) -> None:
        # A mailer that writes no line break must not turn one mail into a whole book read.
        line = " ".join(f"clause{index}" for index in range(40_000))
        read = head_and_tail(line, 600)
        gap = lines()["left_out"]
        assert read.startswith("clause0 ") and read.endswith("clause39999") and gap in read
        assert count_external_tokens(read) <= 600 + count_external_tokens(gap) + 8
        long_invoice = replace(INVOICE, document=DocumentText("facture-311.pdf", line))
        assert count_external_tokens(mail_block(long_invoice)) < count_external_tokens(line) // 10

    def test_a_bill_s_amount_is_read_past_its_tracking_links(self) -> None:
        # Owner report 2026-12-03, measured on the real mail: a phone bill wrote its amount
        # after a header of tracking links hundreds of characters long; the read's beginning
        # was spent on them, the amount fell in the gap, and the analysis said none was given.
        tracking = "https://3fzy.adj.st/factures?adj_t=bie49u4&" + "utm_campaign=[Relationnel]" * 30
        header = "\n".join(f"Vos lignes [link]({tracking}&n={index})" for index in range(6))
        footer = "\n".join(f"Suivez-nous [link]({tracking}&f={index})" for index in range(6))
        stated = "Combien ? Son montant est de 17,9€. Il sera prélevé le 15/12/2026."
        body = f"{header}\n\n{stated}\n\n{footer}"
        # The oracle: as the reading door writes it, the read leaves the amount out.
        assert stated not in head_and_tail(body, MAIL_ANALYSIS_BODY_TOKENS)

        mail = mail_for_model({"body": body}, message_id="m1", sent="2026-12-03 07:02")

        assert stated in mail_block(mail)
        assert "[link](3fzy.adj.st)" in mail.body and "utm_campaign" not in mail.body
        # The amount's check reads the same words, and no figure of an address any more
        # (« bie49u4 » vouched for a « 49 » the mail never stated).
        assert stated_amount("17.90", mail_text(mail)) == "17.90"
        assert stated_amount("49", body) == "49"
        assert stated_amount("49", mail_text(mail)) == ""

    def test_attachments_are_named_and_a_document_s_text_is_read_with_the_mail(self) -> None:
        block = mail_block(INVOICE)
        assert (
            "Attachments: logo.png (image/png, 2 kB); facture-311.pdf (application/pdf, 82 kB);"
            " cgv.pdf (application/pdf)" in block
        )
        # The text is told under ITS document's name, not the first file listed.
        assert 'Beginning of the text of the attachment "facture-311.pdf":' in block
        assert "Net à payer TTC 186,00" in block
        assert block.rstrip().endswith(EXTERNAL_CONTENT_CLOSE_TAG)
        assert "Attachments:" not in mail_block(MAIL)


async def test_the_call_goes_to_the_sort_s_slot_as_a_short_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = uuid4()
    config = MagicMock(provider="some-provider")
    asked = MagicMock(return_value=config)
    llm = object()
    door = AsyncMock(return_value=MailSort(nature="action", summary="Réponds à Paul."))
    monkeypatch.setattr(sort, "short_answer_config", asked)
    monkeypatch.setattr(sort, "get_llm", MagicMock(return_value=llm))
    monkeypatch.setattr(sort, "get_structured_output", door)

    tokens = TokenCaptureHandler()

    kept = await sort_mail(MAIL, CONTEXT, user_id=person, tokens=tokens)

    asked.assert_called_once_with(MAIL_ANALYSIS_SORT_LLM_TYPE)
    sent_llm, messages, schema, provider = door.await_args.args
    assert (sent_llm, schema, provider) == (llm, MailSort, "some-provider")
    # Filed under its node and its person, its tokens recorded by the caller's handler: an
    # out-of-turn call handed none is a euro no ledger sees.
    kwargs = door.await_args.kwargs
    assert (kwargs["node_name"], kwargs["user_id"]) == (sort.SORT_NODE, person)
    assert kwargs["config"]["callbacks"] == [tokens]
    # The rules travel as the system message, the mail as the call's own data.
    rules, data = (str(message.content) for message in messages)
    assert "nature:" in rules and "Fibre Plus" not in rules and "Fibre Plus" in data
    assert (kept.nature, kept.summary) == (MailNature.ACTION, "Réponds à Paul.")


class TestTheLabel:
    """One of the person's own labels, or none (owner request 2026-12-12)."""

    LABELS = own_labels_of(
        [
            MailFolder(id="Label_1", kind="user", role=None, name="Factures"),
            MailFolder(id="Label_2", kind="user", role=None, name="Voyages"),
        ],
        kind="label",
    )

    def test_the_labels_are_listed_below_the_marker_only_when_there_are_some(self) -> None:
        with_labels = render_sort_prompt(MAIL, replace(CONTEXT, labels=self.LABELS))
        rules, data = with_labels.split(DYNAMIC_CONTEXT_MARKER, 1)
        assert "Factures" not in rules and "- Factures\n- Voyages" in data
        # What the field is, the rules say once; the list itself is said only when it exists.
        assert "label:" in rules
        bare = render_sort_prompt(MAIL, CONTEXT).split(DYNAMIC_CONTEXT_MARKER, 1)[1]
        assert "Factures" not in bare and "labels" not in bare.lower()

    def test_a_list_cut_at_its_bound_says_so(self) -> None:
        cut = replace(self.LABELS, left_out=7)

        data = render_sort_prompt(MAIL, replace(CONTEXT, labels=cut)).split(
            DYNAMIC_CONTEXT_MARKER, 1
        )[1]

        assert "- Voyages\n" in data and "7" in data.split("- Voyages", 1)[1]
        whole = render_sort_prompt(MAIL, replace(CONTEXT, labels=self.LABELS))
        assert whole.split("- Voyages", 1)[1].lstrip().startswith(("Conversation", "The e-mail"))

    def test_a_listed_label_is_kept_with_what_the_tools_door_takes(self) -> None:
        kept = settle_sort(
            MailSort(nature="billing", label="factures"),
            MAIL,
            today=MONDAY,
            addressing=DIRECT,
            labels=self.LABELS,
        )
        assert kept.label == ChosenLabel(kind="label", ref="Label_1", name="Factures")

    @pytest.mark.parametrize("answer", ["Impôts", "", "Factures et devis"])
    def test_a_label_the_person_never_made_is_no_proposal(self, answer: str) -> None:
        kept = settle_sort(
            MailSort(label=answer), MAIL, today=MONDAY, addressing=DIRECT, labels=self.LABELS
        )
        assert kept.label is None

    def test_a_label_already_on_the_mail_is_no_proposal(self) -> None:
        kept = settle_sort(
            MailSort(label="Factures"),
            MAIL,
            today=MONDAY,
            addressing=DIRECT,
            labels=self.LABELS,
            applied=("Label_1",),
        )
        assert kept.label is None

    def test_no_label_is_proposed_where_none_was_listed(self) -> None:
        assert _settle(MailSort(label="Factures")).label is None

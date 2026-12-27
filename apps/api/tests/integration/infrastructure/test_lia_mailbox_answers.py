"""An e-mail of the person's is answered — real PostgreSQL, real Gmail client, a scripted engine.

The agents' engine is replaced by a double that records what it was asked and ends as
scripted: everything around it is real — the claim, the read of the whole e-mail, the
second judgement of its author, the send door, the rows. One test per way a turn can end.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.message import Message
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from prometheus_client import REGISTRY
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import CHAT_MESSAGE_MAX_LENGTH, SCHEDULER_JOB_LIA_MAILBOX_SWEEP
from src.core.conversation_execution import ExecutionRevoked
from src.core.hitl_question import AskedDraft
from src.core.i18n_lia_mailbox import lia_mailbox_sentence, written_count, written_duration
from src.core.stream_codes import RUN_STOPPED_ERROR_CODE
from src.domains.attachments.models import Attachment, AttachmentStatus
from src.domains.channels.channel_files import store_file
from src.domains.chat.models import MessageTokenSummary
from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.models import ConnectorStatus
from src.domains.lia_mailbox import capability as capability_switch
from src.domains.lia_mailbox import files as mail_files
from src.domains.lia_mailbox import sending
from src.domains.lia_mailbox.models import (
    LiaMailboxMessage,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
    SentStatus,
)
from src.domains.lia_mailbox.repository import ClosedTurn
from src.domains.lia_mailbox.sending import SendRefusal
from src.domains.users.models import User
from src.infrastructure.scheduler import lia_mailbox_answers as answers
from src.infrastructure.scheduler import lia_mailbox_sweep as sweep
from src.infrastructure.scheduler.lia_mailbox_answers import answer_one, tell_interrupted
from src.infrastructure.scheduler.lia_mailbox_sweep import run_lia_mailbox_sweep, sweep_account
from src.infrastructure.scheduler.mailbox_turn_run import MailboxTurnRequest
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult, TurnInterrupt
from tests.helpers.gmail_mailbox import MailboxFile
from tests.helpers.lia_mailbox_bench import Bench

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


@dataclass
class Engine:
    """The agents' engine, replaced: it records what it was asked and ends as scripted."""

    db: AsyncEngine
    endings: list[RunResult | BaseException] = field(default_factory=list)
    asked: list[MailboxTurnRequest] = field(default_factory=list)
    #: What a turn that ran cost: written under its run, as the real engine does.
    billed: bool = True
    #: The runs whose question the discussion still waits an answer to.
    waiting: set[str] = field(default_factory=set)

    def will(self, *endings: RunResult | BaseException) -> None:
        self.endings.extend(endings)

    async def question_waits(self, user_id: UUID, run_id: str) -> bool:
        return run_id in self.waiting

    async def __call__(self, request: MailboxTurnRequest) -> RunResult:
        self.asked.append(request)
        ending = self.endings.pop(0) if self.endings else RunResult(RunOutcome.SUCCESS, "Fait.")
        if isinstance(ending, BaseException):
            raise ending
        if ending.outcome in (RunOutcome.SUCCESS, RunOutcome.WAITING) and not ending.attempts:
            # As the engine counts: a turn that answered or asked took one attempt at least.
            ending = replace(ending, attempts=1)
        if ending.outcome is RunOutcome.WAITING:
            self.waiting.add(request.run_id)
        elif request.resumes_question and ending.outcome is RunOutcome.SUCCESS:
            self.waiting.discard(request.run_id)
        if self.billed and ending.outcome in (RunOutcome.SUCCESS, RunOutcome.WAITING):
            async with AsyncSession(self.db) as db:
                billed = await db.scalar(
                    select(MessageTokenSummary.id).where(
                        MessageTokenSummary.run_id == request.run_id
                    )
                )
                if billed is not None:
                    # A resumed turn bills under the run that asked: one row, as the engine keeps it.
                    return ending
                db.add(
                    MessageTokenSummary(
                        user_id=request.user_id,
                        session_id="lia_mailbox",
                        run_id=request.run_id,
                        total_prompt_tokens=1_200,
                        total_completion_tokens=34,
                        total_cached_tokens=0,
                        total_cost_eur=Decimal("0.004200"),
                    )
                )
                await db.commit()
        return ending


@pytest.fixture
async def bench(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Bench]:
    """Every door of the feature opens the REAL client, on the account's in-memory mailbox."""
    built = Bench(async_engine, committed_user_ids)

    async def offered(*_: Any) -> bool:
        return True

    for module in (sweep, answers, sending):
        monkeypatch.setattr(module, "open_client_by_type", built.door())
        monkeypatch.setattr(module, "_now", lambda: NOW)
    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    monkeypatch.setattr(capability_switch, "is_capability_enabled", offered)
    yield built
    async with AsyncSession(async_engine) as db:
        # The cost rows outlive an account by design: the test that wrote them removes them.
        await db.execute(
            delete(MessageTokenSummary).where(MessageTokenSummary.user_id.in_(built.registry))
        )
        await db.commit()


@pytest.fixture
def engine(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Engine:
    double = Engine(bench.engine)
    monkeypatch.setattr(answers, "run_mailbox_turn", double)
    monkeypatch.setattr(answers, "question_waits", double.question_waits)
    return double


def _body(message: Message, content_type: str) -> str:
    """One of the two bodies of an e-mail, wherever its files put them in the message."""
    part = next(part for part in message.walk() if part.get_content_type() == content_type)
    return str(part.get_payload(decode=True).decode("utf-8"))


def _text(message: Message) -> str:
    return _body(message, "text/plain")


def _html(message: Message) -> str:
    return _body(message, "text/html")


def _attached(message: Message) -> list[tuple[str | None, bytes]]:
    """The files an e-mail carries: their names and their bytes, in its order."""
    return [
        (part.get_filename(), part.get_payload(decode=True))
        for part in message.walk()
        if part.get_filename()
    ]


async def _waiting(
    bench: Bench, owner: UUID, message_id: str = "m1", *headers: tuple[str, str], **said: Any
) -> None:
    """The person writes, and the sweep records their e-mail as waiting."""
    said.setdefault("body", "Ajoute du lait à ma liste.")
    bench.person_writes(owner, message_id, *headers, **said)
    await sweep_account(owner)


async def _sent(bench: Bench, owner: UUID, kind: SentKind) -> LiaMailboxSent:
    """The one e-mail of a kind LIA sent the account (rows of one instant have no order)."""
    (row,) = [row for row in await bench.sent_rows(owner) if row.kind is kind]
    return row


def _how_to_answer() -> str:
    """What a question's e-mail says of its answer: how, and for how long it waits."""
    wait = written_duration(settings.hitl_pending_data_ttl_seconds, "fr")
    return lia_mailbox_sentence("answer_by_reply", "fr", wait=wait)


#: What LIA says first when the reply it answers named a question that no longer waited.
GONE = (
    "La question à laquelle tu réponds n'attendait plus de réponse\u00a0: ton e-mail a été lu "
    "comme un nouveau message."
)


def _asks(question: str = "Supprimer la liste « Courses » ?", *drafts: AskedDraft) -> RunResult:
    interrupt = TurnInterrupt(kind="draft_critique", question=question, drafts=drafts)
    return RunResult(RunOutcome.WAITING, interrupt=interrupt)


def _act_until(moment: datetime) -> AskedDraft:
    """An application act a question asks, that can be confirmed until then."""
    return AskedDraft("application_action", {"expires_at": moment.isoformat()})


# --- a turn that answers ---------------------------------------------------------------------


async def test_the_person_s_email_runs_their_turn_and_is_answered_in_its_thread(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.SUCCESS, "C'est **ajouté**."))

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (asked,) = engine.asked
    # A new thread is its subject and its words; nobody's question is resumed.
    assert asked.prompt == "Courses\n\nAjoute du lait à ma liste."
    assert (asked.user_id, asked.resumes_question, asked.context.language) == (owner, False, "fr")
    (message,) = mailbox.sent
    assert (message["To"], message["Subject"]) == (bench.addresses[owner], "Re: Courses")
    assert message["In-Reply-To"] == "<m1@mail.example.org>"
    assert mailbox.sent_threads == ["thread-of-m1"]
    # The answer, then what its turn cost — the run's own row — under the signature separator.
    assert _text(message) == (
        "C'est ajouté.\n\n-- \n"
        "Cette réponse a consommé 1\u00a0200 tokens en entrée et 34 en sortie, pour 0,0042\u00a0€."
    )
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.run_id) == (ReceivedStatus.ANSWERED, None, asked.run_id)
    assert row.settled_at == NOW and row.claim_token is None
    assert asked.message_id == row.id
    (sent,) = await bench.sent_rows(owner)
    assert (sent.kind, sent.status, sent.run_id) == (SentKind.ANSWER, SentStatus.SENT, asked.run_id)
    # Settled, the e-mail is read and leaves the inbox; it stays in the mailbox.
    assert mailbox.labels_of("m1") == []


async def test_what_lia_sent_is_no_arrival(bench: Bench, engine: Engine) -> None:
    """A real mailbox lists the reply LIA just sent among what its inbox's history adds,
    labelled SENT (measured 2026-12-24): it is nobody's e-mail — never read as one, never
    recorded or counted, never moved to the trash."""
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    await _waiting(bench, owner)
    assert await answer_one(owner) is ReceivedStatus.ANSWERED
    read_so_far = mailbox.calls("get")

    report = await sweep_account(owner)

    assert (report.waiting, report.set_aside, report.trashed) == (0, 0, 0)
    assert set(await bench.rows(owner)) == {"m1"}
    assert (mailbox.calls("get"), mailbox.calls("trash")) == (read_so_far, 0)
    assert mailbox.labels_of("sent-1") == ["SENT"]
    # The position passes what was sent: the same record is not listed at every sweep.
    assert await bench.position(owner) == mailbox.history_id


async def test_one_email_is_answered_per_pass_the_oldest_first(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    bench.person_writes(owner, "first", body="Un.")
    bench.person_writes(owner, "second", body="Deux.")
    await sweep_account(owner)

    await answer_one(owner)

    rows = await bench.rows(owner)
    assert rows["first"].status is ReceivedStatus.ANSWERED
    assert rows["second"].status is ReceivedStatus.PENDING
    assert [asked.prompt for asked in engine.asked] == ["Courses\n\nUn."]
    await answer_one(owner)
    assert (await bench.rows(owner))["second"].status is ReceivedStatus.ANSWERED
    assert await answer_one(owner) is None and len(engine.asked) == 2


async def test_a_turn_that_cost_nothing_known_is_answered_without_a_footer(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.billed = False

    await answer_one(owner)

    assert _text(bench.mailboxes[owner].sent[0]) == "Fait."


async def test_a_reply_to_an_email_of_lia_s_is_read_under_its_words(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.SUCCESS, "Le lait est ajouté."))
    await answer_one(owner)
    answer_id = (await bench.sent_rows(owner))[0].rfc_message_id

    await _waiting(bench, owner, "m2", ("In-Reply-To", answer_id), body="Et du pain ?")
    await answer_one(owner)

    # « Et du pain ? » alone would mean nothing: the words answered are quoted above it —
    # LIA's words, never the cost it closed its e-mail with.
    assert engine.asked[1].prompt == "> Le lait est ajouté.\n\nEt du pain ?"
    # An ordinary reply: no question was waiting for it, and nothing is said of one.
    assert engine.asked[1].resumes_question is False
    assert GONE not in _text(bench.mailboxes[owner].sent[-1])


async def test_the_cards_drawn_under_an_answer_in_the_chat_never_leave_by_email(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(
        RunResult(
            RunOutcome.SUCCESS,
            "Voici ta liste : lait, pain.\n\n"
            '<div class="lia-response-wrapper"><div class="lia-card" data-id="x">'
            "<span>Courses</span></div></div>",
        )
    )

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (message,) = bench.mailboxes[owner].sent
    # The answer's words, as every surface that draws no card reads them.
    assert _text(message).startswith("Voici ta liste : lait, pain.\n\n-- \n")
    assert "lia-card" not in _html(message) and "&lt;div" not in _html(message)


# --- a turn that asks -------------------------------------------------------------------------


async def test_a_question_leaves_by_email_and_says_how_it_is_answered(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks())

    assert await answer_one(owner) is ReceivedStatus.ASKED

    text = _text(bench.mailboxes[owner].sent[0])
    assert text.startswith(f"Supprimer la liste « Courses » ?\n\n{_how_to_answer()}\n")
    # Sent before its turn ended: the footer says so.
    assert "Consommation du tour à l'envoi\u00a0: 1\u00a0200 tokens en entrée" in text
    (sent,) = await bench.sent_rows(owner)
    assert (sent.kind, sent.run_id) == (SentKind.QUESTION, engine.asked[0].run_id)
    assert sent.question_settled_at is None
    assert (await bench.rows(owner))["m1"].status is ReceivedStatus.ASKED


async def test_a_question_shows_what_it_asks_to_confirm_as_the_engine_wrote_it(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    # The card the engine writes for a surface that draws none, a rule, then its question,
    # whose lines it ends with a tag.
    engine.will(
        _asks(
            "📧 **Réunion de lundi**\n\n- **Destinataire** : paul&#64;example.com\n\n"
            "**Message**\n\nBonjour Paul,\nOn se voit lundi ?\n\n---\n\n"
            "Envoyer ce message ?<br/>\nRéponds oui, non, ou dis ce qu'il faut changer."
        )
    )

    assert await answer_one(owner) is ReceivedStatus.ASKED

    (message,) = bench.mailboxes[owner].sent
    drawn = _html(message)
    assert "<li>" in drawn and "paul@example.com" in drawn and "&lt;br" not in drawn
    lines = _text(message).split("\n\n-- \n")[0].splitlines()
    assert "Bonjour Paul," in lines and "On se voit lundi ?" in lines
    assert lines[-4:] == [
        "Envoyer ce message ?",
        "Réponds oui, non, ou dis ce qu'il faut changer.",
        "",
        _how_to_answer(),
    ]


async def test_a_question_says_how_long_it_waits_as_the_engine_keeps_it(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks())
    # The wait is the engine's own, read when the question leaves: an answer that comes
    # after it confirms nothing, so the person is told before they answer.
    monkeypatch.setattr(settings, "hitl_pending_data_ttl_seconds", 5_400)

    assert await answer_one(owner) is ReceivedStatus.ASKED

    said = _text(bench.mailboxes[owner].sent[0]).split("\n\n-- \n")[0]
    assert said.endswith(
        "Pour répondre, réponds à cet e-mail. La question attend environ 90 minutes\u00a0: "
        "passé ce délai, rien n'est fait."
    )


async def test_a_question_waits_no_longer_than_what_it_asks_can_be_confirmed(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    # The later act of a sequence, prepared with the first: its card says it ends in 23
    # minutes, so the same e-mail never says that its question waits an hour.
    engine.will(_asks("Créer ce rappel ?", _act_until(NOW + timedelta(minutes=23))))

    assert await answer_one(owner) is ReceivedStatus.ASKED

    said = _text(bench.mailboxes[owner].sent[0]).split("\n\n-- \n")[0]
    assert said == (
        "Créer ce rappel ?\n\n"
        "Pour répondre, réponds à cet e-mail. La question attend environ 23 minutes\u00a0: "
        "passé ce délai, rien n'est fait."
    )


async def test_a_question_whose_act_can_no_longer_be_confirmed_says_so(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks("Créer ce rappel ?", _act_until(NOW)))

    assert await answer_one(owner) is ReceivedStatus.ASKED

    # Never « reply to confirm » what no reply confirms: what a late answer would read
    # is said before the person writes it.
    said = _text(bench.mailboxes[owner].sent[0]).split("\n\n-- \n")[0]
    assert said == (
        "Créer ce rappel ?\n\n"
        "Le délai prévu pour cette action a expiré : redemande-la si tu le souhaites toujours."
    )


async def test_what_a_turn_wrote_before_it_asked_is_no_part_of_its_question(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(
        RunResult(
            RunOutcome.WAITING,
            "Je regarde ta liste…",
            interrupt=TurnInterrupt(kind="draft_critique", question="Supprimer la liste ?"),
        )
    )

    await answer_one(owner)

    # As on every other surface: a question is asked alone.
    assert _text(bench.mailboxes[owner].sent[0]).startswith(
        f"Supprimer la liste ?\n\n{_how_to_answer()}\n"
    )


async def test_a_question_with_no_words_is_never_asked_by_email(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks("  "))

    # « Reply to confirm » with nothing shown would confirm an act nobody read.
    assert await answer_one(owner) is ReceivedStatus.FAILED

    (notice,) = bench.mailboxes[owner].sent
    assert _text(notice) == "LIA n'a pas pu répondre à ce message. Tu peux le renvoyer."
    assert [row.kind for row in await bench.sent_rows(owner)] == [SentKind.NOTICE]
    assert (await bench.rows(owner))["m1"].reason == "no_answer"


async def test_a_reply_to_the_question_resumes_its_turn_and_settles_it(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks(), RunResult(RunOutcome.SUCCESS, "Liste supprimée."))
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]

    await _waiting(bench, owner, "m2", ("In-Reply-To", question.rfc_message_id), body="Oui.")
    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    first, second = engine.asked
    # One turn, asked then answered: the reply resumes the run that asked.
    assert (second.resumes_question, second.run_id) == (True, first.run_id)
    # The question frames the answer: its own words alone, no quote of the question above.
    assert second.prompt == "Oui."
    asked_row = await _sent(bench, owner, SentKind.QUESTION)
    answered_row = await _sent(bench, owner, SentKind.ANSWER)
    assert asked_row.question_settled_at == NOW
    assert (answered_row.kind, answered_row.run_id) == (SentKind.ANSWER, first.run_id)
    # Answered while it waited: the answer says nothing of a question that had gone.
    assert _text(bench.mailboxes[owner].sent[-1]).startswith("Liste supprimée.\n")


async def test_an_answer_that_leads_to_another_question_settles_the_first(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks("Envoyer le premier ?"), _asks("Envoyer le second ?"))
    await answer_one(owner)
    first_question = (await bench.sent_rows(owner))[0]

    await _waiting(bench, owner, "m2", ("In-Reply-To", first_question.rfc_message_id), body="Oui")
    assert await answer_one(owner) is ReceivedStatus.ASKED

    rows = {row.rfc_message_id: row for row in await bench.sent_rows(owner)}
    assert rows.pop(first_question.rfc_message_id).question_settled_at == NOW
    (second_question,) = rows.values()
    # The same turn asks again: its new question waits under the same run.
    assert (second_question.kind, second_question.question_settled_at) == (SentKind.QUESTION, None)
    assert second_question.run_id == engine.asked[0].run_id == engine.asked[1].run_id


async def test_a_message_that_is_no_reply_to_the_question_resumes_nothing(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks(), RunResult(RunOutcome.PENDING_QUESTION))
    await answer_one(owner)

    # « Oui. » in a thread of its own names no e-mail: it is nobody's answer.
    await _waiting(bench, owner, "m2", body="Oui.")
    assert await answer_one(owner) is ReceivedStatus.REFUSED

    assert engine.asked[1].resumes_question is False
    assert engine.asked[1].run_id != engine.asked[0].run_id
    notice = bench.mailboxes[owner].sent[1]
    assert _text(notice).startswith("LIA attend ta réponse à une question")
    assert notice["In-Reply-To"] == "<m2@mail.example.org>"
    row = (await bench.rows(owner))["m2"]
    assert (row.status, row.reason) == (ReceivedStatus.REFUSED, "question_waiting")
    assert (await _sent(bench, owner, SentKind.QUESTION)).question_settled_at is None


async def test_a_reply_to_a_question_answered_elsewhere_is_an_ordinary_message(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks(), RunResult(RunOutcome.SUCCESS, "C'est déjà fait."))
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]
    # The question was answered in the app meanwhile: the discussion waits for nothing.
    engine.waiting.clear()

    await _waiting(bench, owner, "m2", ("In-Reply-To", question.rfc_message_id), body="Et après ?")
    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    asked, ordinary = engine.asked
    # Read BEFORE anything runs: one turn for the reply, and it resumes nothing.
    assert ordinary.resumes_question is False and ordinary.run_id != asked.run_id
    # An ordinary reply is read under the words it answers, the question's own.
    assert ordinary.prompt.startswith("> Supprimer la liste « Courses » ?")
    assert ordinary.prompt.endswith("\n\nEt après ?") and "Consommation" not in ordinary.prompt
    assert (await _sent(bench, owner, SentKind.QUESTION)).question_settled_at == NOW
    assert (await bench.rows(owner))["m2"].run_id == ordinary.run_id
    # The person replied to a question: they are told first that it had stopped waiting.
    assert _text(bench.mailboxes[owner].sent[-1]).startswith(f"{GONE}\n\nC'est déjà fait.\n")


async def test_a_reply_after_the_question_s_wait_is_told_so_and_asked_again(
    bench: Bench, engine: Engine
) -> None:
    """Played on a real mailbox (2026-12-24): « oui » after the wait confirmed nothing, and
    the turn asked again — with no word of why the question came back."""
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks(), _asks("Je supprime la liste « Courses », je confirme ?"))
    await answer_one(owner)
    first_question = (await bench.sent_rows(owner))[0]
    # The engine kept the question as long as it keeps any: its wait is over.
    engine.waiting.clear()

    await _waiting(bench, owner, "m2", ("In-Reply-To", first_question.rfc_message_id), body="Oui.")
    assert await answer_one(owner) is ReceivedStatus.ASKED

    asked, again = engine.asked
    assert again.resumes_question is False and again.run_id != asked.run_id
    said = _text(bench.mailboxes[owner].sent[-1]).split("\n\n-- \n")[0]
    assert said == (
        f"{GONE}\n\nJe supprime la liste « Courses », je confirme ?\n\n{_how_to_answer()}"
    )
    rows = {row.rfc_message_id: row for row in await bench.sent_rows(owner)}
    assert rows.pop(first_question.rfc_message_id).question_settled_at == NOW
    (second_question,) = rows.values()
    # The question asked again waits under its own turn, as any other.
    assert (second_question.kind, second_question.question_settled_at) == (SentKind.QUESTION, None)
    assert second_question.run_id == again.run_id


async def test_a_second_reply_to_a_question_already_answered_is_told_so_too(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(
        _asks(),
        RunResult(RunOutcome.SUCCESS, "OK, c'est annulé."),
        RunResult(RunOutcome.SUCCESS, "Je regarde."),
    )
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]
    await _waiting(bench, owner, "m2", ("In-Reply-To", question.rfc_message_id), body="Non.")
    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    await _waiting(
        bench, owner, "m3", ("In-Reply-To", question.rfc_message_id), body="Finalement oui."
    )
    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    # The question was settled by the first reply: the second resumes nothing, and says so.
    assert [turn.resumes_question for turn in engine.asked] == [False, True, False]
    assert _text(bench.mailboxes[owner].sent[-1]).startswith(f"{GONE}\n\nJe regarde.\n")


async def test_a_resumed_turn_that_fails_is_said_and_never_run_again(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(
        _asks(),
        # Whatever ended it — the question answered in the app at that very moment, the
        # discussion reset while it ran — its outcome is unknown.
        RunResult(RunOutcome.FAILED, error_code=ExecutionRevoked.__name__),
    )
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]

    await _waiting(bench, owner, "m2", ("In-Reply-To", question.rfc_message_id), body="Oui.")
    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert len(engine.asked) == 2
    notice = bench.mailboxes[owner].sent[-1]
    assert _text(notice) == "LIA n'a pas pu répondre à ce message. Tu peux le renvoyer."
    row = (await bench.rows(owner))["m2"]
    assert (row.status, row.reason) == (ReceivedStatus.FAILED, "ExecutionRevoked")
    # Its question is settled by whoever next reads that it no longer waits.
    assert (await _sent(bench, owner, SentKind.QUESTION)).question_settled_at is None


async def test_a_reply_to_a_question_that_says_nothing_answers_nothing(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks(), RunResult(RunOutcome.PENDING_QUESTION))
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]
    # The question e-mail can no longer be read back, and the reply holds a signature alone.
    bench.mailboxes[owner].delete_for_good(question.gmail_message_id or "")

    await _waiting(
        bench,
        owner,
        "m2",
        ("In-Reply-To", question.rfc_message_id),
        body="-- \nPaul",
        subject="Re: Courses",
    )
    assert await answer_one(owner) is ReceivedStatus.REFUSED

    # No word of theirs resumes the question: it still waits, and they are told so.
    assert engine.asked[1].resumes_question is False
    assert (await bench.rows(owner))["m2"].reason == "question_waiting"
    assert (await _sent(bench, owner, SentKind.QUESTION)).question_settled_at is None


# --- a turn that does not answer -----------------------------------------------------------------


async def test_a_ceiling_s_refusal_is_said_with_no_footer(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.QUOTA_BLOCKED, error_code="usage_limit_exceeded"))

    assert await answer_one(owner) is ReceivedStatus.REFUSED

    assert _text(bench.mailboxes[owner].sent[0]) == (
        "Ta limite d'utilisation est atteinte\u00a0: LIA n'a pas répondu à ce message."
    )
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason) == (ReceivedStatus.REFUSED, "quota")
    assert (await bench.sent_rows(owner))[0].kind is SentKind.NOTICE


async def test_a_busy_account_leaves_its_email_waiting_for_the_next_pass(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.BUSY))

    assert await answer_one(owner) is ReceivedStatus.PENDING

    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.claim_token, row.settled_at) == (ReceivedStatus.PENDING, None, None)
    assert bench.mailboxes[owner].sent == [] and "INBOX" in bench.mailboxes[owner].labels_of("m1")
    # Nothing ran for it: the next pass answers it.
    assert await answer_one(owner) is ReceivedStatus.ANSWERED


async def test_a_turn_the_person_stopped_sends_nothing(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.FAILED, error_code=RUN_STOPPED_ERROR_CODE))

    assert await answer_one(owner) is ReceivedStatus.FAILED

    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason) == (ReceivedStatus.FAILED, "stopped")
    assert bench.mailboxes[owner].sent == [] and bench.mailboxes[owner].labels_of("m1") == []


async def test_a_turn_that_failed_is_said_and_its_code_kept(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.FAILED, error="boom", error_code="TimeoutError"))

    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert _text(bench.mailboxes[owner].sent[0]) == (
        "LIA n'a pas pu répondre à ce message. Tu peux le renvoyer."
    )
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.run_id) == (
        ReceivedStatus.FAILED,
        "TimeoutError",
        engine.asked[0].run_id,
    )


async def test_an_empty_answer_is_a_failure_that_is_said(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.SUCCESS, "   "))

    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert (await bench.rows(owner))["m1"].reason == "no_answer"
    assert _text(bench.mailboxes[owner].sent[0]).startswith("LIA n'a pas pu répondre")


async def test_an_answer_the_mailbox_refuses_is_a_failure_of_its_email(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    bench.mailboxes[owner].fail("send", 403)

    assert await answer_one(owner) is ReceivedStatus.FAILED

    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason) == (ReceivedStatus.FAILED, "answer_unsent")
    assert row.run_id == engine.asked[0].run_id


async def test_a_defect_closes_the_email_instead_of_leaving_it_running(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RuntimeError("defect"))

    assert await answer_one(owner) is ReceivedStatus.FAILED

    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.claim_token) == (ReceivedStatus.FAILED, "defect", None)
    # Nothing had left: the person is told, in the thread of their e-mail.
    (notice,) = bench.mailboxes[owner].sent
    assert _text(notice) == "LIA n'a pas pu répondre à ce message. Tu peux le renvoyer."
    assert notice["In-Reply-To"] == "<m1@mail.example.org>"


async def test_a_send_that_breaks_fails_its_email_and_writes_no_second_one(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    sends: list[SentKind] = []

    async def broken(user_id: UUID, *, kind: SentKind, **_: Any) -> SendRefusal:
        sends.append(kind)
        raise RuntimeError("the door broke while the answer was leaving")

    monkeypatch.setattr(answers, "send_to_owner", broken)

    assert await answer_one(owner) is ReceivedStatus.FAILED

    # The answer may have left: nothing is written after it that would contradict it.
    assert sends == [SentKind.ANSWER]
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.claim_token) == (
        ReceivedStatus.FAILED,
        "answer_unsent",
        None,
    )


async def test_a_notice_that_cannot_leave_still_closes_its_email(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.QUOTA_BLOCKED, error_code="usage_limit_exceeded"))

    async def broken(user_id: UUID, **_: Any) -> SendRefusal:
        raise RuntimeError("the door broke")

    monkeypatch.setattr(answers, "send_to_owner", broken)

    assert await answer_one(owner) is ReceivedStatus.REFUSED

    # A claim never stays running under a live worker because a notice failed.
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.claim_token) == (ReceivedStatus.REFUSED, "quota", None)
    assert bench.mailboxes[owner].labels_of("m1") == []


async def test_what_follows_a_settled_email_never_fails_its_answer(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)

    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("the mailbox could not be opened to archive the e-mail")

    monkeypatch.setattr(answers, "_leave_inbox", broken)

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    assert (await bench.rows(owner))["m1"].status is ReceivedStatus.ANSWERED
    assert len(bench.mailboxes[owner].sent) == 1


async def test_an_email_closed_by_another_worker_is_told_nothing_more(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)

    async def closed_meanwhile(request: MailboxTurnRequest) -> RunResult:
        async with AsyncSession(bench.engine) as db:
            await db.execute(
                update(LiaMailboxMessage)
                .where(LiaMailboxMessage.id == request.message_id)
                .values(
                    status=ReceivedStatus.FAILED,
                    reason="interrupted",
                    settled_at=NOW,
                    claim_token=None,
                    claimed_at=None,
                    worker_boot_id=None,
                    liveness_attested=False,
                )
            )
            await db.commit()
        return RunResult(RunOutcome.QUOTA_BLOCKED, error_code="usage_limit_exceeded")

    monkeypatch.setattr(answers, "run_mailbox_turn", closed_meanwhile)

    await answer_one(owner)

    # Whoever closed it told the person: a second sentence would contradict the first.
    assert bench.mailboxes[owner].sent == []
    assert "INBOX" in bench.mailboxes[owner].labels_of("m1")
    assert (await bench.rows(owner))["m1"].reason == "interrupted"


# --- an e-mail no turn runs for ----------------------------------------------------------------


async def test_an_email_too_long_for_a_message_is_refused_with_the_bound(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, body="mot " * (CHAT_MESSAGE_MAX_LENGTH // 2))

    assert await answer_one(owner) is ReceivedStatus.REFUSED

    assert engine.asked == []
    # Refused with the bound, written in the person's language: never cut in silence.
    bound = written_count(CHAT_MESSAGE_MAX_LENGTH, "fr")
    assert _text(bench.mailboxes[owner].sent[0]) == (
        f"Ce message dépasse {bound} caractères\u00a0: LIA ne l'a pas lu. Envoies-en un plus court."
    )
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason, row.run_id) == (ReceivedStatus.REFUSED, "too_long", None)


async def test_an_email_that_says_nothing_is_refused(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, body="", subject="")

    assert await answer_one(owner) is ReceivedStatus.REFUSED

    assert engine.asked == []
    assert _text(bench.mailboxes[owner].sent[0]).startswith("LIA n'a rien trouvé à lire")
    assert (await bench.rows(owner))["m1"].reason == "nothing_said"


async def test_an_email_is_judged_again_against_the_address_the_account_holds_now(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    async with AsyncSession(bench.engine) as db:
        # The account's address changed after the sweep recorded the e-mail.
        await db.execute(
            update(User).where(User.id == owner).values(email=f"new-{owner.hex}@example.org")
        )
        await db.commit()

    assert await answer_one(owner) is ReceivedStatus.DISCARDED

    assert engine.asked == [] and bench.mailboxes[owner].sent == []
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason) == (ReceivedStatus.DISCARDED, "not_owner_address")
    # No longer the person's: this step leaves it where it is, and the next sweep moves
    # it to the trash like any other.
    assert "INBOX" in bench.mailboxes[owner].labels_of("m1")
    await sweep_account(owner)
    assert "TRASH" in bench.mailboxes[owner].labels_of("m1")


async def test_an_email_gone_from_the_mailbox_is_closed_without_a_turn(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    bench.mailboxes[owner].delete_for_good("m1")

    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert engine.asked == []
    assert (await bench.rows(owner))["m1"].reason == "gone"


@pytest.mark.parametrize("status", [500, 401])
async def test_a_mailbox_that_cannot_be_read_now_leaves_its_email_waiting(
    bench: Bench, engine: Engine, status: int
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    bench.mailboxes[owner].fail("get:m1", *[status] * 5)

    assert await answer_one(owner) is ReceivedStatus.PENDING

    assert engine.asked == [] and bench.mailboxes[owner].sent == []
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.claim_token) == (ReceivedStatus.PENDING, None)
    if status == 401:
        assert (await bench.connector(owner)).status is ConnectorStatus.ERROR


async def test_a_claim_lost_during_the_turn_sends_nothing_in_its_name(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)

    async def closed_meanwhile(request: MailboxTurnRequest) -> RunResult:
        async with AsyncSession(bench.engine) as db:
            # Another worker judged this one dead and closed its e-mail.
            await db.execute(
                update(LiaMailboxMessage)
                .where(LiaMailboxMessage.id == request.message_id)
                .values(
                    status=ReceivedStatus.FAILED,
                    reason="interrupted",
                    settled_at=NOW,
                    claim_token=None,
                    claimed_at=None,
                    worker_boot_id=None,
                    liveness_attested=False,
                )
            )
            await db.commit()
        return RunResult(RunOutcome.SUCCESS, "Trop tard.")

    monkeypatch.setattr(answers, "run_mailbox_turn", closed_meanwhile)

    await answer_one(owner)

    assert bench.mailboxes[owner].sent == []
    row = (await bench.rows(owner))["m1"]
    assert (row.status, row.reason) == (ReceivedStatus.FAILED, "interrupted")


# --- the hour's ceiling -------------------------------------------------------------------------


async def test_past_the_hour_s_ceiling_emails_wait_and_the_person_is_told_once(
    bench: Bench, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_turns_per_hour", 1)
    bench.person_writes(owner, "m1", body="Un.")
    bench.person_writes(owner, "m2", body="Deux.")
    await sweep_account(owner)
    await answer_one(owner)

    assert await answer_one(owner) is None
    assert await answer_one(owner) is None

    mailbox = bench.mailboxes[owner]
    answer, notice = mailbox.sent
    assert _text(notice).startswith("LIA répond à 1 e-mails par heure au plus")
    assert notice["In-Reply-To"] == "<m2@mail.example.org>"
    row = (await bench.rows(owner))["m2"]
    assert (row.status, row.reason) == (ReceivedStatus.PENDING, "hourly_cap")
    assert len(engine.asked) == 1

    # An hour after the turn that reached the ceiling, the e-mail that waited is answered.
    for module in (answers, sending):
        monkeypatch.setattr(module, "_now", lambda: NOW + timedelta(hours=1, seconds=1))
    assert await answer_one(owner) is ReceivedStatus.ANSWERED
    assert (await bench.rows(owner))["m2"].reason is None


# --- a worker that died in the middle of a turn ---------------------------------------------------


async def test_the_person_is_told_a_dead_worker_s_turn_was_interrupted(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)

    async def closed_by_the_ledger() -> list[ClosedTurn]:
        return [ClosedTurn(owner, "m1")]

    monkeypatch.setattr(answers, "release_dead_turns", closed_by_the_ledger)

    assert await tell_interrupted() == 1

    mailbox = bench.mailboxes[owner]
    (notice,) = mailbox.sent
    assert _text(notice).startswith("LIA a été interrompu pendant qu'il répondait")
    assert notice["In-Reply-To"] == "<m1@mail.example.org>"
    assert mailbox.labels_of("m1") == []


async def test_one_notice_that_fails_stops_no_other(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = await bench.connect(), await bench.connect()
    for owner in (first, second):
        await _waiting(bench, owner)
    bench.mailboxes[first].fail("get:m1", *[500] * 5)

    async def closed_by_the_ledger() -> list[ClosedTurn]:
        return [ClosedTurn(first, "m1"), ClosedTurn(second, "m1")]

    monkeypatch.setattr(answers, "release_dead_turns", closed_by_the_ledger)

    assert await tell_interrupted() == 2
    assert bench.mailboxes[first].sent == [] and len(bench.mailboxes[second].sent) == 1


async def test_a_notice_that_breaks_stops_no_other_either(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = await bench.connect(), await bench.connect()
    for owner in (first, second):
        await _waiting(bench, owner)
    opens = bench.door()

    def broken_for_the_first(connector_type: Any, user_id: UUID) -> Any:
        if user_id == first:
            raise RuntimeError("the mailbox could not be opened")
        return opens(connector_type, user_id)

    monkeypatch.setattr(answers, "open_client_by_type", broken_for_the_first)

    async def closed_by_the_ledger() -> list[ClosedTurn]:
        return [ClosedTurn(first, "m1"), ClosedTurn(second, "m1")]

    monkeypatch.setattr(answers, "release_dead_turns", closed_by_the_ledger)

    assert await tell_interrupted() == 2
    assert bench.mailboxes[first].sent == [] and len(bench.mailboxes[second].sent) == 1


# --- files, both ways ------------------------------------------------------------------------------

_PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic fixture bytes"
_NOTES = b"Meeting notes\nTwo decisions were taken.\n"
_BINARY = b"MZ\x90\x00\x03" + bytes(range(256)) * 4
_NOTES_FILE = MailboxFile("notes.txt", "text/plain", _NOTES)


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The instance takes files, and keeps them under a directory of the test's."""

    async def offered(*_: Any) -> bool:
        return True

    monkeypatch.setattr(settings, "attachments_enabled", True)
    monkeypatch.setattr(settings, "attachments_storage_path", str(tmp_path))
    monkeypatch.setattr(mail_files, "is_capability_enabled", offered)
    return tmp_path


async def _stored(bench: Bench, owner: UUID) -> dict[UUID, Attachment]:
    """The files stored for an account, by id."""
    async with AsyncSession(bench.engine) as db:
        found = await db.scalars(select(Attachment).where(Attachment.user_id == owner))
        return {row.id: row for row in found.all()}


def _kept_on_disk(storage: Path) -> list[Path]:
    return [path for path in storage.rglob("*") if path.is_file()]


async def test_the_files_of_an_email_reach_its_turn_as_the_chat_stores_an_upload(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    photo = MailboxFile("photo.jpg", "image/jpeg", _PNG)
    await _waiting(bench, owner, body="Résume ces notes.", files=[photo, _NOTES_FILE])

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (asked,) = engine.asked
    stored = await _stored(bench, owner)
    first, second = (stored[file_id] for file_id in asked.attachment_ids)
    # What a file IS comes from its bytes: the « photo.jpg » was a PNG.
    assert (first.mime_type, first.status) == ("image/png", AttachmentStatus.READY)
    assert second.original_filename == "notes.txt"
    assert (storage / second.file_path).read_bytes() == _NOTES
    # The person's words are theirs alone: the files travel beside them.
    assert asked.prompt == "Courses\n\nRésume ces notes."


async def test_an_email_that_only_carries_files_says_their_names(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, subject="", body="", files=[_NOTES_FILE])

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (asked,) = engine.asked
    assert asked.prompt == "📎 notes.txt" and len(asked.attachment_ids) == 1


async def test_a_file_sent_in_reply_to_a_question_answers_it(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(_asks("Quel document ?"), RunResult(RunOutcome.SUCCESS, "Reçu."))
    await answer_one(owner)
    question = (await bench.sent_rows(owner))[0]

    await _waiting(
        bench,
        owner,
        "m2",
        ("In-Reply-To", question.rfc_message_id),
        body="",
        subject="Re: Courses",
        files=[_NOTES_FILE],
    )
    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    resumed = engine.asked[1]
    assert (resumed.resumes_question, resumed.prompt) == (True, "📎 notes.txt")
    assert len(resumed.attachment_ids) == 1


async def _refused_for_its_files(
    bench: Bench, engine: Engine, owner: UUID, storage: Path
) -> tuple[str | None, str]:
    """Run the pass on an e-mail whose files are refused.

    Returns:
        The reason its row keeps, and what its sender is told in its thread.
    """
    assert await answer_one(owner) is ReceivedStatus.REFUSED
    # All or nothing: no turn ran, and none of its files is kept.
    assert engine.asked == []
    assert await _stored(bench, owner) == {} and _kept_on_disk(storage) == []
    mailbox = bench.mailboxes[owner]
    (told,) = mailbox.sent
    assert (await _sent(bench, owner, SentKind.NOTICE)).status is SentStatus.SENT
    assert mailbox.sent_threads == ["thread-of-m1"] and mailbox.labels_of("m1") == []
    return (await bench.rows(owner))["m1"].reason, _text(told)


async def test_more_files_than_a_message_carries_are_refused_with_the_limit(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    limit = settings.attachments_max_per_message
    await _waiting(bench, owner, files=[_NOTES_FILE] * (limit + 1))

    reason, told = await _refused_for_its_files(bench, engine, owner, storage)

    assert reason == "files_too_many"
    assert told == lia_mailbox_sentence("notice_files_too_many", "fr", limit=limit)
    assert str(limit) in told
    # Refused on what the message lists: none of them was downloaded.
    assert bench.mailboxes[owner].calls("attachment") == 0


async def test_a_file_listed_past_the_instance_s_ceiling_is_refused_unread(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    ceiling = (
        1024
        * 1024
        * max(settings.attachments_max_image_size_mb, settings.attachments_max_doc_size_mb)
    )
    heavy = MailboxFile("film.mp4", "video/mp4", b"x", listed_size=ceiling + 1)
    await _waiting(bench, owner, files=[_NOTES_FILE, heavy])

    reason, told = await _refused_for_its_files(bench, engine, owner, storage)

    assert (reason, told) == (
        "files_too_large",
        lia_mailbox_sentence("notice_files_too_large", "fr"),
    )
    assert bench.mailboxes[owner].calls("attachment") == 0


async def test_a_file_of_a_type_the_instance_does_not_read_refuses_them_all(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    tool = MailboxFile("tool.exe", "application/octet-stream", _BINARY)
    await _waiting(bench, owner, files=[_NOTES_FILE, tool])

    reason, told = await _refused_for_its_files(bench, engine, owner, storage)

    # The notes, stored first, were deleted with their file.
    assert (reason, told) == (
        "files_refused_type",
        lia_mailbox_sentence("notice_files_refused_type", "fr"),
    )


async def test_an_instance_that_takes_no_file_says_so(
    bench: Bench, engine: Engine, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "attachments_enabled", False)
    await _waiting(bench, owner, files=[_NOTES_FILE])

    reason, told = await _refused_for_its_files(bench, engine, owner, storage)

    assert (reason, told) == (
        "files_unavailable",
        lia_mailbox_sentence("notice_files_unavailable", "fr"),
    )


async def test_a_file_the_mailbox_no_longer_holds_is_a_refusal_that_is_said(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, files=[_NOTES_FILE])
    bench.mailboxes[owner].fail("attachment:m1", 404)

    reason, told = await _refused_for_its_files(bench, engine, owner, storage)

    assert (reason, told) == (
        "files_unreadable",
        lia_mailbox_sentence("notice_files_unreadable", "fr"),
    )


async def test_a_file_the_mailbox_cannot_serve_now_leaves_its_email_waiting(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, files=[_NOTES_FILE])
    bench.mailboxes[owner].fail("attachment:m1", *[503] * 5)

    assert await answer_one(owner) is ReceivedStatus.PENDING

    # No refusal: nothing is said, nothing kept, and the next pass reads it again.
    assert engine.asked == [] and bench.mailboxes[owner].sent == []
    assert await _stored(bench, owner) == {} and _kept_on_disk(storage) == []
    assert await answer_one(owner) is ReceivedStatus.ANSWERED
    assert len(engine.asked[0].attachment_ids) == 1


async def test_a_turn_that_never_started_keeps_none_of_the_files(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, files=[_NOTES_FILE])
    engine.will(RunResult(RunOutcome.BUSY))

    assert await answer_one(owner) is ReceivedStatus.PENDING

    # The next pass stores them again: what no turn read is not kept twice.
    assert len(engine.asked[0].attachment_ids) == 1
    assert await _stored(bench, owner) == {} and _kept_on_disk(storage) == []


async def test_a_turn_that_ran_and_failed_keeps_the_files_it_read(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, files=[_NOTES_FILE])
    engine.will(RunResult(RunOutcome.FAILED, attempts=1, error_code="TimeoutError"))

    assert await answer_one(owner) is ReceivedStatus.FAILED

    # They belong to the message the discussion now holds.
    assert list(await _stored(bench, owner)) == list(engine.asked[0].attachment_ids)


async def test_the_files_of_an_email_that_is_not_the_person_s_are_never_read(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, files=[_NOTES_FILE])
    async with AsyncSession(bench.engine) as db:
        # The account's address changed after the sweep recorded the e-mail.
        await db.execute(
            update(User).where(User.id == owner).values(email=f"new-{owner.hex}@example.org")
        )
        await db.commit()

    assert await answer_one(owner) is ReceivedStatus.DISCARDED

    assert bench.mailboxes[owner].calls("attachment") == 0
    assert await _stored(bench, owner) == {}


async def test_the_files_lia_made_leave_attached_to_its_answer(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    await _waiting(bench, owner)
    made = await store_file(owner, filename="resume.txt", content=_NOTES)
    engine.will(RunResult(RunOutcome.SUCCESS, "Voici le **résumé**.", made_files=(made,)))

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (message,) = mailbox.sent
    assert _attached(message) == [("resume.txt", _NOTES)]
    assert _text(message).startswith("Voici le résumé.\n\n-- \n")
    # In the thread of the person's e-mail, like any answer.
    assert mailbox.sent_threads == ["thread-of-m1"]
    assert message["In-Reply-To"] == "<m1@mail.example.org>"


async def test_a_file_too_heavy_for_the_mailbox_is_named_with_where_to_find_it(
    bench: Bench, engine: Engine, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    light = await store_file(owner, filename="resume.txt", content=_NOTES)
    # A name a renderer would draw as a link to somewhere: a file's name is nobody's markup.
    name = "annexe_[x](https://e.example)_v2.txt"
    heavy = await store_file(owner, filename=name, content=_NOTES * 3)
    # What the mailbox carries is exactly the first file.
    monkeypatch.setattr(GoogleLiaMailboxClient, "OUTGOING_FILE_MAX_BYTES", len(_NOTES))
    engine.will(RunResult(RunOutcome.SUCCESS, "Voici.", made_files=(light, heavy)))

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (message,) = bench.mailboxes[owner].sent
    assert _attached(message) == [("resume.txt", _NOTES)]
    # Said, never cut in silence — and its name drawn as itself, in both bodies.
    left = lia_mailbox_sentence("files_left_in_app", "fr", names=name)
    assert _text(message).startswith(f"Voici.\n\n{left}\n\n-- \n")
    drawn = _html(message)
    assert name in drawn and "<a " not in drawn


async def test_an_answer_that_is_only_a_file_leaves_with_it(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    made = await store_file(owner, filename="resume.txt", content=_NOTES)
    engine.will(RunResult(RunOutcome.SUCCESS, "", made_files=(made,)))

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    (message,) = bench.mailboxes[owner].sent
    assert _attached(message) == [("resume.txt", _NOTES)]
    assert (await _sent(bench, owner, SentKind.ANSWER)).status is SentStatus.SENT


async def test_a_question_carries_no_file(bench: Bench, engine: Engine, storage: Path) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    made = await store_file(owner, filename="resume.txt", content=_NOTES)
    engine.will(
        RunResult(
            RunOutcome.WAITING,
            interrupt=TurnInterrupt(kind="draft_critique", question="Supprimer ?"),
            made_files=(made,),
        )
    )

    assert await answer_one(owner) is ReceivedStatus.ASKED

    # The files are the answer's: they leave when the turn ends.
    assert _attached(bench.mailboxes[owner].sent[0]) == []


# --- the whole pass --------------------------------------------------------------------------------


async def test_a_pass_records_what_arrived_then_answers_it(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    bench.person_writes(owner, "m1", body="Quelle heure est-il ?")
    bench.stranger_writes(owner, "spam")

    await run_lia_mailbox_sweep()

    rows = await bench.rows(owner)
    assert rows["m1"].status is ReceivedStatus.ANSWERED
    assert rows["spam"].status is ReceivedStatus.DISCARDED
    mailbox = bench.mailboxes[owner]
    assert len(mailbox.sent) == 1 and "TRASH" in mailbox.labels_of("spam")


# --- what the mailbox counts (spec §12) ------------------------------------------------------------


def _settled(status: str, reason: str) -> float:
    """How many e-mails were closed in one status for one reason."""
    labels = {"status": status, "reason": reason}
    return REGISTRY.get_sample_value("lia_mailbox_settled_total", labels) or 0.0


def _every_settled() -> float:
    return sum(
        sample.value
        for family in REGISTRY.collect()
        if family.name == "lia_mailbox_settled"
        for sample in family.samples
        if sample.name == "lia_mailbox_settled_total"
    )


def _waits() -> tuple[float, float]:
    """How many replies were timed, and the seconds their e-mails waited in all."""
    return (
        REGISTRY.get_sample_value("lia_mailbox_answer_delay_seconds_count") or 0.0,
        REGISTRY.get_sample_value("lia_mailbox_answer_delay_seconds_sum") or 0.0,
    )


@pytest.mark.parametrize(
    ("ending", "status"),
    [
        (RunResult(RunOutcome.SUCCESS, "Fait."), "answered"),
        (_asks(), "asked"),
    ],
)
async def test_a_reply_is_counted_with_how_long_its_email_waited(
    bench: Bench, engine: Engine, ending: RunResult, status: str
) -> None:
    """The five-minute target is a measure: from the e-mail's arrival to LIA's reply leaving."""
    owner = await bench.connect()
    await _waiting(bench, owner)
    arrived = (await bench.rows(owner))["m1"].received_at
    engine.will(ending)
    counted, (timed, waited) = _settled(status, "none"), _waits()

    await answer_one(owner)

    assert _settled(status, "none") == counted + 1
    assert _waits()[0] == timed + 1
    assert _waits()[1] - waited == pytest.approx((NOW - arrived).total_seconds())


async def test_a_mailbox_whose_clock_runs_ahead_is_no_negative_wait(
    bench: Bench, engine: Engine
) -> None:
    """The arrival's instant is the provider's, the reply's is ours: a mailbox stamped a
    moment ahead is a reply timed at zero, never a wait below it."""
    owner = await bench.connect()
    bench.arrived = 200  # The next arrival is stamped after this step's own clock.
    await _waiting(bench, owner)
    assert (await bench.rows(owner))["m1"].received_at > NOW
    timed, waited = _waits()

    assert await answer_one(owner) is ReceivedStatus.ANSWERED

    assert _waits() == (timed + 1, waited)


async def test_an_email_that_is_not_answered_is_counted_with_why_and_timed_by_nobody(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner, body="", subject="")
    counted, waits = _settled("refused", "nothing_said"), _waits()

    assert await answer_one(owner) is ReceivedStatus.REFUSED

    assert _settled("refused", "nothing_said") == counted + 1
    assert _waits() == waits


async def test_a_turn_s_own_failure_is_counted_under_one_word(bench: Bench, engine: Engine) -> None:
    """A label is a closed vocabulary: the row keeps the engine's code, the counter does not."""
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.FAILED, error="boom", error_code="SomeProviderError"))
    counted = _settled("failed", "turn_failed")

    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert _settled("failed", "turn_failed") == counted + 1
    assert _settled("failed", "SomeProviderError") == 0
    assert (await bench.rows(owner))["m1"].reason == "SomeProviderError"


async def test_a_reason_the_ledger_names_is_counted_under_its_name(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.FAILED, error_code=RUN_STOPPED_ERROR_CODE))
    counted = _settled("failed", "stopped")

    assert await answer_one(owner) is ReceivedStatus.FAILED

    assert _settled("failed", "stopped") == counted + 1


async def test_an_email_judged_no_longer_the_person_s_is_counted_with_its_verdict(
    bench: Bench, engine: Engine
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    async with AsyncSession(bench.engine) as db:
        await db.execute(
            update(User).where(User.id == owner).values(email=f"new-{owner.hex}@example.org")
        )
        await db.commit()
    counted = _settled("discarded", "not_owner_address")

    assert await answer_one(owner) is ReceivedStatus.DISCARDED

    assert _settled("discarded", "not_owner_address") == counted + 1


async def test_an_email_refused_for_its_files_is_counted_with_that_refusal(
    bench: Bench, engine: Engine, storage: Path
) -> None:
    owner = await bench.connect()
    limit = settings.attachments_max_per_message
    await _waiting(bench, owner, files=[_NOTES_FILE] * (limit + 1))
    counted = _settled("refused", "files_too_many")

    await _refused_for_its_files(bench, engine, owner, storage)

    assert _settled("refused", "files_too_many") == counted + 1


async def test_an_email_given_back_is_counted_by_nobody(bench: Bench, engine: Engine) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)
    engine.will(RunResult(RunOutcome.BUSY))
    counted, waits = _every_settled(), _waits()

    assert await answer_one(owner) is ReceivedStatus.PENDING

    # It waits again: nothing was closed, nothing was timed.
    assert (_every_settled(), _waits()) == (counted, waits)


async def test_a_turn_a_dead_worker_left_is_counted_as_interrupted(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _waiting(bench, owner)

    async def closed_by_the_ledger() -> list[ClosedTurn]:
        return [ClosedTurn(owner, "m1")]

    monkeypatch.setattr(answers, "release_dead_turns", closed_by_the_ledger)
    counted = _settled("failed", "interrupted")

    await tell_interrupted()

    assert _settled("failed", "interrupted") == counted + 1


_SWEEP_JOB = {"job_name": SCHEDULER_JOB_LIA_MAILBOX_SWEEP}


def _passes(outcome: str) -> float:
    """How many passes of the sweep ended one way."""
    labels = {"outcome": outcome}
    return REGISTRY.get_sample_value("lia_mailbox_sweep_passes_total", labels) or 0.0


def _passes_timed() -> float:
    return REGISTRY.get_sample_value("background_job_duration_seconds_count", _SWEEP_JOB) or 0.0


def _passes_broken() -> float:
    return REGISTRY.get_sample_value("background_job_errors_total", _SWEEP_JOB) or 0.0


async def test_a_pass_that_ran_to_its_end_is_counted_and_timed(
    bench: Bench, engine: Engine
) -> None:
    """The stalled-sweep alert reads this count: a pass that ENDED, whatever it found."""
    owner = await bench.connect()
    bench.person_writes(owner, "m1", body="Quelle heure est-il ?")
    ended, timed = _passes("completed"), _passes_timed()

    await run_lia_mailbox_sweep()

    assert (_passes("completed"), _passes_timed()) == (ended + 1, timed + 1)


async def test_a_pass_under_the_operator_s_switch_ended_by_decision(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def off(*_: Any) -> bool:
        return False

    monkeypatch.setattr(capability_switch, "is_capability_enabled", off)
    decided, ended, timed = _passes("off"), _passes("completed"), _passes_timed()

    await run_lia_mailbox_sweep()

    # Switched off is a decision, not a breakdown: the tick ended, and served nobody.
    assert (_passes("off"), _passes("completed")) == (decided + 1, ended)
    # The job ran, like every tick: its time is the scheduler's own measure.
    assert _passes_timed() == timed + 1


async def test_a_switch_turned_off_midway_ends_the_pass_by_decision(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    await bench.connect()
    await bench.connect()
    served: list[UUID] = []

    async def offered(*_: Any) -> bool:
        return not served

    async def answered(user_id: UUID) -> None:
        served.append(user_id)

    monkeypatch.setattr(capability_switch, "is_capability_enabled", offered)
    monkeypatch.setattr(sweep, "answer_one", answered)
    decided, ended, timed = _passes("off"), _passes("completed"), _passes_timed()

    await run_lia_mailbox_sweep()

    assert len(served) == 1
    assert (_passes("off"), _passes("completed")) == (decided + 1, ended)
    assert _passes_timed() == timed + 1


async def test_a_pass_that_breaks_is_counted_as_failed_and_still_raises(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    await bench.connect()

    async def broken(*_: Any) -> list[UUID]:
        raise RuntimeError("the directory cannot be read")

    monkeypatch.setattr(sweep, "swept_accounts", broken)
    failed, ended = _passes("failed"), _passes("completed")
    broken_before, timed = _passes_broken(), _passes_timed()

    with pytest.raises(RuntimeError):
        await run_lia_mailbox_sweep()

    # A pass that broke is no pass that ended: the alert's count does not move.
    assert (_passes("failed"), _passes("completed")) == (failed + 1, ended)
    assert (_passes_broken(), _passes_timed()) == (broken_before + 1, timed + 1)

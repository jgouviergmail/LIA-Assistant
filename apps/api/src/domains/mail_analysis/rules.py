"""The rules no model enforces, applied to every answer — measured before they were written.

Each rule closes a defect read in real answers on the bench (``apps/api/scripts/mail_analysis``,
three rounds, 2026-11-23/24), and is pure: no I/O, no clock of its own.

- The six categories shown are DERIVED from two axes a model answers — what the mail is to its
  reader, how much it presses — so one mail sits in one place (:func:`displayed_category`).
- How much a mail presses is settled at EVERY reading by one function (:func:`pressing`): an
  action whose date has come inside the urgent window is urgent whatever a model wrote, an
  appointment that changes inside it presses, and nothing stays urgent past its date.
- A date is an ISO date or nothing; a start is a day and a time or nothing; a start that cannot
  be — an appointment set in the past, an earlier start older than a few days — is REFUSED,
  never repaired (one answer in three wrote last year's date).
- An amount is kept only when the mail writes it, whatever its spelling
  (:func:`stated_amount`): a model never puts a figure on the screen the message does not hold.
- Whether the reader is a recipient or only in copy is COMPUTED from the headers
  (:func:`addressing`), never an address handed to a model.
- A text a model wrote mis-encoded — letters it did not read so — is no text
  (:func:`invents_misencoding`, measured 2026-11-24).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import getaddresses
from typing import Final

from src.core.constants import MAIL_ANALYSIS_EVENT_WAS_PAST_DAYS, MAIL_ANALYSIS_URGENT_DAYS
from src.core.i18n_patterns import FUNCTION_WORDS
from src.core.text_decoding import misencoding_marks
from src.domains.mail_analysis.vocabulary import MailCategory, MailNature, MailPriority
from src.domains.shared.text_normalization import fold_email, fold_name

#: The natures a row of which carries no proposal, no deadline and no appointment of its own.
SILENT_NATURES: Final = frozenset({MailNature.BILLING, MailNature.NOISE})

#: A start as a model may write it: a day, then a time after a space or a « T ».
_START: Final = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})")
#: A day written alone.
_DAY_ALONE: Final = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: What may group the thousands of a written number: a space, a no-break or a narrow
#: no-break space, a dot, a comma, an apostrophe.
_GROUPING: Final = " " + chr(0xA0) + chr(0x202F) + ".,'"
#: One number as a message writes it: grouped thousands or plain digits, then decimals.
_NUMBER: Final = re.compile(
    rf"(?<!\d)(?:\d{{1,3}}(?:[{_GROUPING}]\d{{3}})+|\d+)(?:[.,]\d{{1,2}})?(?!\d)"
)
#: A word: letters only (a Chinese run of characters is one).
_WORDS: Final = re.compile(r"[^\W\d_]+")
#: The Chinese characters of a text, and the share of its letters that makes it Chinese.
_CJK: Final = re.compile(f"[{chr(0x3400)}-{chr(0x9FFF)}]")
_CJK_SHARE: Final = 0.3
_CHINESE: Final = "zh-CN"


def displayed_category(nature: MailNature, priority: MailPriority) -> MailCategory:
    """The category a row is shown in: noise and billing whatever their priority, then urgent,
    then an action, then what is important, then information."""
    if nature is MailNature.NOISE:
        return MailCategory.NOISE
    if nature is MailNature.BILLING:
        return MailCategory.BILLING
    if priority is MailPriority.URGENT:
        return MailCategory.URGENT
    if nature is MailNature.ACTION:
        return MailCategory.ACTION
    if priority is MailPriority.IMPORTANT:
        return MailCategory.IMPORTANT
    return MailCategory.INFORMATION


def trim_words(text: str, limit: int) -> str:
    """A text on one line, held to ``limit`` characters at a word, the cut marked."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 1]
    head = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return head.rstrip(" ,;:") + "…"


def read_deadline(value: str) -> date | None:
    """An ISO date a model wrote, or None: a date it could not write is no date."""
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def read_start(value: str) -> datetime | None:
    """A start a model wrote — a day and a time, to the minute, on the reader's wall — or None."""
    match = _START.match(value.strip())
    if match is None:
        return None
    day = read_deadline(match.group(1))
    hour, minute = int(match.group(2)), int(match.group(3))
    if day is None or hour > 23 or minute > 59:
        return None
    return datetime(day.year, day.month, day.day, hour, minute)


def read_moment(value: str) -> datetime | date | None:
    """A start a model wrote, or a day alone; None otherwise."""
    written = value.strip()
    start = read_start(written)
    if start is not None:
        return start
    return read_deadline(written) if _DAY_ALONE.match(written) else None


def day_of(moment: datetime | date | None) -> date | None:
    """The day of a start or of a day."""
    if isinstance(moment, datetime):
        return moment.date()
    return moment


def possible_moments(
    start: datetime | None, was: datetime | date | None, today: date
) -> tuple[datetime | None, datetime | date | None]:
    """The appointment a sort answered, what cannot be REFUSED.

    A mail received today sets no appointment in the past, and moves none older than a few
    days (``MAIL_ANALYSIS_EVENT_WAS_PAST_DAYS``). Such a date is refused, never repaired —
    the calendar is not read for a guessed day, and an urgency is not judged on it.

    Args:
        start: The new start answered, or None.
        was: The earlier start answered, a day or a day and a time, or None.
        today: The day the mail arrives, in the reader's zone.

    Returns:
        ``(start, was)``, each emptied when it cannot be.
    """
    oldest = today - timedelta(days=MAIL_ANALYSIS_EVENT_WAS_PAST_DAYS)
    start_day, was_day = day_of(start), day_of(was)
    return (
        start if start_day is not None and start_day >= today else None,
        was if was_day is not None and was_day >= oldest else None,
    )


def days_to_read(day: date | None, was: datetime | date | None) -> tuple[date, ...]:
    """The days whose events the reader's calendar is asked for: the appointment's day — with
    or without a time — and the day it leaves; never « the next few meetings »."""
    return tuple(sorted({moment for moment in (day, day_of(was)) if moment is not None}))


def pressing(
    nature: MailNature,
    priority: MailPriority,
    deadline: date | None,
    *,
    received: date,
    today: date,
    moments: Sequence[date] = (),
    changed: bool = False,
) -> MailPriority:
    """How much a mail presses on the day it is READ — the one door for it.

    « Urgent » means within ``MAIL_ANALYSIS_URGENT_DAYS`` days of now, at every reading: a
    table read on Wednesday does not show Monday's judgement. Enforced on the dates the answer
    itself carries — its deadline, the day of the appointment it sets or moves, and the day it
    had before:

    - an ACTION one of whose dates has come inside the window is urgent whatever a model
      wrote; a date an information merely carries promotes nothing (a parcel due tomorrow);
    - an appointment that CHANGES — moved or cancelled — with a day inside the window is
      urgent whatever the mail is;
    - « urgent » with dates of which none is inside the window is not urgent, however it is
      worded; an appointment moved AWAY from a day inside the window still has that day;
    - with no date at all, the model's word stands for the window the mail arrived in.

    Args:
        nature: What the mail is to its reader.
        priority: What a model answered when the mail arrived.
        deadline: The date it answered, or None.
        received: The day the mail arrived, in the reader's zone.
        today: The day the table is read, in the reader's zone.
        moments: The days of the appointment's start and earlier start it answered.
        changed: The mail moves or cancels that appointment (it answered an earlier start).

    Returns:
        The priority the reading shows.
    """
    if nature is MailNature.NOISE:
        return MailPriority.NORMAL
    if nature is MailNature.BILLING:
        return priority
    days = [day for day in (deadline, *moments) if day is not None]
    reach = timedelta(days=MAIL_ANALYSIS_URGENT_DAYS)
    inside = any(today <= day <= today + reach for day in days)
    if inside and (nature is MailNature.ACTION or changed):
        return MailPriority.URGENT
    if priority is MailPriority.URGENT and (not inside if days else today > received + reach):
        return MailPriority.NORMAL
    return priority


def _amount_key(written: str) -> tuple[str, str] | None:
    """The first number of a text as ``(integer digits, two decimals)``; None without one."""
    match = _NUMBER.search(written)
    if match is None:
        return None
    number = match.group()
    decimals = ""
    if len(number) > 2 and number[-3] in ".," and number[-2:].isdigit():
        number, decimals = number[:-3], number[-2:]
    elif len(number) > 1 and number[-2] in ".," and number[-1].isdigit():
        number, decimals = number[:-2], number[-1] + "0"
    digits = re.sub(r"\D", "", number)
    return (digits.lstrip("0") or "0", decimals or "00")


def stated_amount(amount: str, text: str) -> str:
    """The amount a model answered, when the mail writes it; else nothing.

    Spelling apart — « 1 240,50 », « 1.240,50 » and « 1240.5 » are one amount — a figure the
    message does not hold is never kept.

    Args:
        amount: What the model answered.
        text: Everything of the mail an amount may be written in.

    Returns:
        ``amount`` stripped, or an empty string.
    """
    wanted = _amount_key(amount)
    if wanted is None:
        return ""
    written = {_amount_key(match.group()) for match in _NUMBER.finditer(text)}
    return amount.strip() if wanted in written else ""


def same_amount(left: str, right: str) -> bool:
    """Whether two written amounts are one figure, spelling apart."""
    key = _amount_key(left)
    return key is not None and key == _amount_key(right)


@dataclass(frozen=True, slots=True)
class Addressing:
    """How a mail was addressed to its reader, COMPUTED from its headers.

    Attributes:
        known: Whether it could be told at all (a header and the reader's address).
        to_reader: The reader is among the recipients.
        in_copy: The reader is only in copy.
        others: How many other people it went to, the reader apart.
    """

    known: bool
    to_reader: bool = False
    in_copy: bool = False
    others: int = 0


def _addresses(header: str) -> list[str]:
    """The addresses of a recipient header, each once, folded."""
    found = (fold_email(address) for _name, address in getaddresses([header]))
    return list(dict.fromkeys(address for address in found if "@" in address))


def addressing(to: str, cc: str, own_address: str) -> Addressing:
    """Whether the reader is a recipient or a copy, and how many others are.

    Never an address of a third party: a count and a role. What is not known is not said —
    no header, or no address to recognise the reader by, tells nothing rather than a guess.

    Args:
        to: The ``To`` header.
        cc: The ``Cc`` header.
        own_address: The address of the mailbox the mail arrived in.

    Returns:
        The addressing.
    """
    own = fold_email(own_address)
    recipients, copied = _addresses(to), _addresses(cc)
    if not own or not (recipients or copied):
        return Addressing(known=False)
    others = len({*recipients, *copied} - {own})
    return Addressing(
        known=True,
        to_reader=own in recipients,
        in_copy=own in copied and own not in recipients,
        others=others,
    )


def reads_as(language: str, text: str) -> bool | None:
    """Whether a text reads in ``language`` — a vote of function words, never a proof.

    The words every language table holds (``core.i18n_patterns.FUNCTION_WORDS``, accent-free);
    Chinese is told by its characters' share of the letters. A tie keeps the text: the guard is
    against another language entirely (one family wrote French to an English reader), never
    against a sentence that happens to share an article.

    Args:
        language: The reader's language, a backend code.
        text: The summary.

    Returns:
        True or False when the vote decides, None when the text holds no word to vote on.
    """
    words = _WORDS.findall(text)
    letters = sum(len(word) for word in words)
    if not letters:
        return None
    chinese = len(_CJK.findall(text)) / letters >= _CJK_SHARE
    if language == _CHINESE or chinese:
        return chinese == (language == _CHINESE)
    folded = [fold_name(word) for word in words]
    votes: dict[str, int] = {
        name: sum(word in table for word in folded)
        for name, table in FUNCTION_WORDS.items()
        if table
    }
    best = max(votes.values(), default=0)
    return None if best == 0 else votes.get(language, 0) == best


def invents_misencoding(written: Iterable[str], read: str) -> bool:
    """Whether a model wrote letters mis-encoded that it did not read so.

    Measured 2026-11-24: a whole summary written as if its UTF-8 had been read in a
    Central-European code page, from an input that was clean. A mis-encoding the model READ
    (a sender's broken subject, quoted) is faithful and kept; one it did not read is its own,
    and nothing it wrote is shown (``core.text_decoding.misencoding_marks``).

    Args:
        written: What the model wrote that a person would read.
        read: Everything it was given to read.

    Returns:
        True when a text written holds a mark the text read does not.
    """
    seen = misencoding_marks(read)
    return any(misencoding_marks(text) - seen for text in written)


__all__ = [
    "SILENT_NATURES",
    "Addressing",
    "addressing",
    "day_of",
    "days_to_read",
    "displayed_category",
    "invents_misencoding",
    "possible_moments",
    "pressing",
    "read_deadline",
    "read_moment",
    "read_start",
    "reads_as",
    "same_amount",
    "stated_amount",
    "trim_words",
]

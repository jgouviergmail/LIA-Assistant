"""Which message a passage of an indexed mail thread belongs to (ADR-262 amendment 2026-12-21).

A thread is indexed as one Markdown document, one section per message, each opened by
the header line ``mail_render`` writes (``## <ISO minute+offset> <sender>``), then cut
into overlapping passages. A passage's date and sender are those of the header that
governs its FIRST character; the oracle below finds it by OFFSETS in the rendered text,
independently of the code under test.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.domains.rag_spaces.mail_provenance import MailProvenance, governing_header
from src.domains.rag_spaces.mail_render import render_thread
from src.domains.rag_spaces.processing import split_into_passages

pytestmark = pytest.mark.unit

_WORDS = (
    "contract",
    "invoice",
    "meeting",
    "budget",
    "delivery",
    "AZ4471",
    "réunion",
    "facture",
    "日历",
    "plan.",
    "agenda",
    "Monday",
)
_START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


def _words(rng: random.Random, chars: int) -> str:
    out: list[str] = []
    while sum(len(word) + 1 for word in out) < chars:
        out.append(rng.choice(_WORDS))
    return " ".join(out)


def _body(rng: random.Random) -> str:
    """50 to 2,500 characters: paragraphs, lines, and long lines the splitter cuts mid-line."""
    target = rng.randint(50, 2500)
    parts: list[str] = []
    while sum(len(part) + 2 for part in parts) < target:
        shape = rng.random()
        if shape < 0.15:
            parts.append(_words(rng, rng.randint(1100, 1600)))
        elif shape < 0.25:
            parts.append("## Agenda\n" + _words(rng, 80))
        else:
            parts.append("\n".join(_words(rng, rng.randint(30, 200)) for _ in range(3)))
    return "\n\n".join(parts)[:target].strip() or "plan"


def _thread(seed: int) -> tuple[dict[str, Any], list[tuple[str, MailProvenance]]]:
    """A thread of 3 to 12 messages, one without a sender, one without a date.

    Returns the thread and the dated header lines in rendering order with the
    provenance each states; an undated message's line names no instant, so it
    is no header (Gmail dates every message; the renderer sorts an undated one
    first).
    """
    rng = random.Random(seed)
    count = rng.randint(3, 12)
    senderless, undated = rng.randrange(count), rng.randrange(count)
    messages: list[dict[str, Any]] = []
    headers: list[tuple[datetime, str, MailProvenance]] = []
    for index in range(count):
        at = _START + timedelta(minutes=41 * index + rng.randint(0, 30))
        sender = "" if index == senderless else f"Sender {index} <s{index}@example.test>"
        message: dict[str, Any] = {
            "id": f"m{index}",
            "subject": "Quarterly plan" if index == 0 else "",
            "from": sender,
            "body": _body(rng),
            "payload": {},
        }
        if index != undated:
            message["internalDate"] = str(int(at.timestamp() * 1000))
            line = f"## {at.isoformat(timespec='minutes')} {sender}".strip()
            headers.append((at, line, MailProvenance(sent_at=at, sender=sender or None)))
        messages.append(message)
    headers.sort(key=lambda header: header[0])
    return {"id": f"thread-{seed}", "messages": messages}, [
        (line, provenance) for _, line, provenance in headers
    ]


def _offsets(text: str, pieces: list[str], *, from_line_start: bool) -> list[int]:
    found: list[int] = []
    cursor = -1
    for piece in pieces:
        needle = f"\n{piece}\n" if from_line_start else piece
        position = text.find(needle, cursor + 1)
        assert position >= 0, "the oracle lost a piece of the rendered thread"
        found.append(position + 1 if from_line_start else position)
        cursor = found[-1]
    return found


def _truth(
    start: int, end: int, headers: list[tuple[int, MailProvenance]]
) -> MailProvenance | None:
    """The last header at or before the passage's start; else its first header; else none."""
    before = [provenance for offset, provenance in headers if offset <= start]
    if before:
        return before[-1]
    inside = [provenance for offset, provenance in headers if start <= offset < end]
    return inside[0] if inside else None


@pytest.mark.parametrize("seed", range(12))
def test_every_passage_of_a_rendered_thread_gets_the_header_of_its_first_character(
    seed: int,
) -> None:
    thread, headers = _thread(seed)
    text = render_thread(thread, max_chars=1_000_000).markdown
    passages = split_into_passages(text)
    header_offsets = _offsets(text, [line for line, _ in headers], from_line_start=True)
    passage_offsets = _offsets(text, passages, from_line_start=False)
    located = list(zip(header_offsets, (provenance for _, provenance in headers), strict=True))

    for index, (passage, start) in enumerate(zip(passages, passage_offsets, strict=True)):
        expected = _truth(start, start + len(passage), located)
        assert governing_header(passage, passages[:index]) == expected, f"passage {index}"


def test_a_markdown_heading_in_a_body_is_not_a_header() -> None:
    earlier = "# Plan\n\n## 2026-03-01T08:00+00:00 Ana <ana@example.test>\n\nFirst words."
    passage = "## Agenda\nBudget review, then delivery dates."
    assert governing_header(passage, [earlier]) == MailProvenance(
        sent_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC), sender="Ana <ana@example.test>"
    )


def test_a_body_line_imitating_a_header_is_read_as_one() -> None:
    """Documented: a forged header line has the trust of the passage that carries it."""
    passage = "Quoted below:\n## 2026-02-02T10:30+00:00 Mallory\nPlease wire the funds."
    assert governing_header(passage, []) == MailProvenance(
        sent_at=datetime(2026, 2, 2, 10, 30, tzinfo=UTC), sender="Mallory"
    )


@pytest.mark.parametrize(
    "forged",
    [
        "## 2026-13-45T25:99+00:00 Mallory",
        "## 2026-03-01T08:00+99:99 Mallory",
        # Each reads as a date; none is an instant once moved to UTC: before the year 1,
        # after the year 9999. That refusal is an OverflowError, which is no ValueError.
        "## 0001-01-01T00:00+05:00 Mallory",
        "## 9999-12-31T23:59-05:00 Mallory",
    ],
)
def test_an_impossible_instant_is_no_header_and_never_an_error(forged: str) -> None:
    """A third party's text cannot break a search: an instant no calendar holds is text."""
    earlier = "# Plan\n\n## 2026-03-01T08:00+00:00 Ana\n\nFirst words."
    passage = f"Quoted below:\n{forged}\nPlease wire the funds."
    assert governing_header(passage, [earlier]) == MailProvenance(
        sent_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC), sender="Ana"
    )
    assert governing_header(forged, []) is None


def test_a_sender_less_header_gives_no_sender() -> None:
    passage = "## 2026-03-01T08:00+00:00\n\nA message whose sender is unknown."
    assert governing_header(passage, []) == MailProvenance(
        sent_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC), sender=None
    )


def test_an_offset_other_than_utc_is_converted_to_utc() -> None:
    passage = "## 2026-03-01T09:15+01:00 Ana\n\nWords."
    provenance = governing_header(passage, [])
    assert provenance is not None
    assert provenance.sent_at == datetime(2026, 3, 1, 8, 15, tzinfo=UTC)
    assert provenance.sent_at.utcoffset() == timedelta(0)


def test_a_passage_with_no_header_before_or_inside_has_no_provenance() -> None:
    assert governing_header("# Plan\n\nIntroduction only.", []) is None

"""What a message carries at each detail level, and how a long body is served.

ADR-287: the assistant REASONS over e-mails — « résume mes non lus », « synthèse
des newsletters de la semaine », a morning routine — so one tool serves three
levels chosen by the question: ``metadata`` (no body, no model call), ``full``
(the clean body, paginated by PARAGRAPH under a token budget, never cut
mid-sentence, the continuation stated) and ``summary`` (a digest per message,
computed once and cached — the digest itself is ``emails/digest.py``'s job).
Before: every search downloaded every body and cut it at 1 500 characters,
which is how a professional assistant came to treat e-mails superficially.
"""

from __future__ import annotations

import pytest

from src.core.field_names import FIELD_DISPLAY_ONLY
from src.core.token_budget import count_external_tokens
from src.domains.agents.emails.detail_levels import (
    EmailDetail,
    apply_detail_level,
    coerce_detail,
)

pytestmark = [pytest.mark.unit]


def _paragraph(index: int, words: int = 120) -> str:
    return " ".join(f"word{index}n{i}" for i in range(words)) + "."


class TestCoerceDetail:
    def test_the_three_levels_and_their_spellings(self) -> None:
        assert coerce_detail("metadata") is EmailDetail.METADATA
        assert coerce_detail("SUMMARY") is EmailDetail.SUMMARY
        assert coerce_detail(" full ") is EmailDetail.FULL
        assert coerce_detail(EmailDetail.SUMMARY) is EmailDetail.SUMMARY

    def test_anything_else_is_full(self) -> None:
        """The semantic validator does not enforce enums (ADR-184): the tool
        repairs an unknown value to the default rather than failing the step."""
        assert coerce_detail(None) is EmailDetail.FULL
        assert coerce_detail("bogus") is EmailDetail.FULL
        assert coerce_detail(3) is EmailDetail.FULL


class TestApplyDetailLevel:
    def _emails(self) -> list[dict[str, object]]:
        return [
            {
                "id": "m1",
                "subject": "A",
                "snippet": "a…",
                "body": "\n\n".join(_paragraph(i) for i in range(4)),
            },
            {"id": "m2", "subject": "B", "snippet": "b…", "body": "Short."},
        ]

    def test_metadata_drops_the_body_and_keeps_the_snippet(self) -> None:
        emails = self._emails()
        apply_detail_level(emails, detail=EmailDetail.METADATA, part=1, part_tokens=1_000)
        assert all("body" not in e for e in emails)
        assert [e["snippet"] for e in emails] == ["a…", "b…"]

    @pytest.mark.parametrize("detail", [EmailDetail.METADATA, EmailDetail.SUMMARY])
    def test_a_withheld_body_is_kept_whole_for_the_card(self, detail: EmailDetail) -> None:
        """The level decides what the MODEL reads; the card still shows the
        message — its whole clean body, never a part of it."""
        emails = self._emails()
        whole = emails[0]["body"]
        for email in emails:
            email["digest_status"] = "cached"
        apply_detail_level(emails, detail=detail, part=1, part_tokens=10)
        assert emails[0][FIELD_DISPLAY_ONLY] == {"body": whole}
        assert emails[1][FIELD_DISPLAY_ONLY] == {"body": "Short."}

    def test_a_served_body_needs_no_second_copy(self) -> None:
        emails = self._emails()
        apply_detail_level(emails, detail=EmailDetail.FULL, part=1, part_tokens=1_000)
        assert all(FIELD_DISPLAY_ONLY not in e for e in emails)

    def test_a_message_without_a_body_gets_no_display_body(self) -> None:
        emails = [{"id": "m3", "snippet": "…", "body": ""}, {"id": "m4", "snippet": "…"}]
        apply_detail_level(emails, detail=EmailDetail.METADATA, part=1, part_tokens=1_000)
        assert all(FIELD_DISPLAY_ONLY not in e for e in emails)

    def test_full_serves_one_part_and_says_how_many_there_are(self) -> None:
        emails = self._emails()
        budget = count_external_tokens(_paragraph(0)) * 2 + 10
        apply_detail_level(emails, detail=EmailDetail.FULL, part=1, part_tokens=budget)
        assert emails[0]["body_parts"] == 2
        assert emails[0]["body_part"] == 1
        assert "[continued: part 1/2" in str(emails[0]["body"])
        assert emails[1]["body"] == "Short."
        assert emails[1]["body_parts"] == 1

    def test_summary_keeps_the_body_only_where_no_digest_landed(self) -> None:
        """The digest step (emails/digest.py) runs BEFORE this and stamps
        ``digest_status``; a message it could not digest keeps its body so the
        model can still read it, a digested one sheds it."""
        emails = self._emails()
        emails[0]["digest_status"] = "computed"
        emails[1]["digest_status"] = "failed"
        apply_detail_level(emails, detail=EmailDetail.SUMMARY, part=1, part_tokens=1_000)
        assert "body" not in emails[0]
        assert emails[1]["body"] == "Short."

    def test_summary_with_no_digest_at_all_falls_back_to_full(self) -> None:
        emails = self._emails()
        apply_detail_level(emails, detail=EmailDetail.SUMMARY, part=1, part_tokens=1_000)
        assert all("body" in e for e in emails)

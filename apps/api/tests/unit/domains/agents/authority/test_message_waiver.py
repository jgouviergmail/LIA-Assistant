"""The person's own words may dispense one act from its card (ADR-418, C4).

The structural reading (C3) and the citation check are proven here without a model; the
model's reading is doubled (``_read``) — its qualification is a measurement
(``scripts/authority/measure_message_waiver.py``).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.domains.agents.authority import message_waiver as waiver
from src.domains.agents.authority.acts import OWN_SPACE, Act, ActReach, Target, TargetKind
from src.domains.agents.authority.message_waiver import (
    WaiverVerdict,
    cites_the_message,
    named_targets,
    targets_in_words,
)

pytestmark = pytest.mark.unit

ALICE = Target(TargetKind.ADDRESS, "alice@example.com")
MAIL = {"to": "alice@example.com", "subject": "Late", "body": "Six o'clock."}
WAIVED = "Email alice@example.com that I am late, no need to confirm."


class TestTheTargetsMustBeInThePersonsWords:
    @pytest.mark.parametrize(
        ("message", "expected"),
        [
            ("Write to Alice@Example.com now.", {ALICE}),
            ("给 alice@example.com 发邮件", {ALICE}),
            ("给alice@example.com发邮件", {ALICE}),
            ("Text +33 6 12 34 56 78 please", {Target(TargetKind.PHONE, "+33612345678")}),
            ("No target here at all", set()),
        ],
    )
    def test_the_message_names_what_it_names(self, message: str, expected: set[Target]) -> None:
        assert named_targets(message) == expected

    def test_a_target_the_message_does_not_name_asks(self) -> None:
        reach = ActReach(Act.MAIL, (ALICE, Target(TargetKind.ADDRESS, "bob@example.org")))

        assert targets_in_words("Write to alice@example.com", reach) is False
        assert targets_in_words("Write to alice@example.com and bob@example.org", reach)

    def test_the_own_space_needs_no_name(self) -> None:
        assert targets_in_words("Remind me tomorrow", ActReach(Act.REMINDER, (OWN_SPACE,)))


class TestTheCitationIsTheMessagesOwn:
    @pytest.mark.parametrize(
        ("passage", "expected"),
        [
            ("no need to confirm", True),
            ("No   need to CONFIRM", True),
            ("no need to ask me", False),
            ("no", False),
            ("", False),
        ],
    )
    def test_a_citation_is_checked_against_the_message(self, passage: str, expected: bool) -> None:
        assert cites_the_message(WAIVED, passage) is expected


class TestTheWaiver:
    async def _waiver(self, message: str, verdict: WaiverVerdict | None, **draft: Any) -> Any:
        read = AsyncMock(return_value=verdict)
        with patch.object(waiver, "_read", read):
            result = await waiver.message_waiver(
                message, draft.get("draft_type", "email"), draft.get("content", MAIL)
            )
        return result, read

    async def test_a_waiver_in_the_persons_words_answers_the_card(self) -> None:
        verdict = WaiverVerdict(waives_confirmation=True, passage="no need to confirm")

        result, _read = await self._waiver(WAIVED, verdict)

        assert result == waiver.MessageWaiver(Act.MAIL, "no need to confirm")

    @pytest.mark.parametrize(
        "verdict",
        [
            WaiverVerdict(waives_confirmation=False, passage=""),
            # A "no" that still cites the message's words is a no.
            WaiverVerdict(waives_confirmation=False, passage="no need to confirm"),
            WaiverVerdict(waives_confirmation=True, passage="send it without asking"),
            None,
        ],
    )
    async def test_no_waiver_an_unfounded_citation_or_no_reading_asks(
        self, verdict: WaiverVerdict | None
    ) -> None:
        result, read = await self._waiver(WAIVED, verdict)

        assert result is None
        read.assert_awaited_once()

    async def test_a_target_the_message_does_not_name_is_never_read(self) -> None:
        verdict = WaiverVerdict(waives_confirmation=True, passage="no need to confirm")

        result, read = await self._waiver("Answer Alice, no need to confirm.", verdict)

        assert result is None
        read.assert_not_awaited()

    async def test_what_is_never_dispensed_is_never_read(self) -> None:
        verdict = WaiverVerdict(waives_confirmation=True, passage="no need to confirm")

        result, read = await self._waiver(
            "Delete it, no need to confirm.", verdict, draft_type="email_delete", content={}
        )

        assert result is None
        read.assert_not_awaited()


def test_the_model_is_told_what_every_act_does() -> None:
    assert set(waiver._act_texts()) == {act.value for act in Act}

"""The chat's ticket card says the contract and the order (lot 29c).

A ticket read in the chat shows what the screen's detail shows: the points it
must reach, what the last check found for each, and the tickets it waits for.
Three properties only the rendered card can prove:

- **a received fact is shown whole, and somebody's words stay words:** a
  criterion, a proof and a ticket's title are escaped, never markup;
- **the vocabulary is the board's own, in the six languages** — a status or an
  outcome the card does not know is left out, never shown as a raw code;
- **a card with nothing to say of them says nothing:** no empty section.
"""

from typing import Any

import pytest

from src.core.i18n import SUPPORTED_LANGUAGES
from src.domains.agents.display.components.base import RenderContext, escape_html
from src.domains.agents.display.components.snapshot_cards import TicketCard
from src.domains.agents.display.ticket_contract_labels import (
    contract_outcome_label,
    criterion_status_label,
    terms_label,
)
from src.domains.workboard.contract import ContractOutcome, CriterionStatus, UnverifiedReason

pytestmark = pytest.mark.unit


def _card(language: str = "en", **facts: Any) -> str:
    ticket = {"title": "Send the report", "status": "todo", "priority": "medium", **facts}
    return TicketCard().render(ticket, RenderContext(language=language))


def _verdict(outcome: str, **fields: Any) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "criteria": [
            {"text": "The report is sent", "status": "met", "evidence": "Sent at 10:02"},
            {"text": "The client confirmed", "status": "missing", "evidence": ""},
        ],
        "question": "",
        "reason": None,
        "passes": 1,
        **fields,
    }


class TestTheContract:
    def test_a_contract_never_checked_lists_its_points(self) -> None:
        markup = _card(done_when="The report is sent\n\n  The client confirmed  ")

        assert "Done when" in markup
        assert markup.count("<li>") == 2
        assert "The report is sent" in markup and "The client confirmed" in markup
        # Nothing was checked: no status, no outcome.
        assert "Met" not in markup and "Missing" not in markup

    def test_the_last_check_says_each_point_and_what_was_found(self) -> None:
        markup = _card(
            done_when="The report is sent\nThe client confirmed", contract=_verdict("retry")
        )

        assert "Met" in markup and "Missing" in markup
        assert "Sent at 10:02" in markup
        assert contract_outcome_label(ContractOutcome.RETRY, None, "en") in markup

    def test_a_blocker_shows_what_the_person_must_answer(self) -> None:
        markup = _card(
            done_when="The report is sent",
            contract=_verdict("blocked", question="Which address do I send it to?"),
        )

        assert "Which address do I send it to?" in markup
        assert contract_outcome_label(ContractOutcome.BLOCKED, None, "en") in markup

    @pytest.mark.parametrize("reason", [reason.value for reason in UnverifiedReason])
    def test_a_check_that_could_not_judge_says_why(self, reason: str) -> None:
        markup = _card(
            done_when="The report is sent",
            contract=_verdict("unverified", criteria=[], reason=reason),
        )

        said = contract_outcome_label(ContractOutcome.UNVERIFIED, UnverifiedReason(reason), "en")
        assert said and said in markup
        # With nothing judged, the points are still the owner's words.
        assert "The report is sent" in markup

    def test_closing_alone_is_said_only_when_chosen(self) -> None:
        chosen = _card(done_when="The report is sent", close_when_met=True)
        left = _card(done_when="The report is sent", close_when_met=False)

        assert terms_label("closes_when_met", "en") in chosen
        assert terms_label("closes_when_met", "en") not in left
        # A word is no choice: only the stored `true` says it.
        assert terms_label("closes_when_met", "en") not in _card(
            done_when="The report is sent", close_when_met="false"
        )

    def test_the_owners_and_the_checks_words_are_never_markup(self) -> None:
        markup = _card(
            done_when="<b>Sent</b>",
            contract=_verdict(
                "blocked",
                criteria=[
                    {
                        "text": "<img src=x onerror=alert(1)>",
                        "status": "blocked",
                        "evidence": "<script>proof</script>",
                    }
                ],
                question="<i>Which?</i>",
            ),
        )

        for raw in ("<img src=x", "<script>proof", "<i>Which?</i>"):
            assert raw not in markup
        assert "&lt;script&gt;proof&lt;/script&gt;" in markup

    def test_a_line_never_checked_is_never_markup_either(self) -> None:
        markup = _card(done_when="<b>Sent</b> to <i>Marie</i>")

        assert "<b>Sent</b>" not in markup and "<i>Marie</i>" not in markup
        assert "&lt;b&gt;Sent&lt;/b&gt;" in markup

    def test_a_verdict_in_words_the_card_does_not_know_shows_no_raw_code(self) -> None:
        markup = _card(
            done_when="The report is sent",
            contract=_verdict(
                "invented_outcome",
                criteria=[{"text": "The report is sent", "status": "invented", "evidence": ""}],
            ),
        )

        assert "invented" not in markup
        assert "The report is sent" in markup

    def test_a_ticket_with_no_contract_has_no_such_section(self) -> None:
        markup = _card()

        assert "Done when" not in markup


class TestTheOrder:
    def test_the_tickets_before_and_after_are_named_with_their_column(self) -> None:
        markup = _card(
            order={
                "comes_after": [{"id": "a", "title": "Write the report", "status": "done"}],
                "comes_after_hidden": 0,
                "followed_by": [{"id": "b", "title": "Archive the report", "status": "todo"}],
                "followed_by_hidden": 0,
            }
        )

        assert terms_label("comes_after", "en") in markup and "Write the report" in markup
        assert terms_label("followed_by", "en") in markup and "Archive the report" in markup

    def test_tickets_out_of_sight_are_counted_never_named(self) -> None:
        markup = _card(
            order={
                "comes_after": [],
                "comes_after_hidden": 2,
                "followed_by": [],
                "followed_by_hidden": 0,
            }
        )

        assert terms_label("comes_after", "en") in markup
        assert f"{terms_label('hidden', 'en')}: 2" in markup
        assert terms_label("followed_by", "en") not in markup

    def test_tickets_past_the_list_are_counted_beside_it(self) -> None:
        """The followers of a ticket are a bounded list; the rest is a count,
        never silently dropped (ADR-185)."""
        markup = _card(
            order={
                "comes_after": [],
                "comes_after_hidden": 0,
                "followed_by": [{"id": "b", "title": "Archive the report", "status": "todo"}],
                "followed_by_more": 12,
                "followed_by_hidden": 0,
            }
        )

        assert "Archive the report" in markup
        assert f"{terms_label('more', 'en')}: 12" in markup

    def test_a_list_that_holds_every_follower_says_no_more(self) -> None:
        markup = _card(
            order={
                "comes_after": [],
                "comes_after_hidden": 0,
                "followed_by": [{"id": "b", "title": "Archive the report", "status": "todo"}],
                "followed_by_more": 0,
                "followed_by_hidden": 0,
            }
        )

        assert terms_label("more", "en") not in markup

    def test_a_title_is_never_markup(self) -> None:
        markup = _card(
            order={
                "comes_after": [{"id": "a", "title": "<b>Write</b>", "status": "todo"}],
                "comes_after_hidden": 0,
                "followed_by": [],
                "followed_by_hidden": 0,
            }
        )

        assert "<b>Write</b>" not in markup and "&lt;b&gt;Write&lt;/b&gt;" in markup

    def test_a_ticket_that_comes_after_nothing_has_no_such_section(self) -> None:
        markup = _card(
            order={
                "comes_after": [],
                "comes_after_hidden": 0,
                "followed_by": [],
                "followed_by_hidden": 0,
            }
        )

        assert terms_label("comes_after", "en") not in markup

    def test_a_listed_ticket_says_how_many_open_tickets_it_waits_on(self) -> None:
        waiting, free = _card(waits_on=2), _card(waits_on=0)

        assert f"{terms_label('waits_on', 'en')}: 2" in waiting
        assert terms_label("waits_on", "en") not in free

    @pytest.mark.parametrize("count", [-1, "2", True, None, 1.5])
    def test_a_count_that_is_no_count_is_not_shown(self, count: object) -> None:
        assert terms_label("waits_on", "en") not in _card(waits_on=count)


class TestTheVocabularyIsTheBoardsInSixLanguages:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_every_outcome_every_status_and_every_section_has_its_words(
        self, language: str
    ) -> None:
        said = [
            *(criterion_status_label(status, language) for status in CriterionStatus),
            *(
                contract_outcome_label(outcome, None, language)
                for outcome in ContractOutcome
                if outcome is not ContractOutcome.UNVERIFIED
            ),
            *(
                contract_outcome_label(ContractOutcome.UNVERIFIED, reason, language)
                for reason in UnverifiedReason
            ),
            contract_outcome_label(ContractOutcome.UNVERIFIED, None, language),
            *(
                terms_label(key, language)
                for key in (
                    "done_when",
                    "closes_when_met",
                    "comes_after",
                    "followed_by",
                    "hidden",
                    "more",
                    "waits_on",
                )
            ),
        ]
        assert all(said), language

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_a_rendered_card_speaks_that_language(self, language: str) -> None:
        markup = _card(
            language,
            done_when="The report is sent",
            contract=_verdict("met"),
            order={
                "comes_after": [{"id": "a", "title": "Write the report", "status": "done"}],
                "comes_after_hidden": 1,
                "followed_by": [],
                "followed_by_hidden": 0,
            },
        )

        for words in (
            terms_label("done_when", language),
            terms_label("comes_after", language),
            terms_label("hidden", language),
            criterion_status_label(CriterionStatus.MET, language),
            contract_outcome_label(ContractOutcome.MET, None, language),
        ):
            assert escape_html(words) in markup, (language, words)

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("reason", [reason.value for reason in UnverifiedReason])
    def test_a_check_that_could_not_judge_says_why_in_that_language(
        self, language: str, reason: str
    ) -> None:
        markup = _card(
            language,
            done_when="The report is sent",
            contract=_verdict("unverified", criteria=[], reason=reason),
        )

        said = contract_outcome_label(
            ContractOutcome.UNVERIFIED, UnverifiedReason(reason), language
        )
        assert escape_html(said) in markup

    def test_only_the_two_causes_a_person_can_act_on_have_their_own_voice(self) -> None:
        """Quota and a rewritten contract are the person's to act on; every
        other cause is « the check did not complete », as on the board."""
        said = {
            reason: contract_outcome_label(ContractOutcome.UNVERIFIED, reason, "en")
            for reason in UnverifiedReason
        }
        fallback = contract_outcome_label(ContractOutcome.UNVERIFIED, None, "en")
        own_voice = {reason for reason, words in said.items() if words != fallback}
        assert own_voice == {UnverifiedReason.QUOTA, UnverifiedReason.CHANGED}
        assert said[UnverifiedReason.QUOTA] != said[UnverifiedReason.CHANGED]

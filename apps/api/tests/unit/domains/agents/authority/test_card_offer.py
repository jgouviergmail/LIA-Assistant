"""The card offers « Confirm and stop asking » where a grant could answer, and its click grants.

ADR-418: the button exists only for a draft shown alone whose act is dispensable, its offer
lists exactly what the grants' reader reads, a restored card keeps both, and only the click
carries the grant — granted for the draft the card showed, after the answer is in.
"""

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from src.core.config import settings
from src.core.field_names import FIELD_STANDING_GRANT, FIELD_STANDING_OFFER
from src.domains.agents.effects.draft_approval import (
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    MESSAGE_WAIVER_KIND,
    STANDING_AUTHORIZATION_KIND,
)
from src.domains.agents.nodes import draft_preapproval
from src.domains.agents.orchestration.step_results import PendingDraftInfo
from src.domains.agents.services.draft_executor import _approval_of
from src.domains.agents.services.hitl.action_requests import (
    CONFIRM_ALWAYS_ACTION,
    draft_card_controls,
    with_available_actions,
)
from src.domains.agents.services.orchestration.structured_decision import (
    structured_resume_payload,
)

pytestmark = pytest.mark.unit

MAIL = {"to": "Alice <alice@example.com>", "subject": "Hello", "body": "Hi"}
OFFER = {"act": "mail", "targets": [{"kind": "address", "key": "alice@example.com"}]}


def _actions(controls: tuple[list[dict[str, Any]], dict[str, Any] | None]) -> list[str]:
    return [button["action"] for button in controls[0]]


class TestTheButtonExistsWhereAGrantCouldAnswer:
    def test_a_draft_shown_alone_offers_it_with_what_it_would_grant(self) -> None:
        controls = draft_card_controls("email", MAIL, alone=True)

        assert _actions(controls) == ["confirm", CONFIRM_ALWAYS_ACTION, "edit", "cancel"]
        assert controls[1] == OFFER

    def test_a_lot_confirmed_whole_offers_nothing(self) -> None:
        controls = draft_card_controls("email", MAIL, alone=False)

        assert CONFIRM_ALWAYS_ACTION not in _actions(controls)
        assert controls[1] is None

    @pytest.mark.parametrize(
        ("draft_type", "content"),
        [("email_delete", {"subject": "x"}), ("email", {"to": "Alice"}), ("tool_call", {})],
    )
    def test_a_draft_that_always_asks_offers_nothing(
        self, draft_type: str, content: dict[str, Any]
    ) -> None:
        controls = draft_card_controls(draft_type, content, alone=True)

        assert CONFIRM_ALWAYS_ACTION not in _actions(controls)
        assert controls[1] is None

    def test_switched_off_by_the_operator_it_offers_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "act_authorizations_enabled", False)

        controls = draft_card_controls("email", MAIL, alone=True)

        assert CONFIRM_ALWAYS_ACTION not in _actions(controls)
        assert controls[1] is None


class TestARestoredCardKeepsItsOffer:
    def test_the_published_offer_is_projected_back(self) -> None:
        stored = {"type": "draft_critique", "draft_type": "email", "draft_content": MAIL}
        published = {"available_actions": [{"action": "confirm"}], FIELD_STANDING_OFFER: OFFER}

        [restored] = with_available_actions([stored], [published])

        assert restored[FIELD_STANDING_OFFER] == OFFER
        assert restored["available_actions"] == [{"action": "confirm"}]

    def test_a_record_without_buttons_is_read_again_by_the_same_contract(self) -> None:
        stored = {"type": "draft_critique", "draft_type": "email", "draft_content": MAIL}

        [restored] = with_available_actions([stored])

        assert CONFIRM_ALWAYS_ACTION in [b["action"] for b in restored["available_actions"]]
        assert restored[FIELD_STANDING_OFFER] == OFFER

    def test_a_restored_lot_offers_nothing(self) -> None:
        stored = {
            "type": "draft_critique",
            "draft_type": "email",
            "draft_content": MAIL,
            "batch_total": 2,
        }

        [restored] = with_available_actions([stored])

        assert FIELD_STANDING_OFFER not in restored
        assert CONFIRM_ALWAYS_ACTION not in [b["action"] for b in restored["available_actions"]]


class TestOnlyTheClickCarriesTheGrant:
    def test_the_click_is_a_confirmation_that_grants(self) -> None:
        payload = structured_resume_payload("draft_critique", CONFIRM_ALWAYS_ACTION, "draft-1")

        assert payload == {"action": "confirm", FIELD_STANDING_GRANT: True, "draft_id": "draft-1"}

    def test_a_plain_confirmation_grants_nothing(self) -> None:
        payload = structured_resume_payload("draft_critique", "confirm", "draft-1")

        assert payload is not None and FIELD_STANDING_GRANT not in payload


def _pending() -> PendingDraftInfo:
    return PendingDraftInfo(
        draft_id="draft-1",
        draft_type="email",
        draft_content=dict(MAIL),
        draft_summary="",
        registry_ids=[],
    )


@pytest.mark.asyncio
class TestTheAnswerGrantsWhatTheCardShowed:
    async def test_the_click_grants_the_card_s_draft(self) -> None:
        account = uuid4()
        decision = {"action": "confirm", FIELD_STANDING_GRANT: True}
        grant = AsyncMock()
        with (
            patch.object(draft_preapproval, "acting_account", return_value=account),
            patch.object(draft_preapproval, "grant_from_card", grant),
        ):
            assert await draft_preapproval._granted_with(_pending(), decision) == decision

        grant.assert_awaited_once_with(account, "email", MAIL)

    @pytest.mark.parametrize(
        "decision",
        [
            {"action": "confirm"},
            {"action": "cancel", FIELD_STANDING_GRANT: True},
            {"action": "confirm", FIELD_STANDING_GRANT: "yes"},
            "confirm",
        ],
    )
    async def test_anything_but_the_click_grants_nothing(self, decision: Any) -> None:
        grant = AsyncMock()
        with (
            patch.object(draft_preapproval, "acting_account", return_value=uuid4()),
            patch.object(draft_preapproval, "grant_from_card", grant),
        ):
            assert await draft_preapproval._granted_with(_pending(), decision) == decision

        grant.assert_not_awaited()

    async def test_an_unknown_account_grants_nothing(self) -> None:
        grant = AsyncMock()
        decision = {"action": "confirm", FIELD_STANDING_GRANT: True}
        with (
            patch.object(draft_preapproval, "acting_account", return_value=None),
            patch.object(draft_preapproval, "grant_from_card", grant),
        ):
            assert await draft_preapproval._granted_with(_pending(), decision) == decision

        grant.assert_not_awaited()

    async def test_a_grant_that_fails_still_confirms(self) -> None:
        decision = {"action": "confirm", FIELD_STANDING_GRANT: True}
        failing = AsyncMock(side_effect=OperationalError("insert", {}, Exception("down")))
        with (
            patch.object(draft_preapproval, "acting_account", return_value=uuid4()),
            patch.object(draft_preapproval, "grant_from_card", failing),
        ):
            assert await draft_preapproval._granted_with(_pending(), decision) == decision


class TestTheRegisterSaysWhoApproved:
    @pytest.mark.parametrize(
        "kind",
        [STANDING_AUTHORIZATION_KIND, MESSAGE_WAIVER_KIND, EXTERNAL_KEY_AUTHORIZATION_KIND],
    )
    def test_an_act_answered_without_its_card_is_filed_under_what_did_bound_to_its_draft(
        self, kind: str
    ) -> None:
        decided = {"approval_kind": kind, "approval_ref": "mail"}

        assert _approval_of(decided, "draft-1") == {
            "approval_kind": kind,
            "approval_ref": "draft-1",
        }

    @pytest.mark.parametrize(
        "decided", [{}, {"approval_kind": "tool_confirmation", "approval_ref": "forged"}]
    )
    def test_any_other_decision_is_the_card_s(self, decided: dict[str, str]) -> None:
        assert _approval_of(decided, "draft-1") == {
            "approval_kind": "draft_critique",
            "approval_ref": "draft-1",
        }

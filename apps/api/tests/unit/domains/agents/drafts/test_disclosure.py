"""How what leaves a lived-in account says a model holds it, per draft type (spec 2026-12-22).

An account lived in by a model writes to people through the same drafts as anybody. Each
draft type declares how it says so, or why nothing needs saying; an application draft is
decided by its operation. A type nobody declared, or an operation that names somebody and
declares nothing, would let a model pass for a person: the boot refuses both.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, EmailStr

from src.domains.agents.application.operation_spec import (
    ApplicationOperationSpec,
    OperationKind,
    OperationRegistry,
)
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.drafts import disclosure_check
from src.domains.agents.drafts.disclosure import (
    DRAFT_DISCLOSURES,
    OPERATION_DISCLOSURES,
    WORDS_FIELDS,
    Disclosure,
    disclosure_for,
)
from src.domains.agents.drafts.disclosure_check import (
    assert_disclosure_complete,
    undeclared_outward_operations,
)
from src.domains.agents.drafts.models import DraftType
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


class _Answer(BaseModel):
    """What the operations made up here answer."""


class _Recipients(BaseModel):
    people: list[EmailStr]


class _Mail(BaseModel):
    """An address, two models down, under a name that says nothing."""

    envelope: _Recipients | None = None


class _Shared(BaseModel):
    peer_id: UUID


class _Given(BaseModel):
    """A peer account, reached through a tuple."""

    shares: tuple[_Shared, ...]


class _Held(BaseModel):
    assignee_user_id: UUID | None = None


class _ToSomebody(BaseModel):
    recipient: str


class _Own(BaseModel):
    """An operation of the account's own space: its own mail address is nobody else's."""

    account_email: str
    note: str


def _registry(*models: type[BaseModel], kind: OperationKind = OperationKind.ACTION) -> Any:
    registry = OperationRegistry()
    for index, model in enumerate(models):
        registry.register(
            ApplicationOperationSpec(
                operation_id=f"made_up.{index}",
                tool_name=f"made_up_{index}_tool",
                sections=("anywhere",),
                input_model=model,
                output_model=_Answer,
                kind=kind,
            )
        )
    return registry


class TestEveryDraftTypeIsDeclared:
    def test_with_a_reason(self) -> None:
        assert set(DRAFT_DISCLOSURES) == set(DraftType)
        assert all(reason.strip() for _how, reason in DRAFT_DISCLOSURES.values())

    @pytest.mark.parametrize(
        "kind",
        [
            DraftType.EMAIL,
            DraftType.EMAIL_REPLY,
            DraftType.EMAIL_FORWARD,
            DraftType.MAILBOX_DRAFT_SEND,
            DraftType.SMS,
            DraftType.VACATION_RESPONDER,
            DraftType.PEER_MESSAGE,
            DraftType.EVENT_ANSWER,
            DraftType.FILE_SHARE,
        ],
    )
    def test_what_reaches_people_carries_the_sentence(self, kind: DraftType) -> None:
        assert disclosure_for(kind.value, {}) is Disclosure.SENTENCE

    @pytest.mark.parametrize("kind", [DraftType.EVENT, DraftType.EVENT_UPDATE])
    def test_an_event_says_it_to_the_guests_it_has(self, kind: DraftType) -> None:
        assert disclosure_for(kind.value, {"attendees": ["a@example.com"]}) is Disclosure.SENTENCE
        assert disclosure_for(kind.value, {"attendees": []}) is Disclosure.OWN_SPACE
        assert disclosure_for(kind.value, {}) is Disclosure.OWN_SPACE

    def test_an_update_says_it_to_the_guests_the_event_already_has(self) -> None:
        content = {"attendees": None, "current_event": {"attendees": [{"email": "a@example.com"}]}}

        assert disclosure_for(DraftType.EVENT_UPDATE.value, content) is Disclosure.SENTENCE

    @pytest.mark.parametrize(
        "kind",
        [
            DraftType.TOOL_CALL,
            DraftType.BROWSER_COMMITMENT,
            DraftType.SANDBOX_EGRESS,
            DraftType.PHONE_CALL,
        ],
    )
    def test_what_no_code_can_sign_says_so(self, kind: DraftType) -> None:
        assert disclosure_for(kind.value, {}) is Disclosure.CHARTER_ONLY


class TestAnApplicationDraftIsDecidedByItsOperation:
    def test_a_file_sent_by_mail_carries_the_sentence(self) -> None:
        content = {"operation_id": "email_share.send"}

        assert disclosure_for("application_action", content) is Disclosure.SENTENCE

    def test_an_operation_that_addresses_nobody_stays_in_the_account(self) -> None:
        assert OPERATION_DISCLOSURES.get("reminder.create") is None
        content = {"operation_id": "reminder.create"}

        assert disclosure_for("application_action", content) is Disclosure.OWN_SPACE

    def test_every_declared_operation_exists(self) -> None:
        known = {spec.operation_id for spec in APPLICATION_OPERATIONS.all()}

        assert set(OPERATION_DISCLOSURES) <= known

    def test_by_operation_is_never_an_answer(self) -> None:
        """It says WHERE the answer is; no draft is ever answered with it."""
        assert Disclosure.BY_OPERATION not in OPERATION_DISCLOSURES.values()
        for kind in DraftType:
            assert disclosure_for(kind.value, {}) is not Disclosure.BY_OPERATION


class TestAnOperationNamingSomebodyMustBeDeclared:
    def test_every_operation_of_the_application_is(self) -> None:
        assert undeclared_outward_operations() == []

    @pytest.mark.parametrize("model", [_Mail, _Given, _Held, _ToSomebody])
    def test_one_that_is_not_is_found(self, model: type[BaseModel]) -> None:
        """The guard, proved on operations that must fail it."""
        assert undeclared_outward_operations(_registry(model)) == ["made_up.0"]

    def test_the_accounts_own_address_names_nobody(self) -> None:
        assert undeclared_outward_operations(_registry(_Own)) == []

    def test_a_reading_sends_nothing(self) -> None:
        registry = _registry(_Mail, _Given, kind=OperationKind.READ)

        assert undeclared_outward_operations(registry) == []


class TestTheBootRefuses:
    def test_the_real_declaration_stands(self) -> None:
        assert_disclosure_complete()

    def test_an_undeclared_draft_type(self, monkeypatch: pytest.MonkeyPatch) -> None:
        declared = {kind: how for kind, how in DRAFT_DISCLOSURES.items() if kind != DraftType.SMS}
        monkeypatch.setattr(disclosure_check, "DRAFT_DISCLOSURES", declared)

        with pytest.raises(StartupCompletenessError, match="sms"):
            assert_disclosure_complete()

    def test_a_draft_that_carries_the_sentence_and_holds_no_words(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Declared to say it, and saying it nowhere: a model would pass for a person."""
        fields = {kind: field for kind, field in WORDS_FIELDS.items() if kind != DraftType.SMS}
        monkeypatch.setattr(disclosure_check, "WORDS_FIELDS", fields)

        with pytest.raises(StartupCompletenessError, match="sms carries the sentence"):
            assert_disclosure_complete()

    def test_an_operation_that_names_somebody_and_declares_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declared = {
            operation: how
            for operation, how in OPERATION_DISCLOSURES.items()
            if operation != "email_share.send"
        }
        monkeypatch.setattr(disclosure_check, "OPERATION_DISCLOSURES", declared)

        with pytest.raises(StartupCompletenessError, match="email_share.send"):
            assert_disclosure_complete()

    def test_a_declaration_for_no_operation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        declared = {**OPERATION_DISCLOSURES, "gone.away": Disclosure.NO_WORDS}
        monkeypatch.setattr(disclosure_check, "OPERATION_DISCLOSURES", declared)

        with pytest.raises(StartupCompletenessError, match="gone.away"):
            assert_disclosure_complete()

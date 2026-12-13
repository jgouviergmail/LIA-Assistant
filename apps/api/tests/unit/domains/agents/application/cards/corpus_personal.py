"""The personal data drafts no test builds, through the production schemas (ADR-410).

An erasure of a week of SMS, an SMS token revoked twice and a new phone number —
each changed on its own model, its sides written as the preparation writes them,
sealed by the factory.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

from pydantic import JsonValue, TypeAdapter

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.phone_number_schemas import (
    PhoneNumberCommandValues,
    PhoneNumberPatch,
)
from src.domains.agents.application.phone_spec import PHONE_OPERATIONS
from src.domains.agents.application.sms_action_schemas import SmsErasePatch, SmsTokenRevokePatch
from src.domains.agents.application.sms_action_spec import (
    SMS_ERASE_OPERATION,
    SMS_TOKEN_REVOKE_OPERATION,
)
from src.infrastructure.phone_number_preferences import PhoneNumberSnapshot, PhoneNumberValues
from tests.unit.domains.agents.application.cards.drafts import prepared, recorded, with_values

__all__ = ["new_phone_number", "sms_of_a_week", "sms_token_revoked_twice", "unreadable_number"]

#: A draft side as production writes it: JSON through and through.
_JSON: Final = TypeAdapter(JsonValue)
#: The week an erasure covers.
WEEK = (datetime(2026, 11, 30, 8, tzinfo=UTC), datetime(2026, 12, 6, 20, tzinfo=UTC))


def sms_of_a_week(count: int) -> dict[str, object]:
    """An erasure of the SMS received over one week."""
    selected = SmsErasePatch.model_validate(recorded("sms_messages.delete")["intent"])
    selection = selected.sms_messages_to_delete
    request = selection.request.model_copy(
        update={"all_messages": False, "from_ts": WEEK[0], "to_ts": WEEK[1]}
    )
    week = selection.model_copy(update={"request": request, "count": count})
    return prepared(
        build_action_content(
            uuid4(),
            SMS_ERASE_OPERATION,
            SmsErasePatch(sms_messages_to_delete=week),
            {"sms_messages_to_delete": _JSON.validate_python(week.public_scope())},
            {"sms_messages_to_delete": None},
        )
    )


def sms_token_revoked_twice() -> dict[str, object]:
    """A revocation of an SMS token already revoked."""
    selected = SmsTokenRevokePatch.model_validate(recorded("sms_token.revoke")["intent"])
    selection = selected.ingestion_token_to_revoke
    revoked = selection.model_copy(
        update={"token": selection.token.model_copy(update={"revoked_at": WEEK[1]})}
    )
    public = revoked.public_scope()
    return prepared(
        build_action_content(
            uuid4(),
            SMS_TOKEN_REVOKE_OPERATION,
            SmsTokenRevokePatch(ingestion_token_to_revoke=revoked),
            {"ingestion_token_to_revoke": public},
            {"ingestion_token_to_revoke": {**public, "revoked": True}},
        )
    )


def new_phone_number(number: str) -> dict[str, object]:
    """The verified number replaced by another, as the command and its outcome state it."""
    kept = recorded("phone_number.update", {"after.phone_number.number": "+33612345678"})
    return with_values(kept, "phone_number", {"number": number}, sides=("intent", "after"))


def unreadable_number(number: str | None) -> dict[str, object]:
    """A stored number nobody can read, cleared (``None``) or replaced by another."""
    expected = PhoneNumberSnapshot(
        values=PhoneNumberValues(
            phone_number=None, number_status="unreadable", verified=False, verified_at=None
        ),
        stored_digest="a" * 64,
    )
    before = PhoneNumberCommandValues(expected=expected, number=None)
    after = PhoneNumberCommandValues(expected=expected, number=number)
    operation = next(
        spec for spec in PHONE_OPERATIONS if spec.operation_id == "phone_number.update"
    )
    return prepared(
        build_action_content(
            uuid4(),
            operation,
            PhoneNumberPatch(phone_number=after),
            {"phone_number": before.model_dump(mode="json")},
            {"phone_number": after.model_dump(mode="json")},
        )
    )

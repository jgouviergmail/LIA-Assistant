"""Creation grants cannot cross accounts, resources, time or command targets."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.core.constants import TRAINING_GRANT_SECONDS, TRAINING_RECEIPT_SECONDS
from src.core.exceptions import BaseAPIException
from src.domains.training.grants import fingerprint, issue_grant, verify_grant

pytestmark = pytest.mark.unit


def test_grant_is_bound_to_its_account_resource_and_original_deadline() -> None:
    owner = uuid4()
    now = datetime(2026, 11, 17, tzinfo=UTC)
    grant = issue_grant(owner, now)
    verify_grant(grant.grant, owner, grant.resource_id, now)
    for account, resource, instant in (
        (uuid4(), grant.resource_id, now),
        (owner, uuid4(), now),
        (owner, grant.resource_id, now - timedelta(seconds=1)),
        (owner, grant.resource_id, grant.expires_at),
    ):
        with pytest.raises(BaseAPIException):
            verify_grant(grant.grant, account, resource, instant)
    assert TRAINING_RECEIPT_SECONDS > TRAINING_GRANT_SECONDS


def test_invalid_signature_cannot_mint_a_resource() -> None:
    owner = uuid4()
    now = datetime(2026, 11, 17, tzinfo=UTC)
    grant = issue_grant(owner, now)
    for token in ("invalid", grant.grant + "x", grant.grant.split(".")[0] + ".e30."):
        with pytest.raises(BaseAPIException) as error:
            verify_grant(token, owner, grant.resource_id, now)
        assert error.value.status_code == 400


def test_same_words_on_another_target_or_operation_are_not_the_same_command() -> None:
    target = uuid4()
    original = fingerprint("edit", target, "private words")
    assert original == fingerprint("edit", target, "private words")
    assert original != fingerprint("delete", target, "private words")
    assert original != fingerprint("edit", uuid4(), "private words")

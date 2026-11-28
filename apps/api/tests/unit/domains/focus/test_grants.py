"""Untrusted creation tokens are refusals, and content digests cannot authorize acts."""

import base64
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.focus.grants import fingerprint, issue_grant, verify_grant

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("signature", ["é", "授权", "🧪"])
def test_non_ascii_signature_is_a_declared_refusal(signature: str) -> None:
    owner, resource = uuid4(), uuid4()

    with pytest.raises(BaseAPIException) as error:
        verify_grant(f"e30=.{signature}", owner, resource, datetime.now(UTC))

    assert error.value.status_code == 400


def test_a_content_fingerprint_cannot_sign_a_creation_grant() -> None:
    owner = uuid4()
    now = datetime.now(UTC)
    grant = issue_grant(owner, now)
    body = grant.grant.rsplit(".", 1)[0]
    assert base64.urlsafe_b64decode(body)

    with pytest.raises(BaseAPIException) as error:
        verify_grant(f"{body}.{fingerprint(body)}", owner, grant.resource_id, now)

    assert error.value.status_code == 400
    assert verify_grant(grant.grant, owner, grant.resource_id, now).owner == owner


def test_native_grant_keeps_its_account_resource_kind_and_deadline() -> None:
    owner = uuid4()
    now = datetime.now(UTC)
    grant = issue_grant(owner, now, "rhythm")
    verified = verify_grant(grant.grant, owner, grant.resource_id, now, "rhythm")
    assert verified.expires == grant.expires_at
    for account, resource, instant, kind in (
        (uuid4(), grant.resource_id, now, "rhythm"),
        (owner, uuid4(), now, "rhythm"),
        (owner, grant.resource_id, now, "interval"),
        (owner, grant.resource_id, now - timedelta(seconds=1), "rhythm"),
        (owner, grant.resource_id, grant.expires_at, "rhythm"),
    ):
        with pytest.raises(BaseAPIException):
            verify_grant(grant.grant, account, resource, instant, kind)


def test_tampering_with_a_native_grant_cannot_extend_its_deadline() -> None:
    owner = uuid4()
    now = datetime.now(UTC)
    grant = issue_grant(owner, now)
    body, signature = grant.grant.rsplit(".", 1)
    payload = base64.urlsafe_b64decode(body).decode()
    changed = payload.replace(
        grant.expires_at.isoformat().replace("+00:00", "Z"), "2099-01-01T00:00:00Z"
    )
    assert changed != payload
    forged = base64.urlsafe_b64encode(changed.encode()).decode()

    with pytest.raises(BaseAPIException) as error:
        verify_grant(f"{forged}.{signature}", owner, grant.resource_id, now)

    assert error.value.status_code == 400

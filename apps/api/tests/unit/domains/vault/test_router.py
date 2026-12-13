"""The vault's routes are private inputs: a refused request is answered without what was typed.

ADR-419: no route returns a password — FastAPI's default 422 would quote the refused value
back, so the routes run as ``PrivateApplicationInputRoute``; no answer of theirs is cached.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.constants import VAULT_PASSWORD_MAX_LENGTH
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.vault.router import rate_limit_vault_write, router
from src.domains.vault.schemas import VaultLoginResponse

pytestmark = pytest.mark.unit

USER_ID = uuid.uuid4()
SECRET = "correct-horse-"


async def _no_session() -> AsyncIterator[None]:
    yield None


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_active_session] = lambda: SimpleNamespace(id=USER_ID)
    app.dependency_overrides[get_db] = _no_session
    app.dependency_overrides[rate_limit_vault_write] = lambda: None
    return TestClient(app)


def test_a_refused_password_is_never_quoted_back(client: TestClient) -> None:
    too_long = SECRET * (VAULT_PASSWORD_MAX_LENGTH // len(SECRET) + 1)

    answer = client.post(
        "/vault/logins", json={"site": "example.org", "username": "p", "password": too_long}
    )

    assert answer.status_code == 422
    assert answer.json() == {"detail": {"error_code": "INVALID_INPUT"}}
    assert SECRET not in answer.text
    assert answer.headers["cache-control"] == "no-store"


def test_a_kept_login_answers_without_its_password_and_uncached(client: TestClient) -> None:
    now = datetime.now(UTC)
    kept = VaultLoginResponse(
        id=uuid.uuid4(),
        site="example.org",
        username="p",
        readable=True,
        created_at=now,
        updated_at=now,
    )
    with patch("src.domains.vault.router.VaultService") as service:
        service.return_value.keep = AsyncMock(return_value=kept)

        answer = client.post(
            "/vault/logins",
            json={"site": "example.org", "username": "p", "password": SECRET},
        )

    assert answer.status_code == 201
    assert SECRET not in answer.text
    assert answer.headers["cache-control"] == "no-store"
    service.return_value.keep.assert_awaited_once()

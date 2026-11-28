"""Every SMS sending route, through the real application, refuses a request with no session.

Spec 2026-11-18, § 5.4: the settings fold, the send, the retry and the suggestions are the
person's own; nothing is read or handed over for a caller the session door does not know.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration

_KEY = str(uuid4())
_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/api/v1/sms/sending", None),
    ("POST", "/api/v1/sms/sending/activate", None),
    ("POST", "/api/v1/sms/sending/deactivate", None),
    ("GET", "/api/v1/sms/sending/code", None),
    ("POST", "/api/v1/sms/sending/code/regenerate", None),
    ("POST", "/api/v1/sms/sending/destination/confirm", None),
    ("POST", "/api/v1/sms/sending/test", {"recipient": "+33612345678", "idempotency_key": _KEY}),
    (
        "POST",
        "/api/v1/sms/send",
        {"recipients": ["+33612345678"], "body": "Coucou", "idempotency_key": _KEY},
    ),
    ("POST", f"/api/v1/sms/{uuid4()}/retry", None),
    ("GET", "/api/v1/sms/recipients?q=alice", None),
]


@pytest.mark.parametrize(
    ("method", "path", "body"), _ROUTES, ids=[f"{method} {path}" for method, path, _ in _ROUTES]
)
async def test_no_session_reads_or_sends_nothing(
    async_client: AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = await async_client.request(method, path, json=body)

    assert response.status_code == 401, response.text

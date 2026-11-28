"""Authorization reuses the original flow while exposing fresh owner guards."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.exceptions import AuthorizationError, BaseAPIException, ValidationError
from src.domains.user_mcp.authorization import initiate_personal_mcp_authorization
from src.domains.user_mcp.authorization_errors import (
    STATUSES,
    UNEXPECTED_CODE,
    UNEXPECTED_STATUS,
    refuse_authorization,
)
from src.domains.user_mcp.oauth_binding import authorization_binding
from src.infrastructure.mcp.oauth_failure import MCPOAuthFailure, MCPOAuthFlowError


@pytest.mark.parametrize("refuse_at", [None, "flow", "write"])
async def test_authorization_checks_before_network_and_metadata_write(refuse_at):
    db = AsyncMock()
    owner, server_id = uuid4(), uuid4()
    server = SimpleNamespace(
        id=server_id,
        user_id=owner,
        auth_type="oauth2",
        url="https://example.org/mcp",
        oauth_metadata={"requested_scopes": "read"},
    )
    service = MagicMock()
    service.get_with_ownership_check = AsyncMock(return_value=server)
    service.get_decrypted_credentials.return_value = {
        "client_id": "client",
        "client_secret": "private",
        "issuer": "https://issuer.example.org",
    }
    service.cache_oauth_metadata = AsyncMock()
    handler = AsyncMock()
    handler.initiate_flow.return_value = (
        "https://issuer.example.org/authorize?state=private",
        {"issuer": "https://issuer.example.org"},
    )
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=handler)
    context.__aexit__ = AsyncMock(return_value=False)
    before_flow = AsyncMock(side_effect=AuthorizationError() if refuse_at == "flow" else None)
    before_write = AsyncMock(side_effect=AuthorizationError() if refuse_at == "write" else None)
    with (
        patch("src.domains.user_mcp.authorization.UserMCPServerService", return_value=service),
        patch("src.domains.user_mcp.authorization.MCPOAuthFlowHandler", return_value=context),
    ):
        if refuse_at:
            with pytest.raises(AuthorizationError):
                await initiate_personal_mcp_authorization(
                    db, owner, server_id, before_flow=before_flow, before_write=before_write
                )
        else:
            result = await initiate_personal_mcp_authorization(
                db, owner, server_id, before_flow=before_flow, before_write=before_write
            )
            assert result.authorization_url.startswith("https://issuer.example.org/")
            handler.initiate_flow.assert_awaited_once_with(
                server_id=server_id,
                user_id=owner,
                mcp_url=server.url,
                cached_metadata=server.oauth_metadata,
                client_id="client",
                client_secret="private",
                requested_scopes="read",
                stored_issuer="https://issuer.example.org",
                # What the consent is asked for: this row, with the client it stores.
                binding=authorization_binding(server, "client"),
            )
    assert handler.initiate_flow.await_count == int(refuse_at != "flow")
    assert service.cache_oauth_metadata.await_count == int(refuse_at is None)
    assert db.commit.await_count == int(refuse_at is None)


async def test_malformed_stored_client_refuses_without_exposing_its_secret():
    service = MagicMock()
    service.get_with_ownership_check = AsyncMock(
        return_value=SimpleNamespace(
            auth_type="oauth2", oauth_metadata=None, url="https://example.org/mcp"
        )
    )
    service.get_decrypted_credentials.return_value = {
        "client_id": ["invalid"],
        "client_secret": "private-client-secret",
    }
    with (
        patch("src.domains.user_mcp.authorization.UserMCPServerService", return_value=service),
        patch("src.domains.user_mcp.authorization.MCPOAuthFlowHandler") as handler,
    ):
        with pytest.raises(ValidationError) as failure:
            await initiate_personal_mcp_authorization(AsyncMock(), uuid4(), uuid4())
    assert "private" not in str(failure.value)
    handler.assert_not_called()


async def _refused_authorization(
    raised: Exception,
) -> tuple[BaseAPIException, MagicMock, MagicMock]:
    """Start an authorization whose flow raises; return the refusal, the logger, the service."""
    service = MagicMock()
    service.get_with_ownership_check = AsyncMock(
        return_value=SimpleNamespace(
            auth_type="oauth2", oauth_metadata=None, url="https://example.org/mcp"
        )
    )
    service.get_decrypted_credentials.return_value = {}
    service.cache_oauth_metadata = AsyncMock()
    handler = AsyncMock()
    handler.initiate_flow.side_effect = raised
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=handler)
    context.__aexit__ = AsyncMock(return_value=False)
    db = AsyncMock()
    with (
        patch("src.domains.user_mcp.authorization.UserMCPServerService", return_value=service),
        patch("src.domains.user_mcp.authorization.MCPOAuthFlowHandler", return_value=context),
        patch("src.domains.user_mcp.authorization.logger") as logger,
    ):
        with pytest.raises(BaseAPIException) as failure:
            await initiate_personal_mcp_authorization(db, uuid4(), uuid4())
    db.commit.assert_not_awaited()
    return failure.value, logger, service


async def test_provider_error_is_sanitized_and_never_written_or_logged_as_text():
    refusal, logger, service = await _refused_authorization(RuntimeError("private-provider-secret"))

    assert "private" not in str(refusal.detail) + str(logger.error.call_args)
    assert refusal.detail == {"code": UNEXPECTED_CODE}
    service.cache_oauth_metadata.assert_not_awaited()


@pytest.mark.parametrize("failure", list(MCPOAuthFailure), ids=lambda member: member.value)
async def test_a_flow_that_cannot_start_answers_its_reason_by_code(failure: MCPOAuthFailure):
    """The screen states why in the person's language, and the log can tell the reasons apart."""
    refusal, logger, service = await _refused_authorization(
        MCPOAuthFlowError(failure, "text only the server log may carry: private-detail")
    )

    assert refusal.detail == {"code": f"mcp_oauth_{failure.value}"}
    assert refusal.status_code == STATUSES[failure]
    assert logger.error.call_args.kwargs["reason"] == failure.value
    assert "private-detail" not in str(refusal.detail) + str(logger.error.call_args)
    service.cache_oauth_metadata.assert_not_awaited()


def test_every_reason_has_an_answer_a_proxy_on_the_path_does_not_replace():
    """Measured 2026-11-18: a 502 this API answered reached the page as an unreadable 503.

    502 and 504 belong to the proxies between the API and the browser, which replace an
    origin answer carrying one; the person then reads a network error, never the reason.
    """
    assert STATUSES.keys() == set(MCPOAuthFailure)
    assert not {502, 504} & {*STATUSES.values(), UNEXPECTED_STATUS}


def test_a_refusal_leaves_on_the_wire_as_its_status_and_its_code():
    """What the browser parses: FastAPI renders the refusal as ``{"detail": {"code": …}}``."""
    app = FastAPI()

    @app.post("/authorize")
    async def authorize() -> None:
        refuse_authorization(MCPOAuthFailure.METADATA_UNAVAILABLE, server_id="server")

    @app.post("/unnamed")
    async def unnamed() -> None:
        refuse_authorization(None, server_id="server")

    client = TestClient(app, raise_server_exceptions=False)
    named, unexpected = client.post("/authorize"), client.post("/unnamed")

    assert named.status_code == 424
    assert named.json() == {"detail": {"code": "mcp_oauth_metadata_unavailable"}}
    assert unexpected.status_code == UNEXPECTED_STATUS
    assert unexpected.json() == {"detail": {"code": UNEXPECTED_CODE}}

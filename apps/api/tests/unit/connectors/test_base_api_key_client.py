"""
Unit tests for BaseAPIKeyClient.

Phase: PHASE 4.1 - Coverage Baseline & Tests Unitaires
Created: 2025-11-20
"""

import asyncio
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import httpx
import pytest

from src.core.config import settings
from src.core.constants import (
    API_KEY_CLIENT_RATE_LIMIT_ATTEMPTS,
    API_KEY_CLIENT_RETRY_AFTER_MAX_SECONDS,
)
from src.core.exceptions import (
    ConnectorAPIError,
    ExternalServiceError,
    MaxRetriesExceededError,
)
from src.domains.connectors.clients import base_api_key_client
from src.domains.connectors.clients.base_api_key_client import BaseAPIKeyClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.infrastructure.rate_limiting.client_shaping import CallWindow
from src.infrastructure.resilience.circuit_breaker import CircuitBreakerError, CircuitState


# Mock concrete implementation for testing
class MockAPIKeyClient(BaseAPIKeyClient):
    connector_type = ConnectorType.GOOGLE_GMAIL
    api_base_url = "https://api.example.com/v1"
    auth_header_name = "Authorization"
    auth_header_prefix = "Bearer"


@pytest.fixture(autouse=True)
def _fresh_circuit_breaker():
    """Isolate the global circuit-breaker registry between tests.

    The breaker for "apikey_google_gmail" is a process-global singleton;
    without a reset, record_failure() calls accumulate across tests and can
    open the circuit mid-file (order-dependent failures).
    """
    from src.infrastructure.resilience.circuit_breaker import CircuitBreakerRegistry

    CircuitBreakerRegistry.clear()
    yield
    CircuitBreakerRegistry.clear()


@pytest.fixture
def user_id():
    """Provide test user ID."""
    return uuid4()


@pytest.fixture
def valid_credentials():
    """Provide valid API key credentials."""
    return APIKeyCredentials(api_key="sk-test1234567890abcdefghijklmnopqrstuvwxyz")


@pytest.fixture
def client(user_id, valid_credentials):
    """Provide MockAPIKeyClient instance."""
    return MockAPIKeyClient(
        user_id=user_id,
        credentials=valid_credentials,
        rate_limit_per_second=10,
    )


class TestClientInitialization:
    def test_init_sets_attributes(self, user_id, valid_credentials):
        """Test client initialization sets attributes correctly."""
        client = MockAPIKeyClient(
            user_id=user_id,
            credentials=valid_credentials,
            rate_limit_per_second=20,
        )

        assert client.user_id == user_id
        assert client.credentials == valid_credentials
        assert client._rate_limit_per_second == 20
        assert client._rate_limit_interval == 1.0 / 20
        assert client._http_client is None

    def test_init_accepts_fractional_rate_limit(self, user_id, valid_credentials):
        """Test fractional per-second rates (free-tier APIs, e.g. 0.9 req/s)."""
        client = MockAPIKeyClient(
            user_id=user_id,
            credentials=valid_credentials,
            rate_limit_per_second=0.9,
        )

        assert client._rate_limit_per_second == 0.9
        assert client._rate_limit_interval == pytest.approx(1.0 / 0.9)


class TestHttpClient:
    @pytest.mark.asyncio
    async def test_get_client_creates_client(self, client):
        """Test _get_client creates HTTP client with connection pooling."""
        http_client = await client._get_client()

        assert http_client is not None
        assert isinstance(http_client, httpx.AsyncClient)
        assert client._http_client is http_client

    @pytest.mark.asyncio
    async def test_get_client_reuses_existing(self, client):
        """Test _get_client reuses existing HTTP client."""
        client1 = await client._get_client()
        client2 = await client._get_client()

        assert client1 is client2

    @pytest.mark.asyncio
    async def test_close_closes_client(self, client):
        """Test close() closes HTTP client."""
        await client._get_client()
        assert client._http_client is not None

        await client.close()
        assert client._http_client is None


class TestRateLimiting:
    """Calls are paced per SECOND, in the provider's own window when it stated one.

    Production, 2026-12-26: counted over sixty seconds, a 20-per-second setting admitted
    a whole burst, and a person's one-per-second Brave key drew a 429 from every
    parallel search of a turn.
    """

    @pytest.fixture
    def paced(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, CallWindow, float]]:
        calls: list[tuple[str, CallWindow, float]] = []

        async def fake_pace(key: str, window: CallWindow, *, budget_seconds: float) -> bool:
            calls.append((key, window, budget_seconds))
            return True

        async def nothing_learned(key: str) -> CallWindow | None:
            return None

        monkeypatch.setattr(base_api_key_client, "pace", fake_pace)
        monkeypatch.setattr(base_api_key_client, "learned_window", nothing_learned)
        monkeypatch.setattr(settings, "rate_limit_enabled", True)
        return calls

    @pytest.mark.asyncio
    async def test_the_setting_paces_per_second_never_per_minute(self, client, paced) -> None:
        await client._rate_limit()

        ((key, window, budget),) = paced
        assert key == f"apikey:user:{client.user_id}:{client.connector_type.value}"
        assert window == CallWindow(10, 1)
        assert budget == client._get_http_timeout()

    @pytest.mark.asyncio
    async def test_a_fractional_setting_paces_one_call_per_its_interval(
        self, user_id, valid_credentials, paced
    ) -> None:
        slow = MockAPIKeyClient(user_id, valid_credentials, rate_limit_per_second=0.5)

        await slow._rate_limit()

        assert paced[0][1] == CallWindow(1, 2)

    @pytest.mark.asyncio
    async def test_the_window_the_provider_stated_for_the_key_wins_when_tighter(
        self, client, paced, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def one_per_second(key: str) -> CallWindow | None:
            return CallWindow(1, 1)

        monkeypatch.setattr(base_api_key_client, "learned_window", one_per_second)

        await client._rate_limit()

        assert paced[0][1] == CallWindow(1, 1)

    @pytest.mark.asyncio
    async def test_a_looser_provider_window_never_loosens_the_setting(
        self, client, paced, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def generous(key: str) -> CallWindow | None:
            return CallWindow(100, 1)

        monkeypatch.setattr(base_api_key_client, "learned_window", generous)

        await client._rate_limit()

        assert paced[0][1] == CallWindow(10, 1)

    @pytest.mark.asyncio
    async def test_redis_unavailable_paces_on_the_local_interval(
        self, client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def unavailable(key: str) -> CallWindow | None:
            raise ConnectionError("redis down")

        local = AsyncMock()
        monkeypatch.setattr(base_api_key_client, "learned_window", unavailable)
        monkeypatch.setattr(settings, "rate_limit_enabled", True)
        monkeypatch.setattr(client, "_local_rate_limit", local)

        await client._rate_limit()

        local.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_the_window_a_provider_states_is_remembered_once_per_client(
        self, client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        remembered: list[tuple[str, CallWindow]] = []

        async def fake_remember(key: str, window: CallWindow) -> None:
            remembered.append((key, window))

        monkeypatch.setattr(base_api_key_client, "remember_window", fake_remember)
        stated = httpx.Response(
            200, headers={"X-RateLimit-Policy": "1;w=1, 15000;w=2592000"}, json={}
        )

        await client._send_through_rate_limits(AsyncMock(return_value=stated))
        await client._send_through_rate_limits(AsyncMock(return_value=stated))

        assert remembered == [(client._get_rate_limit_key(), CallWindow(1, 1))]

    @pytest.mark.asyncio
    async def test_a_429_retry_is_said_at_info_only_the_hand_back_is_a_warning(
        self, client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import structlog

        refused = httpx.Response(429, headers={"Retry-After": "1"}, json={})
        answered = httpx.Response(200, json={})
        monkeypatch.setattr(base_api_key_client.asyncio, "sleep", AsyncMock())
        monkeypatch.setattr(client, "_breaker_success", AsyncMock())

        with structlog.testing.capture_logs() as captured:
            await client._send_through_rate_limits(AsyncMock(side_effect=[refused, answered]))

        retries = [e for e in captured if e["event"] == "api_rate_limited_retrying"]
        assert [e["log_level"] for e in retries] == ["info"]


class TestAuthHeaders:
    def test_build_auth_headers_with_prefix(self, client):
        """Test building auth headers with prefix."""
        headers = client._build_auth_headers()

        assert headers["Authorization"] == f"Bearer {client.credentials.api_key}"

    def test_build_auth_headers_without_prefix(self, client):
        """Test building auth headers without prefix."""
        client.auth_header_prefix = ""

        headers = client._build_auth_headers()

        assert headers["Authorization"] == client.credentials.api_key

    def test_build_auth_headers_query_method_returns_empty(self, client):
        """Test building auth headers returns empty when using query method."""
        client.auth_method = "query"

        headers = client._build_auth_headers()

        assert headers == {}


class TestAuthParams:
    def test_build_auth_params_query_method(self, client):
        """Test building auth params for query method."""
        client.auth_method = "query"

        params = client._build_auth_params()

        assert params[client.auth_query_param] == client.credentials.api_key

    def test_build_auth_params_header_method_returns_empty(self, client):
        """Test building auth params returns empty for header method."""
        client.auth_method = "header"

        params = client._build_auth_params()

        assert params == {}


class TestMaskAPIKey:
    def test_mask_api_key_standard(self, client):
        """Test masking standard length API key."""
        key = "sk-test1234567890abcdefghijklmnopqrstuvwxyz"
        masked = client._mask_api_key(key)

        assert masked == "sk-t...wxyz"
        assert len(masked) < len(key)

    def test_mask_api_key_short(self, client):
        """Test masking short API key."""
        key = "short"
        masked = client._mask_api_key(key)

        assert masked == "***"

    def test_mask_api_key_preserves_prefix_suffix(self, client):
        """Test masking preserves first 4 and last 4 characters."""
        key = "sk-abcdefghijklmnopqrstuvwxyz"
        masked = client._mask_api_key(key)

        assert masked.startswith(key[:4])
        assert masked.endswith(key[-4:])


class TestValidateAPIKey:
    @pytest.mark.asyncio
    async def test_validate_api_key_valid(self, client):
        """Test API key validation succeeds for valid key."""
        result = await client.validate_api_key()

        assert result is True

    @pytest.mark.asyncio
    async def test_validate_api_key_empty(self, client):
        """Test API key validation fails for empty key."""
        client.credentials.api_key = ""

        result = await client.validate_api_key()

        assert result is False

    @pytest.mark.asyncio
    async def test_validate_api_key_too_short(self, client):
        """Test API key validation fails for short key."""
        client.credentials.api_key = "short"

        result = await client.validate_api_key()

        assert result is False


class TestMakeRequest:
    @pytest.mark.asyncio
    async def test_make_request_get_success(self, client):
        """Test successful GET request with header auth."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = '{"result": "success"}'
        mock_response.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("GET", "/test", params={"query": "test"})

        assert result == {"result": "success"}
        mock_http_client.get.assert_called_once()

    @pytest.mark.asyncio
    async def test_make_request_post_success(self, client):
        """Test successful POST request."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = '{"created": true}'
        mock_response.json.return_value = {"created": True}

        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("POST", "/test", json_data={"data": "value"})

        assert result == {"created": True}
        mock_http_client.post.assert_called_once()

    @pytest.mark.asyncio
    async def test_make_request_includes_auth_in_headers(self, client):
        """Test request includes API key in authorization header."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = '{"result": "success"}'
        mock_response.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            await client._make_request("GET", "/test")

        call_args = mock_http_client.get.call_args
        headers = call_args.kwargs["headers"]
        assert "Authorization" in headers
        assert headers["Authorization"].startswith("Bearer ")

    @pytest.mark.asyncio
    async def test_make_request_includes_auth_in_params_for_query_method(self, client):
        """Test request includes API key in query params when using query method."""
        client.auth_method = "query"

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = '{"result": "success"}'
        mock_response.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            await client._make_request("GET", "/test")

        call_args = mock_http_client.get.call_args
        params = call_args.kwargs["params"]
        assert client.auth_query_param in params
        assert params[client.auth_query_param] == client.credentials.api_key

    @pytest.mark.asyncio
    async def test_make_request_retries_on_429(self, client):
        """Test request retries on 429 rate limit."""
        # First attempt: 429, second attempt: success
        mock_response_429 = Mock()
        mock_response_429.status_code = 429
        mock_response_429.headers = {"Retry-After": "1"}

        mock_response_200 = Mock()
        mock_response_200.status_code = 200
        mock_response_200.text = '{"result": "success"}'
        mock_response_200.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=[mock_response_429, mock_response_200])
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("GET", "/test")

        assert result == {"result": "success"}
        assert mock_http_client.get.call_count == 2

    @pytest.mark.asyncio
    async def test_make_request_retries_on_500(self, client):
        """Test request retries on 500 server error."""
        # First attempt: 500, second attempt: success
        mock_response_500 = Mock()
        mock_response_500.status_code = 500

        mock_response_200 = Mock()
        mock_response_200.status_code = 200
        mock_response_200.text = '{"result": "success"}'
        mock_response_200.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=[mock_response_500, mock_response_200])
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("GET", "/test")

        assert result == {"result": "success"}
        assert mock_http_client.get.call_count == 2

    @pytest.mark.asyncio
    async def test_make_request_raises_external_service_error_on_auth_error(self, client):
        """Test request raises ExternalServiceError on 401 authentication error."""
        mock_response = Mock()
        mock_response.status_code = 401

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            with pytest.raises(ExternalServiceError) as exc_info:
                await client._make_request("GET", "/test")

        assert "Invalid or expired API key" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_make_request_raises_external_service_error_on_forbidden(self, client):
        """Test request raises ExternalServiceError on 403 forbidden error."""
        mock_response = Mock()
        mock_response.status_code = 403

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            with pytest.raises(ExternalServiceError) as exc_info:
                await client._make_request("GET", "/test")

        assert "Invalid or expired API key" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_make_request_raises_on_other_4xx_errors(self, client):
        """Test request raises httpx.HTTPStatusError on non-auth 4xx errors."""
        mock_response = Mock()
        mock_response.status_code = 400
        mock_response.text = "Bad Request"

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                await client._make_request("GET", "/test")

        assert exc_info.value.response.status_code == 400
        assert "HTTP 400" in str(exc_info.value)
        assert "Bad Request" not in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_make_request_handles_network_error(self, client):
        """Test request handles network errors with retry."""
        # First attempt: network error, second attempt: success
        mock_response_200 = Mock()
        mock_response_200.status_code = 200
        mock_response_200.text = '{"result": "success"}'
        mock_response_200.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(
            side_effect=[httpx.RequestError("Network error"), mock_response_200]
        )
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("GET", "/test")

        assert result == {"result": "success"}
        assert mock_http_client.get.call_count == 2

    @pytest.mark.asyncio
    async def test_make_request_raises_max_retries_on_network_errors(self, client):
        """Test request raises MaxRetriesExceededError when network errors exceed retries."""
        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=httpx.RequestError("Network error"))
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            with pytest.raises(MaxRetriesExceededError) as exc_info:
                await client._make_request("GET", "/test", max_retries=3)

        assert exc_info.value.max_retries == 3
        assert isinstance(exc_info.value.last_error, httpx.RequestError)

    @pytest.mark.asyncio
    async def test_retry_after_http_date_falls_back_to_backoff(self, client):
        """A non-numeric Retry-After (RFC 7231 HTTP-date) must not crash the retry loop."""
        mock_response_429 = Mock()
        mock_response_429.status_code = 429
        mock_response_429.headers = {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}

        mock_response_200 = Mock()
        mock_response_200.status_code = 200
        mock_response_200.text = '{"result": "success"}'
        mock_response_200.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=[mock_response_429, mock_response_200])
        client._http_client = mock_http_client

        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch(
                "src.domains.connectors.clients.base_api_key_client.asyncio.sleep",
                new=AsyncMock(),
            ),
        ):
            result = await client._make_request("GET", "/test")

        assert result == {"result": "success"}
        assert mock_http_client.get.call_count == 2

    @pytest.mark.asyncio
    async def test_malformed_json_is_retried_then_succeeds(self, client):
        """A malformed 200 body is retried like a transient failure."""
        mock_bad = Mock()
        mock_bad.status_code = 200
        mock_bad.text = "<html>gateway garbage</html>"
        mock_bad.json.side_effect = ValueError("Expecting value")

        mock_ok = Mock()
        mock_ok.status_code = 200
        mock_ok.text = '{"result": "success"}'
        mock_ok.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=[mock_bad, mock_ok])
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            result = await client._make_request("GET", "/test")

        assert result == {"result": "success"}
        assert mock_http_client.get.call_count == 2

    @pytest.mark.asyncio
    async def test_persistent_malformed_json_raises_max_retries(self, client):
        """Persistently malformed bodies exhaust retries with the decode error kept."""
        mock_bad = Mock()
        mock_bad.status_code = 200
        mock_bad.text = "not-json"
        mock_bad.json.side_effect = ValueError("Expecting value")

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_bad)
        client._http_client = mock_http_client

        with patch.object(client, "_rate_limit", AsyncMock()):
            with pytest.raises(MaxRetriesExceededError) as exc_info:
                await client._make_request("GET", "/test", max_retries=2)

        assert exc_info.value.max_retries == 2
        assert isinstance(exc_info.value.last_error, ValueError)

    @pytest.mark.asyncio
    async def test_make_request_raises_external_service_error_when_circuit_open(self, client):
        """Test request fails fast with ExternalServiceError when circuit is open."""
        mock_cb = Mock()
        mock_cb.check = AsyncMock(
            side_effect=CircuitBreakerError(
                service="apikey_google_gmail",
                state=CircuitState.OPEN,
                retry_after=12.5,
            )
        )

        with (
            patch.object(client, "_get_circuit_breaker", return_value=mock_cb),
            patch.object(client, "_rate_limit", AsyncMock()),
        ):
            with pytest.raises(ExternalServiceError) as exc_info:
                await client._make_request("GET", "/test")

        assert "circuit open" in exc_info.value.detail
        mock_cb.check.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_make_request_returns_empty_dict_on_no_content(self, client):
        """Test request returns empty dict when response has no text."""
        mock_response = Mock()
        mock_response.status_code = 204
        mock_response.text = ""

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            result = await client._make_request("GET", "/test")

        assert result == {}

    @pytest.mark.asyncio
    async def test_make_request_supports_all_http_methods(self, client):
        """Test request supports GET, POST, PUT, DELETE, PATCH methods."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = '{"result": "success"}'
        mock_response.json.return_value = {"result": "success"}

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        mock_http_client.post = AsyncMock(return_value=mock_response)
        mock_http_client.put = AsyncMock(return_value=mock_response)
        mock_http_client.delete = AsyncMock(return_value=mock_response)
        mock_http_client.patch = AsyncMock(return_value=mock_response)
        client._http_client = mock_http_client

        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            await client._make_request("GET", "/test")
            await client._make_request("POST", "/test", json_data={})
            await client._make_request("PUT", "/test", json_data={})
            await client._make_request("DELETE", "/test")
            await client._make_request("PATCH", "/test", json_data={})

        mock_http_client.get.assert_called_once()
        mock_http_client.post.assert_called_once()
        mock_http_client.put.assert_called_once()
        mock_http_client.delete.assert_called_once()
        mock_http_client.patch.assert_called_once()

    @pytest.mark.asyncio
    async def test_make_request_raises_on_unsupported_method(self, client):
        """Test request raises ValueError on unsupported HTTP method."""
        mock_http_client = AsyncMock()
        client._http_client = mock_http_client

        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            with pytest.raises(ValueError, match="Unsupported HTTP method"):
                await client._make_request("INVALID", "/test")


_SLEEP = "src.domains.connectors.clients.base_api_key_client.asyncio.sleep"


def _limited(retry_after: str) -> Mock:
    response = Mock()
    response.status_code = 429
    response.headers = {"Retry-After": retry_after}
    return response


def _answered(payload: dict) -> Mock:
    response = Mock()
    response.status_code = 200
    response.text = "{}"
    response.json.return_value = payload
    return response


class TestAProviderRateLimitIsBackpressure:
    """A 429 is the provider ANSWERING about one account's key (ADR-108 amendment
    2026-10-13). Measured on dev the same day: one delegated research round of four
    parallel searches drew three 429s, the shared breaker opened, and 13 of the 15
    searches the run lost were rejected by the breaker, told to the model as
    « service temporarily unavailable »."""

    @pytest.mark.asyncio
    async def test_a_burst_of_429s_never_opens_the_breaker_every_account_shares(
        self, client, valid_credentials
    ):
        client._http_client = AsyncMock(get=AsyncMock(return_value=_limited("0")))
        with patch.object(client, "_rate_limit", AsyncMock()), patch(_SLEEP, new=AsyncMock()):
            # Every call draws its refusals: past the threshold, a 429 counted as
            # a failure would have opened the breaker.
            for _ in range(settings.circuit_breaker_failure_threshold + 1):
                with pytest.raises(ConnectorAPIError):
                    await client._make_request("GET", "/test")

        assert client._get_circuit_breaker().state is CircuitState.CLOSED
        neighbour = MockAPIKeyClient(
            user_id=uuid4(), credentials=valid_credentials, rate_limit_per_second=10
        )
        neighbour._http_client = AsyncMock(get=AsyncMock(return_value=_answered({"ok": True})))
        with patch.object(neighbour, "_rate_limit", AsyncMock()):
            assert await neighbour._make_request("GET", "/test") == {"ok": True}

    @pytest.mark.asyncio
    async def test_an_exhausted_429_is_a_typed_refusal_with_its_delay(self, client):
        client._http_client = AsyncMock(get=AsyncMock(return_value=_limited("3")))
        sleep = AsyncMock()
        with patch.object(client, "_rate_limit", AsyncMock()), patch(_SLEEP, new=sleep):
            with pytest.raises(ConnectorAPIError) as refused:
                await client._make_request("GET", "/test", max_retries=2)

        assert refused.value.status_code == 429
        assert refused.value.connector_type == client.connector_type.value
        assert refused.value.headers == {"Retry-After": "3"}
        # A 429 has a budget of its own, whatever the call's retries: simulated
        # against a one-request-per-second key, four parallel searches got 12 of 16
        # answers on three attempts and 16 of 16 on four. The last refusal is
        # handed back at once: sleeping after it bought nothing.
        assert client._http_client.get.await_count == API_KEY_CLIENT_RATE_LIMIT_ATTEMPTS
        assert sleep.await_count == API_KEY_CLIENT_RATE_LIMIT_ATTEMPTS - 1

    @pytest.mark.asyncio
    async def test_a_failing_service_is_waited_for_between_attempts_only(self, client):
        failing = Mock()
        failing.status_code = 503
        client._http_client = AsyncMock(get=AsyncMock(return_value=failing))
        sleep = AsyncMock()
        with patch.object(client, "_rate_limit", AsyncMock()), patch(_SLEEP, new=sleep):
            with pytest.raises(MaxRetriesExceededError):
                await client._make_request("GET", "/test", max_retries=3)

        assert client._http_client.get.await_count == 3
        # The backoff precedes a retry: four seconds slept after the last 5xx
        # delayed the failure for nothing.
        assert [call.args[0] for call in sleep.await_args_list] == [1, 2]

    @pytest.mark.asyncio
    async def test_a_retry_after_past_the_bound_is_handed_back_not_waited(self, client):
        too_long = str(API_KEY_CLIENT_RETRY_AFTER_MAX_SECONDS + 1)
        client._http_client = AsyncMock(get=AsyncMock(return_value=_limited(too_long)))
        sleep = AsyncMock()
        with patch.object(client, "_rate_limit", AsyncMock()), patch(_SLEEP, new=sleep):
            with pytest.raises(ConnectorAPIError) as refused:
                await client._make_request("GET", "/test", max_retries=3)

        assert refused.value.headers == {"Retry-After": too_long}
        assert client._http_client.get.await_count == 1
        sleep.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_siblings_of_one_parallel_round_do_not_retry_in_lockstep(self, valid_credentials):
        waits: list[float] = []

        async def record(seconds: float) -> None:
            waits.append(seconds)

        siblings = []
        for _ in range(3):
            sibling = MockAPIKeyClient(
                user_id=uuid4(), credentials=valid_credentials, rate_limit_per_second=10
            )
            sibling._http_client = AsyncMock(
                get=AsyncMock(side_effect=[_limited("1"), _answered({"ok": True})])
            )
            sibling._rate_limit = AsyncMock()
            siblings.append(sibling)

        with patch(_SLEEP, new=record):
            await asyncio.gather(*(s._make_request("GET", "/test") for s in siblings))

        # The provider asked for one second; three callers waiting exactly that
        # would collide again on the same tick.
        assert len(waits) == 3
        assert all(1.0 <= wait <= 2.0 for wait in waits)
        assert len(set(waits)) == 3

"""
Unit tests for GoogleGmailClient.

Tests cover:
- MIME parsing (base64url, multipart, HTML stripping)
- OAuth token refresh
- Rate limiting
- Caching
- Error handling
- Email search and retrieval
- Email sending
"""

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from src.core.constants import GMAIL_FORMAT_FULL
from src.domains.connectors.clients.gmail_message_text import decode_base64url
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.oauth_refresh_io import ServedCredentials

# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def user_id():
    """Generate test user ID."""
    return uuid4()


@pytest.fixture
def valid_credentials():
    """Generate valid (non-expired) credentials."""
    return ConnectorCredentials(
        access_token="test_access_token",
        refresh_token="test_refresh_token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),  # Valid for 1 hour
    )


@pytest.fixture
def expired_credentials():
    """Generate expired credentials."""
    return ConnectorCredentials(
        access_token="expired_access_token",
        refresh_token="test_refresh_token",
        expires_at=datetime.now(UTC) - timedelta(hours=1),  # Expired 1 hour ago
    )


@pytest.fixture
def mock_connector_service():
    """Mock ConnectorService for token refresh."""
    service = MagicMock()
    service.read_connector_credentials = AsyncMock(return_value=None)
    # Mock db context manager
    service.db = MagicMock()
    service.db.__aenter__ = AsyncMock(return_value=MagicMock())
    service.db.__aexit__ = AsyncMock(return_value=None)
    return service


@pytest.fixture
def gmail_client(user_id, valid_credentials, mock_connector_service):
    """Create GoogleGmailClient instance."""
    return GoogleGmailClient(user_id, valid_credentials, mock_connector_service)


# ============================================================================
# MIME PARSING TESTS
# ============================================================================


def test_decode_base64url_valid():
    """Test base64url decoding with valid input."""
    # Gmail uses base64url encoding (- instead of +, _ instead of /)
    text = "Hello, World!"
    encoded = base64.urlsafe_b64encode(text.encode("utf-8")).decode("utf-8").rstrip("=")

    decoded = decode_base64url(encoded)
    assert decoded == text


def test_decode_base64url_with_padding():
    """Test base64url decoding with missing padding."""
    # Test with no padding (Gmail format)
    encoded = "SGVsbG8sIFdvcmxkIQ"  # "Hello, World!" without padding
    decoded = decode_base64url(encoded)
    assert decoded == "Hello, World!"


def test_decode_base64url_invalid():
    """Test base64url decoding with invalid input."""
    # Should return empty string on decode error
    decoded = decode_base64url("invalid!!!base64")
    assert decoded == ""


def test_encode_base64url():
    """Test base64url encoding."""
    text = "Hello, World!"
    encoded = GoogleGmailClient._encode_base64url(text)

    # Verify no padding
    assert "=" not in encoded

    # Verify roundtrip
    decoded = decode_base64url(encoded)
    assert decoded == text


def test_extract_headers():
    """Test header extraction from Gmail message."""
    message = {
        "payload": {
            "headers": [
                {"name": "From", "value": "john@example.com"},
                {"name": "To", "value": "jane@example.com"},
                {"name": "Subject", "value": "Test Email"},
                {"name": "Date", "value": "Mon, 01 Jan 2025 12:00:00 +0000"},
                {"name": "X-Custom", "value": "ignored"},  # Should be ignored
            ]
        }
    }

    headers = GoogleGmailClient._extract_headers(message)

    assert headers["from"] == "john@example.com"
    assert headers["to"] == "jane@example.com"
    assert headers["subject"] == "Test Email"
    assert headers["date"] == "Mon, 01 Jan 2025 12:00:00 +0000"
    assert "x-custom" not in headers  # Not in whitelist


def test_extract_body_text_plain():
    """Test body extraction from text/plain message."""
    body_text = "This is a plain text email."
    encoded_body = base64.urlsafe_b64encode(body_text.encode("utf-8")).decode("utf-8").rstrip("=")

    payload = {
        "mimeType": "text/plain",
        "body": {"data": encoded_body},
    }

    extracted = GoogleGmailClient._extract_body_recursive(payload)
    assert extracted == body_text


def test_extract_body_text_html():
    """Test body extraction from text/html message with tag stripping."""
    html_body = "<html><body><h1>Hello</h1><p>This is <b>bold</b> text.</p></body></html>"
    encoded_body = base64.urlsafe_b64encode(html_body.encode("utf-8")).decode("utf-8").rstrip("=")

    payload = {
        "mimeType": "text/html",
        "body": {"data": encoded_body},
    }

    extracted = GoogleGmailClient._extract_body_recursive(payload)

    # HTML tags should be stripped
    assert "<html>" not in extracted
    assert "<body>" not in extracted
    assert "<h1>" not in extracted
    assert "<p>" not in extracted
    assert "Hello" in extracted
    assert "This is bold text." in extracted


def test_extract_body_multipart_alternative():
    """Test body extraction from multipart/alternative (text + HTML)."""
    text_body = "Plain text version"
    html_body = "<html><body><p>HTML version</p></body></html>"

    text_encoded = base64.urlsafe_b64encode(text_body.encode("utf-8")).decode("utf-8").rstrip("=")
    html_encoded = base64.urlsafe_b64encode(html_body.encode("utf-8")).decode("utf-8").rstrip("=")

    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": text_encoded}},
            {"mimeType": "text/html", "body": {"data": html_encoded}},
        ],
    }

    extracted = GoogleGmailClient._extract_body_recursive(payload)

    # Should prefer text/plain over HTML
    assert extracted == text_body


def test_extract_body_multipart_mixed_with_attachment():
    """Test body extraction from multipart/mixed (text + attachment)."""
    text_body = "Email with attachment"
    text_encoded = base64.urlsafe_b64encode(text_body.encode("utf-8")).decode("utf-8").rstrip("=")

    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": text_encoded}},
            {"mimeType": "application/pdf", "filename": "document.pdf"},  # Attachment (ignored)
        ],
    }

    extracted = GoogleGmailClient._extract_body_recursive(payload)
    assert extracted == text_body


def test_extract_body_empty():
    """Test body extraction with no body data."""
    payload = {"mimeType": "text/plain", "body": {}}

    extracted = GoogleGmailClient._extract_body_recursive(payload)
    assert extracted == ""


def test_extract_body_bounded_recursion():
    """Test that deeply nested structures don't cause stack overflow (Security 2025-12-19)."""
    # Build deeply nested multipart structure (20 levels)
    current: dict = {"mimeType": "text/plain", "body": {"data": ""}}
    for _ in range(20):
        current = {
            "mimeType": "multipart/mixed",
            "parts": [current],
        }

    # Should NOT raise RecursionError
    extracted = GoogleGmailClient._extract_body_recursive(current)
    # May return empty due to max_depth, but should not crash
    assert isinstance(extracted, str)


def test_extract_body_max_depth_limit():
    """Test that max_depth parameter limits recursion depth (Security 2025-12-19)."""
    import base64

    body_text = "deep body"
    encoded = base64.urlsafe_b64encode(body_text.encode()).decode().rstrip("=")

    # Create 15-level deep structure with text at bottom
    payload: dict = {"mimeType": "text/plain", "body": {"data": encoded}}
    for _ in range(15):
        payload = {"mimeType": "multipart/mixed", "parts": [payload]}

    # With max_depth=5, should return "" (text is too deep)
    result = GoogleGmailClient._extract_body_recursive(payload, max_depth=5)
    assert result == ""

    # With max_depth=20, should find the text
    result = GoogleGmailClient._extract_body_recursive(payload, max_depth=20)
    assert result == body_text


# ============================================================================
# OAUTH & TOKEN REFRESH TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_ensure_valid_token_valid_token(gmail_client):
    """Test that valid token is not refreshed."""
    token = await gmail_client._ensure_valid_token()

    assert token == "test_access_token"
    gmail_client.connector_service.read_connector_credentials.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_valid_token_expired_token(
    user_id, expired_credentials, mock_connector_service
):
    """An expired token is replaced by what the service and its refresh door serve."""
    client = GoogleGmailClient(user_id, expired_credentials, mock_connector_service)
    refreshed = ConnectorCredentials(
        access_token="new_access_token",
        refresh_token="test_refresh_token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    served = ServedCredentials(refreshed)
    mock_connector_service.read_connector_credentials.return_value = served

    token = await client._ensure_valid_token()

    assert token == "new_access_token"
    assert served.asked == 1
    assert client.credentials.access_token == "new_access_token"
    mock_connector_service.read_connector_credentials.assert_awaited_once()


@pytest.mark.asyncio
async def test_refresh_token_lock_contention(user_id, expired_credentials, mock_connector_service):
    """A token another process already refreshed is served as it is, with no exchange.

    The coalescing itself (one exchange across callers and workers) is the refresh
    door's, proven in ``tests/unit/domains/connectors/test_oauth_refresh.py``.
    """
    client = GoogleGmailClient(user_id, expired_credentials, mock_connector_service)
    mock_connector_service.read_connector_credentials.return_value = ServedCredentials(
        ConnectorCredentials(
            access_token="refreshed_by_other_process",
            refresh_token="test_refresh_token",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )

    token = await client._ensure_valid_token()

    assert token == "refreshed_by_other_process"


# NOTE (audit F006): the two client-side "RATE LIMITING TESTS"
# (test_rate_limit_throttle / test_rate_limit_no_throttle_after_interval) were
# removed here — dead, unconditionally @pytest.mark.skip'd because rate limiting
# moved to Redis. That behaviour is covered by
# tests/integration/test_redis_limiter_integration.py.


# ============================================================================
# HTTP CLIENT TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_get_client_creates_once(gmail_client):
    """Test HTTP client is created once and reused."""
    client1 = await gmail_client._get_client()
    client2 = await gmail_client._get_client()

    assert client1 is client2  # Same instance
    assert isinstance(client1, httpx.AsyncClient)


@pytest.mark.asyncio
async def test_close_cleanup(gmail_client):
    """Test close() cleanup."""
    await gmail_client._get_client()
    assert gmail_client._http_client is not None

    await gmail_client.close()
    assert gmail_client._http_client is None


# ============================================================================
# API REQUEST TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_make_request_success(gmail_client):
    """Test successful API request."""
    mock_response = {"messages": [], "resultSizeEstimate": 0}

    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_response_obj = MagicMock()
            mock_response_obj.status_code = 200
            mock_response_obj.json.return_value = mock_response
            mock_response_obj.content = b'{"messages": [], "resultSizeEstimate": 0}'
            mock_client.get = AsyncMock(return_value=mock_response_obj)
            mock_get_client.return_value = mock_client

            result = await gmail_client._make_request(
                "GET", "/users/me/messages", params={"q": "test"}
            )

            assert result == mock_response
            mock_client.get.assert_called_once()


@pytest.mark.asyncio
async def test_make_request_401_unauthorized(gmail_client):
    """Test 401 Unauthorized error handling."""
    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 401
            mock_response.text = "Unauthorized"
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await gmail_client._make_request("GET", "/users/me/messages")

            assert exc_info.value.status_code == 401
            # BaseGoogleClient uses different error format
            assert "google_gmail" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_make_request_403_forbidden(gmail_client):
    """Test 403 Forbidden error handling."""
    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 403
            mock_response.text = "Insufficient permissions"
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await gmail_client._make_request("GET", "/users/me/messages")

            assert exc_info.value.status_code == 403
            assert "HTTP 403" in exc_info.value.detail
            assert "Insufficient permissions" not in exc_info.value.detail


@pytest.mark.asyncio
async def test_make_request_404_not_found(gmail_client):
    """Test 404 Not Found error handling."""
    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 404
            mock_response.text = "Message not found"
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await gmail_client._make_request("GET", "/users/me/messages/123")

            assert exc_info.value.status_code == 404
            assert "HTTP 404" in exc_info.value.detail
            assert "Message not found" not in exc_info.value.detail


@pytest.mark.asyncio
async def test_make_request_429_rate_limit(gmail_client):
    """Test 429 Too Many Requests error handling - retries then fails."""
    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 429
            mock_response.text = "Rate limit exceeded"
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            with patch("asyncio.sleep", new_callable=AsyncMock):  # Speed up test
                with pytest.raises(HTTPException) as exc_info:
                    await gmail_client._make_request("GET", "/users/me/messages", max_retries=3)

            # After max retries, should raise HTTPException with 503 (service unavailable)
            assert exc_info.value.status_code == 503
            assert "max retries exceeded" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_make_request_network_error(gmail_client):
    """Test network error handling - retries then fails."""
    with patch.object(gmail_client, "_rate_limit", AsyncMock()):
        with patch.object(gmail_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=httpx.RequestError("Connection failed"))
            mock_get_client.return_value = mock_client

            with patch("asyncio.sleep", new_callable=AsyncMock):  # Speed up test
                with pytest.raises(HTTPException) as exc_info:
                    await gmail_client._make_request("GET", "/users/me/messages", max_retries=3)

            assert exc_info.value.status_code == 503
            assert "RequestError" in exc_info.value.detail
            assert "Connection failed" not in exc_info.value.detail


# ============================================================================
# EMAIL SEARCH TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_search_emails_success(gmail_client):
    """Test search_emails with valid results."""
    mock_search_response = {
        "messages": [{"id": "msg1"}, {"id": "msg2"}],
        "resultSizeEstimate": 2,
    }

    mock_message_1 = {
        "id": "msg1",
        "threadId": "thread1",
        "snippet": "First email...",
        "internalDate": "1609459200000",
    }

    mock_message_2 = {
        "id": "msg2",
        "threadId": "thread2",
        "snippet": "Second email...",
        "internalDate": "1609545600000",
    }

    with patch.object(gmail_client, "_make_request") as mock_request:
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            # Setup mocks
            mock_request.side_effect = [
                mock_search_response,
                mock_message_1,
                mock_message_2,
            ]

            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)  # No cache
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis

            # Execute
            result = await gmail_client.search_emails(query="from:john@example.com", max_results=10)

            # Verify
            assert result["resultSizeEstimate"] == 2
            assert len(result["messages"]) == 2
            assert result["messages"][0]["id"] == "msg1"
            assert result["messages"][1]["id"] == "msg2"
            assert result["from_cache"] is False

            # Verify cache was set (3 times: 2 individual messages + 1 search result)
            assert mock_redis.set.call_count == 3


@pytest.mark.asyncio
async def test_search_emails_cache_hit(gmail_client):
    """Test search_emails returns cached results."""
    import json

    cached_data = {
        "messages": [{"id": "cached_msg"}],
        "resultSizeEstimate": 1,
        "cached_at": "2025-01-01T12:00:00",
    }

    with patch("src.domains.connectors.clients.google_gmail_client.get_redis_cache") as mock_cache:
        mock_redis = AsyncMock()
        # get_redis_cache returns JSON string, not dict. The mailbox's cache
        # generation is read first (ADR-369): never written, it is absent.
        mock_redis.get = AsyncMock(
            side_effect=lambda key: (
                None if key.startswith("mail:generation:") else json.dumps(cached_data)
            )
        )
        mock_cache.return_value = mock_redis

        result = await gmail_client.search_emails(query="test", use_cache=True)

        assert result["from_cache"] is True
        assert result["messages"][0]["id"] == "cached_msg"
        assert result["cached_at"] == "2025-01-01T12:00:00"


# ============================================================================
# GET MESSAGE TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_get_message_success(gmail_client):
    """Test get_message retrieves single message."""
    mock_message = {
        "id": "msg123",
        "threadId": "thread123",
        "labelIds": ["INBOX"],
        "snippet": "Test email",
        "payload": {
            "headers": [{"name": "Subject", "value": "Test"}],
            "mimeType": "text/plain",
        },
    }

    with patch.object(gmail_client, "_make_request") as mock_request:
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            mock_request.return_value = mock_message

            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis

            result = await gmail_client.get_message("msg123", format=GMAIL_FORMAT_FULL)

            assert result["id"] == "msg123"
            assert result["from_cache"] is False
            mock_request.assert_called_once_with(
                "GET",
                "/users/me/messages/msg123",
                params={"format": GMAIL_FORMAT_FULL},
                expected_refusals=frozenset(),
            )


# ============================================================================
# SEND EMAIL TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_send_email_success(gmail_client):
    """Test send_email sends plain text email."""
    mock_response = {
        "id": "sent_msg123",
        "threadId": "thread123",
        "labelIds": ["SENT"],
    }

    with patch.object(gmail_client, "_make_request") as mock_request:
        mock_request.return_value = mock_response

        result = await gmail_client.send_email(
            to="john@example.com",
            subject="Test Email",
            body="Hello, World!",
        )

        assert result["id"] == "sent_msg123"
        mock_request.assert_called_once()

        # Verify request structure
        call_args = mock_request.call_args
        assert call_args[0][0] == "POST"
        assert call_args[0][1] == "/users/me/messages/send"
        assert "raw" in call_args[1]["json_data"]


@pytest.mark.asyncio
async def test_send_email_html(gmail_client):
    """Test send_email sends HTML email."""
    mock_response = {"id": "sent_msg456"}

    with patch.object(gmail_client, "_make_request") as mock_request:
        mock_request.return_value = mock_response

        result = await gmail_client.send_email(
            to="john@example.com",
            subject="HTML Email",
            body="<h1>Hello</h1><p>World</p>",
            is_html=True,
        )

        assert result["id"] == "sent_msg456"
        mock_request.assert_called_once()


@pytest.mark.asyncio
async def test_send_email_with_cc_bcc(gmail_client):
    """Test send_email with CC and BCC recipients."""
    mock_response = {"id": "sent_msg789"}

    with patch.object(gmail_client, "_make_request") as mock_request:
        mock_request.return_value = mock_response

        result = await gmail_client.send_email(
            to="john@example.com",
            subject="Test",
            body="Body",
            cc="jane@example.com",
            bcc="admin@example.com",
        )

        assert result["id"] == "sent_msg789"


# ============================================================================
# MESSAGE NORMALIZATION TESTS
# ============================================================================


@pytest.mark.unit
class TestNormalizeMessageFields:
    """Tests for _normalize_message_fields — unified provider format.

    Google Gmail messages store from/subject/to/cc in payload.headers.
    This normalization extracts them to top-level fields, matching the
    format already produced by Apple and Microsoft normalizers.
    """

    def test_metadata_format_extracts_headers(self):
        """Test header extraction to top-level in metadata format."""
        msg = {
            "id": "msg-1",
            "snippet": "Preview text",
            "internalDate": "1737000000000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "alice@gmail.com"},
                    {"name": "To", "value": "bob@example.com"},
                    {"name": "Cc", "value": "carol@example.com"},
                    {"name": "Subject", "value": "Meeting tomorrow"},
                    {"name": "Date", "value": "Mon, 15 Jan 2026 14:00:00 +0000"},
                ]
            },
        }

        GoogleGmailClient._normalize_message_fields(msg, "metadata")

        assert msg["from"] == "alice@gmail.com"
        assert msg["to"] == "bob@example.com"
        assert msg["cc"] == "carol@example.com"
        assert msg["subject"] == "Meeting tomorrow"
        assert msg["date"] == "Mon, 15 Jan 2026 14:00:00 +0000"
        assert msg["_provider"] == "google"
        # Original payload preserved
        assert len(msg["payload"]["headers"]) == 5

    def test_metadata_format_does_not_extract_body(self):
        """Test that body is NOT extracted in metadata format (no body data available)."""
        msg = {
            "id": "msg-2",
            "payload": {
                "headers": [{"name": "Subject", "value": "Test"}],
                "mimeType": "text/plain",
                "body": {"size": 0},
            },
        }

        GoogleGmailClient._normalize_message_fields(msg, "metadata")

        assert "body" not in msg

    def test_full_format_extracts_body(self):
        """Test that body IS extracted in full format."""
        import base64

        body_text = "Hello, World!"
        encoded_body = base64.urlsafe_b64encode(body_text.encode()).decode().rstrip("=")

        msg = {
            "id": "msg-3",
            "payload": {
                "headers": [{"name": "Subject", "value": "Test"}],
                "mimeType": "text/plain",
                "body": {"data": encoded_body},
            },
        }

        GoogleGmailClient._normalize_message_fields(msg, "full")

        assert msg["body"] == "Hello, World!"
        assert msg["subject"] == "Test"

    def test_existing_top_level_fields_not_overwritten(self):
        """Test that pre-existing top-level fields are not overwritten."""
        msg = {
            "id": "msg-4",
            "from": "existing@example.com",
            "subject": "Existing subject",
            "_provider": "already-set",
            "payload": {
                "headers": [
                    {"name": "From", "value": "header@example.com"},
                    {"name": "Subject", "value": "Header subject"},
                ]
            },
        }

        GoogleGmailClient._normalize_message_fields(msg, "metadata")

        # Original values preserved
        assert msg["from"] == "existing@example.com"
        assert msg["subject"] == "Existing subject"
        assert msg["_provider"] == "already-set"

    def test_empty_payload_no_crash(self):
        """Test graceful handling of missing payload."""
        msg = {"id": "msg-5"}

        GoogleGmailClient._normalize_message_fields(msg, "metadata")

        assert msg["_provider"] == "google"
        assert "from" not in msg
        assert "subject" not in msg

    @staticmethod
    def _alternative(text: bytes, html: bytes, html_charset: str = "utf-8") -> dict:
        """A ``multipart/alternative`` message: a text part beside its layout."""
        return {
            "id": "msg-6",
            "payload": {
                "headers": [],
                "mimeType": "multipart/alternative",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {"data": base64.urlsafe_b64encode(text).decode()},
                    },
                    {
                        "mimeType": "text/html",
                        "headers": [
                            {
                                "name": "Content-Type",
                                "value": f'text/html; charset="{html_charset}"',
                            }
                        ],
                        "body": {"data": base64.urlsafe_b64encode(html).decode()},
                    },
                ],
            },
        }

    def test_a_reader_reads_the_layout_the_person_sees(self):
        """The text part a mailer wrote beside its layout says nothing of the event in it
        (ADR-287 amendment 2026-11-15): a reader reads the layout, as Graph's always did."""
        msg = self._alternative(
            b"To view this email, open it in a client that shows HTML.",
            b"<h1>Board meeting</h1><p>Thursday 20 November, 14:00</p>",
        )

        GoogleGmailClient._normalize_message_fields(msg, "full")

        assert msg["body"] == "Board meeting\n\nThursday 20 November, 14:00"

    def test_a_layout_is_read_in_the_charset_its_part_names(self):
        msg = self._alternative(b"-", "<p>Réunion à Orléans</p>".encode("latin-1"), "iso-8859-1")

        GoogleGmailClient._normalize_message_fields(msg, "full")

        assert msg["body"] == "Réunion à Orléans"

    def test_a_layout_holding_no_words_leaves_the_text_part(self):
        msg = self._alternative(b"Plain text body", b'<img src="https://example.org/a.png">')

        GoogleGmailClient._normalize_message_fields(msg, "full")

        assert msg["body"] == "Plain text body"

    def test_a_draft_is_read_as_the_text_the_person_wrote(self):
        """A mailbox draft is read to be edited and written back (ADR-344): its text part,
        never a layout's text carrying the model's link labels into the person's mail."""
        msg = self._alternative(
            b"My own words",
            b'<p>My own words <a href="https://example.org/x">here</a></p>',
        )

        GoogleGmailClient._normalize_message_fields(msg, "full", keep_quoted=True)

        assert msg["body"] == "My own words"


@pytest.mark.asyncio
async def test_search_emails_fetches_metadata_concurrently(gmail_client):
    """Per-message metadata fetches must overlap (audit wave 3, N-194.8).

    Gmail's list endpoint returns IDs only; fetching each message's metadata
    one-by-one costs N sequential round-trips. The overlap is counted, not
    timed: a wall-clock bound read 979 ms for 25 fetches on a loaded machine
    (2026-10-26) while the fetches still overlapped, so the peak of fetches in
    flight is what proves it — exactly the configured bound.
    """
    from src.core.config import settings

    # Never hardcode a settings-driven threshold: search results are capped
    # by api_max_items_per_request, so size the workload from settings.
    num_messages = settings.api_max_items_per_request
    search_response = {
        "messages": [{"id": f"msg{i}"} for i in range(num_messages)],
        "resultSizeEstimate": num_messages,
    }
    in_flight = peak = 0

    async def fake_request(method, endpoint, params=None, **kwargs):
        nonlocal in_flight, peak
        if endpoint == "/users/me/messages":
            return search_response
        in_flight += 1
        peak = max(peak, in_flight)
        try:
            await asyncio.sleep(0.01)  # simulated network round-trip
        finally:
            in_flight -= 1
        msg_id = endpoint.rsplit("/", 1)[-1]
        return {"id": msg_id, "threadId": f"thread-{msg_id}", "snippet": f"snippet {msg_id}"}

    with patch.object(gmail_client, "_make_request", side_effect=fake_request):
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis

            result = await gmail_client.search_emails(query="test", max_results=num_messages)

    # Same payloads, same order as the ID list
    assert [m["id"] for m in result["messages"]] == [f"msg{i}" for i in range(num_messages)]
    assert all(m["threadId"] == f"thread-{m['id']}" for m in result["messages"])
    assert result["from_cache"] is False

    # Bounded and concurrent: every slot fills before any fetch returns.
    assert (
        peak == min(settings.emails_search_fetch_concurrency, num_messages) > 1
    ), f"{peak} metadata fetches overlapped — not the configured concurrency"


@pytest.mark.asyncio
async def test_search_emails_skips_failed_fetches(gmail_client):
    """A failing per-message fetch is skipped, others are returned."""

    async def fake_request(method, endpoint, params=None, **kwargs):
        if endpoint == "/users/me/messages":
            return {"messages": [{"id": "ok1"}, {"id": "boom"}, {"id": "ok2"}]}
        msg_id = endpoint.rsplit("/", 1)[-1]
        if msg_id == "boom":
            raise RuntimeError("fetch failed")
        return {"id": msg_id, "threadId": f"thread-{msg_id}"}

    with patch.object(gmail_client, "_make_request", side_effect=fake_request):
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis

            result = await gmail_client.search_emails(query="test", max_results=10)

    assert [m["id"] for m in result["messages"]] == ["ok1", "ok2"]


@pytest.mark.asyncio
async def test_a_page_counts_the_hits_it_could_not_read_and_is_not_kept(gmail_client):
    """F11: a hit Gmail listed but could not read is COUNTED, never dropped in
    silence — and a page missing hits is not cached: the next read retries them."""
    from src.core.constants import REDIS_KEY_GMAIL_SEARCH_PREFIX
    from src.core.field_names import FIELD_SKIPPED_HITS

    async def fake_request(method, endpoint, params=None, **kwargs):
        if endpoint == "/users/me/messages":
            return {"messages": [{"id": "ok1"}, {"id": "boom"}, {"id": "ok2"}]}
        if endpoint.endswith("/boom"):
            raise RuntimeError("fetch failed")
        return {"id": endpoint.rsplit("/", 1)[-1], "threadId": "t"}

    with patch.object(gmail_client, "_make_request", side_effect=fake_request):
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis

            result = await gmail_client.search_emails(query="test", max_results=10)

    assert result[FIELD_SKIPPED_HITS] == 1
    written = [call.args[0] for call in mock_redis.set.await_args_list]
    assert not [key for key in written if key.startswith(REDIS_KEY_GMAIL_SEARCH_PREFIX)]


@pytest.mark.asyncio
async def test_a_search_is_narrowed_to_labels_by_their_ids(gmail_client):
    """Gmail's documented ``labelIds``: a label of the person's own is read by its
    id — never by a ``label:`` term — and the cache tells two labels apart."""
    asked: list[dict[str, object]] = []

    async def fake_request(method, endpoint, params=None, **kwargs):
        asked.append(params or {})
        return {"messages": []}

    with patch.object(gmail_client, "_make_request", side_effect=fake_request):
        with patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
        ) as mock_cache:
            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_cache.return_value = mock_redis

            await gmail_client.search_in_labels(["Label_12"], "is:unread")
            await gmail_client.search_in_labels(["Label_13"])

    assert (asked[0]["q"], asked[0]["labelIds"]) == ("is:unread", ["Label_12"])
    assert "q" not in asked[1], "an empty query is not sent"
    from src.core.constants import REDIS_KEY_GMAIL_SEARCH_PREFIX

    read_keys = {call.args[0] for call in mock_redis.get.await_args_list}
    assert len({key for key in read_keys if key.startswith(REDIS_KEY_GMAIL_SEARCH_PREFIX)}) == 2


class TestSearchHitFormat:
    """A hit carries its whole message unless the caller asks for headers only.

    ``headers_only`` used to be « accepted for parity » and ignored: every hit
    was read at ``format=metadata``, so a listing could never show a body or an
    attachment — the cards of a ``detail=metadata`` answer were empty. It now
    means what it means on IMAP, with the same number of requests either way.
    """

    @staticmethod
    async def _search(gmail_client, **kwargs):
        formats: list[str] = []

        async def fake_request(method, endpoint, params=None, **_kwargs):
            if endpoint == "/users/me/messages":
                return {"messages": [{"id": "m1"}, {"id": "m2"}], "resultSizeEstimate": 2}
            formats.append(params["format"])
            return {"id": endpoint.rsplit("/", 1)[-1], "threadId": "t"}

        with (
            patch.object(gmail_client, "_make_request", side_effect=fake_request),
            patch(
                "src.domains.connectors.clients.google_gmail_client.get_redis_cache"
            ) as mock_cache,
        ):
            mock_redis = AsyncMock()
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.set = AsyncMock()
            mock_cache.return_value = mock_redis
            await gmail_client.search_emails(query="in:inbox", max_results=10, **kwargs)
        return formats, mock_redis

    async def test_a_hit_is_read_whole_by_default(self, gmail_client):
        formats, _ = await self._search(gmail_client)
        assert formats == [GMAIL_FORMAT_FULL, GMAIL_FORMAT_FULL]

    async def test_headers_only_reads_the_headers(self, gmail_client):
        from src.core.constants import GMAIL_FORMAT_METADATA

        formats, _ = await self._search(gmail_client, headers_only=True)
        assert formats == [GMAIL_FORMAT_METADATA, GMAIL_FORMAT_METADATA]

    async def test_the_two_shapes_never_share_a_cache_entry(self, gmail_client):
        """A headers-only page served to a caller that expects bodies would
        silently bring the empty cards back."""
        _, whole = await self._search(gmail_client)
        _, headers = await self._search(gmail_client, headers_only=True)
        assert whole.set.await_args_list[-1].args[0] != headers.set.await_args_list[-1].args[0]

    async def test_a_bypassed_cache_is_bypassed_for_every_hit(self, gmail_client):
        """``use_cache=False`` used to reach the listing only: each hit was
        still served from (and written to) the message cache."""
        _, redis = await self._search(gmail_client, use_cache=False)
        redis.get.assert_not_awaited()
        redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_email_quoted_body_survives_mime_encoding(gmail_client):
    """Reply body + quoted original must decode correctly (audit wave 3, N-194.10).

    The old code called set_payload(raw utf-8 bytes) on a MIMEText that was
    already base64-encoded: the stale Content-Transfer-Encoding header made
    recipients decode garbage (broken accents, scrambled body). The payload
    of the raw message actually sent to the Gmail API must decode back to the
    exact reply text with the quoted original.
    """
    import email as email_lib

    original_message = {
        "id": "orig-1",
        "threadId": "thread-1",
        "payload": {
            "headers": [
                {"name": "Subject", "value": "Réunion budget"},
                {"name": "From", "value": "Paul Lemoine <jerome@example.com>"},
                {"name": "Date", "value": "Thu, 2 Jul 2026 10:00:00 +0200"},
                {"name": "Message-ID", "value": "<orig-1@mail.example.com>"},
            ],
            "mimeType": "text/plain",
            "body": {
                "data": base64.urlsafe_b64encode(
                    "Voici l'échéance prévue : début août.".encode()
                ).decode("ascii")
            },
        },
    }

    captured: dict = {}

    async def fake_request(method, endpoint, params=None, json_data=None, **kwargs):
        if endpoint == "/users/me/messages/send":
            captured.update(json_data)
            return {"id": "sent-1", "threadId": "thread-1"}
        raise AssertionError(f"unexpected request {endpoint}")

    with patch.object(gmail_client, "get_message", AsyncMock(return_value=original_message)):
        with patch.object(gmail_client, "_make_request", side_effect=fake_request):
            await gmail_client.reply_email(
                message_id="orig-1",
                body="Merci, c'est noté — à très bientôt !",
            )

    # Decode the exact bytes Gmail would deliver
    raw = captured["raw"]
    padding = len(raw) % 4
    if padding:
        raw += "=" * (4 - padding)
    parsed = email_lib.message_from_bytes(base64.urlsafe_b64decode(raw))
    decoded_body = parsed.get_payload(decode=True).decode("utf-8")

    assert "Merci, c'est noté — à très bientôt !" in decoded_body
    assert "> Voici l'échéance prévue : début août." in decoded_body
    assert "Paul Lemoine" in decoded_body  # quoted attribution line
    assert captured["threadId"] == "thread-1"
    # Subject is RFC 2047-encoded (non-ASCII) — decode before asserting
    from email.header import decode_header

    subject_decoded = "".join(
        part.decode(enc or "ascii") if isinstance(part, bytes) else part
        for part, enc in decode_header(parsed["Subject"])
    )
    assert subject_decoded == "Re: Réunion budget"

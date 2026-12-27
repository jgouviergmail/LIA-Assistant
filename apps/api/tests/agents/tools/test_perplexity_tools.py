"""
Tests for Perplexity tools.

LOT 10: Tests for Perplexity web search integration.

Updated for APIKeyConnectorTool architecture that retrieves user-specific
API keys from the database via ToolDependencies.

Updated for UnifiedToolOutput format with Data Registry support
(registry_enabled=True on both tools).
"""

import inspect
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from langgraph.prebuilt.tool_node import ToolRuntime

from src.core.config import settings
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.perplexity_client import PerplexityClient
from src.domains.connectors.schemas import APIKeyCredentials
from tests.helpers.runtime_context import make_tool_runtime


def create_mock_perplexity_client() -> AsyncMock:
    """A PerplexityClient mock that has exactly the real client's surface.

    No instance attribute is added by hand: the tools used to read a
    ``user_language`` this mock invented after the real client had lost it,
    so every test passed while every real call failed (ADR-323 review). The
    person's clock and language come from the runtime, never the client.
    """
    from src.domains.connectors.clients.perplexity_client import PerplexityClient

    return AsyncMock(spec=PerplexityClient)


def create_mock_api_key_dependencies(
    api_key_credentials: APIKeyCredentials | None = None,
) -> MagicMock:
    """Create a mock ToolDependencies for API key connectors.

    Args:
        api_key_credentials: Credentials to return from get_api_key_credentials.
            If None, simulates disabled connector.
    """
    mock_deps = MagicMock()

    # Mock connector service with get_api_key_credentials
    mock_connector_service = MagicMock()
    mock_connector_service.get_api_key_credentials = AsyncMock(return_value=api_key_credentials)
    mock_deps.get_connector_service = AsyncMock(return_value=mock_connector_service)

    # Mock db property
    mock_deps.db = MagicMock()

    return mock_deps


def create_mock_runtime(user_id: str) -> ToolRuntime:
    """The runtime the graph injects, carrying a real typed context (ADR-231).

    It used to be an autospec mock whose ``context`` was ``{}`` and whose
    identity sat in ``configurable``. Both halves are now wrong: the tool layer
    reads the acting user from the typed context, and a plain dict is not one.
    """
    mock_store = MagicMock()
    mock_store.get = MagicMock(return_value=None)
    mock_store.put = MagicMock()
    return make_tool_runtime(
        user_id=user_id,
        configurable={"thread_id": f"test_thread_{user_id[:8]}"},
        store=mock_store,
        state={},
        tool_call_id="test_call_id",
    )


class TestPerplexitySearchTool:
    """Tests for perplexity_search_tool with APIKeyConnectorTool architecture."""

    @pytest.fixture
    def mock_credentials(self) -> APIKeyCredentials:
        """Create mock API key credentials."""
        return APIKeyCredentials(
            api_key="pplx-test-api-key-12345",
            key_name="Test Key",
        )

    @pytest.fixture
    def user_id(self) -> str:
        """Generate test user ID."""
        return str(uuid4())

    @pytest.mark.asyncio
    async def test_the_tool_s_client_runs_at_the_configured_depth(
        self, mock_credentials, user_id, monkeypatch
    ):
        """The depth of a search is the instance's setting, handed to the client as built."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        monkeypatch.setattr(settings, "perplexity_search_effort", "low")

        client = _perplexity_search_tool_impl.create_client(mock_credentials, UUID(user_id))
        try:
            assert client.effort == "low"
        finally:
            await client.close()

    @pytest.mark.asyncio
    async def test_search_success(self, mock_credentials, user_id):
        """Test successful web search with user's API key."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        # Create mock client
        mock_client = create_mock_perplexity_client()
        mock_client.search = AsyncMock(
            return_value={
                "answer": "AI developments include LLMs and multimodal models.",
                "citations": ["https://example.com/ai-news"],
                "query": "Latest AI developments",
                "model": "sonar",
            }
        )

        # Create mock dependencies
        mock_deps = create_mock_api_key_dependencies(
            api_key_credentials=mock_credentials,
        )

        # Create runtime
        runtime = create_mock_runtime(user_id)

        # Patch get_dependencies to return our mock deps
        # AND patch create_client to return our mock client
        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            original_create_client = _perplexity_search_tool_impl.create_client
            _perplexity_search_tool_impl.create_client = lambda creds, uid: mock_client

            try:
                result = await _perplexity_search_tool_impl.execute(
                    runtime,
                    query="Latest AI developments",
                )

                # Verify UnifiedToolOutput format (Data Registry mode)
                assert isinstance(result, UnifiedToolOutput)
                assert result.success is True
                assert (
                    "AI developments include LLMs and multimodal models." in result.summary_for_llm
                )
                assert len(result.registry_updates) == 1
                # Verify registry item
                registry_item = list(result.registry_updates.values())[0]
                assert (
                    registry_item.payload["answer"]
                    == "AI developments include LLMs and multimodal models."
                )
                assert registry_item.payload["citations"] == ["https://example.com/ai-news"]
                assert registry_item.payload["model"] == "sonar"
                # The vendor's Agent API hands back an answer and its sources, nothing else:
                # the item carries what was received, under no key nothing fills.
                assert set(registry_item.payload) == {
                    "query",
                    "answer",
                    "citations",
                    "model",
                    "source",
                    "type",
                }
            finally:
                _perplexity_search_tool_impl.create_client = original_create_client

    @pytest.mark.asyncio
    async def test_search_with_recency_filter(self, mock_credentials, user_id):
        """Test search with recency filter."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        mock_client = create_mock_perplexity_client()
        mock_client.search = AsyncMock(
            return_value={
                "answer": "Stock news from today",
                "citations": [],
                "query": "Stock market news",
                "model": "sonar",
            }
        )

        mock_deps = create_mock_api_key_dependencies(api_key_credentials=mock_credentials)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            original_create_client = _perplexity_search_tool_impl.create_client
            _perplexity_search_tool_impl.create_client = lambda creds, uid: mock_client

            try:
                result = await _perplexity_search_tool_impl.execute(
                    runtime,
                    query="Stock market news",
                    recency="day",
                )

                # Verify UnifiedToolOutput format (Data Registry mode)
                assert isinstance(result, UnifiedToolOutput)
                assert result.success is True
                assert "Stock news from today" in result.summary_for_llm
                # Verify recency filter was passed
                mock_client.search.assert_called_once()
                call_args = mock_client.search.call_args
                assert call_args.kwargs["search_recency_filter"] == "day"
                # A mock takes anything: what the tool passes is held to what the
                # client takes (the vendor's Agent API has no related questions).
                taken = set(inspect.signature(PerplexityClient.search).parameters)
                assert set(call_args.kwargs) <= taken
            finally:
                _perplexity_search_tool_impl.create_client = original_create_client

    @pytest.mark.asyncio
    async def test_search_connector_not_activated(self, user_id):
        """Test handling when connector is not activated."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        # No credentials = connector not activated
        mock_deps = create_mock_api_key_dependencies(api_key_credentials=None)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            result = await _perplexity_search_tool_impl.execute(
                runtime,
                query="Test query",
            )

            assert isinstance(result, UnifiedToolOutput)
            assert result.success is False
            assert result.error_code == ToolErrorCode.CONNECTOR_NOT_ACTIVATED
            assert "Perplexity" in result.message

    @pytest.mark.asyncio
    async def test_search_api_error(self, mock_credentials, user_id):
        """Test handling of API errors."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        mock_client = create_mock_perplexity_client()
        mock_client.search = AsyncMock(side_effect=Exception("API Error"))

        mock_deps = create_mock_api_key_dependencies(api_key_credentials=mock_credentials)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            original_create_client = _perplexity_search_tool_impl.create_client
            _perplexity_search_tool_impl.create_client = lambda creds, uid: mock_client

            try:
                result = await _perplexity_search_tool_impl.execute(
                    runtime,
                    query="Test query",
                )

                # A registry tool fails by RETURNING a typed failure the one
                # success predicate reads (ADR-303) — never a JSON string, which
                # read as a success — classified by the ToolErrorCode taxonomy.
                assert isinstance(result, UnifiedToolOutput)
                assert result.success is False
                assert result.error_code == "INTERNAL_ERROR"
            finally:
                _perplexity_search_tool_impl.create_client = original_create_client


class TestPerplexityAskTool:
    """Tests for perplexity_ask_tool with APIKeyConnectorTool architecture."""

    @pytest.fixture
    def mock_credentials(self) -> APIKeyCredentials:
        """Create mock API key credentials."""
        return APIKeyCredentials(
            api_key="pplx-test-api-key-12345",
            key_name="Test Key",
        )

    @pytest.fixture
    def user_id(self) -> str:
        """Generate test user ID."""
        return str(uuid4())

    @pytest.mark.asyncio
    async def test_ask_success(self, mock_credentials, user_id):
        """Test successful question answering with user's API key."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_ask_tool_impl

        mock_client = create_mock_perplexity_client()
        mock_client.ask = AsyncMock(
            return_value={
                "answer": "REST API design involves resources, HTTP methods, and status codes.",
                "citations": ["https://restfulapi.net"],
                "question": "Best practices for REST API design",
                "model": "sonar",
            }
        )

        mock_deps = create_mock_api_key_dependencies(api_key_credentials=mock_credentials)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            original_create_client = _perplexity_ask_tool_impl.create_client
            _perplexity_ask_tool_impl.create_client = lambda creds, uid: mock_client

            try:
                result = await _perplexity_ask_tool_impl.execute(
                    runtime,
                    question="Best practices for REST API design",
                )

                # Verify UnifiedToolOutput format (Data Registry mode)
                assert isinstance(result, UnifiedToolOutput)
                assert result.success is True
                assert "REST API design involves resources" in result.summary_for_llm
                assert len(result.registry_updates) == 1
                # Verify registry item
                registry_item = list(result.registry_updates.values())[0]
                assert (
                    registry_item.payload["answer"]
                    == "REST API design involves resources, HTTP methods, and status codes."
                )
                assert registry_item.payload["citations"] == ["https://restfulapi.net"]
            finally:
                _perplexity_ask_tool_impl.create_client = original_create_client

    @pytest.mark.asyncio
    async def test_ask_with_context(self, mock_credentials, user_id):
        """Test question with custom context."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_ask_tool_impl

        mock_client = create_mock_perplexity_client()
        mock_client.ask = AsyncMock(
            return_value={
                "answer": "Medical treatment options include...",
                "citations": [],
                "question": "Treatment options",
                "model": "sonar",
            }
        )

        mock_deps = create_mock_api_key_dependencies(api_key_credentials=mock_credentials)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            original_create_client = _perplexity_ask_tool_impl.create_client
            _perplexity_ask_tool_impl.create_client = lambda creds, uid: mock_client

            try:
                result = await _perplexity_ask_tool_impl.execute(
                    runtime,
                    question="Treatment options",
                    context="medical",
                )

                # Verify UnifiedToolOutput format (Data Registry mode)
                assert isinstance(result, UnifiedToolOutput)
                assert result.success is True
                assert "Medical treatment options include" in result.summary_for_llm
                assert "medical" in result.summary_for_llm  # Context in summary
                # Verify registry item has context
                registry_item = list(result.registry_updates.values())[0]
                assert registry_item.payload["context"] == "medical"
                # Verify system prompt was built with context
                mock_client.ask.assert_called_once()
                call_args = mock_client.ask.call_args
                assert "medical" in call_args.kwargs["system_prompt"]
            finally:
                _perplexity_ask_tool_impl.create_client = original_create_client

    @pytest.mark.asyncio
    async def test_ask_connector_not_activated(self, user_id):
        """Test handling when connector is not activated."""
        from src.domains.agents.tools.perplexity_tools import _perplexity_ask_tool_impl

        mock_deps = create_mock_api_key_dependencies(api_key_credentials=None)
        runtime = create_mock_runtime(user_id)

        with patch(
            "src.domains.agents.tools.base.get_dependencies",
            return_value=mock_deps,
        ):
            result = await _perplexity_ask_tool_impl.execute(
                runtime,
                question="Test question",
            )

            assert isinstance(result, UnifiedToolOutput)
            assert result.success is False
            assert result.error_code == ToolErrorCode.CONNECTOR_NOT_ACTIVATED
            assert "Perplexity" in result.message


class TestThePersonsClock:
    """The date line Perplexity is told is the PERSON's, in their language.

    The client is built from the API key alone. The tools used to read a
    timezone and a language off it — always « UTC », and a language attribute
    the client had lost — so every real call failed while the mocks, which
    invented the attribute, passed (ADR-323 review).
    """

    @pytest.mark.asyncio
    async def test_search_is_told_the_persons_timezone_in_their_language(self) -> None:
        from src.core.i18n_dates import get_day_name
        from src.domains.agents.tools.perplexity_tools import _perplexity_search_tool_impl

        mock_client = create_mock_perplexity_client()
        mock_client.search = AsyncMock(
            return_value={
                "answer": "ok",
                "citations": [],
                "query": "q",
                "model": "sonar",
            }
        )
        runtime = make_tool_runtime(
            user_id=str(uuid4()),
            timezone="Asia/Tokyo",
            language="de",
            store=MagicMock(get=MagicMock(return_value=None), put=MagicMock()),
            state={},
            tool_call_id="test_call_id",
        )
        deps = create_mock_api_key_dependencies(
            api_key_credentials=APIKeyCredentials(api_key="pplx-test", key_name="Test Key")
        )

        with (
            patch("src.domains.agents.tools.base.get_dependencies", return_value=deps),
            patch.object(
                _perplexity_search_tool_impl, "create_client", lambda creds, uid: mock_client
            ),
        ):
            result = await _perplexity_search_tool_impl.execute(runtime, query="q")

        assert result.success is True
        prompt = mock_client.search.call_args.kwargs["system_prompt"]
        assert prompt.endswith("(Asia/Tokyo)")
        assert any(get_day_name(day, "de") in prompt for day in range(7))

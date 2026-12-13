"""Tests for user MCP session context manager and setup/cleanup functions."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.context import UserMCPToolsContext, user_mcp_tools_ctx
from src.infrastructure.mcp.user_context import (
    cleanup_user_mcp_tools,
    setup_user_mcp_tools,
    user_mcp_session,
)

pytestmark = pytest.mark.usefixtures("isolated_mcp_embedding_boundaries")


def _adapter_double(name: str) -> MagicMock:
    """An adapter double that honours the production contract a turn checks:
    its call goes through the effect gate, under its own name (spec D3)."""
    from src.domains.agents.effects.runtime import gated

    async def _call(**_: object) -> None:
        return None

    double = MagicMock()
    double.name = name
    double.coroutine = gated(name, _call)
    return double


@pytest.fixture(autouse=True)
def _fresh_vector_cache() -> Iterator[None]:
    """A test never reads vectors another test cached per worker (ADR-283 amendment)."""
    from src.domains.agents.services.tool_vectors import reset_server_vector_cache

    reset_server_vector_cache()
    yield
    reset_server_vector_cache()


@pytest.fixture(autouse=True)
def _short_sessions() -> Iterator[None]:
    """The servers are read, and a refreshed envelope written, in short
    sessions of their own (ADR-304) — none of them on the turn's session."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[MagicMock]:
        yield MagicMock()

    with patch("src.infrastructure.database.session.get_db_context", _session):
        yield


class TestSetupUserMCPTools:
    """Tests for setup_user_mcp_tools standalone function."""

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    async def test_disabled_returns_none(self, mock_settings) -> None:
        """Should return None immediately when feature is disabled."""
        mock_settings.mcp_user_enabled = False
        token = await setup_user_mcp_tools(uuid4())
        assert token is None

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    async def test_no_servers_returns_none(self, mock_repo_cls, mock_settings) -> None:
        """Should return None when user has no active servers."""
        mock_settings.mcp_user_enabled = True
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[])
        mock_repo_cls.return_value = mock_repo

        token = await setup_user_mcp_tools(uuid4())
        assert token is None

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    async def test_pool_not_initialized_returns_none(
        self, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should return None when pool is not initialized."""
        mock_settings.mcp_user_enabled = True
        mock_repo = AsyncMock()
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Test"
        server.url = "https://example.com"
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo
        mock_get_pool.return_value = None

        token = await setup_user_mcp_tools(uuid4())
        assert token is None

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_server_connect_failure_is_resilient(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should skip server on connection failure without raising."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Failing Server"
        server.url = "https://fail.example.com"
        server.auth_type = "none"
        server.credentials_encrypted = None
        server.timeout_seconds = 30
        server.hitl_required = None

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(side_effect=RuntimeError("connection refused"))
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        # Should NOT raise — failure is logged and skipped
        token = await setup_user_mcp_tools(uuid4())
        assert token is None  # No tools available → no ContextVar set

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_a_paused_server_is_skipped_quietly(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Point 29: a paused server is a known state, not a new failure — one
        info line per turn, never a warning with a traceback."""
        from src.infrastructure.mcp.rate_limit import MCPServerPausedError

        mock_settings.mcp_user_enabled = True
        server = MagicMock(
            user_id=uuid4(),
            id=uuid4(),
            url="https://down.example.com",
            timeout_seconds=30,
            managed_by=None,
        )
        server.name = "Down Server"
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(side_effect=MCPServerPausedError(42))
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        with patch("src.infrastructure.mcp.user_context.logger") as logger:
            token = await setup_user_mcp_tools(uuid4())

        assert token is None
        logger.warning.assert_not_called()
        (call,) = [c for c in logger.info.call_args_list if c.args[0] == "user_mcp_server_paused"]
        assert call.kwargs["retry_in_seconds"] == 42

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    async def test_sets_context_var(
        self, mock_manifest, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should set ContextVar when tools are discovered."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Good Server"
        server.url = "https://good.example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.tool_embeddings_cache = None
        server.iterative_mode = False

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "test_tool", "description": "Test", "input_schema": {}},
        ]

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        mock_manifest.return_value = MagicMock()

        user_id = uuid4()

        token = await setup_user_mcp_tools(user_id)
        try:
            assert token is not None
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None
            assert len(ctx.tool_instances) == 1
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    async def test_loads_server_descriptions(
        self, mock_manifest, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should populate server_descriptions from domain_description."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "HuggingFace"
        server.url = "https://hf.example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = "Search ML models on HuggingFace Hub"
        server.tool_embeddings_cache = None
        server.iterative_mode = False

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "hub_search", "description": "Search HF Hub", "input_schema": {}},
        ]

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        mock_manifest.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        try:
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None
            assert "HuggingFace" in ctx.server_descriptions
            description = ctx.server_descriptions["HuggingFace"]
            assert description.startswith("Search ML models on HuggingFace Hub")
            assert "hub_search" in description
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    async def test_rekeys_embeddings_to_adapter_names(
        self, mock_manifest, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should re-key embeddings from raw MCP names to adapter names."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "TestServer"
        server.url = "https://example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.iterative_mode = False
        # Embeddings stored by raw MCP tool name, in the envelope this model wrote
        from src.domains.agents.services.tool_embeddings_envelope import wrap_server_cache

        server.tool_embeddings_cache = wrap_server_cache(
            {"hub_search": {"description": [0.1, 0.2], "keywords": [[0.3, 0.4]]}},
            tool_metadata=[{"name": "hub_search", "description": "Search", "input_schema": {}}],
            server_name="TestServer",
        )

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        # The envelope is read ALONE, never from the listed row (ADR-283 amendment).
        mock_repo.get_tool_embeddings_cache = AsyncMock(return_value=server.tool_embeddings_cache)
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "hub_search", "description": "Search", "input_schema": {}},
        ]

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        # The adapter's name will be the prefixed version
        adapter_name = f"mcp_user_{str(server.id)[:8]}_hub_search"
        adapter_mock = _adapter_double(adapter_name)
        mock_manifest.return_value = MagicMock()

        from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter

        with patch.object(UserMCPToolAdapter, "from_discovered_tool", return_value=adapter_mock):
            token = await setup_user_mcp_tools(uuid4())
            try:
                ctx = user_mcp_tools_ctx.get()
                assert ctx is not None
                # Embeddings should be re-keyed from "hub_search" to adapter_name,
                # in their compact form (float32 arrays), the envelope read once.
                assert adapter_name in ctx.tool_embeddings
                assert ctx.tool_embeddings[adapter_name]["description"].tolist() == pytest.approx(
                    [0.1, 0.2]
                )
                assert ctx.tool_embeddings[adapter_name]["keywords"].shape == (1, 2)
                mock_repo.get_tool_embeddings_cache.assert_awaited_once_with(server.id)
                mock_repo.update.assert_not_awaited()
            finally:
                cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("stored", "reason"),
        [
            ({"hub_search": {"description": [0.1, 0.2], "keywords": []}}, "legacy_shape"),
            (
                {
                    "embedding_model": "models/old-embedder:384",
                    "tools": {"hub_search": {"description": [0.1, 0.2], "keywords": []}},
                },
                "model_changed",
            ),
        ],
    )
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    @patch("src.domains.agents.services.tool_selector.compute_tool_embeddings")
    async def test_a_stale_cache_is_recomputed_and_persisted_on_the_turn(
        self,
        mock_compute,
        mock_manifest,
        mock_build_auth,
        mock_get_pool,
        mock_repo_cls,
        mock_settings,
        stored,
        reason,
    ) -> None:
        """A cache of another model (or of the legacy shape) is never handed to
        the ranking — measured 2026-09-20, 384-d rows scored 0 against 1 536-d
        queries in silence — it is recomputed from the tools just fetched and
        persisted in the envelope, so the row heals on the person's next turn."""
        from src.domains.agents.services.tool_embeddings_envelope import wrap_server_cache

        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "TestServer"
        server.url = "https://example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.iterative_mode = False
        server.tool_embeddings_cache = stored
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo.get_tool_embeddings_cache = AsyncMock(return_value=stored)
        mock_repo_cls.return_value = mock_repo
        entry = MagicMock()
        entry.tools = [{"name": "hub_search", "description": "Search", "input_schema": {}}]
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        fresh = {"hub_search": {"description": [0.5] * 4, "keywords": []}}
        mock_compute.return_value = fresh
        # The envelope is written on a fresh read of the row (ADR-304).
        mock_repo.get_by_id = AsyncMock(return_value=server)
        adapter_name = f"mcp_user_{str(server.id)[:8]}_hub_search"
        adapter_mock = _adapter_double(adapter_name)
        mock_manifest.return_value = MagicMock()

        from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter

        with patch.object(UserMCPToolAdapter, "from_discovered_tool", return_value=adapter_mock):
            token = await setup_user_mcp_tools(uuid4())
            try:
                ctx = user_mcp_tools_ctx.get()
                assert ctx is not None
                assert ctx.tool_embeddings[adapter_name]["description"].tolist() == pytest.approx(
                    [0.5] * 4
                )
            finally:
                cleanup_user_mcp_tools(token)
        mock_compute.assert_awaited_once_with(tool_metadata=entry.tools, server_name="TestServer")
        mock_repo.update.assert_awaited_once_with(
            server,
            {
                "tool_embeddings_cache": wrap_server_cache(
                    fresh, tool_metadata=entry.tools, server_name="TestServer"
                )
            },
        )

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    @patch("src.domains.agents.services.tool_selector.compute_tool_embeddings")
    async def test_a_refresh_that_fails_leaves_the_tools_unranked_and_the_turn_alive(
        self,
        mock_compute,
        mock_manifest,
        mock_build_auth,
        mock_get_pool,
        mock_repo_cls,
        mock_settings,
    ) -> None:
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "TestServer"
        server.url = "https://example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.iterative_mode = False
        server.tool_embeddings_cache = {"hub_search": {"description": [0.1, 0.2], "keywords": []}}
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo
        entry = MagicMock()
        entry.tools = [{"name": "hub_search", "description": "Search", "input_schema": {}}]
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        mock_compute.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")
        adapter_mock = _adapter_double(f"mcp_user_{str(server.id)[:8]}_hub_search")
        mock_manifest.return_value = MagicMock()

        from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter

        with patch.object(UserMCPToolAdapter, "from_discovered_tool", return_value=adapter_mock):
            token = await setup_user_mcp_tools(uuid4())
            try:
                ctx = user_mcp_tools_ctx.get()
                assert ctx is not None
                assert adapter_mock.name in ctx.tool_instances
                assert ctx.tool_embeddings == {}
            finally:
                cleanup_user_mcp_tools(token)
        mock_repo.update.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_iterative_mode_registers_task_tool(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should register a single task tool for iterative_mode servers."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Excalidraw"
        server.url = "https://mcp.excalidraw.com"
        server.timeout_seconds = 60
        server.hitl_required = None
        server.domain_description = "Interactive diagram creation"
        server.tool_embeddings_cache = None
        server.iterative_mode = True

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "create_view", "description": "Create diagram", "input_schema": {}},
            {"name": "read_me", "description": "Read docs", "input_schema": {}},
        ]
        entry.reference_content = "Format reference docs"

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        user_id = uuid4()

        token = await setup_user_mcp_tools(user_id)
        try:
            assert token is not None
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None

            server_prefix = str(server.id)[:8]
            task_tool_name = f"mcp_user_{server_prefix}_task"

            # Task tool should be in instances
            assert task_tool_name in ctx.tool_instances

            # Individual tools should also be in instances (for ReAct agent)
            individual_tools = [
                k
                for k in ctx.tool_instances
                if k.startswith(f"mcp_user_{server_prefix}_") and k != task_tool_name
            ]
            assert len(individual_tools) == 2  # create_view + read_me

            # Only one manifest (the task tool), not individual tools
            assert len(ctx.tool_manifests) == 1
            assert ctx.tool_manifests[0].name == task_tool_name

            # Its sub-agent calls read_me itself: no reference for the planner
            # (spec 2026-10-21 §5.5b).
            assert ctx.server_reference_sources == {}
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_iterative_task_tool_instance_speaks_the_domain(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """The BOUND instance's description must carry the server's domain and
        the exact parameter constants.

        The manifest's rich description only ever reaches the planner and the
        selector — ``bind_tools`` serializes the INSTANCE. Before this, the
        model saw ``mcp_user_<hex>_task`` described as "Execute a multi-step
        task on a user MCP server" for the user's BANK, could not connect
        "my last expenses" to it, and honestly answered "I have no access"
        (2026-09-02, ReAct-only — the pipeline never reads the instance).
        """
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = True

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Era banque"
        server.url = "https://mcp.era.app"
        server.timeout_seconds = 60
        server.hitl_required = None
        server.domain_description = "Personal finance: accounts, balances, transactions"
        server.tool_embeddings_cache = None
        server.iterative_mode = True

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "list_accounts", "description": "List accounts", "input_schema": {}},
        ]
        entry.reference_content = None

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        try:
            assert token is not None
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None

            server_prefix = str(server.id)[:8]
            instance = ctx.tool_instances[f"mcp_user_{server_prefix}_task"]

            description = instance.description
            # The domain, so the model can MATCH the user's request to it.
            assert "Personal finance: accounts, balances, transactions" in description
            assert "Era banque" in description
            # The exact constants, so the model can CALL it without guessing.
            assert server_prefix in description
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    # Read by its one reader (spec 2026-10-30 D9), not by user_context.
    @patch("src.core.config.settings.mcp_react_enabled", False)
    async def test_iterative_mode_disabled_when_react_disabled(
        self, mock_manifest, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        """Should fall back to standard mode when mcp_react_enabled=False."""
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = False

        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "TestServer"
        server.url = "https://example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.tool_embeddings_cache = None
        server.iterative_mode = True  # Enabled but mcp_react_enabled=False

        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "test_tool", "description": "Test", "input_schema": {}},
        ]
        entry.reference_content = None

        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        mock_manifest.return_value = MagicMock()

        user_id = uuid4()
        token = await setup_user_mcp_tools(user_id)
        try:
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None

            # Standard mode: individual tool registered, no task tool
            assert len(ctx.tool_instances) == 1
            server_prefix = str(server.id)[:8]
            assert f"mcp_user_{server_prefix}_task" not in ctx.tool_instances
        finally:
            cleanup_user_mcp_tools(token)


class TestResolveToolName:
    """Tests for UserMCPToolsContext.resolve_tool_name fuzzy matching."""

    def _make_ctx_with_manifests(self, names: list[str]) -> UserMCPToolsContext:
        """Create context with mock tool manifests having given names."""
        ctx = UserMCPToolsContext()
        for name in names:
            m = MagicMock()
            m.name = name
            ctx.tool_manifests.append(m)
        return ctx

    def test_exact_match(self) -> None:
        """Should return exact name when it matches."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_hub_repo_search"])
        assert (
            ctx.resolve_tool_name("mcp_user_37e4_hub_repo_search")
            == "mcp_user_37e4_hub_repo_search"
        )

    def test_strip_tool_suffix(self) -> None:
        """Should strip '_tool' suffix hallucinated by planner LLM."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_hub_repo_search"])
        assert (
            ctx.resolve_tool_name("mcp_user_37e4_hub_repo_search_tool")
            == "mcp_user_37e4_hub_repo_search"
        )

    def test_strip_action_suffix(self) -> None:
        """Should strip '_action' suffix hallucinated by planner LLM."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_space_search"])
        assert (
            ctx.resolve_tool_name("mcp_user_37e4_space_search_action")
            == "mcp_user_37e4_space_search"
        )

    def test_no_match_returns_none(self) -> None:
        """Should return None when no match found."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_hub_repo_search"])
        assert ctx.resolve_tool_name("completely_different_tool") is None

    def test_suffix_strip_no_false_positive(self) -> None:
        """Should not strip suffix if the stripped name doesn't match either."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_hub_repo_search"])
        assert ctx.resolve_tool_name("mcp_user_37e4_other_tool") is None

    def test_native_tool_unaffected(self) -> None:
        """Should return None for native tools not in user MCP context."""
        ctx = self._make_ctx_with_manifests(["mcp_user_37e4_hub_search"])
        assert ctx.resolve_tool_name("unified_web_search_tool") is None

    def test_empty_manifests(self) -> None:
        """Should return None when no manifests registered."""
        ctx = UserMCPToolsContext()
        assert ctx.resolve_tool_name("any_tool") is None

    def test_exact_match_preferred_over_fuzzy(self) -> None:
        """Exact match should be returned even if fuzzy would also match."""
        ctx = self._make_ctx_with_manifests(
            [
                "mcp_user_37e4_search",
                "mcp_user_37e4_search_tool",  # This IS a real tool name
            ]
        )
        assert ctx.resolve_tool_name("mcp_user_37e4_search_tool") == "mcp_user_37e4_search_tool"


class TestCleanupUserMCPTools:
    """Tests for cleanup_user_mcp_tools."""

    def test_cleanup_none_token_is_noop(self) -> None:
        """Should be safe to call with None token."""
        cleanup_user_mcp_tools(None)  # Should not raise

    def test_cleanup_resets_context_var(self) -> None:
        """Should reset ContextVar to None."""
        ctx = UserMCPToolsContext()
        token = user_mcp_tools_ctx.set(ctx)
        assert user_mcp_tools_ctx.get() is ctx

        cleanup_user_mcp_tools(token)
        assert user_mcp_tools_ctx.get() is None


class TestUserMCPSessionContextManager:
    """Tests for the user_mcp_session context manager wrapper."""

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    async def test_disabled_feature_yields(self, mock_settings) -> None:
        """Should yield immediately when feature disabled."""
        mock_settings.mcp_user_enabled = False
        async with user_mcp_session(uuid4()):
            # Should reach here without error
            pass

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.setup_user_mcp_tools")
    @patch("src.infrastructure.mcp.user_context.cleanup_user_mcp_tools")
    async def test_cleanup_called_on_exception(self, mock_cleanup, mock_setup) -> None:
        """Should call cleanup even when exception occurs in body."""
        mock_token = MagicMock()
        mock_setup.return_value = mock_token

        with pytest.raises(ValueError, match="test error"):
            async with user_mcp_session(uuid4()):
                raise ValueError("test error")

        mock_cleanup.assert_called_once_with(mock_token)


class TestToolRegistrationFailuresAreVisible:
    """The incident, at the level the user experienced it.

    A server declaring ``"type": ["boolean", "null"]`` — legal JSON Schema, and
    what Era Context publishes for every optional parameter — used to raise
    ``TypeError`` inside the per-tool guard. The tool was dropped, the model
    never saw it, and the user was told the assistant could not list their bank
    accounts. Nothing counted it.
    """

    @staticmethod
    def _server(*, iterative: bool):
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Era banque"
        server.url = "https://mcp.era.example"
        server.timeout_seconds = 60
        server.hitl_required = None
        server.domain_description = "Personal finance"
        server.tool_embeddings_cache = None
        server.iterative_mode = iterative
        return server

    #: The exact declaration Era Context publishes for this tool.
    ERA_TOOL = {
        "name": "accounts__list_financial_accounts",
        "description": "List all linked bank accounts and balances",
        "input_schema": {
            "type": "object",
            "properties": {
                "include_hidden": {
                    "default": False,
                    "description": "Also show hidden accounts.",
                    "type": ["boolean", "null"],
                }
            },
        },
    }

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_a_union_typed_tool_reaches_the_react_agent(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = True

        server = self._server(iterative=True)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [self.ERA_TOOL]
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        try:
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None
            name = f"mcp_user_{str(server.id)[:8]}_accounts__list_financial_accounts"
            assert name in ctx.tool_instances, "the tool the incident dropped"
            adapter = ctx.tool_instances[name]
            field = adapter.args_schema.model_json_schema()["properties"]["include_hidden"]
            assert field["anyOf"] == [{"type": "boolean"}, {"type": "null"}]
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context.UserMCPToolAdapter.from_discovered_tool")
    @patch("src.infrastructure.mcp.registration.mcp_tool_registration_failures_total")
    async def test_an_iterative_drop_is_counted(
        self,
        mock_counter,
        mock_factory,
        mock_build_auth,
        mock_get_pool,
        mock_repo_cls,
        mock_settings,
    ) -> None:
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = True
        mock_factory.side_effect = TypeError("unhashable type: 'list'")

        server = self._server(iterative=True)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [self.ERA_TOOL]
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        try:
            mock_counter.labels.assert_called_once_with(
                scope="user_iterative", error_type="TypeError"
            )
            mock_counter.labels.return_value.inc.assert_called_once()
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context.UserMCPToolAdapter.from_discovered_tool")
    @patch("src.infrastructure.mcp.registration.mcp_tool_registration_failures_total")
    async def test_a_standard_drop_is_counted_under_its_own_scope(
        self,
        mock_counter,
        mock_factory,
        mock_build_auth,
        mock_get_pool,
        mock_repo_cls,
        mock_settings,
    ) -> None:
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = False
        mock_factory.side_effect = TypeError("unhashable type: 'list'")

        server = self._server(iterative=False)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [self.ERA_TOOL]
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        try:
            mock_counter.labels.assert_called_once_with(
                scope="user_standard", error_type="TypeError"
            )
        finally:
            cleanup_user_mcp_tools(token)


class TestToolMetadataReachesTheAdapter:
    """Discovery reads ``title`` and ``annotations``; they must survive the pool
    dict, the adapter and the manifest, or the whole lot does nothing.
    """

    @staticmethod
    def _server(*, iterative: bool):
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Era banque"
        server.url = "https://mcp.era.example"
        server.timeout_seconds = 60
        server.hitl_required = False
        server.domain_description = "Personal finance"
        server.tool_embeddings_cache = None
        server.iterative_mode = iterative
        return server

    TOOLS = [
        {
            "name": "knowledge__forget",
            "description": "Forget a stored fact",
            "input_schema": {"type": "object", "properties": {}},
            "title": "Forget a fact",
            "annotations": {"read_only_hint": False, "destructive_hint": True},
        },
        {
            "name": "accounts__list_financial_accounts",
            "description": "List accounts",
            "input_schema": {"type": "object", "properties": {}},
        },
    ]

    async def _setup(self, mock_get_pool, mock_repo_cls, mock_settings, *, iterative: bool):
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = False
        mock_settings.mcp_react_enabled = iterative

        server = self._server(iterative=iterative)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = self.TOOLS
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        return server, await setup_user_mcp_tools(uuid4())

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_the_iterative_adapter_carries_the_hints(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        mock_build_auth.return_value = MagicMock()
        server, token = await self._setup(
            mock_get_pool, mock_repo_cls, mock_settings, iterative=True
        )
        try:
            ctx = user_mcp_tools_ctx.get()
            prefix = f"mcp_user_{str(server.id)[:8]}"
            destructive = ctx.tool_instances[f"{prefix}_knowledge__forget"]
            plain = ctx.tool_instances[f"{prefix}_accounts__list_financial_accounts"]
            assert destructive.annotations == {
                "read_only_hint": False,
                "destructive_hint": True,
            }
            assert plain.annotations is None
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_the_pipeline_manifest_carries_the_declared_category(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        mock_build_auth.return_value = MagicMock()
        _server, token = await self._setup(
            mock_get_pool, mock_repo_cls, mock_settings, iterative=False
        )
        try:
            ctx = user_mcp_tools_ctx.get()
            by_name = {m.name: m for m in ctx.tool_manifests}
            forget = next(m for n, m in by_name.items() if n.endswith("knowledge__forget"))
            listing = next(m for n, m in by_name.items() if n.endswith("list_financial_accounts"))
            assert forget.tool_category == "delete"
            assert listing.tool_category is None
        finally:
            cleanup_user_mcp_tools(token)


class TestAccountScopePublication:
    """``auth_type`` becomes a published affordance, per server (2026-09-02).

    A server whose credential is the USER'S OWN (oauth2, bearer, api_key)
    serves account-scoped data, and the model must read that fact where it
    reads the server's capabilities — the task tool instance, the planner
    manifest, and the sub-agent's ``{auth_context}`` variable (fed through
    ``account_scoped_prefixes``). A ``none`` server must publish NOTHING:
    claiming authentication there is an invented capability.
    """

    def _server(self, auth_type: str) -> MagicMock:
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Github"
        server.url = "https://api.githubcopilot.com/mcp/x/repos/readonly"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = "Repository search and inspection."
        server.tool_embeddings_cache = None
        server.iterative_mode = True
        server.auth_type = auth_type
        server.extra_headers = None
        return server

    async def _context_for(
        self, auth_type: str, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ):
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        mock_settings.mcp_react_enabled = True

        server = self._server(auth_type)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo_cls.return_value = mock_repo

        entry = MagicMock()
        entry.tools = [
            {"name": "search_repositories", "description": "Search repos", "input_schema": {}},
        ]
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()

        token = await setup_user_mcp_tools(uuid4())
        assert token is not None
        return server, token

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_oauth_server_publishes_account_scope(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        server, token = await self._context_for(
            "oauth2", mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
        )
        try:
            ctx = user_mcp_tools_ctx.get()
            prefix = str(server.id)[:8]
            assert prefix in ctx.account_scoped_prefixes

            instance = ctx.tool_instances[f"mcp_user_{prefix}_task"]
            assert "user's own account" in instance.description

            manifest = next(m for m in ctx.tool_manifests if m.name.endswith("_task"))
            assert "user's own account" in manifest.description
        finally:
            cleanup_user_mcp_tools(token)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_none_server_publishes_nothing(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        server, token = await self._context_for(
            "none", mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
        )
        try:
            ctx = user_mcp_tools_ctx.get()
            prefix = str(server.id)[:8]
            assert prefix not in ctx.account_scoped_prefixes

            instance = ctx.tool_instances[f"mcp_user_{prefix}_task"]
            assert "own account" not in instance.description

            manifest = next(m for m in ctx.tool_manifests if m.name.endswith("_task"))
            assert "own account" not in manifest.description
        finally:
            cleanup_user_mcp_tools(token)


class TestRegistrationFailure:
    """A server whose tools cannot be registered is absent from the turn, never fatal."""

    @staticmethod
    def _server(name: str) -> MagicMock:
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = name
        server.url = f"https://{name.lower()}.example.com"
        server.timeout_seconds = 30
        server.hitl_required = None
        server.domain_description = None
        server.tool_embeddings_cache = None
        server.iterative_mode = False
        return server

    @pytest.mark.asyncio
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    @patch("src.infrastructure.mcp.user_context._build_user_tool_manifest")
    async def test_one_failed_registration_keeps_the_other_servers(
        self, mock_manifest, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings
    ) -> None:
        from src.infrastructure.mcp import user_context

        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = True
        broken, good = self._server("Broken"), self._server("Good")
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[broken, good])
        mock_repo_cls.return_value = mock_repo
        entry = MagicMock()
        entry.tools = [{"name": "test_tool", "description": "Test", "input_schema": {}}]
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        mock_build_auth.return_value = MagicMock()
        mock_manifest.return_value = MagicMock()
        real_register = user_context._register_user_standard_server

        def register(server, *args, **kwargs):  # type: ignore[no-untyped-def]
            if server is broken:
                raise RuntimeError("unregistrable tool schema")
            return real_register(server, *args, **kwargs)

        with patch.object(user_context, "_register_user_standard_server", register):
            token = await setup_user_mcp_tools(uuid4())
        try:
            assert token is not None
            ctx = user_mcp_tools_ctx.get()
            assert ctx is not None
            assert {inst.server_id for inst in ctx.tool_instances.values()} == {good.id}
        finally:
            cleanup_user_mcp_tools(token)


class TestDisabledToolsAreNeverRegistered:
    """A tool the person switched off is absent from the run in every mode.

    It is never registered: no instance (nothing can call it), no pipeline manifest, no
    ReAct manifest, and the other tools keep the names they had — an alias is computed
    over the server's whole catalogue, never over the tools left on.
    """

    TOOLS = [
        {"name": "knowledge__forget", "description": "Forget a fact", "input_schema": {}},
        {"name": "accounts__list", "description": "List accounts", "input_schema": {}},
    ]

    @staticmethod
    def _server(*, iterative: bool) -> MagicMock:
        server = MagicMock(user_id=uuid4(), managed_by=None)
        server.id = uuid4()
        server.name = "Era banque"
        server.url = "https://mcp.era.example"
        server.timeout_seconds = 60
        server.hitl_required = False
        server.domain_description = "Personal finance"
        server.tool_embeddings_cache = None
        server.iterative_mode = iterative
        return server

    async def _setup(self, mock_get_pool, mock_repo_cls, mock_settings, *, iterative: bool):
        mock_settings.mcp_user_enabled = True
        mock_settings.mcp_hitl_required = False
        mock_settings.mcp_react_enabled = iterative
        server = self._server(iterative=iterative)
        mock_repo = AsyncMock()
        mock_repo.get_enabled_active_for_user = AsyncMock(return_value=[server])
        mock_repo.disabled_tools = AsyncMock(
            return_value={server.id: frozenset({"knowledge__forget"})}
        )
        mock_repo_cls.return_value = mock_repo
        entry = MagicMock()
        entry.tools = self.TOOLS
        entry.reference_content = None
        mock_pool = AsyncMock()
        mock_pool.get_or_connect = AsyncMock(return_value=entry)
        mock_get_pool.return_value = mock_pool
        return server, await setup_user_mcp_tools(uuid4())

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize("iterative", [False, True])
    @patch("src.infrastructure.mcp.user_context.settings")
    @patch("src.domains.user_mcp.repository.UserMCPServerRepository")
    @patch("src.infrastructure.mcp.user_context.get_user_mcp_pool")
    @patch("src.infrastructure.mcp.user_context.build_auth_for_server")
    async def test_a_switched_off_tool_is_absent_and_the_others_keep_their_names(
        self, mock_build_auth, mock_get_pool, mock_repo_cls, mock_settings, iterative: bool
    ) -> None:
        mock_build_auth.return_value = MagicMock()
        server, token = await self._setup(
            mock_get_pool, mock_repo_cls, mock_settings, iterative=iterative
        )
        try:
            ctx = user_mcp_tools_ctx.get()
            prefix = f"mcp_user_{str(server.id)[:8]}"
            assert f"{prefix}_accounts__list" in ctx.tool_instances
            assert not any(name.endswith("knowledge__forget") for name in ctx.tool_instances)
            offered = [m.name for m in ctx.tool_manifests] + list(ctx.reactive_tool_manifests)
            assert not any(name.endswith("knowledge__forget") for name in offered)
        finally:
            cleanup_user_mcp_tools(token)

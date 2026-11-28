"""
Integration tests for LangGraph PostgreSQL Checkpointer.

Tests checkpointer initialization, connection management, and state persistence.

Note: psycopg v3 async does not work on Windows' default ProactorEventLoop,
but the test suite provides a compatible SelectorEventLoop on Windows (see
``conftest.pytest_asyncio_loop_factories``), so these tests RUN on Windows
(against Testcontainers/the configured test DB). Database selection belongs
to the shared async_engine fixture, which applies
TEST_DATABASE_URL and fails if the promised database is unavailable. Collection
must not probe settings before that fixture redirects the application pools.
Run manually with: pytest tests/integration/test_checkpointer.py -v
"""

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from src.domains.conversations.checkpointer import cleanup_checkpointer, get_checkpointer

pytestmark = pytest.mark.usefixtures("async_engine")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_get_checkpointer_creates_instance() -> None:
    """Test get_checkpointer creates checkpointer instance."""
    # Reset first to ensure clean state
    await cleanup_checkpointer()

    checkpointer = await get_checkpointer()

    assert checkpointer is not None
    assert isinstance(checkpointer, AsyncPostgresSaver)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_get_checkpointer_returns_singleton() -> None:
    """Test get_checkpointer returns same instance (singleton pattern)."""
    await cleanup_checkpointer()

    checkpointer1 = await get_checkpointer()
    checkpointer2 = await get_checkpointer()

    # Should be same instance
    assert checkpointer1 is checkpointer2


@pytest.mark.asyncio
@pytest.mark.integration
async def test_cleanup_checkpointer_releases_singleton() -> None:
    """A joined cleanup releases the singleton before another is opened."""
    # Create checkpointer
    checkpointer1 = await get_checkpointer()

    # Reset
    await cleanup_checkpointer()

    # Should create new instance
    checkpointer2 = await get_checkpointer()

    # Different instances after reset
    assert checkpointer1 is not checkpointer2


@pytest.mark.asyncio
@pytest.mark.integration
async def test_checkpointer_setup_is_idempotent() -> None:
    """Test checkpointer setup can be called multiple times safely."""
    await cleanup_checkpointer()

    # Call setup multiple times
    checkpointer1 = await get_checkpointer()
    checkpointer2 = await get_checkpointer()
    checkpointer3 = await get_checkpointer()

    # All should be same instance
    assert checkpointer1 is checkpointer2
    assert checkpointer2 is checkpointer3


@pytest.mark.asyncio
@pytest.mark.integration
async def test_checkpointer_connection_string_format() -> None:
    """Test checkpointer uses correct psycopg3 connection string format."""
    await cleanup_checkpointer()

    checkpointer = await get_checkpointer()

    # Verify connection is established (connection attribute should exist)
    assert hasattr(checkpointer, "conn")
    assert checkpointer.conn is not None


# Note: Full integration tests for checkpointer state persistence
# are in tests/integration/test_agents.py since they require LangGraph

"""Opt-in external boundaries for personal MCP context and confirmation tests."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def isolated_mcp_embedding_boundaries() -> Iterator[None]:
    """Prepare real contexts without consulting instance budgets or a provider.

    Missing vectors pass the spend gate before computation. Context and
    confirmation tests own neither the quota store nor the embedding provider.
    Refresh tests replace this deterministic default at their inner computation
    seam. Preparation, vector reuse and persistence remain real.
    """
    with (
        patch(
            "src.domains.usage_limits.enforcement.spend_blocked",
            AsyncMock(return_value=False),
        ),
        patch(
            "src.domains.agents.services.tool_selector.compute_tool_embeddings",
            AsyncMock(return_value={}),
        ),
    ):
        yield

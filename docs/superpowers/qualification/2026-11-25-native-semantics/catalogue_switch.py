"""Compare skill declarations, per-turn menus and callable resolution without running a tool.

Use the API interpreter. Each invocation starts a fresh process for one deployment profile.
The synthetic account is active, has no connectors and uses the default operator switches.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID

import structlog
from dotenv import load_dotenv
from measure import API, FLAGS, ROOT, offline
from sqlalchemy.ext.asyncio import AsyncSession


@asynccontextmanager
async def account_session() -> AsyncIterator[AsyncSession]:
    """No operator override rows are present, so every fresh setting read returns None."""
    session = AsyncMock(spec=AsyncSession)
    session.scalar.return_value = None
    yield session


def enabled_switches(keys: Sequence[str]) -> dict[str, bool]:
    """The batch settings read returns the default enabled value for every supplied key."""
    return dict.fromkeys(keys, True)


async def measure(skills_enabled: bool, application_tools_enabled: bool) -> dict[str, object]:
    """Run the actual catalogue, both selectors and the shared resolver on one query."""
    sys.path.insert(0, str(API))
    sys.addaudithook(offline)
    load_dotenv(API / ".env.test", override=True)
    os.environ["OTEL_SDK_DISABLED"] = "true"
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".tmp/tiktoken")
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))
    from src.core.config import settings

    for flag in FLAGS:
        setattr(settings, flag, False)
    settings.skills_enabled = skills_enabled
    settings.application_tools_enabled = application_tools_enabled
    from src.domains.agents.registry.agent_registry import AgentRegistry, set_global_registry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    set_global_registry(registry)
    initialize_catalogue(registry)
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
    from src.domains.agents.application import discovery
    from src.domains.agents.services.react_tool_selector import ReactToolSelector
    from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService
    from src.domains.agents.services.turn_catalogue import build_turn_catalogue
    from src.domains.agents.tools.tool_resolution import resolve_tool_instance
    from src.domains.feature_switches import registry as capabilities
    from src.domains.skills.catalogue_manifests import SKILLS_BINDING_UNIT
    from src.domains.users.models import User

    skills = {
        m.name for m in registry.list_tool_manifests() if m.binding_unit == SKILLS_BINDING_UNIT
    }
    assert skills
    account = Mock(spec=User, id=UUID(int=1), is_active=True, is_deleted=False, is_superuser=False)
    with (
        patch.object(capabilities, "read_settings", AsyncMock(side_effect=enabled_switches)),
        patch.object(discovery, "get_db_context", account_session),
        patch.object(discovery, "load_actor", AsyncMock(return_value=account)),
    ):
        disabled = await capabilities.disabled_capabilities()
        offered = await build_turn_catalogue(registry, account.id, frozenset())
    assert (capabilities.PlatformCapability.SKILLS in disabled) == (not skills_enabled)
    assert (capabilities.PlatformCapability.APPLICATION_TOOLS in disabled) == (
        not application_tools_enabled
    )
    query = QueryIntelligence(
        original_query="Read a skill resource.",
        english_query="Read a skill resource.",
        immediate_intent="detail",
        immediate_confidence=1.0,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="fixture",
        primary_domain="query",
        domains=["query"],
    )
    token = request_tool_manifests_ctx.set(offered)
    try:
        # The same agent owns a regular Pipeline read outside the skills binding unit.
        assert resolve_tool_instance("local_query_engine_tool") is not None
        service = SmartCatalogueService(registry)
        ordinary = service.filter_for_intelligence(query)
        ranked = service.filter_for_intelligence(
            query, tool_selection_result={"all_scores": dict.fromkeys(skills, 1.0)}
        )
        bound, _ = ReactToolSelector().select(query, ranking=sorted(skills))
        return {
            "skills_enabled": skills_enabled,
            "application_tools_enabled": application_tools_enabled,
            "boot_declarations": sorted(skills),
            "boot_instances": sorted(skills & set(registry.list_tool_instances())),
            "turn_catalogue": sorted(skills.intersection(m.name for m in offered)),
            "pipeline_unscored": sorted(skills.intersection(ordinary.get_tool_names())),
            "pipeline_scored": sorted(skills.intersection(ranked.get_tool_names())),
            "react_bound": sorted(skills.intersection(t.name for t in bound)),
            "resolved_instances": sorted(n for n in skills if resolve_tool_instance(n) is not None),
        }
    finally:
        request_tool_manifests_ctx.reset(token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills", choices=("on", "off"), required=True)
    parser.add_argument("--application-tools", choices=("on", "off"), required=True)
    args = parser.parse_args()
    facts = asyncio.run(measure(args.skills == "on", args.application_tools == "on"))
    sys.stdout.write(json.dumps(facts, sort_keys=True) + "\n")

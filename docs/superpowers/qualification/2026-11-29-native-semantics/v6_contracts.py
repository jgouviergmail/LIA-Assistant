"""Reproduce v6 native linking observations without providers, databases or model calls.

Run with the API interpreter from the repository root and an output JSON path.
This is analysis instrumentation: it observes the current implementation and does
not declare every missing annotation a defect or every suggested link authorized.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import structlog
from dotenv import load_dotenv
from measure import API, FLAGS, ROOT, offline

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ToolManifest


def _window_contract(manifests: dict[str, ToolManifest]) -> dict[str, object]:
    """Compare both documentary manifests with the terminal window they publish."""
    from src.domains.agents.tools.text_window import window_of

    terminal = window_of("A whole short document.", 0, 1_000)
    assert terminal.next_offset is None
    nullable = {
        name: next(o.nullable for o in manifests[name].outputs if o.path == "next_offset")
        for name in ("read_document_tool", "read_user_document_tool")
    }
    return {
        "real_terminal_next_offset": terminal.next_offset,
        "declared_nullable_by_tool": nullable,
    }


async def measure() -> dict[str, object]:
    """Load native contracts and observe hints, actual projections and schema boundaries."""
    sys.path.insert(0, str(API))
    sys.addaudithook(offline)
    load_dotenv(API / ".env.test", override=True)
    os.environ["OTEL_SDK_DISABLED"] = "true"
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".tmp/tiktoken")
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))
    from src.core.config import settings

    for flag in FLAGS:
        setattr(settings, flag, True)
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.media.payloads import broadcast_payload
    from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
    from src.domains.agents.registry.agent_registry import AgentRegistry, set_global_registry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue
    from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions
    from src.domains.media.schemas import TvBroadcastResponse, TvFilmMatchResponse
    from src.domains.media.tv_genres import TvGenre
    from src.domains.shared.private_sessions import SESSION_KINDS, SessionItem

    registry = AgentRegistry()
    set_global_registry(registry)
    initialize_catalogue(registry)
    manifests = registry.list_tool_manifests()
    by_name = {m.name: m for m in manifests}
    pairs = (
        ("search_user_documents_tool", "read_user_document_tool", "document_id"),
        ("get_tv_guide_tool", "get_tv_broadcast_tool", "channel_id"),
        ("get_tv_guide_tool", "get_tv_broadcast_tool", "start_at"),
        ("get_tv_guide_tool", "get_film_details_tool", "tmdb_id"),
        ("search_films_tool", "update_watchlist_tool", "tmdb_id"),
        ("list_tickets_tool", "create_ticket_tool", "after"),
        ("list_contact_groups_tool", "create_contact_tool", "add_to_groups"),
    )
    token = request_tool_manifests_ctx.set(manifests)
    try:
        hints = {
            f"{producer}->{consumer}.{parameter}": generate_jinja2_suggestions(
                consumer, parameter, ["source"], step_tool_mapping={"source": producer}
            )
            for producer, consumer, parameter in pairs
        }
    finally:
        request_tool_manifests_ctx.reset(token)

    start = datetime(2026, 11, 29, 20, 10, tzinfo=UTC)
    source = TvBroadcastResponse(
        channel_id="fixture.fr",
        start_at=start,
        stop_at=start + timedelta(hours=2),
        title="Fixture film",
        genre=TvGenre.MOVIE,
        film=TvFilmMatchResponse(tmdb_id=42),
    )
    payload = broadcast_payload(
        source, channel="Fixture", zone=ZoneInfo("Europe/Paris"), now=start, country="FR"
    )
    resolved = ReferenceResolver().resolve_args(
        {
            "channel_id": "$steps.source.broadcasts[0].channel_id",
            "start_at": "$steps.source.broadcasts[0].start_at",
            "country": "$steps.source.broadcasts[0].country",
        },
        {"source": {"broadcasts": [payload]}},
    )
    tool = registry.get_tool_instance("get_tv_broadcast_tool")
    assert tool is not None
    validated = tool.tool_call_schema.model_validate(resolved).model_dump(mode="json")
    assert validated["channel_id"] == source.channel_id
    assert validated["start_at"] == start.isoformat()
    assert validated["country"] == "FR"
    assert payload["start_local"] == "21:10"
    empty_match = broadcast_payload(
        source.model_copy(update={"film": None}),
        channel="Fixture",
        zone=ZoneInfo("Europe/Paris"),
        now=start,
        country="FR",
    )
    assert empty_match["film"] is None
    declared = {o.path for o in by_name["get_tv_guide_tool"].outputs}
    missing = sorted(key for key in payload if f"broadcasts[].{key}" not in declared)
    return {
        "link_hints": hints,
        "broadcast_projection": {
            "explicit_reference_reaches_callable_schema": validated,
            "start_local": payload["start_local"],
            "start_at": payload["start_at"],
            "stop_at": payload["stop_at"],
            "guide_zone": payload["zone"],
            "unknown_match_is_none": empty_match["film"] is None,
            "payload_top_level_keys_without_exact_manifest_path": missing,
        },
        "window_contract": _window_contract(by_name),
        "private_summary_boundary": {
            "declared_kinds": SESSION_KINDS,
            "allowed_fields": sorted(SessionItem.__dataclass_fields__),
            "note": "No claim about every private-domain consumer is made by this type census.",
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.write_text(
        json.dumps(asyncio.run(measure()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

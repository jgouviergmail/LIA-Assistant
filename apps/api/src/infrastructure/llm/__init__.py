"""
LLM Infrastructure.
Factory and providers for Large Language Models (OpenAI, etc.).

Phase 6 - LLM Observability:
    - get_llm(): Factory with automatic Langfuse callback attachment
    - invoke_helpers: Generic utilities for instrumented LLM calls
    - instrumentation: Config-based Langfuse integration

Note: instrument_node/instrument_tool decorators removed (unused, 2025-11-07); the
LLM-as-judge evaluation pipeline removed with its slot (no caller, ADR-107 amendment
2026-12-04 (b)); ``invoke_sync_with_instrumentation`` removed (no caller, and a
synchronous model call has no place on an async path: ADR-107 amendment 2026-12-22).
"""

from src.infrastructure.llm.factory import get_llm

# Phase 6 - LLM Observability exports
from src.infrastructure.llm.instrumentation import (
    create_instrumented_config,
    enrich_config_with_callbacks,
    extract_session_user_from_state,
)
from src.infrastructure.llm.invoke_helpers import (
    create_instrumented_config_from_node,
    invoke_with_instrumentation,
)

__all__ = [
    # Core factory
    "get_llm",
    # Phase 6 - Instrumentation utilities
    "create_instrumented_config",
    "enrich_config_with_callbacks",
    "extract_session_user_from_state",
    "create_instrumented_config_from_node",
    "invoke_with_instrumentation",
]

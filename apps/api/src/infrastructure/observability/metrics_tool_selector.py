"""Readiness of the semantic tool selector (ADR-163 amendment 2026-11-26).

A worker whose selector does not hold the tool catalogue's embeddings ranks no
tool: the planner gets no domain scores and the ReAct loop binds by fallback, while
every answer still flows. It recovers in the background
(``domains/agents/services/tool_selector_recovery.py``); this gauge says whether
every live worker has, and ``SemanticToolSelectorNotReady`` reads it.
"""

from __future__ import annotations

from prometheus_client import Gauge

#: 1 once this worker's selector holds the embeddings, 0 before and after a reset.
#: Exported as the least ready LIVE worker (``livemin``): one degraded worker reads
#: 0, and a worker that died leaves with its value
#: (``process_memory.reap_dead_worker_series``).
semantic_tool_selector_ready = Gauge(
    "semantic_tool_selector_ready",
    "Whether the semantic tool selector holds the tool catalogue embeddings "
    "(1 ready, 0 not), for the least ready live API worker",
    multiprocess_mode="livemin",
)

# LangGraph troubleshooting guides

Six troubleshooting guides for the agent graph, written during phase 2.5 (November 2025).

**No alert rule carries the names these guides quote** (`LangGraph…`): they are pages to read
when a symptom shows, not runbooks an alert opens. The alerts that can fire, each with its
runbook, are in [the runbook index](../README.md). This summary lists only what exists: the
alert tables, the escalation paths and the diagnostic script it used to announce were never
built, and it no longer announces them.

## The six guides

| When | Guide |
|------|-------|
| The graph's success rate drops | [low-success-rate.md](./low-success-rate.md) |
| The graph's latency rises | [high-latency.md](./high-latency.md) |
| The graph's error rate rises | [high-error-rate.md](./high-error-rate.md) |
| A run reaches the recursion limit | [recursion-error.md](./recursion-error.md) |
| Several of these signals degrade together | [system-degraded.md](./system-degraded.md) |
| The graph's state grows | [state-size-critical.md](./state-size-critical.md) |

## Dashboard

« 15 - LangGraph Framework Deep Dive » (`/d/15-langgraph-deep`), described in
[GRAFANA_DASHBOARDS.md](../../technical/GRAFANA_DASHBOARDS.md).

## Useful Prometheus queries

```promql
# Graph success rate over the last 5 minutes
(
  sum(rate(langgraph_graph_executions_total{status="success"}[5m]))
  /
  sum(rate(langgraph_graph_executions_total[5m]))
) * 100

# Graph P95 latency
histogram_quantile(0.95,
  sum by (le) (rate(langgraph_graph_duration_seconds_bucket[5m]))
)

# Error rate
sum(rate(langgraph_graph_executions_total{status="error"}[5m]))

# The most frequent errors, by type
topk(5,
  sum by (error_type) (rate(langgraph_graph_errors_total[5m]))
)
```

## Sources

- The graph's series: [metrics_langgraph.py](../../../apps/api/src/infrastructure/observability/metrics_langgraph.py)
- Their tests: [test_metrics_langgraph.py](../../../apps/api/tests/unit/infrastructure/observability/test_metrics_langgraph.py)

---

**Last updated**: 2026-12-22 (summary reduced to what exists)

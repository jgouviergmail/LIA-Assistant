# TracesNotDelivered — Runbook

**Severity**: warning
**Component**: observability
**Impact**: spans the API produced never reach Tempo. The traces of those requests are
lost: no trace search, no log → trace link and no exemplar will find them. The application
itself is not affected.

---

## Definition

```promql
sum(increase(trace_spans_export_total{outcome="dropped"}[5m])) > 0
unless on() (max(up{job="tempo"}) == 0)
```

held for 15 minutes.

The API counts the spans of every batch its OTLP exporter is handed
(`trace_spans_export_total`, declared in
`apps/api/src/infrastructure/observability/metrics_tracing.py`): `exported`, or `dropped`
once the exporter's retries ran out (`SpanExportResult.FAILURE`) or it raised
(`CountedSpanExporter` in `apps/api/src/infrastructure/observability/tracing.py`).

- **Tempo down is not this alert**: `ObservabilityScrapeTargetMissing` says it
  (`up{job="tempo"} == 0`), and this one keeps silent meanwhile.
- **This alert** is a Tempo that answers its scrape while the API cannot hand it spans: the
  network path between the API and Tempo's OTLP gRPC port, the endpoint the API is
  configured with (`OTEL_EXPORTER_OTLP_ENDPOINT`), or a Tempo refusing the batches.
- The exporter's own log lines about an unreachable trace store are withheld from the API's
  log (`UnreachableTraceStoreFilter`, ADR-333 amendment 2026-12-26): this counter is what
  tells the loss.

Losses in every 5-minute window for 15 minutes: a Tempo restart during a deployment drops a
few minutes of spans and does not fire.

---

## Diagnosis

### 1. How many spans, since when?

```promql
sum by (outcome) (increase(trace_spans_export_total[1h]))
```

Dashboard 16 (« Meta health »), row « Observability pipeline »: « Spans the API exported
and dropped » sits beside « Spans received and refused », Tempo's side. Spans the API
dropped that Tempo never received point at the path; spans Tempo received and refused
point at Tempo.

### 2. Does the API reach Tempo?

```bash
docker exec lia-api-prod python -c "import socket; socket.create_connection(('tempo', 4317), timeout=5); print('tempo:4317 reachable')"
```

- refused or timed out: Tempo's OTLP receiver is down while its HTTP port still answers the
  scrape, or the API is not on Tempo's network — check `docker compose ps` and the networks
  of both services;
- reachable: the endpoint the API uses may not be Tempo's (`OTEL_EXPORTER_OTLP_ENDPOINT` in
  the instance's environment file: read its NAME and whether it is set, never print it).

### 3. Does Tempo refuse the batches?

```promql
sum by (reason) (rate(tempo_discarded_spans_total{job="tempo"}[5m]))
```

```bash
docker logs lia-tempo-prod --since 1h 2>&1 | grep -iE "error|refus|limit" | tail -20
```

A refusal by rate or size limit is Tempo's configuration
(`infrastructure/observability/tempo/tempo.yml`): find what produces the spans before
raising a limit.

---

## Resolution

Fix the cause (steps 2 and 3). Dropped spans do not come back; the alert resolves once a
5-minute window passes without a loss.

## References

- The exporter and its counting: `apps/api/src/infrastructure/observability/tracing.py`
- The withheld exporter lines: `apps/api/src/infrastructure/observability/logging.py`
- Tempo's configuration: `infrastructure/observability/tempo/tempo.yml`
- Decision: [ADR-333](../../architecture/ADR-333-Linked-Signals-And-A-Pipeline-That-Watches-Itself.md), amendment 2026-12-26
- Dashboard 16, row « Observability pipeline »: [GRAFANA_DASHBOARDS.md](../../technical/GRAFANA_DASHBOARDS.md)

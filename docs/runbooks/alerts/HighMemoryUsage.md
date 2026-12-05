# HighMemoryUsage - Runbook

**Severity**: Warning
**Component**: Host
**Impact**: None yet — past it the kernel swaps, then kills a process in whichever container it chooses
**SLA Impact**: No — a warning ahead of the OOM kill [OOMKillDetected](OOMKillDetected.md) would report after the fact

---

## 📊 Alert Definition

**Alert Name**: `HighMemoryUsage` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)
  > ALERT_CORE_HOST_MEMORY_PERCENT
```

Held for 15 minutes. Both series come from node-exporter. `MemAvailable` is the kernel's own
estimate of what it can still hand out without swapping: it counts the page cache it can
reclaim, so a large file cache is not a shortage.

Every container shares this memory whatever its own limit says. The core watches the other
sides of it: [ContainerMemoryNearLimit](ContainerMemoryNearLimit.md) judges each container
against its compose limit, [ApiWorkerMemoryHigh](ApiWorkerMemoryHigh.md) one API worker's heap,
[OOMKillDetected](OOMKillDetected.md) the kill itself. Only this rule adds up the sum: several
containers each well under their limit can together exhaust the host.

The in-app self-check `memory_usage` (`domains/diagnostics/checks.py`) reads the same figure
under the same name, degraded at `DIAGNOSTICS_CHECK_MEMORY_USAGE_WARN` and critical at
`DIAGNOSTICS_CHECK_MEMORY_USAGE_CRIT`: the alert and the check open one incident,
whichever observer sees it first.

**Threshold**: `ALERT_CORE_HOST_MEMORY_PERCENT`
(`infrastructure/observability/prometheus/thresholds/`) — in production, the check's degraded
value. `development.env` sets a higher one, which the dev stack loads (its own render,
`alerts-core.development.yml`, since 2026-12-04): Docker Desktop's virtual machine hands its
memory back late (98 % held 15 minutes on a working dev machine, measured 2026-12-04), so at
the production value the alert would describe the VM, not the application.

**Production baseline** (7 days to 2026-12-04, 16 GB host): median 56 %, 99th percentile 70 %,
never above 70 % for 10 minutes. One peak reached 92 % for about a minute, and the 2 GB of swap
filled during it (swap above 90 % for 116 minutes over the week). No OOM kill in the week.

**Labels**:
- `severity`: warning
- `component`: host
- `tier`: core

---

## 🔍 Symptoms

- Nothing visible at first. Then slower answers as the kernel swaps (the swap is on the same
  disk as PostgreSQL and the Prometheus TSDB), then a process killed: a container restarts,
  an API worker disappears, a sandbox run fails.
- Dashboard 03, Host row: « Host memory in use » holding high, « Host swap in use » climbing.

---

## 🎯 Possible Causes

### One container grew
The usual case. Read « Memory by container » on dashboard 03: the one whose curve rose with
the host's is the cause. In the API container, one worker loading what the others did not (a
speech recognizer, ~0.8 GB each) or leaking is what `ApiWorkerMemoryHigh` names by pid.

### Several containers at their usual ceiling at once
The observability stack (Prometheus head, Loki, Tempo), PostgreSQL under a heavy query and
the API's four workers each within their limit, summed past the host. The compose limits are
then larger together than the host: a sizing decision, not an incident.

### Something outside the containers
A process on the host itself (a backup, a package upgrade, a shell left running a build).
`docker stats` does not show it; `ps` on the host does.

---

## 🔧 Diagnosis

1. Which container holds what — dashboard 03 « Memory by container », or on the host:
   ```bash
   docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}'
   ```
   The diagnostics evidence pack collects the same breakdown (`container_memory_by_container`)
   beside the host figure and each API worker's heap.
2. What the host holds outside the containers:
   ```bash
   free -m
   ps -eo pid,rss,comm --sort=-rss | head -15
   ```
3. Whether the kernel already killed something — [OOMKillDetected](OOMKillDetected.md) fires on
   the count; the victim is named in the kernel log only:
   ```bash
   sudo journalctl -k --since "-2h" --output=short-iso | grep -i -E "out of memory|oom-kill"
   ```

---

## 🛠️ Resolution

- A container that grew: read what it holds before restarting it — a restart erases the
  evidence. For an API worker, follow [ApiWorkerMemoryHigh](ApiWorkerMemoryHigh.md).
- A sum past the host: lower what is configurable (`WEB_CONCURRENCY`, the observability
  retention sizes) or the compose limits, so that their total fits the host with room for
  the page cache. Raising the threshold hides the shortage; it does not create memory.
- A host process: stop it, and schedule it outside the busy hours.

---

## 🔗 Related

- [ContainerMemoryNearLimit](ContainerMemoryNearLimit.md) — one container against its own limit
- [ApiWorkerMemoryHigh](ApiWorkerMemoryHigh.md) — one API worker's heap
- [OOMKillDetected](OOMKillDetected.md) — the kernel killed a process
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04 (b)

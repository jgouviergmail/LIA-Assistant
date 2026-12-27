# ToolFamilyMissing - Runbook

**Severity**: Warning
**Component**: Agents
**Impact**: A family of tools does not exist for anyone: LIA answers as if it had never known how
**SLA Impact**: No — conversations work, without what the family does

---

## Alert Definition

**Alert Name**: `ToolFamilyMissing` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

**Prometheus Expression**:
```promql
max by (module) (present_over_time(tool_module_import_failures_total[5m]))
```

`for: 5m`. In production a tool module that fails to import is counted and skipped, so that one
broken family does not keep the API down; in development it stops the boot. The import happens
once per worker, at start: a rise would be read for a few minutes and forgotten. A module's
series is born with its failure and dies with the process, so its presence is the fact.

**Labels**: `severity: warning`, `component: agents`, `tier: core`, `module`

---

## Symptoms

- LIA says it cannot do something it did the day before, or does it another way.
- Nothing else: no error in the conversation, no failed turn.

---

## Diagnosis

```bash
docker logs lia-api-prod 2>&1 | \
  grep -E 'tool_module_import_failed|conditional_tool_import_failed' | tail -5
```

`tool_module_import_failed` is a module of the catalogue, `conditional_tool_import_failed` a
family behind a switch. `error_type` separates the two causes:

| `error_type` | Cause |
|---|---|
| `ModuleNotFoundError` | A package is missing from the image: added to a manifest without its lockfile, or an image built before it |
| `ImportError`, `AttributeError`, `NameError` | The release itself: a name moved or removed |
| `ValidationError`, `ValueError` | A setting the module reads at import is invalid on this instance |

Reproduce it in the running image: `docker exec lia-api-prod python -c "import <module>"`.

---

## Resolution

- A missing package: `task deps:lock`, rebuild the image, deploy.
- A defect of the release: go back to the previous one, then fix the import. The unit test
  `test_tool_registry_smoke.py` imports every tool module: if it passed, the cause is in the
  image or in the settings, not in the code.
- An invalid setting: fix `.env.prod` and recreate the API.

---

## Verification

After the restart, no `…_import_failed` line, and no series of the counter.

---

## Related

- [SemanticToolSelectorNotReady](SemanticToolSelectorNotReady.md) — the tools exist, their ranking does not
- [ServiceDown](ServiceDown.md) — the API does not start at all

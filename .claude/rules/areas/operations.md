---
paths:
  - "apps/api/src/domains/{devops,diagnostics}/**"
  - "apps/api/src/infrastructure/observability/**"
  - "apps/api/src/domains/agents/drafts/result_channel.py"
  - "infrastructure/{claude-cli,observability}/**"
  - "scripts/deploy/**"
---

# Operations and observability

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Operations: the Claude CLI on a host** (ADR-408, `docs/guides/GUIDE_DEVOPS_CLAUDE_CLI.md`): the host kit (`infrastructure/claude-cli/host`) owns the command policy and is the ONE producer of a verdict, `devops/verdict.py` its one reader; a run is a `devops_runs` row written BEFORE the host is asked, closed from the verdict and told once; an administrator closes one through `recovery.close_by_operator` alone; the credential rests nowhere on the host and no route returns it; every draft type declares its result channel (`drafts/result_channel.py`).
- **Logs carry facts, never words** (ADR-317, `docs/technical/PII_LOGGING_SECURITY.md`, `observability/pii_filter.py`): see Observability & honesty.
- **Linked signals** (ADR-333): log → trace → logs/metrics → exemplar links, the observability stack scraped on keep-lists, every dashboard (`grafana/dashboards`) on 7 days (logs/traces 4 h) behind one menu, guarded.
- **A failed model call has ONE reader** (ADR-303 amendment 2026-12-23): `observability/error_taxonomy.classify_llm_error` names it from what it CARRIES (typed overflow, the provider's code, the status, LangChain's typed classes, a timeout, the wire), never from a class's name; the metric label, `failure_kind`, a sub-loop's code and the person's sentence all derive from it, each table complete at import. A cancelled call is `cancelled`: `observability/callbacks.py` counts it as no failure and writes no failure row.
- **Diagnosis evidence** (ADR-266): the evidence pack is collected by the PUMP, per `diagnostics/evidence_recipes.EvidenceRecipe` (boot assert + CI test), fail-open source by source, a blind source named; runbooks are staged by `prepare-prod.ps1`.

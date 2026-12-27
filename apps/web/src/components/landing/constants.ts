/**
 * Centralized landing page statistics.
 * Single source of truth consumed by CosmosHero (trust badges), ProofSection
 * (animated counters + engineering proof) and JsonLd (SEO feature list).
 *
 * Verified against the codebase (2026-07):
 * - agents: a floor, shown with « + ». A domain agent is a name in the catalogue,
 *   not a compiled graph (ADR-371), so `register_agent(` no longer counts them.
 *   Re-measured 2026-12-03 (v6.1.0): 42 manifests, the same method as the tools
 *   below; News' article agent and Media's series agent joined, among others.
 *   Re-measured 2026-11-28 (v6.0.0): 39 manifests, the same method as the tools
 *   below; the Media family's two agents (TV guide, films) joined. The same
 *   method on the commit before the release gives 37 agents and 340 tools.
 *   Re-measured 2026-11-06: 38 manifests (`agent_count` of `catalogue_initialized`
 *   on dev).
 * - tools: tool manifests the running catalogue actually EXPOSES, not the count
 *   Re-measured 2026-12-27 (v7.2.0): 383 native tool manifests and 42 agent
 *   manifests, the same method; the documents' list and extraction tools and
 *   the proposed skill's two tools joined.
 *   Re-measured 2026-12-19 (v7.1.0): 379 native tool manifests and 42 agent
 *   manifests, the same method; Media's two makers tools joined (the director's
 *   films, the creator's works).
 *   Re-measured 2026-12-13 (v7.0.0): 377 native tool manifests and 42 agent
 *   manifests from initialize_catalogue in a cold, test-configured interpreter
 *   with every flag of CATALOGUE_FEATURE_FLAGS on. Joined, among others: the four
 *   Composio tools (its catalogue, connecting and disconnecting an app, choosing
 *   its tools).
 *   Re-measured 2026-12-03 (v6.1.0): 370 native tool manifests and 42 agent
 *   manifests from initialize_catalogue in a cold, test-configured interpreter
 *   with every flag of CATALOGUE_FEATURE_FLAGS on (NEWS_ENABLED included). Joined:
 *   the two News tools and the Stream and series tools of Media, among others.
 *   Re-measured 2026-11-28 (v6.0.0): 356 native tool manifests and 39 agent
 *   manifests from initialize_catalogue in a cold, test-configured interpreter
 *   with every optional native family enabled (MEDIA_ENABLED included). Joined:
 *   Media's seven tools, the five weather-alert tools, SMS sending and replying,
 *   the inbox analysis and the windowed document read.
 *   Re-measured 2026-11-16 (v5.1.0): 345 native tool manifests and 38 agent
 *   manifests from initialize_catalogue in a cold, test-configured interpreter
 *   with every optional native family enabled. Personal/admin MCP tools are
 *   excluded. Memory import, skill restore and the three writing-style tools joined.
 *   Re-measured 2026-11-14 (v5.0.0): 340 native manifests, the `tool_count` of
 *   `catalogue_initialized` on dev: the search across every discussion and
 *   the list of ticket categories joined.
 *   Re-measured 2026-11-06 (v4.4.0): 338 native manifests from
 *   initialize_catalogue in a cold interpreter with every optional native
 *   family enabled, the same figure as `tool_count` of `catalogue_initialized`
 *   on dev: the organising tools of mail, files, tasks and calendars, the
 *   invitation answer, the mailbox settings and the interactive page joined.
 *   Re-measured 2026-10-31 (v4.3.0): 323 native manifests from
 *   initialize_catalogue with every optional native family enabled in an
 *   isolated test process. Personal/admin server tools vary by instance and
 *   are excluded from this fixed native-catalogue figure.
 *   Re-measured 2026-10-22 (v3.4.0) on the Docker dev runtime: 327 registered
 *   manifests (`tool_count` of `catalogue_initialized`, 2026-10-22T05:19:15Z):
 *   the eight SMS tools (ADR-357) and the eight proactive-discussion tools
 *   (ADR-358/359) joined the catalogue. Agents were re-measured the same day:
 *   `grep -c 'register_agent(' agents.py` = 19 (the SMS agent joined), + MCP
 *   iterative + sub-agents = 21.
 *   Re-measured 2026-10-19 (v3.3.0) after DEV recreation: 311 registered
 *   manifests (`catalogue_initialized`, 2026-10-19T02:05:42Z), unchanged.
 *   Re-measured 2026-10-18 (v3.2.0) at Docker dev startup: 311 (`tool_count`
 *   of `catalogue_initialized`, 2026-10-18T13:02:32Z), unchanged.
 *   Re-measured 2026-10-16 (v3.1.0) at Docker dev startup: 311 registered
 *   manifests (`catalogue_initialized`, 2026-10-16T19:04:21Z): the seven mailbox-draft
 *   tools (ADR-344) joined the catalogue.
 *   Previous re-measure 2026-10-12 (v3.0.0) at Docker dev startup: 304 registered
 *   manifests (`catalogue_initialized`, 2026-10-12T02:32:09.503568Z).
 *   This is the instance catalogue, not the tools available to each account.
 *   Re-measured 2026-09-30 (v2.2.0) on the dev instance = 124 (`"tool_manifests": 124`
 *   in the catalogue stats at boot): `run_skill_command` (ADR-327) joined the catalogue.
 *   Previous re-measure 2026-09-25 (v1.47.4) on the dev instance = 123 (`tool_count` in
 *   the catalogue log at boot): the six assistant tools of ADR-318, the memory
 *   lookup (ADR-313) and the e-mail to oneself (ADR-314) joined the catalogue.
 *   Previous re-measure 2026-09-18 (v1.45.2) on the dev instance = 115 (`tool_count` in
 *   the catalogue log at boot): the mail-attachment read tool (ADR-296) joined
 *   the e-mail agent.
 *   Previous re-measure 2026-09-10 (v1.44.0) on the dev instance = 114 (`tool_count` in
 *   the catalogue log at boot): the six ticket manifests of the workboard
 *   (ADR-276) joined the catalogue, under a domain of their own.
 *   Previous re-measure 2026-09-03 (v1.39.0) on the dev instance = 108 (`tool_count` in the
 *   catalogue log at boot; `grep -rcE '^[A-Za-z_]+ = ToolManifest\(' src/domains/agents/`
 *   agrees): the meetings read tool (ADR-258) joined the catalogue.
 *   Re-measured 2026-08-29 (v1.37.0) on the running production instance =
 *   107 (`len(registry._tool_manifests)` after `initialize_catalogue`), up
 *   from the 102 carried since v1.30.x. FOUR of the five are drift that
 *   predates this release — the tile had not been re-measured while the
 *   diagnostics tools landed; the fifth is `run_python_tool` (ADR-249).
 *   Agents were re-measured the same day and did NOT move: the sandbox
 *   agent is a MANIFEST, not a builder, so `grep -c 'register_agent('`
 *   still returns 18 (+ MCP iterative + sub-agents = 20).
 *   of `X = ToolManifest(` declarations. Re-measured 2026-08-05 (v1.27.14) = 88,
 *   down from the 89 carried since v1.27.6 — the grep and the runtime had drifted
 *   apart and stopped measuring the same thing: production registers 88, while
 *   the grep returns 89 by counting five browser manifests that no call site in
 *   catalogue_loader.py ever registers, and missing four skill tools built by a
 *   factory rather than assigned at module level. The tile renders a raw number
 *   with no "+", so the runtime figure is the only one that cannot over-claim.
 *   Historical note — Re-measured 2026-08-02 (v1.27.6) = 89: the three CRM read capabilities
 *   (get_calls, get_open_loops, get_peer_messages), each registered in the
 *   domain whose catalogue had none (ADR-193).
 *   Previous measurement 2026-07-31 (v1.27.3) = 86. This tile renders the raw number
 *   with no "+", so an over-count is a false claim — hence the runtime
 *   cross-check rather than grep alone: production logs 344
 *   `catalogue_tool_registered` events across 4 uvicorn workers = 86 per
 *   worker, matching `grep -rcE '^[A-Za-z_]+ = ToolManifest\(' src/domains/agents/`.
 *   CORRECTED at v1.32.0: 102, down from the 105 published since v1.31.1.
 *   That 105 was 102 MEASURED plus 3 PREDICTED — three manifests a release
 *   was expected to register unconditionally (write_spreadsheet,
 *   append_document_text, create_email_filter). Measured on the v1.32.0
 *   production runtime, they are not there: `"tool_manifests": 102` on all
 *   four workers, and no `catalogue_tool_registered` event names any of the
 *   three. They are declared in `drive/catalogue_manifests.py` and
 *   `emails/settings_catalogue_manifests.py` but registered conditionally, so
 *   the running catalogue does not expose them — the same trap this comment
 *   already recorded for five browser manifests. A prediction is not a
 *   measurement, and this tile renders a raw number with no "+".
 *   The v1.31.1 note read: 102 runtime + 3 expected. The +15 over v1.30.11 is the Google API ecosystem
 *   programme: contact groups (3), availability (1), Gmail settings (3),
 *   workspace docs read+write (4), air quality / pollen (2), plus the two
 *   above. Runtime figure, never the grep — the tile renders a raw number.
 *   Previous re-measure at v1.30.11: 90 (the two peer-facing manifests added
 *   since v1.27.0 had never been carried into this tile).
 *   The +4 over the v1.25.27 measurement of 82 is the peer tool family shipped
 *   in v1.27.0 (list_peer_connections, get_peer_availability, get_peer_tasks,
 *   send_peer_message), which had never been carried into this tile.
 * - providers: ProviderType Literal in infrastructure/llm/providers/adapter.py
 *   (openai, anthropic, deepseek, perplexity, ollama, gemini, qwen)
 * - metrics: Prometheus metric definitions across src/. Since v1.38.0 this tile
 *   is a DERIVED count, not a hand-measurement: `version_surfaces.py` reads it
 *   from `scripts/audit/measure_metric_coverage.py` (AST, not a grep — a grep
 *   reads `ZoneInfo("UTC")` as an `Info` metric) and the CI guard fails on any
 *   drift. It sat at 486 against a real 490, one line below two guarded
 *   neighbours: a number next to a guarded number is the least likely one
 *   anybody re-reads. The historical traces below record how it was taken
 *   before; do not re-run the grep, run the scanner.
 *   Previous re-measure 2026-08-27
 *   (v1.32.0): `grep -rhE '= (Counter|Gauge|Histogram|Summary)\(' src` = 486,
 *   the three series of `observability/metrics_llm_config.py` — capability
 *   mismatch, unmapped agent (ADR-244) and reasoning coercion (ADR-245).
 *   Previous re-measure 2026-08-21
 *   (v1.31.1): `grep -rhE '= (Counter|Gauge|Histogram|Summary)\(' src` = 483
 *   (+3: the two push-channel counters and the Web Risk screening counter).
 *   Previous re-measure 2026-08-20
 *   (v1.30.14): `grep -rhE '= (Counter|Gauge|Histogram|Summary)\(' src` = 480
 *   (adaptive candidate evidence, consolidation census + the ADR-232/233
 *   funnels). Previous re-measure 2026-08-16 (v1.30.1): 473,
 *   the no-usage accounting counter and the cache write-skip counter (ADR-220)
 *   over the 471 of v1.29.0 (instance ceiling, administrable capabilities and
 *   demonstrator envelope, ADR-216/217/218; 466 at v1.27.7).
 * - tests: SUM of both suites, rounded DOWN (the landing renders it as "N+").
 *   Measured for v7.2.0: backend 98,834 in 5,825 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-27)
 *   + frontend 30,108 in 2,133 files (vitest list, 2026-12-27)
 *   = 128,942; rounded strictly down to 128,900.
 *   Measured for v7.1.0: backend 90,017 in 5,562 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-19)
 *   + frontend 28,424 in 2,047 files (vitest list, 2026-12-19)
 *   = 118,441; rounded strictly down to 118,400.
 *   Measured for v7.0.0: backend 88,741 in 5,463 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-13)
 *   + frontend 27,745 in 2,005 files (vitest list, 2026-12-13)
 *   = 116,486; rounded strictly down to 116,400.
 *   Measured for v6.2.1: backend 78,544 in 5,090 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-05)
 *   + frontend 26,357 in 1,923 files (vitest, 2026-12-05)
 *   = 104,901; rounded strictly down to 104,900.
 *   Measured for v6.2.0: backend 78,477 in 5,087 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-05)
 *   + frontend 26,263 in 1,917 files (vitest list, 2026-12-05)
 *   = 104,740; rounded strictly down to 104,700.
 *   Measured for v6.1.0: backend 77,496 in 5,013 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-12-03)
 *   + frontend 26,071 in 1,901 files (vitest list, 2026-12-03)
 *   = 103,567; rounded strictly down to 103,500.
 *   Measured for v6.0.0: backend 73,749 in 4,765 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-11-29)
 *   + frontend 25,399 in 1,843 files (vitest list, 2026-11-29)
 *   = 99,148; rounded strictly down to 99,100.
 *   Measured for v5.1.0: backend 67,008 in 4,343 files
 *   (pytest tests --collect-only -q --no-cov, Windows/Python 3.14, 2026-11-16)
 *   + frontend 22,436 in 1,604 files (vitest list, 2026-11-16)
 *   = 89,444; rounded strictly down to 89,400.
 *   Measured for v5.0.0: backend 65,431 collected in 4,246 files (pytest tests
 *   --collect-only -q --no-cov, 2026-11-14); frontend 22,065 tests in 1,586 files
 *   (vitest list, 2026-11-14). Combined inventory: 87,496.
 *   Measured for v4.6.0: backend 60,666 collected in 3,983 files (pytest tests
 *   --collect-only -q --no-cov, 2026-11-10); frontend 20,587 tests in 1,494 files
 *   (vitest list, 2026-11-10). Combined inventory: 81,253.
 *   Measured for v4.5.0: backend 59,486 collected in 3,895 files (pytest tests
 *   --collect-only -q --no-cov, 2026-11-07); frontend 17,682 tests in 1,446 files
 *   (vitest list, 2026-11-07). Combined inventory: 77,168.
 *   Measured for v4.4.0: backend 59,214 collected in 3,872 files (pytest tests
 *   --collect-only -q --no-cov, 2026-11-06); frontend 17,167 tests in 1,421 files
 *   (vitest list, 2026-11-06). Combined inventory: 76,381.
 *   Measured for v4.3.0: backend 56,255 collected (pytest --collect-only,
 *   2026-10-31); frontend: 15,882 collected (vitest list, 2026-11-01).
 *   Combined inventory: 72,137 -> 72000. Collection is distinct from execution.
 *   Measured for v4.2.0: backend 54,537 collected in 3,679 files (Windows, 2026-10-30)
 *   (pytest tests --collect-only -q --no-cov); frontend 15,357 tests in 1,327
 *   files (vitest list, 2026-10-30). Combined inventory: 69,894 -> 69000.
 *   Re-measured 2026-10-28 (v4.1.0): backend 54,033 collected in 3,636 files
 *   (pytest tests --collect-only -q --no-cov); frontend 15,161 tests in 1,317
 *   files (vitest list, 2026-10-28). Combined inventory: 69,194 -> 69000.
 *   Re-measured 2026-10-27 (v4.0.0): backend 53,682 collected in 3,605 files
 *   (pytest tests --collect-only -q --no-cov); frontend 14,674 tests in 1,238
 *   files (vitest list, 2026-10-26). Combined inventory: 68,356 -> 68000.
 *   Re-measured 2026-10-24 (v3.6.0): backend 53,014 collected in 3,542 files
 *   (pytest tests --collect-only -q --no-cov); frontend: 14,114 tests in 1,128
 *   files (vitest list). Combined inventory: 67,128 -> 67000.
 *   Re-measured 2026-10-23 (v3.5.1): backend 52,390 collected in 3,498 files
 *   (pytest tests --collect-only -q --no-cov); frontend coverage: 13,948 tests
 *   in 1,118 files. Combined inventory: 66,338 -> 66000 (unchanged).
 *   Re-measured 2026-10-23 (v3.5.0): backend 52,397 collected in 3,500 files
 *   (pytest tests --collect-only -q --no-cov); frontend coverage: 13,948 tests
 *   in 1,118 files. Combined inventory: 66,345 -> 66000 (unchanged).
 *   Re-measured 2026-10-22 (v3.4.0): backend 52,293 collected in 3,489 files
 *   (pytest tests --collect-only -q --no-cov); frontend coverage: 13,919 tests
 *   in 1,117 files. Combined inventory: 66,212 -> 66000.
 *   Re-measured 2026-10-19 (v3.3.0): backend 50,770 collected in 3,318 files
 *   (pytest tests --collect-only -q --no-cov); frontend coverage: 13,231 tests
 *   in 1,075 files. Combined inventory: 64,001 -> 64000.
 *   Re-measured 2026-10-18 (v3.2.0): backend 50,397 collected in 3,292 files
 *   (pytest --collect-only -q --no-cov); frontend coverage: 13,177 tests in
 *   1,066 files, for a combined inventory of 63,574 -> 63000 (unchanged).
 *   Re-measured 2026-10-17 (v3.1.1): backend 50,011 collected in 3,275 files
 *   (pytest --collect-only -q --no-cov); frontend coverage: 13,128 tests in
 *   1,062 files, for a combined inventory of 63,139 -> 63000 (unchanged).
 *   Re-measured 2026-10-16 (v3.1.0): backend 50,010 collected in 3,275 files
 *   (pytest --collect-only -q --no-cov); frontend coverage: 13,098 tests in
 *   1,061 files, for a combined inventory of 63,108 -> 63000.
 *   Re-measured 2026-10-13 (v3.0.1): backend 47,023 collected in 3,134 files
 *   (pytest --collect-only -q --no-cov); frontend coverage: 12,510 tests in
 *   1,032 files, for a combined inventory of 59,533 -> 59000 (unchanged).
 *   Re-measured 2026-10-12 (v3.0.0): backend 46,912 collected in 3,118 files;
 *   frontend coverage: 12,501 passed in 1,032 files, for a combined inventory
 *   of 59,413. Inventory is distinct from executing every suite at commit.
 *   Re-measured 2026-10-06 (v2.6.1): backend 40,039 collected
 *   (pytest --collect-only -q --no-cov, 2,315 files) + frontend 11,066 collected
 *   (892 files, collected 2026-10-06) = 51,105 -> 51000. Coverage and runtime gates qualify the snapshot.
 *   Re-measured 2026-10-05 (v2.6.0): backend 40,019 collected
 *   (pytest --collect-only -q) + frontend 11,038 collected
 *   (vitest list --json) = 51,057 -> 51000.
 *   Full coverage and runtime gates qualify these tests before publication.
 *   Re-measured 2026-10-04 (v2.5.0): backend 39 146 collected
 *   (`task test:markers`) + frontend 10 860 passing in 864 files
 *   (`task test:frontend:coverage`) = 50 006 -> 50000.
 *   Re-measured 2026-10-03 (v2.4.0): backend 38 452 collected
 *   (`task test:markers`) + frontend 10 521 passing in 841 files
 *   (`task test:frontend:coverage`) = 48 973 -> 48000 (unchanged).
 *   Re-measured 2026-09-30 (v2.2.0): backend 38 041 collected
 *   (`task test:markers`) + frontend 10 136 passing in 802 files
 *   (`task test:frontend`) = 48 177 -> 48000.
 *   Re-measured 2026-09-30 (v2.1.1): backend 37 483 collected
 *   (`task test:markers`) + frontend 10 052 passing in 796 files
 *   (`task test:frontend:coverage`) = 47 535 -> 47000.
 *   Re-measured 2026-09-29 (v2.1.0): backend 37 003 collected
 *   (`task test:markers`) + frontend 9 729 passing in 788 files
 *   (`task test:frontend:coverage`) = 46 732 -> 46000.
 *   Re-measured 2026-09-29 after JEV lots 1-3: backend 36 855 collected
 *   (`task test:markers`) + frontend 9 712 passing in 787 files
 *   (`task test:frontend:coverage`) = 46 567 -> 46000 (unchanged).
 *   Re-measured 2026-09-28 (v2.0.0): backend 36 614 collected over `tests/`
 *   (2 123 files) + frontend 9 685 passing (`task test:frontend:coverage`,
 *   781 files) = 46 299 -> 46000. The backend collection gained one contract test after
 *   the 36 613-item measurement.
 *   Re-measured 2026-09-25 (v1.47.4): backend 32 725 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 974 files) +
 *   frontend 9 160 passing (`task test:frontend:coverage`, 738 files) =
 *   41 885 -> 41000.
 *   Re-measured 2026-09-24 (v1.47.3): backend 32 106 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 937 files) +
 *   frontend 9 071 passing (`task test:frontend:coverage`, 729 files) =
 *   41 177 -> 41000.
 *   Re-measured 2026-09-24 (v1.47.2): backend 31 980 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 931 files) +
 *   frontend 8 956 passing (`task test:frontend:coverage`, 714 files) =
 *   40 936 -> 40000.
 *   Re-measured 2026-09-22 (v1.47.1): backend 30 855 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 852 files) +
 *   frontend 8 911 passing (`task test:frontend:coverage`, 712 files) =
 *   39 766 -> 39000. The frontend suite also reports skipped cases; only
 *   passing tests contribute to this conservative displayed total.
 *   Re-measured 2026-09-18 (v1.46.0): backend 30 096 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 786 files) +
 *   frontend 8 504 (`vitest list` on the HOST, 667 files) = 38 600 -> 38000.
 *   Re-measured 2026-09-17 (v1.45.1): backend 29 725 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 758 files) +
 *   frontend 8 423 (`vitest list` on the HOST, 660 files) = 38 148 -> 38000.
 *   Re-measured 2026-09-16 (v1.44.7): backend 29 284 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 722 files) +
 *   frontend 8 319 (`vitest list` on the HOST, 652 files) = 37 603 -> 37000
 *   (v1.44.6 had already shipped 37000 without a note here).
 *   Re-measured 2026-09-12 (v1.44.5): backend 28 583 collected over `tests/`
 *   (`pytest --collect-only -q`, 1 685 files) +
 *   frontend 8 314 (`vitest list` on the HOST, 651 files) = 36 897 -> 36000.
 *   Re-measured 2026-09-11 (v1.44.3): backend 28 443 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 669 files) +
 *   frontend 8 256 (`vitest list` on the HOST, 645 files) = 36 699 -> 36000.
 *   Re-measured 2026-09-11 (v1.44.2): backend 28 233 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 652 files) +
 *   frontend 8 246 (`vitest list` on the HOST, 644 files) = 36 479 -> 36000.
 *   v1.44.1 (2026-09-10) was 27 863 + 8 178 = 36 041 -> 36000, derived from
 *   the v1.44.0 measure plus the 573 + 161 its CHANGELOG entry counts.
 *   Re-measured 2026-09-10 (v1.44.0): backend 27 290 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 601 files) +
 *   frontend 8 017 (`vitest list` on the HOST, 631 files) = 35 307 -> 35000.
 *   Re-measured 2026-09-09 (v1.43.2): backend 25 732 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 548 files) +
 *   frontend 7 642 (`vitest list` on the HOST) = 33 374 -> 33000 (the value
 *   only moves when the rounded-down thousand does).
 *   Re-measured 2026-09-05 (v1.42.3): backend 24 263 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 473 files) +
 *   frontend 7 397 (`vitest list` on the HOST, 586 files) = 31 660 -> 31600.
 *   Re-measured 2026-09-05 (v1.42.0): backend 24 053 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 452 files) +
 *   frontend 7 198 (`vitest list` on the HOST, 578 files) = 31 251 -> 31000,
 *   unchanged in VALUE and now backed by the release that carries it.
 *   Re-measured 2026-09-05 (v1.41.0): backend 24 042 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 451 files) +
 *   frontend 7 191 (`vitest list` on the HOST, 576 files) = 31 233 -> 31000.
 *   Re-measured 2026-09-03 (v1.39.0): backend 22 416 collected over `tests/`
 *   (sum of the per-file counts of `pytest --collect-only -q`, 1 337 files) +
 *   frontend 6 861 (vitest, 542 files) = 29 277 → 29200.
 *   Re-measured at v1.38.6: backend 21,545 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,698 (`vitest list`) = 28,243
 *   -> 28,000 (unchanged in VALUE, now backed by a measurement: v1.38.4 had
 *   raised it 27,000 -> 28,000 without an entry here, which is the very sin
 *   the v1.38.3 note describes. The figure it set happens to be correct
 *   today, and is now provable. NOTE: `vitest list` must run on the HOST —
 *   inside lia-web-dev only apps/web is bind-mounted, and one suite reads a
 *   backend source file, so the listing aborts with ENOENT and counts 0.)
 *   Re-measured at v1.38.3: backend 21,020 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,670 (`vitest list`) = 27,690
 *   -> 27,000, CORRECTING v1.38.2 DOWNWARD. That release raised this to
 *   28,000 without adding an entry here, on a backend count of 21,584 that the
 *   command above does not produce: 21,584 sits between this method (21,020)
 *   and a collect over the whole `tests/` tree (21,724, which includes the
 *   integration and e2e suites the other releases never counted). Two methods
 *   for one public number is one number nobody can check, so the declared
 *   command wins and the figure comes back to the truth it can prove. A count
 *   shown to a visitor is exact or it does not exist — and it is allowed to go
 *   down when the previous one was wrong.
 *   Re-measured at v1.38.1: backend 20,816 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,409 (`vitest list`) = 27,225
 *   -> 27,000 (unchanged: the settings-tone suites and the /more card did not
 *   cross the next thousand, and the figure is rounded DOWN by contract).
 *   Re-measured at v1.38.0: backend 20,817 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,368 (`vitest list`) = 27,185
 *   -> 27,000 (unchanged: the ADR-231 migration proofs, the metric-coverage
 *   ratchet and the psyche default guards did not cross the next thousand,
 *   and the figure is rounded DOWN by contract).
 *   Re-measured at v1.37.0: backend 20,780 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,368 (`vitest list`) = 27,148
 *   -> 27,000 (unchanged: the sandbox-traversal guard and the FAQ length
 *   ratchet did not cross the next thousand, and the figure is rounded DOWN
 *   by contract).
 *   Re-measured at v1.36.0: backend 20,774 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,347 (`vitest list`) = 27,121
 *   -> 27,000 (unchanged: still short of the next thousand; the figure is
 *   rounded DOWN by contract).
 *   Re-measured at v1.35.0: backend 20,741 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,344 (`vitest list`) = 27,085
 *   -> 27,000 (unchanged: the ADR-248 suites did not cross the next
 *   thousand, and the figure is rounded DOWN by contract).
 *   Re-measured at v1.34.1: backend 20,698 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,344 (`vitest list`) = 27,042
 *   -> 27,000. The figure goes DOWN from the 27,600 stamped at v1.34.0, which
 *   over-claimed by 558: the number was not re-measured with the documented
 *   commands. A count shown to a visitor is exact or it does not exist, and
 *   correcting it downward costs nothing next to stating it wrong.
 *   Re-measured at v1.33.0: backend 20,409 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`; +251 — the native-shells programme: the wake
 *   relay's seal/client/service/router, the APNs client, the native OAuth
 *   return across connectors AND MCP, the shell pages/plugin-surface/deep-link
 *   guards) + frontend 6,318 (`vitest list`) = 26,727 → 26,700.
 *   Re-measured at v1.32.0: backend 20,158 (`pytest tests/unit tests/agents
 *   --collect-only --no-cov`) + frontend 6,258 vitest (489 files) = 26,416
 *   -> 26,400. The figure goes DOWN by 400 and that is the point (zero
 *   oversell): ADR-245 replaced a cross-product of four stored reasoning
 *   shapes against four widget values with one shape, and the catalogue
 *   deletion took the widget-conditional suites with it. What replaced them
 *   is fewer tests asserting more — the golden equivalence over the live
 *   configuration, the published-vs-enforced contract, and the invariant that
 *   the identity sentinel never reaches a provider.
 *   Previous re-measure at v1.30.15: backend 19,335 (pytest tests/unit tests/agents,
 *   1,076 files — the prod-log remediation: SSE stream registry + eviction
 *   wiring, GraphInterrupt carve-outs, Brave clamp, OWM 404 verdicts,
 *   event_type capacity guard, web-research timeout family, catalogue
 *   registration order) + frontend 5,869 vitest (468 files) = 25,204
 *   -> 25200.
 *   Previous re-measure at v1.30.14: backend 19,291 (pytest, 1,073 files — the
 *   ADR-233 ontology purge removed more collected items than the evolution
 *   program added; ~155 new: activity timeline, memory supersession,
 *   procedural memory, prosody/readout, proposals inbox, adaptive ReAct) +
 *   frontend 5,859 vitest = 25,150 -> 25,100 (the honest figure goes DOWN
 *   this release; zero oversell doctrine).
 *   Previous re-measure at v1.30.13: backend 19,894 (pytest, 1,131 files) +
 *   frontend 5,816 vitest = 25,710.
 *   Re-measured at v1.30.11: backend 19,100 (1,042 files;
 *   `pytest tests/unit tests/agents --collect-only --no-cov`; +342 — the
 *   tabular import/export foundation (ADR-228): workbook writer/reader and
 *   their OOXML pins, the column-coverage guard against the live schema,
 *   the change-plan engine, the transactional applier, the deterministic
 *   pricing read paths and the unique-active-tariff migration) + frontend
 *   5,812 (463 files — the sheet hook, the import state machine and the
 *   preview dialog with its issue/diff/apply oracles) = 24,912 -> 24,900.
 *   Previous re-measure at v1.30.10: backend 18,758 (1,028 files)
 *   + frontend 5,733
 *   (455 files — the capability↔section table and its derived reverse, the
 *   settings-hub status line with its four silences, the landing release band,
 *   the shared changelog key builders, and the single-form SettingsSection
 *   contract) = 24,491 → 24,400 (the rounded value does not move this time).
 *   Previous re-measure at v1.30.9: backend 18,705
 *   (`pytest tests/unit tests/agents --collect-only --no-cov`; the master-detail
 *   settings program (ADR-227) is frontend-only, and the per-user
 *   document-generation opt-in removal trimmed a few backend suites) +
 *   frontend 5,710 (453 files — shell model, rail, overview, pane with its
 *   honest-absence and focus-ratchet contracts, integrated page journeys, the
 *   two compile-complete registries proven against each section's source, and
 *   the 15 admin sections joining search and deep links) = 24,415 → 24,400.
 *   Previous at v1.30.8: backend 18,710
 *   (`pytest tests/unit tests/agents --collect-only --no-cov`; +92 — the
 *   Document Generation domain (ADR-226): content schemas, sanitization
 *   incl. the proven formula-injection cases, the seven pure renderers
 *   round-tripped through the RAG readers, the pending store, the service
 *   and tool guard chains, catalogue/taxonomy/timeout wiring and the
 *   PDF-inline serving rule) + frontend 5,537 (446 files — the document
 *   cards, reducer/history mapping and the settings opt-in) = 24,247 →
 *   24,200.
 *   Previous at v1.30.7: backend 18,618
 *   (`pytest tests/unit tests/agents --collect-only --no-cov`; +189 — the
 *   Agent Plugins domain: spec-driven manifest and mcp.json validation
 *   against the standard's own examples, staging guards, the
 *   install/update/uninstall orchestrator, provenance invariants on both
 *   the skills and MCP sides, and the account-deletion purge extensions)
 *   + frontend 5,522 (444 files — the Plugins settings section, its
 *   import-report dialog and the two delete-lock guards) = 24,140 → 24,100.
 *   Previous at v1.30.5: backend 18,429
 *   (`pytest tests/unit tests/agents --collect-only --no-cov`; +72 — the
 *   time-slot tariff suites: resolution/overlap/round-trip, admin schema and
 *   service inheritance contracts, both cost chokepoints, Redis blob
 *   compatibility, plus the modal scroll-architecture pin) + frontend 5,501
 *   (442 files — the slot editor helpers and modal journeys) = 23,930 → 23,900.
 *   Previous at v1.30.4: backend 18,357
 *   (`pytest tests/unit tests/agents --collect-only -q --no-cov`; +36 — the
 *   executor failure-propagation contract, the peers manifest pins, the
 *   oversize-clarification i18n and the FOR_EACH measured-claims suites) +
 *   frontend 5,479 = 23,836 → 23,800.
 *   Previous at v1.30.3: backend 18,321 (997 yielding files) + frontend
 *   5,479 (vitest, 442 files — the self-hosted-fonts guards) = 23,800.
 *   Previous at v1.30.2: 18,321 + 5,476 = 23,797 → 23,700; the backend drop
 *   from v1.30.1's 18,369 was ADR-222 deleting ~50 dead-code tests while the
 *   upgrade lots added ~30 behavioral ones.
 *   Previous measurement at v1.30.1: backend 18,369 (997 files) + frontend
 *   5,476 = 23,845 → 23,800.
 *   Previous measurement at v1.30.0: backend 18,254 (990 files) + frontend
 *   5,475 = 23,729 → 23,700.
 *   Previous measurement at v1.29.0: backend 18,206 collected across 987 files
 *   + frontend 5,448 (440 files) = 23,654 → 23,600. The backend figure is LOWER
 *   than v1.28.0's 18,276 and that is correct, not a regression: the isolated
 *   agentic-demonstrator prototype (44 modules, 35 unit suites, 244 tests) was
 *   deleted in favour of running the STANDARD image inside an isolated Compose
 *   envelope — the product demonstrates itself rather than a reduction of
 *   itself. Two POSIX-only suites do not collect on the Windows measurement
 *   host (989 files exist, 987 yield tests), so CI collects marginally more.
 *   Re-measured at v1.27.10: backend 18,016 collected (+14 over v1.27.9 —
 *   the hub-count probes and their gate-keeper, the two repository
 *   counters now sharing ONE filter, and the provenance route guards),
 *   frontend 4,830 (+22 — the status-tone module, the priority density
 *   oracle, the tinted count pill and the clickable memories) = 22,846 →
 *   22,800, a strict round-DOWN to the hundred.
 *   Re-measured at v1.31.2: backend 20,565 (pytest --collect-only, 1,202 files)
 *   + frontend 6,088 (vitest list) = 26,653 → 26,600, a strict round-DOWN to the
 *   hundred. The +91 backend is the RAG-fusion lot (ADR-242: the fusion contract
 *   and its shared harness, the six-language BM25 tokenizer guards, the Gemini
 *   adapter's token/cost contract, the embedding boot guard) and the +12 frontend
 *   is the shared retrieval-settings bar and the recalibrated relevance tiers.
 *   Previous re-measure at v1.31.1: backend 20,474 (pytest --collect-only) + frontend
 *   6,076 (vitest list) = 26,550 → 26,500, a strict round-DOWN to the hundred.
 *   The +1,096 backend is the Google API ecosystem programme landing whole
 *   (11 lots: Places SKU + field masks, Meet, contact groups, Web Risk,
 *   freeBusy, Street View, Gmail history delta, Weather/AQ/Pollen, Sheets/Docs
 *   read+write, Gmail settings, push channels) plus this release's air-quality
 *   enrichment and admin-coverage guards.
 *   Previous re-measure at v1.31.0: backend 19,378 (pytest --collect-only; +43 — the
 *   Python 3.14 migration guards (version-surface guard, native-wheel import
 *   smoke, hermetic Telegram audio pipeline, ADR-241), the rate-limiter
 *   request-id collision pins and the __main__ loop-branch pins) + frontend
 *   6,066 (475 files, vitest; the eyes idle-engine wave and the data-driven
 *   changelog surfaces iterating the new key) = 25,444 → 25,400.
 *   Previous re-measure at v1.30.16: backend 19,335 (1,076 files, pytest
 *   --collect-only, unchanged — frontend-only release) + frontend 6,035
 *   Re-measured at v1.40.0 (the silent-loops programme: key families,
 *   push-driven wake, Gmail label source): backend 22,997 (1,375 files,
 *   pytest --collect-only) + frontend 7,018 (vitest list) = 30,015 →
 *   30,000 (rounded strictly down).
 *   (475 files, vitest; the expressive-eyes wave) = 25,370 → 25,300.
 *   Previous re-measure at v1.30.12: backend 19,844 (1,119 files, pytest
 *   --collect-only) + frontend 5,815 (463 files, vitest) = 25,659 → 25,600.
 *   Previous re-measure at v1.27.14: backend 18,128 (pytest --collect-only) +
 *   frontend 5,018 (vitest) = 23,146 → 23100 (rounded down, the only stat
 *   where "+" stays legitimate by contract).
 *   Previous re-measure at v1.27.12: backend 18,041 (985 files) + frontend
 *   4,987 = 23,028.
 *   Previous re-measure at v1.27.8: backend 17,925, frontend 4,690 = 22,615.
 *   Re-measure every release: the value carried the backend count alone
 *   until v1.25.9.
 * - adrs: docs/architecture/ ADR files — recount every release, never carry it
 *   over (it was stranded at 183 from v1.27.0 to v1.27.4). 241 files at
 *   v1.31.2, numbered up to ADR-242: ADR-008 has no separate file, so the
 *   highest number runs one above the file count.
 * - releases: CHANGELOG.md release entries — `grep -c '^## \['` MINUS the
 *   `## [Unreleased]` heading when one is present (it is not a release).
 *   223 headings at v1.31.2, no Unreleased pending. 253 at v1.44.0.
 * - auditScore/auditAreas: V15 of 2026-10-25, an audit of the committed
 *   v3.6.0 (commit 3909d87c5) — 24 normalized areas mapped to ISO/IEC
 *   25010:2023, each scored by explicit judgment on a published ordinal scale,
 *   arithmetic mean 190/240 = 7.9/10, security out of scope. Previous cycles:
 *   V11/V12 8.3 (2026-07-16/24), V13 7.3 (2026-08-02), V14 8.0 and its
 *   revision 7.8 (2026-10-22). Full public report + protocol: docs/audit/
 *   (AUDIT_REPORT_URL below). No landing band renders the score today; the
 *   texts that quote it (README, story/how guides, the getting-started FAQ
 *   answer and story.meta.description in the 6 locales) follow this value.
 * - composioApps: a FLOOR of Composio's catalogue, the one figure the home page's
 *   integrations section quotes (« 2,000+ »). Measured 2026-12-09 through its API
 *   with a test key: 2,177 toolkits (ADR-413); read 2026-12-13 on its public pages:
 *   « 2,000+ apps » in its own wording, 2,225 toolkits listed on
 *   composio.dev/toolkits, 2,183 in its documentation. It is Composio's
 *   catalogue, not LIA's: lower it the day Composio's own wording does.
 */

export const LANDING_STATS = {
  agents: 42,
  tools: 383,
  providers: 7,
  voiceLanguages: 99,
  metrics: 730,
  uiLanguages: 6,
  tests: 128900,
  adrs: 428,
  releases: 305,
  auditScore: '7.9/10',
  auditAreas: 24,
  composioApps: 2000,
} as const;

/**
 * Whether the legacy /demo draws the planetarium — LIA's features orbiting
 * the chat mockup. Off since 2026-10-01; the landing hero now uses the living
 * functional map. The demo's component, styles and tests retain this switch.
 */
export const LANDING_PLANETARIUM_ENABLED = false;

/** Public audit report — target of the ProofSection audit tile. */
export const AUDIT_REPORT_URL =
  'https://github.com/jgouviergmail/LIA-Assistant/blob/main/docs/audit/README.md';

/** LIA's own Instagram account — target of the hero's follow badge. */
export const LIA_INSTAGRAM_URL = 'https://www.instagram.com/liamyassistant';

/**
 * Where « Installer LIA » leads: the README's quick start, the command and its prerequisites
 * on one screen. A plain module on purpose: server and client components both read it.
 */
export const INSTALL_GUIDE_URL = 'https://github.com/jgouviergmail/LIA-Assistant#quick-start';

/** The README's one-line start of the guided installer, shown as it must be typed. */
export const INSTALL_COMMAND =
  'git clone --depth 1 https://github.com/jgouviergmail/LIA-Assistant.git && cd LIA-Assistant && ./install.sh';

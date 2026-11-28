# Video Domain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans, task by task. Execution is strictly INLINE. No subagents, Git operations or implementation before design review.

**Goal:** Deliver the native Video journeys and their assistant tools on TMDB/XMLTV, with complete non-title localization and three independently configurable LLM slots.

**Architecture:** A FastAPI business domain serves both REST and the existing Pipeline/ReAct catalogue. Next.js uses the existing dashboard shell and API hooks. TMDB metadata, deterministic constraints, translation, editorial generation, personal persistence and native reminders have explicit boundaries.

**Tech Stack:** Existing FastAPI/Pydantic/SQLAlchemy/PostgreSQL/Redis/httpx/defusedxml, Next.js/React/TypeScript, native LIA LLM/voice infrastructure, pytest/Vitest/Playwright. No Express service or new TMDB SDK.

**Spec:** [Native Video design](../specs/2026-11-20-video-domain-design.md). Read the [detailed analysis and evidence](2026-11-20-video-analysis.md) before execution.

The upstream baseline is the published fix from `b412915` to `0875b4c`. Section 3.4 of the analysis maps every changed file to a lot below. In task 0, compare that commit with the current default branch and carry forward any later behavioral change before freezing the tests. [Upstream changes](https://github.com/jgouviergmail/Video/compare/b4129153ce1fac6f4caa790d15a2a9193a63d7d8...0875b4c5d8d46bc2e5309c30ffb6e1c12d0fd0a1)

## Global constraints

- Preserve concurrent changes, especially navigation/weather, account lifecycle, source transport and language work.
- Follow root and frontend CLAUDE.md; new code/docs/comments use English. Six product locales and backend zh-CN are mandatory.
- Keep official work titles out of translation output schemas. All other displayed prose is localized or explicitly unavailable.
- TMDB_API_KEY is backend-only in .env. The actual key is already configured locally; never place it in source, fixtures, URLs in logs, NEXT_PUBLIC variables or env examples.
- Use TMDB for movies/series/cinema/streaming. XMLTV France supplies the French TV guide. No AlloCiné, TVmaze or Gemini-generated catalogue fallback.
- Three slots: video_translation, video_curator, video_editorial. Existing voice/STT mechanisms remain the callers for audio.
- VIDEO_ENABLED and VIDEO_AI_ENABLED are opt-ins; VIDEO_AI guards all three new model calls. Withdraw capabilities without erasing retained records.
- No session/transaction/lock around external I/O. Every resource has an owner and a close/cancel path.
- Cache keys include the complete scope. Never use Redis coalescing as the sole durable fence for paid work.
- Private rows must be export/purge classified. Personal prose and personalized results are encrypted. Proposed result retention: thirty days, configurable and disclosed.
- Existing coverage/complexity/type/size/accessibility/hook/cycle baselines only shrink. No baseline increase, suppressions, broad Any or copied giant components.
- Every functional increment includes page/service/tool parity, its six-language copy and impacted documentation/maps.
- Each table ships with its first reader and writer in its owning lot. In that lot register the model once, declare ownership, export/deletion and encrypted fields, and replay the forward/backward migration on disposable PostgreSQL. Exercise real FK actions, rollback and the lot's concurrency invariants.
- Run each lot through the HTTP operations in the design spec. Authentication derives the actor. The retained library and its read, removal, erasure and cancellation operations remain reachable when the operator withdraws discovery or AI.
- Each task follows RED → GREEN → review → checkpoint evidence. Checkpoints contain commands, statuses, counts, warnings and limits; they do not perform Git operations.
- Real provider probes are separate qualification. Product tests are hermetic; database/Redis semantic tests use explicitly disposable targets.

## Review focus

1. A non-empty TMDB overview can still be in a fallback language: prove field provenance and the translation/refusal path.
2. A country can support cinema but not streaming or certification: CN must not become an empty catalogue or a fallback to another country.
3. Deleting or changing account/language/country while work is in flight must prevent old text, preferences and results from republishing.
4. Programme identity, broadcast identity and movie/tv namespaces must survive refresh, homonyms, saved selections and confirmation resumes.
5. A timeout after sending a model request or losing a reminder response must recover the same work and never duplicate a billable call or reminder.

Each item has explicit tests in the owning tasks below.

## Interfaces shared across tasks

These are proposed interfaces, not claims that files already exist. Freeze the names in task 1 and change every caller/test together if implementation review finds a necessary adjustment.

| Type / function | Definition and owning task |
|---|---|
| VideoActor | Frozen detached values: user_id UUID, language canonical backend Language, timezone ZoneInfo; task 1 |
| VideoRef | Stable programme_id UUID and optional broadcast_id UUID. A streaming offering is scoped by country, provider, access type and media scope. A cinema release retains its regional source evidence. Task 1. |
| VideoQuery | Source/view, movie/tv kind, country, filters, page/cursor and detail; no arbitrary source URL or user_id; task 1 |
| VideoPage | items, count_unit, total int or None, total_exact bool, pagination/truncation, sources and revisions; task 1 |
| VideoExecution | Frozen run_id str, config RunnableConfig, origin page or turn; page construction opens native accounting, turn construction receives it; task 1 contract/task 6 implementation |
| read_catalogue(actor: VideoActor, query: VideoQuery) -> VideoPage | async, deterministic source data, no recommendation model; task 2/3 |
| read_program(actor: VideoActor, ref: VideoRef, detail: VideoDetail) -> VideoProgram | async, canonical facts and availability/provenance; task 2/3 |
| localize_fields(actor: VideoActor, request: VideoLocalizationRequest, execution: VideoExecution) -> VideoLocalizationResult | async, exact translatable-field set, no titles; task 6 |
| update_preferences(actor: VideoActor, patch: VideoPreferencePatch, expected_version: int) -> VideoPreferences | async CAS; task 4 |
| set_selection(actor: VideoActor, ref: VideoRef, kind: VideoSelectionKind, selected: bool, expected_collection_revision: int) -> VideoSelectionReceipt | Add or remove a favourite or watch_later mark and return the authoritative revision. Task 4. |
| arm_alert(actor: VideoActor, request: VideoAlertRequest) -> VideoAlertReceipt | async native reminder + link, one transaction; task 5 |
| change_alert_lead(actor: VideoActor, alert_id: UUID, command: VideoLeadChange) -> VideoAlertReceipt | Update the same pending native reminder. The command carries the expected version, timing evidence, new lead and idempotency key. Task 5. |
| cancel_alert(actor: VideoActor, alert_id: UUID, expected_version: int) -> VideoAlertReceipt | async owned cancellation using native reminder service; task 5 |
| run_video_operation(actor: VideoActor, request: VideoOperationRequest, execution: VideoExecution) -> VideoRun | async durable request fence then operation dispatch; task 6/7/8 |
| read_video_run(actor: VideoActor, request_id: UUID) -> VideoRun | async ownership-checked recovery/history; task 6 |
| VideoRunPhase | accepted, running, succeeded, failed, unknown, cancelled; each has a producer and reader. cancelled means stopped before sending; after-send uncertainty is unknown; task 6 |

All async functions above must receive/return the declared domain schemas. Repository constructors receive their short-lived AsyncSession and inherit the appropriate BaseRepository type. Network orchestration receives detached values, not a session-bound service.

## File responsibilities

New backend business files are grouped in apps/api/src/domains/video: contracts.py and schemas.py (types), models.py (six tables), repository.py/private_repository.py (queries), tmdb_client.py/xmltv.py (sources), normalization.py/catalogue.py (facts), cache.py (scope/coalescing), preferences.py/selection.py/alerts.py (private acts), localization.py (field translation), requests.py/runner.py (durable invocation ownership), budget.py/register.py (budgets/native recording), curator.py/editorial.py (model-specific work), router.py/private_router.py/ai_router.py (HTTP), media.py (images/trailers). Split only further when a coherent responsibility or a measured cap requires it.

Proposed assistant files to create are apps/api/src/domains/agents/video/context.py, catalogue_manifests.py, catalogue_registration.py, and tools/video_tools.py. Add source-specific schema helpers there only when needed by the public tool contract.

Proposed frontend files to create are apps/web/src/components/video/ for page sections and dialogs, src/hooks/useVideoCatalogue.ts, useVideoLibrary.ts, useVideoAi.ts for lifetimes, src/types/video.ts for validated wire contracts, and app/[lng]/dashboard/video/ for route/loading/error components. Use src/lib/video/ for pure formatting/availability/state decisions.

Do not reproduce the prototype's App.tsx, aiService.ts or large panels in a single new file. Every extraction must own a coherent rule, not merely move branches around a ratchet.

## Task 0 — Reconcile the current snapshot and freeze reviewable contracts

**Files:** Read the sources linked by the analysis, current CLAUDE.md files, current navigation tests, migration directory, configuration registries and living maps. Write a dated progress/evidence record under docs/superpowers/plans/2026-11-20-video-progress.md during implementation.

**Consumes:** Approved design and current checkout, including concurrent work.
**Produces:** Current baseline, reviewed API/type list, no feature exposure.

- [ ] Read the complete design and verify that the owner's final TMDB/three-slot/localization choices are the active ones.
- [ ] Record hashes/timestamps of shared files before editing. Reconcile the current header table and tests; the initial analysis observed a transient Météo mismatch that may already have been resolved.
- [ ] Inventory the actual migration head without modifying a development database. Assign the new revision from that current head at implementation time.
- [ ] Run the targeted baseline commands from the analysis and record actual outcomes. Do not reinterpret unrelated failures as Video defects or absorb them into new baselines.
- [ ] Freeze request DTOs, endpoint names, source statuses, tool names and the country/locale behavior in the task 1 tests.
- [ ] Checkpoint: contract review and clean ownership of the intended edits. No implementation if design review has not occurred.

## Task 1 — Shared contracts, feature switches and privacy boundaries

**Create:** domains/video/contracts.py, schemas.py, core/config/video.py and contract/capability unit tests.
**Modify:** Settings composition, constants, the feature-switch registry and its system settings, env templates, the public capability projection and frontend AppConfig types. Follow the native system-settings migration contract for the new switches.

**Consumes:** Task 0 frozen vocabulary.
**Produces:** Shared contracts for facts, source and field states, owned commands, effective switches and their public projection.

- [ ] RED: missing duration/certification stays None; unsupported streaming region is not_covered; a movie and a TV series with equal provider id remain distinct; all schemas reject extras/unbounded text where appropriate.
- [ ] RED effective-offer matrix for deployment and operator switches, including a switch changed after the turn catalogue was built. Recheck at use. With discovery and AI withdrawn, existing owners still have a management entry for retained reads and erasure. Exclude tools by operation.
- [ ] Freeze the six-table ownership and migration sequence. Task 2 owns programmes, task 3 broadcasts, task 4 preferences and selection, task 5 reminder receipts and task 6 AI requests. Each owning lot exercises actual persistence and account lifecycle.
- [ ] Wire config MRO, effective capabilities and the public projection. VIDEO_AI covers translation, curator and editorial generation. Publish each runnable capability when its service, page and assistant tool exist.
- [ ] Add public configuration fields for features/capabilities only. TMDB_API_KEY uses SecretStr and never enters the public payload. Keep the configured local secret; templates contain an empty placeholder.
- [ ] GREEN: run contract/config/env/capability guards and the applicable system-settings migration replay. Later lots run the data-map/model guards as their tables land.
- [ ] Document the domain in the actual owning architecture/maps files in six languages; assign an ADR number only after checking the current index. Regenerate maps/counts using their normal tasks when the new ADR is created.

## Task 2 — TMDB movie/series catalogue, country scope and assistant reads

**Create:** tmdb_client.py, normalization.py, catalogue.py, cache.py, router.py; agents/video/context.py and catalogue_registration.py; first manifests and tools/video_tools.py; frontend useVideoCatalogue.ts, types/video.ts, VideoProgramCard.tsx, VideoStreaming.tsx, VideoCinema.tsx.
**Modify:** agents/registry/program_domain_configs.py and program_manifests.py, tools/tool_registry.py import path, data_registry/models.py and trust.py, utils/type_domain_mapping.py, display/component_registry.py and API router mounting. Create display/components/video.py for the card; use the existing build_components dispatch rather than growing html_renderer.py.
**Tests:** tests/unit/domains/video/test_tmdb_client.py, test_normalization.py, test_catalogue.py; assistant test_video_context.py and test_video_reads.py; frontend VideoCatalogue.test.tsx. These are proposed new tests.

**Consumes:** Task 1 identities, states and source schemas.
**Produces:** read_catalogue/read_program for streaming/cinema, same data for page and get_video_programs_tool.

- [ ] Create video_programs and its repository/migration. Deliver the protected dashboard route, Video header/menu destination, native shell and the two working catalogue tabs in this lot. Test authenticated entry on desktop and mobile and the hidden switch. Task 3 extends this page.

- [ ] RED client assertions cover language, region/watch_region, monetization types, include_adult, page, and namespace. No key appears in a raised/logged error or returned URL.
- [ ] RED: replay the observed CN coverage and a subsequent provider response adding coverage for the same country. Re-evaluate by resource and country using current provider evidence. Missing certification stays unknown, an age rating and a content warning stay separate, rental/buy is distinct from a subscription, and absent duration stays unknown.
- [ ] RED cinema facets on actual results. Duplicate genre tags count a film once, translated labels retain their genre ids, frequency ties sort with the viewer's locale and a stable id, and a genre beyond the compact display stays selectable. Label the scope of every count and test a changed page/filter or language.
- [ ] RED: provider totals remain provider totals before any extra local filter; a local-filtered page cannot claim that unfiltered total; pagination cuts and query scope are explicit.
- [ ] RED: a response announcing more than 500 pages still exposes the provider-accessible cut; page 501 is not blindly fetched. A future regional theatrical date is not labelled already released just because it came from now_playing.
- [ ] Implement native async client on a fixed API origin. Use targeted append_to_response on opened detail only, bounded bodies, timeouts, 429 handling and shared-key shaping. Never follow arbitrary redirects with the credential.
- [ ] Cache typed query pages/details by their full scope. Serve validated data with its age on refresh failure. Test two workers publishing out of order, plus a translation arriving for an older source revision. The latest facts and their official title survive. Ordinary refresh starts zero model calls.
- [ ] Expose the corresponding assistant read in the same task; publish limits in manifests and tool schemas.
- [ ] Register VIDEO as EXTERNAL with the full context chain and deterministic semantic/card rendering. Assert checkpoint round-trip equality and that artist/genre/offer/source facts reach both engines.
- [ ] GREEN: targeted unit/tool/frontend tests, trust/context/catalogue completeness and no-cycle/size/typing gates.

## Task 3 — French television guide and native navigation

**Create new:** video_broadcasts migration and repository queries, xmltv.py, VideoGuide.tsx, VideoDiscovery.tsx, availability/time helpers, unit and browser guide tests.
**Extend:** the native page, loading/error views and destination tests delivered with task 2, agents/video manifests/tools for get_video_channels_tool and broadcast reads, and all six locale files.

**Consumes:** Task 2 catalogue contracts/context.
**Produces:** One Video destination, guide/cards on the existing shell, read parity with assistant.

- [ ] RED: menu/header expose Video only under effective capability; unknown config never flashes the link; Météo and the personal-growth group retain their current positions/behavior.
- [ ] RED parser: real-shaped XMLTV with DTD declaration, reordered attributes, CDATA, invalid/missing times, unknown channels, duplicate ids, oversized/gzip/XXE payloads and empty-but-valid results.
- [ ] RED time: half-open live interval, source timezone converted to viewer timezone, both DST transitions, civil tomorrow, cross-midnight programme and deterministic secondary ordering.
- [ ] Implement XML parsing off the event loop with no external DTD/entity resolution. Channel numbering is source metadata with a maintained declared mapping, never assumed from list order.
- [ ] Extend the existing Video page on PAGE_FRAME_RAIL. Render cinema and streaming independently while the French guide is slow or unavailable. A valid empty EPG reports empty. Mark French coverage in all catalogue countries. Test source combinations and distinguish supported replays from unknown rights.
- [ ] Test the first load with no settled source, pending refresh with a previous observation, and one settled source while the others are pending. A pending fetch has no fresh verdict. Discovery requests each source independently, and the assistant publishes its observed coverage within the configured wait.
- [ ] Expose channel/broadcast reads through the same service and source-state payload.
- [ ] GREEN: new guide tests plus dashboard-nav/header/mobile tests, i18n parity and hermetic guide E2E. Measure reachability with the additional header slot at lg.

## Task 4 — Preferences, saved selection, account scope and invalidation

**Create:** preferences.py, selection.py, private_router.py, useVideoLibrary.ts, VideoSelection.tsx, VideoPreferencesDialog.tsx; tests/unit/domains/video/test_library.py; tests/integration/domains/video/test_library_races.py; frontend library/lifetime tests.
**Modify:** existing application resource vocabulary on API/frontend, its after-commit invalidation producer, user export/purge integration, agents/video preference/selection manifests and tools.

**Consumes:** Task 1 privacy/command contracts, task 2 canonical identities and task 3 source states.
**Produces:** update_preferences/set_selection plus read endpoints/tools; account-owned state on two tabs/devices.

- [ ] RED: empty preferences have no fabricated subscriptions; explicit country survives language change; A/B accounts cannot read or overwrite each other; stale mutation response cannot publish after account switch.
- [ ] RED PostgreSQL: CAS conflict, add twice/remove twice, concurrent insert, source removal retaining a saved snapshot, successful commit followed by lost HTTP response, real account deletion.
- [ ] Add the video_preferences and video_selections migrations. Test favourite and watch_later independently on the same work. Saving a film without a broadcast schedules nothing and displays a saved receipt. On a stale membership change return current state if already satisfied, otherwise conflict. Test an old add replayed after removal. Keep the collection revision on the owner's preferences row after the last item is removed, and commit its advance with the membership change.
- [ ] Wire get_video_selection_tool/update_video_selection_tool with the same kind and revision. Exercise private reads, removal and account access to the library with both switches off, including direct navigation and hidden existence for another owner.
- [ ] Implement versioned preferences, immutable selection snapshots and ownership checks with hidden existence. Do not use localStorage for account data.
- [ ] Add reversible tool policies with written rationale. Read back stored values; no dead preference selector accepted and ignored.
- [ ] Publish video_preferences/video_selections invalidations only after commit through the existing resource bus. Subscribing views refresh in place.
- [ ] GREEN: integration and UI tests assert retained text input, focus, current account/country and visible saved records.

## Task 5 — Durable broadcast reminders on the native reminder service

**Create:** alerts.py, VideoAlertControls.tsx and alert views, unit/integration/browser alert tests and migrations for video_alert_links and the native temporal policy.
**Modify:** the native reminder model, service, schemas, firing and readout paths, timezone/edit/snooze tests, and Video read/create/update/cancel manifests, previews and six locale messages. The native field is timezone_policy = follow_user | fixed on reminder and firing records.

**Consumes:** Task 3 VideoRef/broadcast and task 4 ownership/invalidation.
**Produces:** arm_alert/change_alert_lead/cancel_alert and active-alert reads shared by page and tools.

- [ ] RED: require a real future broadcast; reject already-past lead time, unknown datetime, spoofed title/start and ambiguous broadcast. Non-broadcast reminders require the existing native explicit-time handoff.
- [ ] RED PostgreSQL: receipt and reminder roll back together. Two tabs converge on one active native reminder per owner/broadcast. A lost response resolves to the original receipt. Cancel/consume from native management, replay the original create, and prove zero re-arming. Retain the receipt with reminder_id SET NULL through command expiry. A fresh request after deliberate cancellation has a new identity.
- [ ] RED an advance change locks and updates the same pending reminder. Race two different lead edits and a cancellation, including an already firing event. Verify the actual armed instant and changed version on the card, list and chat.
- [ ] RED E2E a mixed evening with an undated streaming work, a dated broadcast, an already-saved work and an individually refused action. Only the broadcast offers a lead. Preview each effect once and derive exact outcome counts and localized toasts from server receipts. Retry each item with the same key. A native explicit-time reminder remains a separate gesture.
- [ ] RED flow: confirmation preview contains canonical programme/channel/instant/zone/lead; changed approved snapshot refuses or asks again, never acts on an unseen replacement.
- [ ] RED native clock policy: migrate existing reminders/firings to follow_user; changing Paris to Tokyo still moves ordinary one-shot and recurring reminders, while a fixed Video alert keeps its exact UTC instant. Cover both DST transitions, a due/processing reminder, native time editing and a snoozed copy after the original row disappeared.
- [ ] Implement the declared native timezone policy. Video creation passes fixed explicitly and uses a UTC one-shot schedule; timezone propagation never reinterprets it in the account's new zone. Preserve the policy through firing/snooze and serializers. Keep ordinary creation defaults/semantics. Publish the fixed one-shot bound to native read/edit clients and refuse an incompatible recurrence centrally.
- [ ] RED native-to-Video edit: a reminder changed through native management shows its actual armed instant and a manual-change indication, without claiming the original lead time is still armed. Display both kinds of reminder in the viewer's current zone.
- [ ] Implement through ReminderService, not a browser timer or second dispatcher. Keep native delivery/occurrence history as authority.
- [ ] Implement create_video_alert_tool, update_video_alert_tool and cancel_video_alert_tool with generic confirmation once per proposed act. Read and cancel retained alerts with discovery withdrawn. Editing a lead rechecks the effective capability at use.
- [ ] GREEN: native reminder unit subset, new real-DB tests and controlled pipeline/ReAct confirmation/resume journeys. Manually qualify actual push on closed/locked devices later, not in hermetic E2E.

## Task 6 — Dedicated translation slot, durable dispatch and field-level localization

**Create:** requests.py, runner.py, budget.py, register.py, localization.py, ai_router.py; versioned video translation prompts; useVideoAi.ts and VideoTranslationState.tsx; tests/unit/domains/video/test_budget.py, test_localization.py, test_request_lifecycle.py; tests/integration/domains/video/test_request_ownership.py.
**Modify:** llm_config/constants.py, infrastructure/llm/factory.py Literal, prompt loader declarations, six admin descriptions, seeds only as required by the existing seed contract; spend_roads, decision_filers, consultation_surfaces/user_data_readers and direct-client declarations. Add task-specific video config constants and public bounds.

**Consumes:** Task 1 VideoExecution/VideoRun, task 2 canonical text and task 4 ownership.
**Produces:** localize_fields, the video_translation slot, durable run/status, retained result management and native usage receipts.

- [ ] Introduce each slot together with its working reader. Here wire video_translation end to end, including defaults, Literal, override/admin, prompt, actual invocation and measured usage. Tasks 7 and 8 do the same for their slots. Derive independent initial defaults from radio translation, planner and tool-assist respectively, subject to each new slot's required capabilities. Future admin changes are independent.
- [ ] Create video_ai_requests, real PostgreSQL transitions and lifecycle cleanup. Expose read_video_run, get_video_sessions_tool and the confirmed delete_video_session_tool alongside the reachable retained library. Test encrypted export, erasure during generation, retention cleanup with switches off and exclusion of fencing and payer credentials from responses/exports. Use the existing scheduler with a constant job id and jitter.
- [ ] RED budget: count whole prompt plus schema, history, sources and resolved output/reasoning reserve, including a Chinese/long-field case. Too large is an explicit result, not a silent shortened translation.
- [ ] RED localization: title keys are impossible in output; exact requested field-id set; native translated field bypasses the model; non-empty foreign fallback is translated; missing target/partial JSON/extra ids fails; URLs/numbers/people identities remain canonical.
- [ ] Request only canonical programme references, expected revisions and allowed visible field selectors. Reject client prose ahead of dispatch. Exercise a synopsis already in target language alongside an untranslated subtitle, a localized country name shared across languages, short categories, mixed scripts and quoted official titles. Restore protected spans exactly. Verify per-field status and source provenance in page, detail and tool output for all six locales.
- [ ] Reject an incomplete generated batch atomically, keep independently verified fields readable, and render canonical titles in curator and editorial output from admitted references. Assert the localized status for every field still missing.
- [ ] RED cache: same text and target reuses a public translation; text/model/prompt/language change misses; no personalized input enters global cache; only visible requested fields are generated.
- [ ] RED real ownership: same request id plus different digest conflicts; two workers cause one paid invocation; Redis loss does not repeat a sent call; before-send cancel becomes cancelled; after-send uncertainty becomes unknown; privacy deletion prevents late publication.
- [ ] Install a durable unique live dispatch claim on the full digest for a shareable public batch. Personal requests remain owner-scoped. Commit the dispatch transition ahead of network I/O. A second owner receives published fields or the pending state. Keep the payer, private request id and usage receipt hidden. A dead worker with an uncertain send grants no automatic replacement call. Test identical public requests across owners/workers with Redis down and partially overlapping batches that reuse already-published fields.
- [ ] Implement native accounting/decision/consultation declarations. A page run has its own books and a tool joins the turn. Store available partial usage once, preserve a recoverable receipt on settlement failure and identify unknown usage when the provider returned none. Bound concurrent dispatches per account and per instance in a short DB transaction. Test both thresholds with unrelated LIA spend already posted and other calls in flight.
- [ ] Admit at most one translation model invocation per localization request; visible additional batches have distinct stable identities. Declare every tool's real optional slot sequence in TOOL_LLM_SLOTS, including translation where its returned cards require it; never fit multiple calls inside a one-call deadline.
- [ ] Bound the number of batches opened by one view, their concurrency and in-flight field count. Prioritize the open detail over visible list work, coalesce duplicates and return pending fields for explicit continuation. Test a partially completed wave, quota between batches, typed 429, account/locale change, and a reopened card needing zero calls. Reject a stale publication after source refresh. Rotate the locale, prompt revision or effective model and assert the correct misses.
- [ ] Keep deterministic catalogue reads and model-triggering localization separate. VIDEO_AI off/quota blocked shows native localized fields and localized missing-translation states; no foreign-text fallback.
- [ ] GREEN: request/localization/budget suites plus LLM slot, spend-road, decision-filer, prompt-placeholder, quota, lifetime and resource-warning guards.

## Task 7 — Curator, feed, group choice, comparator and taste summaries

**Create:** curator.py, constraint/ranking helpers where cohesive, VideoStudio.tsx with smaller planner/group/compare panels; versioned prompts; test_curator_constraints.py, test_group_choice.py, test_compare.py, assistant flow tests, frontend/E2E studio tests.
**Modify:** ai_router operation dispatch, catalogue manifests/tools, TOOL_LLM_SLOTS in orchestration/step_timeouts.py, locale files and retained-session reads.

**Consumes:** Task 6 native execution/localization plus catalogue/library facts.
**Produces:** Independent video_curator slot, curator modes including taste summaries, and get_video_recommendations_tool. Task 6's retained-session readers expose these results.

- [ ] RED all twelve prototype gaps receive desired-behavior assertions rather than the characterization assertions: strict family classification/duration/format, true direct, civil dates, non-overlap, refusal of malformed output and no timeout replay.
- [ ] RED: no candidates gives a useful empty result without a paid call; unknown duration cannot satisfy a hard bound; a started film is labelled in progress; total evening duration is validated, not just each individual step.
- [ ] RED Discovery and its assistant tool with TV only, cinema only, streaming only, slow/failed guide, all empty, and a nonempty source whose candidates all fail the requested filters. Run only when at least one requested source offers an eligible item. Include the source coverage in the answer. A second click joins the pending operation. A mixed evening uses task 5's per-item receipts.
- [ ] Register and invoke video_curator with its own defaults, admin descriptions, versioned prompts, capabilities, slot timeouts and pricing/usage assertions from task 6. Switch the translation model alone and demonstrate that the curator selection is unchanged.
- [ ] RED group: two/four participants, duplicate display names with distinct ids, empty preference, contradictory constraints and no common option; never fetch a named person's private data.
- [ ] RED compare: two/three canonical ids, deleted or changed selection, no winner, foreign/malformed winner id, no forced affinity floor or default score.
- [ ] RED taste: zero favourites is explained; platform counts state the actual filtered sample and its scope, not the entire subscription value; no inferred psychological trait or watched history. Generate this operation with video_curator.
- [ ] Implement hard rules deterministically before and after the structured call. Use semantic candidates and complete relevant history; refine/page the search if the resolved context requires it, with stated coverage.
- [ ] Preserve session identity and results across page tabs/reload through owned request reads. Abort/ignore superseded client work without silently relaunching provider work.
- [ ] Establish the first explicit request as the session root. Compare the expected latest accepted request on each refinement. Test two divergent submissions from separate tabs, a lost response to a committed child, and deletion while a child runs. Retained history and the assistant show the same ordered lineage. Translation-only requests stay out of the list.
- [ ] Expose the same operations in tools in this lot; verify Pipeline and ReAct read identical canonical facts and declared errors.
- [ ] GREEN: targeted tests, real mocked-provider graph journeys and studio E2E with request/cancel/retry traces.

## Task 8 — Editorial briefs, briefing text and native voice

**Create:** editorial.py, VideoEditorialPanel.tsx, VideoBriefingPanel.tsx; source-bound editorial/briefing prompts; tests/unit/domains/video/test_editorial.py and test_audio_handoff.py; frontend/audio tests.
**Modify:** operation dispatch, get_video_editorial_tool, relevant TOOL_LLM_SLOTS, voice readout integration and six locale files.

**Consumes:** Task 6 execution/localization, task 7 admitted choices and preference evidence.
**Produces:** Opened programme brief, short briefing script and audio at explicit gesture.

- [ ] RED: audience votes never become press reviews; unknown awards/reviews remain unknown; unsupported source/citation ids are rejected; recommendations reference valid programmes.
- [ ] RED audio: text remains when voice/quota/permission fails; true MP3 MIME; native voice cost once; no auto-play/repeat synthesis on rerender; stop/revoke/close resources on navigation.
- [ ] Implement editorial generation from verified facts through video_editorial. Optional web research follows the existing search capability/accounting doors and is labelled as such.
- [ ] Introduce video_editorial and its reader in this lot. Check all three slots independently through admin overrides, model choice, native charging, prompt failure and withdrawal. Warm catalogue reads and passive cache refreshes remain free of generation with every slot enabled.
- [ ] Use synthesize_user_text and existing STT inputs, not Gemini-specific audio APIs. The text and selected programme ids remain accessible through the assistant.
- [ ] GREEN: content/usage/resource tests and hermetic browser journeys for TTS refusal, audio playback lifecycle and dictation absence.

## Task 9 — Media, accessibility and complete mobile qualification

**Create:** media.py and VideoTrailer.tsx if integrated playback is retained; media and browser contract tests.
**Modify:** csp.ts and its tests only for the exact required embed origins/paths; image delivery configuration; native probes as necessary; no second shell or weakened global policy.

**Consumes:** Task 2 TMDB images/videos and task 3/8 page/dialog/audio.
**Produces:** Qualified images, trailer behavior and accessible layouts.

- [ ] RED: image path traversal, unexpected host, redirect, oversized decoded body and wrong MIME; no credential in media URL; missing poster has a neutral visible state.
- [ ] RED: trailer only on user gesture, no fabricated official flag, correct language label, Referer policy, blocked embed with usable external action, focus after closing.
- [ ] Implement declared TMDB image sizes and bounded on-demand delivery. Do not fetch every original image or replicate the old URL proxy.
- [ ] Verify keyboard, names, focus restoration, tabs, route/error announcements and translated empty/loading/quota states in all six languages.
- [ ] Run Chromium/Firefox/WebKit journeys at phone/tablet/desktop widths, 200% zoom and 320 CSS-pixel reflow; check dock/keyboard/safe areas.
- [ ] If CSP changes, run task mobile:probe:android and task mobile:probe:ios. Record missing SDK/device evidence as incomplete qualification, not passed.
- [ ] Qualify iOS/Android playback, dictation and push with physical devices and NVDA/VoiceOver where relevant. Do not claim the feature fully qualified from browser automation alone.

## Task 10 — Full gates, capacity/cost evidence and documentation

**Create/update:** docs/technical/VIDEO.md, relevant guides and six-locale FAQ/help, README navigation/features where changed, docs/INDEX.md, architecture/domain/tool/traceability references and living maps. The technical document name above is a proposed new file.

**Consumes:** All functional lots and their red/green/checkpoint evidence.
**Produces:** Reviewable release candidate, published limits and reproducible verification report; no deployment or Git action.

- [ ] Review the complete journeys as a new implementer: every analysis row maps to an implemented service/UI/tool test; every status has a producer and reader; no unused config/prompt/registry row.
- [ ] Run task lint; task test:backend:unit:fast and the sequential backend coverage gate for changed background/cancellation behavior; task test:frontend and task test:frontend:coverage.
- [ ] Run relevant disposable PostgreSQL/Redis suites, task db:migrate:replay-check, assistant flows and full impacted hermetic E2E. Run ci:fast before any separately requested push.
- [ ] Apply backend aggregate/diff coverage gates when backend code changes, from the current GUIDE_TESTING/Taskfile source. Never replace clean gates with cached targeted results.
- [ ] Measure cold/warm catalogue, translated/untranslated page, open detail, comparison and briefing; concurrent users and shared key bursts; price per visible unit using actual selected model tariffs and complete native usage.
- [ ] Compare p50/p95 first usable content with the guide deliberately delayed, and actual spend per visible unit in all six languages. Measure the same view after reopening, a new account reading an already-published public translation, and bursts near the daily ceiling. Record zero generation on a warm hit, unknown invoices when applicable, refusals by scope and peak unposted spend. Set deployment concurrency and batch defaults from this evidence.
- [ ] Verify missing key, bad key, TMDB/Redis/DB/search/model outage, unknown outcomes, instance/account quota exhaustion and operator withdrawal. No source/model call should bypass its declared gate.
- [ ] Verify no leaked key/PII in logs, traces, exception bodies, API payload, browser bundles or rendered media URLs.
- [ ] Reconcile docs/locale/maps and their audits. Ratchet updates only follow measured debt reduction. No release version bump without a release request.
- [ ] Publish exact commands, exit codes, counts, warnings, remaining device/provider constraints and the final functional acceptance matrix for review.

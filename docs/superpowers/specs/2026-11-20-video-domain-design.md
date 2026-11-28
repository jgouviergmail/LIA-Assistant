# Native Video domain design

Date: 2026-11-20. Status: proposed design, awaiting review before implementation.

This specification records the final requirements after the owner's TMDB and dedicated-model decisions. The [functional and technical analysis](../plans/2026-11-20-video-analysis.md) contains source evidence, risks and measurements. The [implementation plan](../plans/2026-11-20-video-implementation-plan.md) defines the execution sequence. Work remains strictly inline.

## Intent and accepted direction

Add a localized Video destination to LIA's existing authenticated dashboard navigation. Preserve the prototype's useful journeys: discovery, television guide, streaming, cinema, saved selection, preferences, recommendations, group choice, comparisons, programme briefs, taste summaries, audio briefing and dictation. Give the assistant the same information and supported operations through the normal catalogue in both execution engines.

Use TMDB for movie/series metadata, cinema discovery, images, videos and country-scoped streaming offers. Use the prototype's XMLTV France source for its French television guide. The final design does not use AlloCiné scraping, TVmaze or Gemini-generated catalogues.

TMDB_API_KEY is an instance-owned backend environment secret. It has been configured in the local .env at the owner's request. Do not copy its value into examples, browser configuration, provider logs, source URLs in reports, or committed documents. The current application has not yet been wired to read it.

All displayed textual content except work titles must be in the user's language. Product copy is translated in the six normal locale files. Use source-native localized metadata with proven field-level provenance, then the dedicated translator for missing text. Missing translation is explicitly unavailable; foreign text is not a successful fallback. Titles are official source titles, never model translations. Preserve original titles separately.

Create three independently configurable LLM slots: video_translation, video_curator and video_editorial. This is the owner's final choice, replacing reuse of the radio/world/broadcast translator configurations. Reuse LIA's execution, accounting, voice, STT and prompt mechanisms.

## Explicit product boundaries

Language, catalogue country and viewing timezone are separate inputs. Initial country may follow LIA's declared locale-country mapping until the person stores a Video country preference. A later language change never overwrites that explicit country.

TMDB contract probes accepted six localized movie details and six regional cinema requests. Its available streaming-region list did not include CN, and its movie certification table had no CN entry. Chinese text remains supported; CN streaming reports not_covered. No silent country fallback.

Resolve coverage independently for each source and operation from a validated, dated provider response. The observed CN result is a test fixture. A later provider update can introduce CN streaming without a code change. If the coverage lookup fails, return its last known scope with its age, or unavailable when no verified scope exists.

The XMLTV adapter remains a French broadcast guide, named as such. TMDB does not supply linear television schedules or local cinema showtimes. Adding other national guides or a local ticketing service is additional sourcing work. The feature does not host movies, authenticate platform subscribers or implement co-watching playback.

A subscription is a user declaration, not a proven entitlement. Distinguish flatrate, free, ads, rent and buy. A series-level offer does not prove every episode is available. A channel's replay service does not prove replay availability.

Unknown duration, age certification, review or availability stays unknown. TMDB audience scores keep their scale and vote count; they never become press ratings. Affinity is an explained AI estimate, not a fabricated calibrated probability.

## Architecture

The business domain is domains/video. Assistant vocabulary is video / video_agent / videos. There is no new LangGraph node, compiled domain agent or graph-state channel. A domain is registered by its manifests and tools, through the existing extension points.

Use asynchronous HTTP clients with native bounded reads and pinned validation where URLs can vary. No new TMDB SDK is needed. Parse XML off the event loop with the existing secure XML dependency; allow a document declaration without fetching its external DTD, and refuse entity expansion. Read sizes are bounded while decompressing.

Public metadata and query caches are shared and keyed by source, media type, id, language, region, full filters and revision. Personalized caches additionally include owner, preference version, request/session identity and model/prompt configuration. A public translation can be shared only if it contains no personal material.

Fetch pages on demand. Do not mirror TMDB globally or pretranslate all countries. Preserve provider totals for provider-filtered queries; state pagination limits and the count unit. Private aggregate/page queries use one filtered database statement and deterministic ordering.

A live counter-probe accepted page 500 but refused page 501 although the response announced more pages. Keep the reported total distinct from accessible results and offer narrower filters. Check regional release dates/types before labelling an item already released; the tested now_playing date window extended beyond the probe day.

Source state, coverage and freshness are independent. Vocabulary: used, empty, disabled, unavailable, not_covered, not_requested. Last checked time does not replace source publication time.

Loading has its own phase. A pending source may carry a previous dated observation. On first load it has no factual verdict until it settles. The Discovery page requests its sources independently through the source-filtered catalogue contract. The assistant consumes available eligible results under the same filters and a bounded wait, and lists outstanding or failed sources in its answer. If no requested source has settled, the page remains in a loading state and the assistant reports that coverage is pending.

## Core contracts

| Contract | Required meaning |
|---|---|
| VideoActor | Detached account id, canonical language and viewing zone; never an open ORM session around I/O |
| VideoRef | Stable programme UUID plus an optional persisted broadcast UUID. A dated streaming offer is resolved with the country, provider id, access type and media scope. A cinema release is resolved with the regional release evidence. Only the broadcast gets a durable timing handle. TMDB work identity includes the movie/tv namespace. |
| VideoProgram | Canonical facts, source and original titles, optional metadata and source revision |
| VideoAvailability | Discriminated broadcast / streaming_offer / theatrical_release data with country and evidence |
| VideoPage | Items, count unit, exact supported total or explicit unknown total, pagination/coverage and source statuses |
| VideoLocalization | Allowed field ids, source digest, target language, native/model provenance and completion state |
| VideoRun | One owned request id, optional retained session id and parent request id, operation, immutable digest, outcome, result and native usage receipt |
| VideoConstraintSet | Explicit format, country, maximum duration, age constraints, subscriptions and viewing instant |

Text generation receives a bounded semantic projection with all material facts and source identities. Images, audio bytes, credentials and full vendor response trees are excluded. A projection cut is stated. Never remove useful history or tools merely to lower cost. Split/refine work when the resolved context cannot hold it.

## Persistence and lifetime

Create video_programs, video_broadcasts, video_preferences, video_selections, video_alert_links and video_ai_requests. Public programme identities survive normal cache eviction. Saved selections contain a durable source snapshot. User-owned rows are classified in user_data_map and covered by account purge/export.

Store personal free text and personalized model results encrypted. Suggested result retention is thirty days, configurable and published. Retained private rows remain readable/erasable after new Video acts are disabled.

Declare encrypted export columns and redact operational owner tokens in the existing account export builder. Retention cleanup removes expired prose even when new acts are disabled, but does not make uncertain request identities replayable.

Preferences use compare-and-set versions. A selection membership has a kind, either favourite or watch_later, unique per owner, programme and kind. The two marks can coexist. A revision of the owner's collection survives an empty collection. On a stale change, return the current state if it already matches, otherwise return a conflict. This prevents an old add response or replay from undoing a subsequent removal.

Reminder creation and its Video link commit atomically. The link keeps a minimal command receipt when the reminder is deleted (nullable reminder id, SET NULL). Active reads resolve the actual native row. Retain the receipt through the interval in which the original command could arm a future alert, then reject expired commands. Two tabs requesting the same active broadcast share one reminder. Editing the lead updates that reminder in place. Explicit re-arming after cancellation is a new command.

AI requests have an owner and unique request key before the model is called. A repeated key with another digest conflicts.

For an explicit curator or editorial session, the first request id is the stable session id. A refinement names that session and its expected latest request. Admit a new child under an owner-scoped comparison with the latest accepted head. Two distinct concurrent refinements of the same head yield one admission and one conflict with the current head. A retry with the same accepted request id recovers that request first. Store the linkage in video_ai_requests. Passive localization batches have recoverable request ids and stay out of editorial history. Erasing a session clears its retained input and output and fences unfinished publication. Minimal command receipts and native usage records follow their declared retention.

No database session, transaction or lock survives a provider/model wait. A late result publishes only through a conditional update of its still-owned row and active account. Deletion never permits reinsertion. An uncertain provider outcome is never automatically retried; recovery reads the same request.

Existing single_flight/shared_flight are coalescing mechanisms, not exactly-once guarantees for paid generation. Redis failure must not create permission to repeat an already-sent generation.

## Localization and LLM behavior

video_translation handles fields that remain untranslated. A caller sends references, visible field selectors, their expected revision and a request identity. The server reads those fields from the canonical source under the account's access rules. Reject a client-supplied programme or prose, foreign private references and unknown field selectors before any provider call. A changed revision returns a conflict and a new reading of the card. The detail, lists and assistant consume the same localization result.

Every returned field has its own evidence and state (ready, pending, unavailable or absent at source). Known translated fields show immediately. Localized status wording covers the remaining fields. Preserve source facts, ids, numeric values, URLs and source references outside the translated output. Keep official titles outside writable model fields. A title explicitly identified inside a synopsis is protected in that field with an opaque reference and restored verbatim after validation. Missing, duplicated or invented references invalidate the result. Language metadata, localized vocabularies and translation records take precedence over spelling heuristics. Test short labels, an ambiguous country name and mixed scripts in an otherwise localized sentence.

Publish the fields of one generated batch only after its whole response passes validation. Already proven fields from source data and other successful batches stay readable. Curator and editorial references to an admitted work use its canonical id so the renderer supplies its official title.

Cache validated translations by field meaning, complete source digest, protected references, target locale, effective model and prompt revision. Publish a validated variant against its source revision. Other language variants and an immutable favourite snapshot keep their own provenance. A detail reopened or read through the assistant reuses the published variant.

One localization request makes at most one model invocation for its admitted field batch. Additional visible batches have distinct stable request identities; tools declare their actual slot sequence and do not hide multiple calls under a single-call wall-clock allowance. Full requested fields are never silently shortened to fit.

One screen opening also has a bounded batch dispatcher. It deduplicates visible fields, prioritizes the open detail, admits a configured number of batches with bounded concurrency, then reports remaining visible fields for an explicit continuation. A typed backpressure or quota result stops new admissions at its proper account or provider-key scope. Already dispatched calls settle individually. Switching views detaches obsolete demand. Ordinary source refresh and an empty filtered pool generate zero model calls.

video_curator handles interactive recommendations, feed ranking, group choice, comparisons and declared taste summaries. User constraints are enforced before and after the model; no silent format/duration/age relaxation. Group participants are manually supplied preferences, not people whose private profiles may be fetched.

video_editorial handles programme briefs and briefing scripts from verified metadata/evidence. A source-bound observation is distinguished from LIA's interpretation. Optional web research uses existing search gates and records its actual source.

All slots use effective LIA configuration, structured-output validation, native reasoning translation, context windows, timeout and retry policy. A truncated, malformed or refused answer is not repaired into apparent success. Output ids must belong to the admitted candidates. Empty results and no winner are permitted.

Accounting follows actual ownership: page runs open their own native accounting and decision record; nested assistant calls join their existing run. Both account and instance ceilings apply to platform-paid work. Count cache reads/writes, failed paid attempts and native voice costs once. Do not pre-generate content the person will not read.

Commit dispatch authority before sending a paid generation. After a crash at that boundary, recover the existing request and any received usage by its native receipt id. Show unknown usage where the provider supplied none. A shared public hit never reveals the payer's identity, private request id or usage receipt. On a simultaneous miss for the same public batch, one durable owner may dispatch. Concurrent readers get the public result or a localized pending state. A Redis timeout cannot confer dispatch authority. Personal requests only join within their own account. The existing daily quota gate reads recorded spend. Bound concurrent work per account and instance and measure outstanding exposure near a ceiling, including other LIA activity. Report observed spend and possible outstanding exposure separately.

## Assistant and mutations

The assistant can read programmes and channels, manage preferences, selection and alerts, request curator and editorial work, and read or erase retained sessions. Page and tools use identical services and validation within each delivered lot.

Register the complete VIDEO registry/context chain, EXTERNAL trust, type mapping, semantic/card rendering and checkpoint round-trip. Use stable identities in displayed references. Actions re-read canonical facts and ownership.

Preferences and selection tools are reversible with a written policy rationale. Creating, changing the lead of, or cancelling a Video alert uses generic tool confirmation and native ReminderService. The page's explicit click is the person's act. Saving an undated movie for later creates a watch_later selection and returns a saved receipt. Only a scheduled broadcast has lead-time controls. A mixed evening flow previews both types of outcome, uses one stable command identity per item and displays exact saved, scheduled, already present and refused counts from the item receipts. The card, toast, selection and chat read these same outcomes.

Keep the recorded reminder instant explicit. Do not move a reminder to an unrelated broadcast after source refresh. Native reminder delivery continues without a page open. Native reminder lifecycle, not an independent Video delivery flag, determines its state.

Native reminders currently follow the user's wall clock on timezone changes, deliberately including single occurrences. Extend the native contract with timezone_policy = follow_user | fixed rather than assuming a supplied UTC instant stays fixed. Existing rows and ordinary creations remain follow_user. Video alerts use fixed with a UTC one-shot schedule; account timezone propagation preserves their instant, while display uses the current viewer zone. Carry the policy through native occurrence/snooze copies. Publish and enforce the one-shot-only bound for fixed reminders in their native read/edit contracts. A native manual time edit is shown as such in Video using the reminder's actual armed instant. This extension needs a migration and native regression coverage; it does not introduce a second recurrence engine or change ordinary reminders.

## Shell, media and accessibility

The Video destination is added to DASHBOARD_DESTINATIONS and its effective-offer mapping. Preserve concurrent weather/group navigation changes. Use the existing rail and design system, one application header, native tabs/controls, first-load skeletons and refresh in place.

Discovery can curate when any requested source supplies an eligible programme. A slow TV guide must not block cinema or streaming. Return independent source states, keep strict filters and show which sources contributed. Cinema genre choices use canonical TMDB genre ids, localized labels and a deterministic tie break. Count each film once per genre. Any figure computed on a loaded page names that scope. A genre outside the initial compact set remains reachable through the filter, and its selection survives a language change.

Keep account/operation fences for asynchronous mutations as well as reads. URL state includes only non-sensitive view/filter identity. Questions to the assistant prepare a draft with canonical references.

Use deliberate image sizes from TMDB configuration. Validate image paths; no user-controlled open proxy. A trailer starts only on gesture. Extending CSP requires matching policy tests and both mobile probes; preserve a usable external departure for unsupported embedded playback. No silent global COEP change.

Acceptance covers translated accessible names, keyboard equivalence, deterministic focus return, error/disabled states, phone safe areas, keyboard, reduced motion, zoom/reflow, Firefox/WebKit and physical native shells.

## Capability and release policy

VIDEO_ENABLED and VIDEO_AI_ENABLED are opt-ins. The effective capability combines deployment ceiling and operator switch. VIDEO_AI covers all three new model calls, including missing-field translation; source-native localized content and retained results remain usable when generation is off. No foreign-text fallback is introduced by that switch.

Mount the owned record management routes even when the deployment withdraws discovery. Provide the retained-library view through a direct route and an account-management entry when relevant. Scope agent tool exclusions to the affected operations. Recheck capabilities at use, especially if an operator withdrew one between selection and execution.

### HTTP contract for the page and service parity

Paths below are relative to the existing API v1 router. Every operation authenticates the current account. The account comes from the session or tool runtime.

| Path and method | Behavior and matching assistant surface |
|---|---|
| GET /video/programs, /video/programs/{id}, /video/channels | Deterministic paged catalogue, detail or channels. Return scoped totals/facets, source state, field state and revision. The programme and channel tools read the same service. |
| GET, PATCH /video/preferences | Read or versioned mutation of country, subscriptions and other explicit preferences. |
| GET /video/selections, PUT or DELETE /video/selections/{kind}/{programme_id} | Paged retained selections. Add or remove the particular mark with the expected collection revision. The selection tools take the same kind. |
| GET, POST /video/alerts, PATCH or DELETE /video/alerts/{id} | List actual active native reminders, create, change lead in place, or cancel. Each change receives the expected timing identity/version and an idempotency key. Corresponding alert tools share the commands. |
| POST /video/requests, GET /video/requests/{id}, POST /video/requests/{id}/cancel | Typed localization, curator or editorial operation. Return a completed owned result or HTTP 202 with the stable request reference. Recovery reads the existing work. Cancellation distinguishes work stopped before dispatch from a request already sent. |
| GET /video/sessions, GET or DELETE /video/sessions/{id} | Read or erase the owner's retained results. The session read tool and confirmed erasure tool share ownership and redaction checks. |

Return an ownership-hiding 404 for foreign private identities, 409 for a stale revision or a reused command with different input, 422 for invalid shapes, and the native quota/backpressure response with its retry information when known. Source-level failures in a partial catalogue stay on that source. Retained reads and erasure use stored data. They remain available with both switches off. Adding content, scheduling or changing its lead and discovery need Video enabled. Generation also needs Video AI enabled. Removing retained selections and cancelling existing reminders remain possible on withdrawal.

API_KEY missing/invalid is a stable source/configuration refusal, never an echoed credential. No model or browser call uses the TMDB key. Refreshes do not generate recommendations.

The implementation must pass the current applicable static, behavioral, migration, integration, E2E and coverage gates. Ratchets are shrink-only. No production deployment, paid LLM qualification, automatic Git action or subagent execution is authorized by this design document.

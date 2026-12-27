# ADR-432: The guided showroom leaves the demo page

**Status:** Accepted, 2026-12-27. Owner decision (2026-12-20, home page redesign): the demonstrator is
reactivated and the demo page becomes its access page; the showroom's guided missions are to be removed,
with their tests, their telemetry and the browser journeys of the former `/demo`. The access page shipped
in 7.2.0 without the removal, and the release's CI failed on it: its showroom contract waited ninety
seconds, test after test, for a mission picker no page draws any more.

Amends the public showroom program (`docs/superpowers/specs/2026-08-05-public-web-showroom-program.md`,
P0) and applies [ADR-107](ADR-107-Dead-Code-Remediation-S7.md) (dead code is deleted, not kept for later).

## Context

Since 2026-08 the demo page could render, by a build setting (`NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT`),
either a passive mockup or six guided missions: synthetic, client-only storyboards over the real
confirmation, trace and rich-reply components, with a proof drawer whose links named a commit
(`NEXT_PUBLIC_SHOWROOM_PROOF_SHA`) and a funnel of its own sent to a credential-less collector. The
redesign replaced the page: what the demonstrator is and what to know before going in, the screens a
visitor can try there, the button that opens it. Nothing reads the variant on that page, so the missions,
their components and the setting that chose them stood in the repository, built and tested, and never
shown.

## Decision

1. **The guided missions are removed whole**: their components, state machine, mission definitions and
   proof links (`components/showroom/`, but `DemoCapabilityLists`, which the access page reads), the
   unmounted hero that offered them (`CosmosHero`), the scroll helper only a mission used
   (`useFollowLatest`), their translation keys in the six languages, the operators' guide and its launch
   playbook.
2. **The build setting goes with them.** Neither `NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT` nor
   `NEXT_PUBLIC_SHOWROOM_PROOF_SHA` is passed by the image, the production compose file, the release
   workflow or the templates (guard `test_web_release_image_contract.py`). The presentation's closing call
   keeps what production built with the variant on: a way to the demo page, never an account button.
3. **The funnel keeps what the page emits.** The collector stays, credential-less and non-attributed, its
   vocabulary narrowed to `demo_viewed` and `demo_live_clicked`; the missions' events and `demo_started`
   (the former page's, emitted by nothing since) leave the vocabulary on both sides, and the dashboard
   keeps one panel. The rows already written stay readable: `product_events.event_type` is a string and
   keeps its width.
4. **The CI runs one browser pass.** The two showroom passes, their tasks and their reports leave the E2E
   job. The capture specs, which only the showroom switch let run, are asked for by `E2E_CAPTURE=1`.

## Consequences

- An operator who had set the variant loses nothing visible: the demo page had already stopped reading it.
- The product dashboard no longer shows mission starts, completions or decisions; their history lives in
  the `product_events` table, and Prometheus forgets their series within its retention.
- A guided, synthetic demonstration would come back as a new decision, not by re-enabling a setting.

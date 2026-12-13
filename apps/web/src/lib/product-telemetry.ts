/**
 * Product telemetry emitter (ADR-178 Phase 4).
 *
 * Inert unless NEXT_PUBLIC_PRODUCT_TELEMETRY === 'true' (build-time inlined:
 * dev, vitest and the hermetic e2e suite never emit). Fire-and-forget by
 * contract: fetch keepalive with credentials (authenticated attribution when
 * a session cookie exists), sendBeacon for the page-hide flush, every failure
 * swallowed — telemetry must never affect the UX. Payloads are enum-bounded
 * mirrors of the backend vocabulary (never free text); the one exception is
 * the path of a refused answer, which the server files as its own route
 * template and keeps nowhere as sent.
 */

export type ProductFunnelEvent =
  | 'landing_view'
  | 'signup_started'
  | 'demo_started'
  | 'pwa_install_prompt'
  | 'pwa_installed';

/**
 * Bounded mission identifiers of the multi-mission guided showroom — the
 * exact mirror of the backend `SHOWROOM_MISSION_IDS` registry (guarded on
 * both sides). Adding a mission means adding it HERE and in the backend
 * vocabulary, or its per-mission events are schema-rejected (422).
 */
export const SHOWROOM_MISSION_IDS = [
  'overloaded_morning',
  'proactive_alert',
  'memory_dinner',
  'phone_booking',
  'daily_briefing',
  'config_tour',
] as const;

export type ShowroomMissionId = (typeof SHOWROOM_MISSION_IDS)[number];

/**
 * Showroom funnel vocabulary (P0 program) — accepted ONLY by the dedicated
 * credential-less collector, never by the ordinary /product/events route.
 * `demo_completed` moved here from the ordinary union: it was declared but
 * never emitted there, and the two vocabularies must stay disjoint.
 * Per-mission variants add the bounded mission dimension (which mission
 * engages / converts) without any free-text property.
 */
export type ShowroomFunnelEvent =
  | 'demo_viewed'
  | 'demo_mission_started'
  | 'demo_first_hitl_decided'
  | 'demo_hitl_confirm'
  | 'demo_hitl_edit'
  | 'demo_hitl_cancel'
  | 'demo_completed'
  | 'demo_first_proof_opened'
  | 'demo_source_clicked'
  | 'demo_release_clicked'
  | 'demo_install_guide_clicked'
  | 'demo_live_clicked'
  | `demo_mission_started_${ShowroomMissionId}`
  | `demo_completed_${ShowroomMissionId}`;

export type SearchOutcome = 'results' | 'zero_results' | 'result_used';

export type VitalMetric = 'lcp' | 'cls';

/**
 * Journey timings (spec 2026-10-21 O2): seconds a person waited, measured where
 * they wait — never content. The exact mirror of the backend CLIENT_TIMING_METRICS.
 */
export type ClientTiming =
  | 'chat_first_token'
  | 'dashboard_first_card'
  | 'dashboard_all_cards'
  | 'dashboard_text';

/**
 * The backend's bound on a measurement (`value <= 120`), a timing's or a vital's. A longer
 * one is sent AT the bound: it still lands in the histogram's overflow bucket, where dropping
 * it would bias the measured tail down — and one value past it refused its WHOLE batch.
 */
const TIMING_MAX_SECONDS = 120;

/** The methods a request is made by: the mirror of the backend `ANSWER_REFUSAL_METHODS`. */
export type AnswerMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

type TelemetryItem =
  | { kind: 'event'; event_type: ProductFunnelEvent }
  | { kind: 'search'; surface: 'settings'; outcome: SearchOutcome }
  | { kind: 'vital'; metric: VitalMetric; value: number }
  | { kind: 'timing'; metric: ClientTiming; value: number }
  | { kind: 'refusal'; method: AnswerMethod; path: string; code: string; part?: string };

export function isTelemetryEnabled(): boolean {
  return typeof window !== 'undefined' && process.env.NEXT_PUBLIC_PRODUCT_TELEMETRY === 'true';
}

function endpoint(): string {
  return `${process.env.NEXT_PUBLIC_API_URL || ''}/api/v1/product/events`;
}

function send(items: TelemetryItem[], useBeacon = false): void {
  if (!isTelemetryEnabled() || items.length === 0) return;
  try {
    const body = JSON.stringify({ events: items });
    if (useBeacon && typeof navigator.sendBeacon === 'function') {
      // Same-origin only (a cross-origin JSON beacon cannot preflight) —
      // fine in production where the API sits behind the same proxy.
      navigator.sendBeacon(endpoint(), new Blob([body], { type: 'application/json' }));
      return;
    }
    void fetch(endpoint(), {
      method: 'POST',
      body,
      keepalive: true,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
    }).catch(() => undefined);
  } catch {
    // Telemetry never throws.
  }
}

export function trackProductEvent(eventType: ProductFunnelEvent): void {
  send([{ kind: 'event', event_type: eventType }]);
}

/**
 * Fire-and-forget showroom emitter (P0 program).
 *
 * Contract differences from the ordinary path, all deliberate:
 * - `credentials: 'omit'` — the request NEVER carries the session cookie;
 * - dedicated enum-only endpoint (`/product/showroom-events`);
 * - never `sendBeacon`, whose same-origin credential behavior would violate
 *   the no-cookie contract;
 * - at-most-once attempt semantics live in the mission controller — this
 *   function guarantees nothing about delivery and swallows every failure.
 */
export function trackShowroomEvent(event: ShowroomFunnelEvent): void {
  if (!isTelemetryEnabled()) return;
  try {
    void fetch(`${process.env.NEXT_PUBLIC_API_URL || ''}/api/v1/product/showroom-events`, {
      method: 'POST',
      body: JSON.stringify({ events: [event] }),
      keepalive: true,
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
    }).catch(() => undefined);
  } catch {
    // Telemetry never throws.
  }
}

export function trackSettingsSearch(outcome: SearchOutcome): void {
  send([{ kind: 'search', surface: 'settings', outcome }]);
}

export function trackVitals(vitals: ReadonlyArray<{ metric: VitalMetric; value: number }>): void {
  send(
    vitals
      .filter(({ value }) => value >= 0)
      .map(({ metric, value }) => ({
        kind: 'vital' as const,
        metric,
        value: Math.min(value, TIMING_MAX_SECONDS),
      })),
    true
  );
}

/** The backend's shape of an issue code (`ANSWER_REFUSAL_CODE_PATTERN`). */
const REFUSAL_CODE = /^[a-z_]{1,40}$/;
/** What tells two requests of one route apart: a segment that is an identifier or a number. */
const ROUTE_ARGUMENT = /^(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\d+)$/i;
/** The refusals this page already said: one report per route, method and issue. */
const saidRefusals = new Set<string>();

/** A path with its arguments set aside: what two requests of one route share. */
function routeOf(path: string): string {
  return path
    .split('/')
    .map(segment => (ROUTE_ARGUMENT.test(segment) ? '{id}' : segment))
    .join('/');
}

/**
 * Tell the server that this page refused an answer to a request that succeeded.
 *
 * The server sees a 2xx and nothing else: this is the only trace of what the
 * person is looking at. Said once per route, method and issue for the page's
 * life (a poll refusing every four seconds is one fact); the query is left out,
 * and the server files the path as its own route template.
 *
 * @param method - The request's method.
 * @param endpoint - The endpoint as the API client names it (`/things/…`).
 * @param code - The validator's code for the first issue.
 * @param part - The reader that refused a nested part, when several share one answer.
 */
export function trackAnswerRefusal(
  method: AnswerMethod,
  endpoint: string,
  code: string,
  part?: string
): void {
  if (!isTelemetryEnabled()) return;
  const path = `/api/v1${endpoint.split('?')[0]}`;
  const bounded = REFUSAL_CODE.test(code) ? code : 'custom';
  // The reader of a nested part, when several share one answer: a token the page declares.
  const reader = part !== undefined && REFUSAL_CODE.test(part) ? part : undefined;
  const said = `${method} ${routeOf(path)} ${bounded} ${reader ?? ''}`;
  if (saidRefusals.has(said)) return;
  saidRefusals.add(said);
  send([{ kind: 'refusal', method, path, code: bounded, ...(reader ? { part: reader } : {}) }]);
}

/** One journey timing, in seconds; a wait past the backend's bound is sent at the bound. */
export function trackClientTiming(metric: ClientTiming, seconds: number): void {
  if (!(seconds >= 0)) return;
  const bounded = Math.min(seconds, TIMING_MAX_SECONDS);
  send([{ kind: 'timing', metric, value: Math.round(bounded * 1000) / 1000 }]);
}

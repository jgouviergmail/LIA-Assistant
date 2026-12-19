/** Real open SSE sockets on the hermetic proxy; no application API or provider is contacted. */
import type { Page } from '@playwright/test';
import type { ApiNetworkGuard } from './api-network-guard';
import type { MockRoute } from './api-mock';
import type { ObservationEvent } from '../../src/components/debug/contract';
import { MAIN_DISCUSSION_ID } from './discussions';

export const diagnosticEvent = (
  sequence: number,
  patch: Partial<ObservationEvent> = {}
): ObservationEvent => ({
  schema_version: 1,
  event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, '0')}`,
  producer_id: '00000000-0000-4000-8000-0000000000ab',
  sequence,
  conversation_id: MAIN_DISCUSSION_ID,
  conversation_revision: 2,
  run_id: 'execution-001',
  stream_id: 'invocation-001',
  observed_at: `2026-12-03T10:00:${String(sequence % 60).padStart(2, '0')}Z`,
  kind: 'node',
  phase: 'router',
  operation_id: null,
  parent_id: null,
  status: 'unknown',
  elapsed_ms: null,
  availability: 'observed',
  data: {},
  ...patch,
});
export const diagnosticFrame = (event: ObservationEvent) =>
  `event: observation\ndata: ${JSON.stringify(event)}\n\n`;
export const diagnosticEvents = [
  diagnosticEvent(1, { kind: 'invocation', phase: 'started', status: 'running' }),
  diagnosticEvent(2, {
    status: 'completed',
    data: {
      facts: {
        query_intelligence: {
          requested_mode: 'auto',
          execution_mode: 'react',
          domains: ['event', 'place'],
        },
      },
    },
  }),
  diagnosticEvent(3, {
    kind: 'llm',
    phase: 'react_agent',
    status: 'success',
    elapsed_ms: 100,
    data: {
      model_name: 'synthetic-model',
      tokens_in: 1400,
      tokens_out: 180,
      tokens_cache: 900,
      cost_eur: '0.001240',
      settled: false,
    },
  }),
  diagnosticEvent(4, {
    kind: 'tool',
    phase: 'search_calendar',
    operation_id: 'attempt-1',
    status: 'error',
    elapsed_ms: 100,
    data: { error_code: 'TIMEOUT' },
  }),
  diagnosticEvent(5, {
    kind: 'tool',
    phase: 'search_calendar',
    operation_id: 'attempt-2',
    status: 'success',
    elapsed_ms: 80,
    data: { item_count: 3 },
  }),
  diagnosticEvent(6, {
    kind: 'extraction',
    phase: 'memory_extraction',
    status: 'success',
    data: {
      applied: 1,
      content: '<img src=x onerror=alert(1)>',
      api_key: 'PRIVATE',
      code: 'PRIVATE',
    },
  }),
  diagnosticEvent(7, { kind: 'invocation', phase: 'closed', status: 'completed', elapsed_ms: 900 }),
];

export function debugObservationFixture(
  page: Page,
  guard: ApiNetworkGuard,
  events: ObservationEvent[] = diagnosticEvents
) {
  let created = 0,
    renewed = 0,
    closed = 0,
    historyReads = 0;
  let nativeReads = 0;
  const chatStreams: ReturnType<ApiNetworkGuard['openObservationStream']>[] = [];
  const nativeStreams: typeof chatStreams = [];
  const streams: ReturnType<ApiNetworkGuard['openObservationStream']>[] = [];
  const section = { total: 0, rows: [], truncated: false };
  const routes: MockRoute[] = [
    {
      url: '**/api/v1/debug/observations',
      method: 'POST',
      handler: async route => {
        const request: unknown = route.request().postDataJSON();
        const jev =
          typeof request === 'object' &&
          request !== null &&
          'kind' in request &&
          request.kind === 'jev';
        // Both views follow the discussion shown, as the server requires: a JEV view that
        // names no discussion is refused like one the account does not own.
        if (
          jev &&
          (typeof request !== 'object' ||
            request === null ||
            !('conversation_id' in request) ||
            request.conversation_id !== MAIN_DISCUSSION_ID)
        ) {
          await route.fulfill({ status: 404, json: { detail: 'Not found' } });
          return;
        }
        const id = `00000000-0000-4000-8000-${String(++created + 1000).padStart(12, '0')}`;
        const url = new URL(`/api/v1/debug/observations/${id}/events`, route.request().url()).href;
        const stream = guard.openObservationStream(
          url,
          `event: attached\ndata: {"id":"${id}","partial":true}\n\n` +
            (jev ? '' : events.map(diagnosticFrame).join(''))
        );
        streams.push(stream);
        (jev ? nativeStreams : chatStreams).push(stream);
        await page.route(url, r => r.continue());
        await route.fulfill({
          json: {
            id,
            token: 'synthetic-private-nonce',
            conversation_id: MAIN_DISCUSSION_ID,
            conversation_revision: 2,
            lease_ms: 15000,
            renew_ms: 5000,
            // The server's bound on one fact (DEBUG_OBSERVATION_EVENT_BYTES).
            event_bytes: 262144,
          },
        });
      },
    },
    {
      url: '**/api/v1/debug/observations/*',
      method: 'PATCH',
      handler: async route => {
        renewed++;
        await route.fulfill({ json: { phase: 'active', max_remote_stop_ms: 15000 } });
      },
    },
    {
      url: '**/api/v1/debug/observations/*',
      method: 'DELETE',
      handler: async route => {
        closed++;
        await route.fulfill({ json: { phase: 'closed', max_remote_stop_ms: 15000 } });
      },
    },
    {
      url: '**/api/v1/debug/observations/*/runs/*',
      method: 'GET',
      handler: async route => {
        historyReads++;
        await route.fulfill({
          json: {
            schema_version: 1,
            run_id: 'execution-001',
            read_at: '2026-12-03T10:00:10Z',
            billing: {
              billed_cost_eur: '0.363456',
              tokens_in: 100,
              tokens_out: 20,
              tokens_cache: 70,
              payer: 'platform',
            },
            invocations: section,
            calls: section,
            decisions: {
              total: 1,
              truncated: false,
              rows: [
                {
                  id: 'decision-1',
                  requested_mode: 'auto',
                  execution_mode: 'react',
                  outcome: 'success',
                },
              ],
            },
            actions: section,
            consultations: section,
          },
        });
      },
    },
    {
      // The history of the discussion shown, named in the query.
      url: '**/api/v1/debug/jev?*',
      handler: async route => {
        nativeReads++;
        await route.fulfill({ json: { calls: [], limit: 30, retention_seconds: 3600 } });
      },
    },
  ];
  return {
    routes,
    streams,
    chatStreams,
    nativeStreams,
    nativeReads: () => nativeReads,
    counts: () => ({ created, renewed, closed, historyReads }),
  };
}

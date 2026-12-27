/**
 * Product telemetry emitter (ADR-178 Phase 4).
 *
 * What must hold:
 * - inert by default (flag unset): no network call ever leaves;
 * - enabled: items post to /api/v1/product/events with the bounded shape;
 * - vitals prefer sendBeacon (page-hide survival), falling back to fetch;
 * - a network failure is swallowed (telemetry never throws).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  isTelemetryEnabled,
  trackAnswerRefusal,
  trackClientTiming,
  trackProductEvent,
  trackSettingsSearch,
  trackShowroomEvent,
  trackVitals,
} from '@/lib/product-telemetry';

describe('product-telemetry', () => {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true });

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    fetchMock.mockClear();
  });

  it('is inert when the flag is unset', () => {
    // Pinned empty: a developer or container environment with the flag on
    // must not decide what "unset" means for this test (empty == absent).
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', '');
    expect(isTelemetryEnabled()).toBe(false);
    trackProductEvent('landing_view');
    trackSettingsSearch('results');
    trackVitals([{ metric: 'lcp', value: 1.2 }]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('posts a bounded funnel event when enabled', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    trackProductEvent('signup_started');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/product/events');
    expect(init.keepalive).toBe(true);
    expect(init.credentials).toBe('include');
    expect(JSON.parse(init.body)).toEqual({
      events: [{ kind: 'event', event_type: 'signup_started' }],
    });
  });

  it('sends a wait past the bound AT the bound, never drops the tail it measures', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    trackClientTiming('dashboard_text', 300);
    trackClientTiming('chat_first_token', 1.23456);
    trackClientTiming('chat_first_token', -1);
    const sent = fetchMock.mock.calls.map(call => JSON.parse(call[1].body).events[0]);
    expect(sent).toEqual([
      { kind: 'timing', metric: 'dashboard_text', value: 120 },
      { kind: 'timing', metric: 'chat_first_token', value: 1.235 },
    ]);
  });

  it('sends a vital past the bound AT the bound, so one slow page never costs the whole batch', () => {
    // Production, a week to 2026-12-13: 13 batches refused whole (`value <= 120`) because
    // one LCP was over the bound, the CLS beside it lost with it.
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    Object.defineProperty(navigator, 'sendBeacon', { value: undefined, configurable: true });
    trackVitals([
      { metric: 'lcp', value: 300 },
      { metric: 'cls', value: 0.1 },
      { metric: 'lcp', value: -1 },
    ]);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).events).toEqual([
      { kind: 'vital', metric: 'lcp', value: 120 },
      { kind: 'vital', metric: 'cls', value: 0.1 },
    ]);
  });

  it('posts search outcomes on the settings surface', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    trackSettingsSearch('zero_results');
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      events: [{ kind: 'search', surface: 'settings', outcome: 'zero_results' }],
    });
  });

  it('prefers sendBeacon for vitals and falls back to fetch without it', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    const beacon = vi.fn().mockReturnValue(true);
    Object.defineProperty(navigator, 'sendBeacon', {
      value: beacon,
      configurable: true,
    });
    trackVitals([{ metric: 'cls', value: 0.05 }]);
    expect(beacon).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();

    Object.defineProperty(navigator, 'sendBeacon', {
      value: undefined,
      configurable: true,
    });
    trackVitals([{ metric: 'lcp', value: 2.1 }]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('swallows network failures', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    fetchMock.mockRejectedValueOnce(new Error('offline'));
    expect(() => trackProductEvent('landing_view')).not.toThrow();
  });

  it('sends nothing for an empty vitals batch', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    trackVitals([]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  describe('trackShowroomEvent (credential-less collector)', () => {
    it('is inert when the flag is unset', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', '');
      trackShowroomEvent('demo_viewed');
      expect(fetchMock).not.toHaveBeenCalled();
    });

    it('posts the bare enum WITHOUT credentials to the dedicated route', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackShowroomEvent('demo_live_clicked');
      expect(fetchMock).toHaveBeenCalledTimes(1);
      const [url, init] = fetchMock.mock.calls[0];
      expect(url).toBe('/api/v1/product/showroom-events');
      expect(init.credentials).toBe('omit');
      expect(init.keepalive).toBe(true);
      expect(JSON.parse(init.body)).toEqual({
        events: ['demo_live_clicked'],
      });
    });

    it('never uses sendBeacon, even when available', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      const beacon = vi.fn().mockReturnValue(true);
      Object.defineProperty(navigator, 'sendBeacon', {
        value: beacon,
        configurable: true,
      });
      trackShowroomEvent('demo_live_clicked');
      expect(beacon).not.toHaveBeenCalled();
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    it('swallows network failures', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      fetchMock.mockRejectedValueOnce(new Error('offline'));
      expect(() => trackShowroomEvent('demo_viewed')).not.toThrow();
    });
  });

  describe('a refused answer', () => {
    const one = '8c0f5f0e-6b1f-4f0e-9d53-0f6a4f1f2b10';
    const other = '11111111-2222-4333-8444-555555555555';
    const sent = () => fetchMock.mock.calls.map(([, init]) => JSON.parse(init.body).events).flat();

    it('is reported as the API path it answered, without its query', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackAnswerRefusal('GET', `/things/${one}/parts?q=private+words`, 'invalid_value');

      expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/product/events');
      expect(sent()).toEqual([
        {
          kind: 'refusal',
          method: 'GET',
          path: `/api/v1/things/${one}/parts`,
          code: 'invalid_value',
        },
      ]);
    });

    it('is reported once per route and issue, whatever the identifier or the page number', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackAnswerRefusal('GET', `/once/${one}`, 'invalid_value');
      trackAnswerRefusal('GET', `/once/${other}`, 'invalid_value');
      trackAnswerRefusal('GET', `/once/${one}?page=2`, 'invalid_value');
      expect(sent()).toHaveLength(1);

      // Another issue on the same route, the same issue on another method: each is its own fact.
      trackAnswerRefusal('GET', `/once/${one}`, 'unrecognized_keys');
      trackAnswerRefusal('PATCH', `/once/${one}`, 'invalid_value');
      expect(sent().map(item => `${item.method} ${item.code}`)).toEqual([
        'GET invalid_value',
        'GET unrecognized_keys',
        'PATCH invalid_value',
      ]);
    });

    it('names the reader of a nested part, each reader its own fact', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackAnswerRefusal('GET', '/conversations/me/messages', 'invalid_type', 'habit_proposal');
      trackAnswerRefusal('GET', '/conversations/me/messages', 'invalid_type', 'habit_proposal');
      trackAnswerRefusal('GET', '/conversations/me/messages', 'invalid_type', 'location_map');
      // A part outside the bounded shape is not sent: the refusal still is.
      trackAnswerRefusal('GET', '/parts', 'invalid_type', 'Not A Part');

      expect(sent()).toEqual([
        {
          kind: 'refusal',
          method: 'GET',
          path: '/api/v1/conversations/me/messages',
          code: 'invalid_type',
          part: 'habit_proposal',
        },
        {
          kind: 'refusal',
          method: 'GET',
          path: '/api/v1/conversations/me/messages',
          code: 'invalid_type',
          part: 'location_map',
        },
        { kind: 'refusal', method: 'GET', path: '/api/v1/parts', code: 'invalid_type' },
      ]);
    });

    it('names a code outside the bounded shape as custom', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackAnswerRefusal('POST', '/shaped', 'Not A Code!');

      expect(sent()).toEqual([
        { kind: 'refusal', method: 'POST', path: '/api/v1/shaped', code: 'custom' },
      ]);
    });

    it('leaves nothing when the flag is unset, and is not remembered as said', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', '');
      trackAnswerRefusal('GET', '/unsaid', 'invalid_value');
      expect(fetchMock).not.toHaveBeenCalled();

      // A page whose reporting starts later still says what it then refuses.
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      trackAnswerRefusal('GET', '/unsaid', 'invalid_value');
      expect(sent()).toHaveLength(1);
    });

    it('never throws when the report cannot leave', () => {
      vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
      fetchMock.mockRejectedValueOnce(new Error('offline'));
      expect(() => trackAnswerRefusal('GET', '/offline', 'invalid_value')).not.toThrow();
    });
  });
});

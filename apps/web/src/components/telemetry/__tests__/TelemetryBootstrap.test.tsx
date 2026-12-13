/**
 * TelemetryBootstrap / TrackView (ADR-178 Phase 4).
 *
 * What must hold:
 * - TrackView emits its funnel event exactly once on mount (flag on);
 * - the PWA install signals are wired globally (arbitration c);
 * - everything stays inert when the flag is off.
 */

import { render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TelemetryBootstrap, TrackView } from '@/components/telemetry/TelemetryBootstrap';

describe('TelemetryBootstrap', () => {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    fetchMock.mockClear();
  });

  it('TrackView emits one funnel event on mount when enabled', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    vi.stubGlobal('fetch', fetchMock);
    render(<TrackView event="landing_view" />);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      events: [{ kind: 'event', event_type: 'landing_view' }],
    });
  });

  it('TrackView stays inert when the flag is off', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', '');
    vi.stubGlobal('fetch', fetchMock);
    render(<TrackView event="landing_view" />);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('emits pwa_install_prompt / pwa_installed on the window signals', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    vi.stubGlobal('fetch', fetchMock);
    render(<TelemetryBootstrap />);
    window.dispatchEvent(new Event('beforeinstallprompt'));
    window.dispatchEvent(new Event('appinstalled'));
    const bodies = fetchMock.mock.calls.map(call => JSON.parse(call[1].body));
    expect(bodies).toContainEqual({
      events: [{ kind: 'event', event_type: 'pwa_install_prompt' }],
    });
    expect(bodies).toContainEqual({
      events: [{ kind: 'event', event_type: 'pwa_installed' }],
    });
  });

  it('reports no LCP painted after the page was first hidden', () => {
    // A page opened in a background tab paints its largest content when it is finally
    // shown, counted from the navigation: past the server's bound, and no wait the
    // person had (web-vitals' rule: only a paint before the page was first hidden).
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    vi.stubGlobal('fetch', fetchMock);
    Object.defineProperty(navigator, 'sendBeacon', { value: undefined, configurable: true });
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    const entry = (entryType: string, startTime: number) => ({
      name: entryType,
      entryType,
      startTime,
      duration: 0,
      toJSON: () => ({}),
    });
    const shift = { ...entry('layout-shift', 10), value: 0.02, hadRecentInput: false };
    class LateLargestPaint implements PerformanceObserver {
      constructor(private readonly report: PerformanceObserverCallback) {}
      observe(options?: PerformanceObserverInit): void {
        const entries: PerformanceEntry[] =
          options?.type === 'largest-contentful-paint'
            ? [entry('largest-contentful-paint', 150_000)]
            : [shift];
        const list: PerformanceObserverEntryList = {
          getEntries: () => entries,
          getEntriesByName: () => [],
          getEntriesByType: () => [],
        };
        this.report(list, this);
      }
      disconnect(): void {}
      takeRecords(): PerformanceEntryList {
        return [];
      }
    }
    vi.stubGlobal('PerformanceObserver', LateLargestPaint);

    render(<TelemetryBootstrap />);
    document.dispatchEvent(new Event('visibilitychange'));

    const sent = fetchMock.mock.calls.flatMap(call => JSON.parse(call[1].body).events);
    expect(sent).toEqual([{ kind: 'vital', metric: 'cls', value: 0.02 }]);
    visibility.mockRestore();
  });

  it('unmount removes the PWA listeners (no leak, no late emission)', () => {
    vi.stubEnv('NEXT_PUBLIC_PRODUCT_TELEMETRY', 'true');
    vi.stubGlobal('fetch', fetchMock);
    const { unmount } = render(<TelemetryBootstrap />);
    unmount();
    window.dispatchEvent(new Event('beforeinstallprompt'));
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

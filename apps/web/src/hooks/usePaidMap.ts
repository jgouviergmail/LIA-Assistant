'use client';

import { useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from 'react';
import { apiClient } from '@/lib/api-client';
import { parseMapAdmission, reportRouteMapLoad, type MapGrant } from '@/lib/route-map-metering';
type Controller = { destroy(): void };
interface Options<Prepared, Mounted extends Controller> {
  purpose?: 'places';
  /**
   * Whether an interactive map is offered here (configured, priced, a signed-in
   * owner, something to show). An offered map loads by itself once it is on
   * screen; a map that is not offered is never asked for.
   */
  offered: boolean;
  prepare(grant: MapGrant): Promise<Prepared>;
  mount(
    prepared: Prepared,
    element: HTMLDivElement,
    grant: MapGrant,
    onFailure: () => void,
    onConstruct: () => void
  ): Mounted;
}

/**
 * How long a card must STAY on screen before its map is asked for. A thread
 * flung through, or one that opens at its top before it jumps to its end, shows
 * cards nobody looks at: each would be billed, and each would take one of the
 * few admissions a minute allows away from the map the person stops at.
 */
export const PAID_MAP_DWELL_MS = 300;
/** The share of the card that must be on screen: a sliver at the edge is not a card being looked at. */
export const PAID_MAP_VISIBLE_SHARE = 0.25;

const never = () => () => {};
const canWatchScreen = () => typeof IntersectionObserver !== 'undefined';
// The server renders as an engine that can watch: no offer is drawn that the browser would withdraw.
const assumeWatchable = () => true;

/**
 * One admitted map: no bill until construction, every async step owner fenced.
 *
 * The map loads by itself once its card is ON SCREEN and stays there (owner
 * decision 2026-11-23, ADR-352 amendment): never for a card under a closed fold
 * or far down a thread nobody scrolled, since each construction is billed. The
 * admission is the same as before (the account's and the instance's ceilings,
 * the per-user rate limit), and it is attempted ONCE per mounted card.
 *
 * The person is ASKED (`explicit`) wherever the map did not come by itself: its
 * load was refused, the engine cannot watch the screen, or a map failed. A
 * refused automatic load says nothing — nobody asked for it — and leaves the
 * preview with the way to the map; once asked, the card stays asked, so the
 * control the person acts from is never taken away under their focus.
 */
export function usePaidMap<Prepared, Mounted extends Controller>(
  options: Options<Prepared, Mounted>
) {
  const [state, setState] = useState<'idle' | 'loading' | 'ready' | 'error'>('idle');
  const [reportFailed, setReportFailed] = useState(false);
  const [asked, setAsked] = useState(false);
  const watchable = useSyncExternalStore(never, canWatchScreen, assumeWatchable);
  const element = useRef<HTMLDivElement>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  const controller = useRef<Mounted | null>(null);
  const lifecycle = useRef(0);
  const pending = useRef<number | null>(null);
  const sequence = useRef(0);
  const reports = useRef(new Map<string, boolean>());
  const reporting = useRef(new Set<string>());
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    lifecycle.current += 1;
    return () => {
      lifecycle.current += 1;
      pending.current = null;
      request.current?.abort();
      controller.current?.destroy();
      controller.current = null;
    };
  }, []);

  async function report(token: string, generation: number) {
    if (reporting.current.has(token)) return;
    reporting.current.add(token);
    try {
      await reportRouteMapLoad(token);
      reports.current.delete(token);
    } catch {
      reports.current.set(token, true);
    } finally {
      reporting.current.delete(token);
      if (lifecycle.current === generation)
        setReportFailed([...reports.current.values()].some(Boolean));
    }
  }
  /** `quiet`: the load nobody asked for; refused, it says nothing and the person is asked instead. */
  async function load(quiet: boolean) {
    if (pending.current !== null || controller.current) return;
    const own = ++sequence.current,
      generation = lifecycle.current;
    const current = () => lifecycle.current === generation && sequence.current === own;
    pending.current = own;
    setState('loading');
    request.current = new AbortController();
    try {
      const raw = await apiClient.post<unknown>(
        `/connectors/google-maps/load-admissions${options.purpose ? '?purpose=places' : ''}`,
        undefined,
        { signal: request.current.signal, timeout: 10000 }
      );
      const grant = parseMapAdmission(raw, options.purpose === 'places');
      if (!grant) throw new Error('Invalid map admission');
      if (!current()) return;
      const prepared = await options.prepare(grant);
      if (!current() || !element.current) return;
      controller.current = options.mount(
        prepared,
        element.current,
        grant,
        () => {
          if (!current()) return;
          controller.current?.destroy();
          controller.current = null;
          setAsked(true);
          setState('error');
        },
        () => {
          reports.current.set(grant.load_token, false);
          void report(grant.load_token, generation);
        }
      );
      setState('ready');
    } catch {
      if (!current()) return;
      setAsked(true);
      setState(quiet ? 'idle' : 'error');
    } finally {
      if (pending.current === own) pending.current = null;
    }
  }
  function activate() {
    return load(false);
  }

  const automatic = options.offered && watchable && !asked;
  const onSeen = useEffectEvent(() => {
    void load(true);
  });
  useEffect(() => {
    const watched = sentinel.current;
    if (!automatic || state !== 'idle' || !watched) return;
    let dwell: ReturnType<typeof setTimeout> | null = null;
    const observer = new IntersectionObserver(
      entries => {
        // Several crossings may be delivered at once: the last one is where the card is.
        if (!entries.at(-1)?.isIntersecting) {
          if (dwell !== null) clearTimeout(dwell);
          dwell = null;
          return;
        }
        dwell ??= setTimeout(() => {
          observer.disconnect();
          onSeen();
        }, PAID_MAP_DWELL_MS);
      },
      { threshold: PAID_MAP_VISIBLE_SHARE }
    );
    observer.observe(watched);
    return () => {
      if (dwell !== null) clearTimeout(dwell);
      observer.disconnect();
    };
  }, [automatic, state]);

  function retryReport() {
    for (const [token, failed] of reports.current) {
      if (failed) void report(token, lifecycle.current);
    }
  }
  return {
    state,
    reportFailed,
    element,
    sentinel,
    controller,
    /** The map will come by itself once the card is looked at: its place is kept. */
    coming: automatic && state === 'idle',
    /** The person is asked, and stays asked: the map did not come by itself. */
    explicit: options.offered && !automatic,
    activate,
    retryReport,
  };
}

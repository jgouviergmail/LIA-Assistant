/**
 * How the interactive maps take gestures and speak (owner request 2026-11-20, as in
 * the weather POC): the wheel zooms at once with a mouse or a trackpad, a touch
 * screen keeps one finger for the conversation, full screen is offered, and the
 * map's own labels speak the page's language.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { MapsLibrary, MapsMap, MapsBounds } from '../google-maps-sdk';

function pointer(fine: boolean | null) {
  if (fine === null) {
    vi.stubGlobal('matchMedia', undefined);
    return;
  }
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({ matches: query === '(pointer: fine)' && fine }))
  );
}

function fakeMaps(): MapsLibrary & { Map: ReturnType<typeof vi.fn> } {
  const map: MapsMap = { fitBounds: vi.fn(), setOptions: vi.fn() };
  return {
    MapTypeControlStyle: { DROPDOWN_MENU: 1 },
    Map: vi.fn(function () {
      return map;
    }),
    Polyline: vi.fn(function () {
      return {
        setMap: vi.fn(),
        setOptions: vi.fn(),
        addListener: vi.fn(() => ({ remove: vi.fn() })),
      };
    }),
    LatLngBounds: vi.fn(function (): MapsBounds {
      return { extend: vi.fn() };
    }),
    event: { clearInstanceListeners: vi.fn() },
  };
}

const route = {
  primary_id: 'route-0',
  omitted_count: 0,
  routes: [
    {
      id: 'route-0',
      path: [
        { lat: 48.85, lng: 2.35 },
        { lat: 48.86, lng: 2.36 },
      ],
      duration_seconds: 600,
      distance_meters: 1500,
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  document.documentElement.lang = '';
  delete window.liaRouteMapsCallbacks;
  delete window.gm_authFailure;
  document.head
    .querySelectorAll('script[src*="maps.googleapis.com"]')
    .forEach(script => script.remove());
});

describe('gestures', () => {
  it.each([
    [true, 'greedy'],
    [false, 'cooperative'],
    [null, 'cooperative'],
  ] as const)('a fine pointer %s takes the wheel as %s', async (fine, expected) => {
    pointer(fine);
    const { mapGestureHandling } = await import('../google-maps-sdk');
    expect(mapGestureHandling()).toBe(expected);
  });

  it('builds a route map that zooms on the wheel and offers full screen', async () => {
    pointer(true);
    const { mountRouteMap } = await import('../google-route-map');
    const maps = fakeMaps();
    mountRouteMap(maps, document.createElement('div'), route, vi.fn(), vi.fn());
    expect(maps.Map).toHaveBeenCalledWith(
      expect.any(HTMLElement),
      expect.objectContaining({ gestureHandling: 'greedy', fullscreenControl: true })
    );
  });

  it('keeps two fingers for a route map on a touch screen', async () => {
    pointer(false);
    const { mountRouteMap } = await import('../google-route-map');
    const maps = fakeMaps();
    mountRouteMap(maps, document.createElement('div'), route, vi.fn(), vi.fn());
    expect(maps.Map).toHaveBeenCalledWith(
      expect.any(HTMLElement),
      expect.objectContaining({ gestureHandling: 'cooperative' })
    );
  });
});

describe('the language of the map', () => {
  it.each([
    ['fr', 'fr'],
    ['de', 'de'],
    ['zh', 'zh-CN'],
  ])('a page in %s loads the SDK in %s', async (page, expected) => {
    document.documentElement.lang = page;
    const { loadMapsSdk } = await import('../google-maps-sdk');
    void loadMapsSdk('public-key').catch(() => {});
    const script = document.head.querySelector<HTMLScriptElement>(
      'script[src*="maps.googleapis.com"]'
    );
    expect(new URL(script!.src).searchParams.get('language')).toBe(expected);
  });

  it('lets the SDK choose when the page states no language', async () => {
    const { loadMapsSdk } = await import('../google-maps-sdk');
    void loadMapsSdk('public-key').catch(() => {});
    const script = document.head.querySelector<HTMLScriptElement>(
      'script[src*="maps.googleapis.com"]'
    );
    expect(new URL(script!.src).searchParams.has('language')).toBe(false);
  });
});

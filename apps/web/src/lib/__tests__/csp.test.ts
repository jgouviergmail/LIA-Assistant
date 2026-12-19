/**
 * CSP policy builders — non-regression tests (ADR-098).
 *
 * Two CSP regressions shipped blind before these tests existed (wave-3
 * audit): voice AudioWorklets (blob: missing from script-src) and the
 * interactive-map Google Maps embed (no frame-src). Every directive that a
 * runtime feature depends on is pinned here so a future hardening pass
 * cannot silently re-break it.
 */

import { describe, it, expect } from 'vitest';

import {
  APP_HEADERS_SOURCE,
  DEFAULT_COEP_MODE,
  DEFAULT_HSTS_MAX_AGE,
  WIDGET_FRAME_CORP,
  WIDGET_FRAME_PATH,
  buildAppCsp,
  buildConnectSrc,
  buildHsts,
  buildWidgetFrameCsp,
  resolveCoepMode,
  widgetFrameCoep,
} from '../csp';

/** Parse a policy string into a directive → sources map. */
function parsePolicy(policy: string): Map<string, string[]> {
  const map = new Map<string, string[]>();
  for (const raw of policy.split(';')) {
    const parts = raw.trim().split(/\s+/);
    const [directive, ...sources] = parts;
    if (directive) map.set(directive, sources);
  }
  return map;
}

describe('buildAppCsp (strict app policy)', () => {
  const prod = parsePolicy(buildAppCsp(false, 'https://api.example.com'));
  const dev = parsePolicy(buildAppCsp(true, undefined));

  it('keeps blob: in script-src — voice AudioWorklets load code from blob: URLs (worklet destination is governed by script-src, not worker-src)', () => {
    expect(prod.get('script-src')).toContain('blob:');
    expect(dev.get('script-src')).toContain('blob:');
  });

  it('keeps wasm-unsafe-eval in script-src (the wake-word engine, ADR-329)', () => {
    expect(prod.get('script-src')).toContain("'wasm-unsafe-eval'");
  });

  it('allows eval only in dev (turbopack HMR)', () => {
    expect(dev.get('script-src')).toContain("'unsafe-eval'");
    expect(prod.get('script-src')).not.toContain("'unsafe-eval'");
  });

  it('declares frame-src with self + the maps embed path (interactive-map) + the Turnstile challenge frame (ADR-364)', () => {
    expect(prod.get('frame-src')).toEqual([
      "'self'",
      'https://www.google.com/maps/embed',
      'https://challenges.cloudflare.com',
    ]);
  });

  it('keeps the worker sources: the wake-word worker (ADR-329) and the service worker', () => {
    expect(prod.get('worker-src')).toEqual(["'self'", 'blob:']);
  });

  it('allows only the beacon, exact Maps SDK hosts and the Turnstile loader, never general Google scripts', () => {
    const scriptSrc = prod.get('script-src') ?? [];
    expect(scriptSrc.filter(s => s.startsWith('https://'))).toEqual([
      'https://static.cloudflareinsights.com',
      'https://maps.googleapis.com',
      'https://maps.gstatic.com',
      'https://challenges.cloudflare.com',
    ]);
  });

  it('covers Google Fonts (stylesheet + font files)', () => {
    expect(prod.get('style-src')).toContain('https://fonts.googleapis.com');
    expect(prod.get('font-src')).toContain('https://fonts.gstatic.com');
  });

  it('keeps blob: images (attachment previews) and https: images (chat markdown)', () => {
    expect(prod.get('img-src')).toEqual(expect.arrayContaining(['blob:', 'https:', 'data:']));
  });

  it('lets media come from any https origin — the landing video is hosted where the operator says (ADR-330)', () => {
    // The pages are prebuilt and host-neutral, so the media origin cannot be
    // named here; the same posture img-src already has.
    expect(prod.get('media-src')).toEqual(
      expect.arrayContaining(["'self'", 'blob:', 'data:', 'https:'])
    );
    expect(dev.get('media-src')).toContain('https:');
  });

  it('locks object-src, base-uri, form-action, frame-ancestors', () => {
    expect(prod.get('object-src')).toEqual(["'none'"]);
    expect(prod.get('base-uri')).toEqual(["'self'"]);
    expect(prod.get('form-action')).toEqual(["'self'"]);
    expect(prod.get('frame-ancestors')).toEqual(["'self'"]);
  });
});

describe('buildConnectSrc', () => {
  // Hosts are spelled out here on purpose: asserting against the exported
  // constant would make a typo in that constant pass its own pinning test.
  const FIREBASE_HOSTS =
    'https://firebaseinstallations.googleapis.com https://fcmregistrations.googleapis.com';
  // Provider signaling hosts, including ElevenLabs' WebRTC LiveKit signaling
  // and Fish Audio's LiveKit Cloud project (its socket, and the origin the
  // LiveKit client reads the project's region settings from), then Fish
  // Audio's Realtime API socket (the connector's model with no agent).
  const LIVE_HOSTS =
    'wss://generativelanguage.googleapis.com wss://api.elevenlabs.io wss://livekit.rtc.elevenlabs.io wss://fish-agent-dn1z7qaf.livekit.cloud https://fish-agent-dn1z7qaf.livekit.cloud wss://api.fish.audio wss://api.simli.ai';
  const MAPS_HOSTS = 'https://maps.googleapis.com https://maps.gstatic.com';

  it('includes the API origin and its websocket variant in prod', () => {
    expect(buildConnectSrc(false, 'https://api.example.com')).toBe(
      `'self' https://api.example.com wss://api.example.com ${FIREBASE_HOSTS} ${LIVE_HOSTS} ${MAPS_HOSTS}`
    );
  });

  it('falls back to self (plus push enrolment and the live provider) on malformed API URL', () => {
    const value = buildConnectSrc(false, 'not a url');
    expect(value).toBe(`'self' ${FIREBASE_HOSTS} ${LIVE_HOSTS} ${MAPS_HOSTS}`);
    expect(value).not.toContain('not a url');
  });

  // ADR-299: the live mode opens the provider's WebSocket from the page, on a
  // credential the API minted — the audio never transits the API, so the host
  // must be allowlisted here. An exact host, never a wildcard.
  it('allows every live provider WebSocket host in prod and dev', () => {
    for (const host of LIVE_HOSTS.split(' ')) {
      expect(buildConnectSrc(false, 'https://api.example.com').split(' ')).toContain(host);
      expect(buildConnectSrc(true, undefined).split(' ')).toContain(host);
      expect(
        parsePolicy(buildAppCsp(false, 'https://api.example.com')).get('connect-src')
      ).toContain(host);
    }
  });

  it('adds HMR websockets and local API origins in dev', () => {
    const value = buildConnectSrc(true, undefined);
    expect(value).toContain('ws:');
    expect(value).toContain('http://localhost:8000');
  });

  // Regression, 2026-07-24: the first CSP (v1.21.5, 2026-07-03) never
  // allowlisted these two hosts, so `getToken()` died on "Refused to connect"
  // and NO browser could enrol for push — first activation included. It stayed
  // invisible for three weeks because delivery to already-registered devices
  // is server-side and needs no client call to Google. Both hosts are used
  // sequentially (FIS mints the auth token fcmregistrations then requires), so
  // dropping either one re-breaks enrolment.
  it.each([
    ['https://firebaseinstallations.googleapis.com'],
    ['https://fcmregistrations.googleapis.com'],
  ])('allows %s — Firebase Web Push enrolment fetches it from the document', host => {
    expect(buildConnectSrc(false, 'https://api.example.com').split(' ')).toContain(host);
    expect(buildConnectSrc(true, undefined).split(' ')).toContain(host);
    expect(parsePolicy(buildAppCsp(false, 'https://api.example.com')).get('connect-src')).toContain(
      host
    );
  });

  it('keeps the allowlist to exact hosts — never a wildcard Google origin', () => {
    const sources = buildConnectSrc(false, 'https://api.example.com').split(' ');
    expect(sources.filter(s => s.includes('googleapis.com'))).toEqual([
      'https://firebaseinstallations.googleapis.com',
      'https://fcmregistrations.googleapis.com',
      'wss://generativelanguage.googleapis.com',
      'https://maps.googleapis.com',
    ]);
    expect(sources).not.toContain('https:');
    expect(sources).not.toContain('*');
    // The ElevenLabs host is exact too: the API host, never the whole domain.
    expect(sources.filter(s => s.includes('elevenlabs'))).toEqual([
      'wss://api.elevenlabs.io',
      'wss://livekit.rtc.elevenlabs.io',
    ]);
    // LiveKit Cloud is shared by every tenant: ONE project's host, twice (its
    // socket and its settings origin), never the whole `livekit.cloud` domain.
    expect(sources.filter(s => s.includes('livekit.cloud'))).toEqual([
      'wss://fish-agent-dn1z7qaf.livekit.cloud',
      'https://fish-agent-dn1z7qaf.livekit.cloud',
    ]);
    // Fish Audio's Realtime API: its one socket host, never the vendor's domain.
    expect(sources.filter(s => s.includes('fish.audio'))).toEqual(['wss://api.fish.audio']);
    expect(sources.some(s => s.includes('*'))).toBe(false);
  });
});

describe('buildWidgetFrameCsp (airlock policy)', () => {
  const policy = parsePolicy(buildWidgetFrameCsp());

  it('allows third-party CDN runtimes (scripts, styles, fonts) — the reason the airlock exists', () => {
    expect(policy.get('script-src')).toEqual(
      expect.arrayContaining(['https:', 'blob:', "'unsafe-inline'"])
    );
    expect(policy.get('style-src')).toEqual(expect.arrayContaining(['https:', "'unsafe-inline'"]));
    expect(policy.get('font-src')).toEqual(expect.arrayContaining(['https:', 'data:']));
  });

  it("locks frame-ancestors to 'self' — the one directive doing real security work (no external site may embed the shell unsandboxed)", () => {
    expect(policy.get('frame-ancestors')).toEqual(["'self'"]);
  });

  it('keeps object-src none and base-uri none', () => {
    expect(policy.get('object-src')).toEqual(["'none'"]);
    expect(policy.get('base-uri')).toEqual(["'none'"]);
  });
});

describe('headers routing (app policy vs airlock)', () => {
  it('excludes exactly the widget frame path from the app-policy source pattern', () => {
    // path-to-regexp semantics: '/((?!widget-frame\.html).*)'
    const re = new RegExp('^/((?!widget-frame\\.html).*)$');
    expect(re.test(WIDGET_FRAME_PATH)).toBe(false);
    expect(re.test('/')).toBe(true);
    expect(re.test('/fr')).toBe(true);
    expect(re.test('/fr/chat')).toBe(true);
    expect(re.test('/api/v1/health')).toBe(true);
    expect(re.test('/models/wake/v1/fr/manifest.json')).toBe(true);
  });

  it('keeps the exported pattern in sync with the regex used above', () => {
    expect(APP_HEADERS_SOURCE).toBe('/((?!widget-frame\\.html).*)');
  });

  it('serves the shell from the public root', () => {
    expect(WIDGET_FRAME_PATH).toBe('/widget-frame.html');
  });
});

describe('resolveCoepMode (COEP posture)', () => {
  it('defaults to credentialless — require-corp blocks every external embed on WebKit, where the Chromium-only `credentialless` attribute that lifts it does not exist', () => {
    expect(DEFAULT_COEP_MODE).toBe('credentialless');
    expect(resolveCoepMode(undefined)).toBe('credentialless');
  });

  it('honours an explicit require-corp opt-in (reverting the posture without a rebuild)', () => {
    expect(resolveCoepMode('require-corp')).toBe('require-corp');
    expect(resolveCoepMode('  Require-Corp  ')).toBe('require-corp');
  });

  it('never emits a value the platform would ignore — unknown input falls back to the default', () => {
    // A typo must not silently drop cross-origin isolation by emitting an
    // unparseable header value.
    for (const raw of ['', '   ', 'unsafe-none', 'require corp', 'true', 'credential-less']) {
      expect(resolveCoepMode(raw)).toBe(DEFAULT_COEP_MODE);
    }
  });
});

describe('widgetFrameCoep (the airlock shell follows the app posture)', () => {
  it('lets a widget load its CDN scripts under the default posture', () => {
    // Measured 2026-12-11: under a fixed `require-corp`, AllTrails' widget lost
    // `mapbox-gl.js` (no CORP header) and never loaded — « mapboxgl is not defined ».
    // `credentialless` sends such a request without credentials instead of refusing it.
    expect(widgetFrameCoep(DEFAULT_COEP_MODE)).toBe('credentialless');
  });

  it('keeps require-corp where the operator chose it: a shell must satisfy its parent', () => {
    // WebKit implements no `credentialless`: under a require-corp parent it would read
    // the shell as declaring nothing and refuse to frame it (ADR-136).
    expect(widgetFrameCoep('require-corp')).toBe('require-corp');
  });

  it('lets any engine frame the sandboxed shell under COEP', () => {
    // Measured 2026-12-12: Firefox reads a sandboxed frame (an opaque origin) as another
    // origin and refused the shell under either COEP posture « due to its
    // Cross-Origin-Resource-Policy header (or lack thereof) »: every MCP App stayed blank.
    // `cross-origin` loads it on Chromium, Firefox and WebKit; framing stays the shell's
    // `frame-ancestors 'self'`.
    expect(WIDGET_FRAME_CORP).toBe('cross-origin');
    expect(buildWidgetFrameCsp()).toContain("frame-ancestors 'self'");
  });
});

describe('buildHsts (SEC-025)', () => {
  it('emits a max-age with the requested value', () => {
    expect(buildHsts(31536000)).toBe('max-age=31536000');
  });

  it('never emits includeSubDomains or preload (near-irreversible — out of scope)', () => {
    const value = buildHsts(63072000);
    expect(value).not.toContain('includeSubDomains');
    expect(value).not.toContain('preload');
  });

  it('falls back to the conservative default for invalid/absent max-age', () => {
    // Number(undefined) === NaN, Number('') === 0 — both must fall back.
    expect(buildHsts(Number(undefined))).toBe(`max-age=${DEFAULT_HSTS_MAX_AGE}`);
    expect(buildHsts(0)).toBe(`max-age=${DEFAULT_HSTS_MAX_AGE}`);
    expect(buildHsts(-1)).toBe(`max-age=${DEFAULT_HSTS_MAX_AGE}`);
    expect(buildHsts()).toBe(`max-age=${DEFAULT_HSTS_MAX_AGE}`);
  });

  it('floors fractional values to an integer max-age', () => {
    expect(buildHsts(100.9)).toBe('max-age=100');
  });

  it('keeps a conservative default (<= 1 day) so rollout starts short', () => {
    expect(DEFAULT_HSTS_MAX_AGE).toBeLessThanOrEqual(86_400);
  });
});

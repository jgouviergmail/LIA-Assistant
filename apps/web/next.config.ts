import type { NextConfig } from 'next';
import { configureNativeEngine } from './src/lib/writing/native-build';
import screenshotManifest from './public/screenshots/manifest.json';
import applicationProof from './public/screenshots/proof/manifest.json';
import monitoringProof from './public/screenshots/proof/grafana-manifest.json';

import {
  APP_HEADERS_SOURCE,
  WIDGET_FRAME_CORP,
  WIDGET_FRAME_PATH,
  buildAppCsp,
  buildHsts,
  buildWidgetFrameCsp,
  resolveCoepMode,
  widgetFrameCoep,
} from './src/lib/csp';
import { nonIndexedHeaderSources } from './src/lib/public-pages';

// Allowed dev origins for cross-origin requests in development
// Must include patterns for local network access
const envOrigins = process.env.NEXT_PUBLIC_ALLOWED_DEV_ORIGINS
  ? process.env.NEXT_PUBLIC_ALLOWED_DEV_ORIGINS.split(',').map(o => o.trim())
  : [];
// Note: Wildcard patterns may not work in Next.js 16, use explicit origins
const allowedDevOrigins = [...new Set([...envOrigins, 'localhost', '127.0.0.1'])];

// --- Content-Security-Policy (audit wave 3, A4 + widget airlock) ---
// Both policies (strict app CSP + permissive widget-frame CSP) live in
// src/lib/csp.ts — a pure module shared with unit tests so every directive
// change is covered by non-regression tests (two CSP regressions shipped
// blind before this: voice worklets and the interactive-map embed).
const isDev = process.env.NODE_ENV === 'development';

// SEC-025: HSTS max-age (seconds), env-tunable so it can be ramped up in
// production without a rebuild. Invalid/absent → conservative default in
// buildHsts(). Only emitted in production (see headers() below) — pinning
// localhost to HTTPS-only would break local HTTP dev.
const hstsMaxAge = Number(process.env.HSTS_MAX_AGE);

// Cross-Origin-Embedder-Policy posture (ADR-136). The VALUE is measured, not a
// default: `require-corp` blocks every external embed on WebKit (all iOS
// browsers), because the lift depends on the Chromium-only `credentialless`
// iframe attribute. See CoepMode in src/lib/csp.ts for the engine matrix.
// Env-tunable (COEP_MODE) so the posture can be reverted by restarting the
// container, without a rebuild.
const coepMode = resolveCoepMode(process.env.COEP_MODE);

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  compress: true,
  images: {
    localPatterns: [
      { pathname: '/**', search: '' },
      // Permit only the gallery's current content revision, keeping other
      // query-bearing image URLs outside the optimizer's allowlist.
      { pathname: '/screenshots/*.png', search: `?v=${screenshotManifest.revision}` },
      ...[applicationProof, monitoringProof].flatMap(proof =>
        proof.images.map(image => ({
          pathname: `/screenshots/proof/${image.file}`,
          search: `?v=${proof.revision}`,
        }))
      ),
    ],
  },

  // E2E: let a production build/serve coexist with the running dev server in
  // the same bind-mounted tree. The hermetic E2E suite builds with
  // NEXT_DIST_DIR=.next-e2e and serves it on a separate port while `next dev`
  // keeps using `.next` untouched (see apps/web/e2e/README.md). Unset
  // (default) everywhere else, including the production Docker image.
  distDir: process.env.NEXT_DIST_DIR || '.next',

  // Isolated world previews reserve the corners for touch controls. Only the
  // development status badge is suppressed; build/runtime error overlays stay
  // active. Ordinary development and production retain their normal behavior.
  ...(isDev && /^\.next-world(?:-|$)/.test(process.env.NEXT_DIST_DIR ?? '')
    ? { devIndicators: false }
    : {}),

  // Production build configuration for Docker
  output: 'standalone',
  // The engine's own distribution is self-hosted intact, including its notices.
  // The AGPL facade is a lazy client chunk; the separately licensed engine stays intact.
  serverExternalPackages: ['superdoc', '@superdoc/docx-engine'],
  webpack: (config, context) => {
    if (!context.isServer) {
      config.plugins.push(
        new context.webpack.DefinePlugin({
          __VUE_OPTIONS_API__: true,
          __VUE_PROD_DEVTOOLS__: false,
          __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: false,
        })
      );
    }
    return configureNativeEngine(config, context.isServer);
  },

  // Allow development access from local network (configured via NEXT_PUBLIC_ALLOWED_DEV_ORIGINS)
  ...(allowedDevOrigins && { allowedDevOrigins }),

  // Typed routes disabled due to incompatibility with i18n dynamic routes
  typedRoutes: false,

  // The build type-checks the shipped code: tsconfig.json without the tests and the
  // dev server's route types, which the lint checks whole (the reason is in the file).
  typescript: {
    tsconfigPath: 'tsconfig.build.json',
  },

  // Turbopack configuration (default in Next.js 16)
  turbopack: {},

  experimental: {
    // The same-origin notification stream sends periodic keepalives. Next's
    // default 30s idle timeout raced their boundary and severed healthy SSE
    // connections. Keep a bounded idle timeout with room for several pulses;
    // individual application requests retain their client/API deadlines.
    proxyTimeout: 90_000,
    // Increase proxy body size limit for RAG document uploads (default: 10MB)
    // Must match RAG_SPACES_MAX_FILE_SIZE_MB (20MB) + overhead for multipart encoding
    proxyClientMaxBodySize: '25mb',
    // No route is predicted from the SHAPE of a URL: the i18n middleware
    // rewrites every default-language path (`/more` → `/fr/more`), so once the
    // client had learned `/` as `/[lng]`, a link prefetched afterwards read
    // `/more` as `lng = more`, asked for a segment that does not exist (404)
    // and re-fetched the 1.8 MB `[lng]` layout segment forever — measured on
    // Next 16.4.1: ~6 requests per second per link for /login, /register and
    // /more, so a public page never went idle. Each link fetches its own tree
    // instead, as the links prefetched before that learning already did.
    optimisticRouting: false,
    // Next 16.5 writes an « upgrade reminders » block into AGENTS.md that tells coding
    // agents to follow the CLI's upgrade prompts. Versions move here through the
    // dependency watch and its cooldowns (ADR-331), never through a reminder, and
    // AGENTS.md is generated from CLAUDE.md (`task docs:sync-agents`): off.
    agentUpgrade: false,
    // qemu-emulated cross-arch Docker builds (the arm64 image built on the
    // amd64 CI runner) flakily kill Next's parallel build workers with SIGILL
    // ("qemu: uncaught target signal 4"). Dockerfile.prod sets
    // NEXT_BUILD_CPUS=1 ONLY under emulation: a single build worker, plus a
    // retry margin for pages whose generation attempt was killed. Native
    // builds (env absent) keep Next's default parallelism.
    ...(process.env.NEXT_BUILD_CPUS
      ? {
          cpus: Number(process.env.NEXT_BUILD_CPUS),
          staticGenerationRetryCount: 3,
        }
      : {}),
  },

  // Environment variables.
  // `??`, NOT `||`: an EXPLICIT empty string means "same-origin relative
  // /api/v1 URLs through the BFF proxy" (hermetic E2E/CI builds set
  // NEXT_PUBLIC_API_URL=""). `||` silently rewrote it to the dev fallback and
  // every browser call went cross-origin, missing the route mocks. Only a
  // truly ABSENT variable gets the dev fallback. This block is inlined into
  // the client bundle, so it is the root of what every consumer reads.
  env: {
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000',
  },

  // Headers for security
  async headers() {
    return [
      {
        // Unified service worker (D5, ADR-146): must revalidate on every
        // check so a new release's SW (bumped CACHE_VERSION) deploys
        // promptly instead of being pinned by an HTTP cache.
        source: '/firebase-messaging-sw.js',
        headers: [{ key: 'Cache-Control', value: 'no-cache' }],
      },
      {
        // Wake-word models (ADR-329): every model file is named after its
        // SHA-256 (a retrained model is a new URL), so it is immutable ...
        source: '/models/wake/:version/:directory/:file',
        headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }],
      },
      {
        // ... except the manifest, which keeps its name and points at them:
        // revalidated, so a new model reaches the browser at once. Declared
        // AFTER the rule above, which it overrides (the last match wins).
        source: '/models/wake/:version/:language/manifest.json',
        headers: [{ key: 'Cache-Control', value: 'no-cache' }],
      },
      {
        // ONNX Runtime Web's binary, under its release's directory
        // (scripts/copy-ort-runtime.mjs): an upgrade is a new URL.
        source: '/ort/:version/:file',
        headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }],
      },
      {
        // PDF.js's worker and data, under its release's directory
        // (scripts/copy-pdf-runtime.mjs): an upgrade is a new URL.
        source: '/pdfjs/:version/:path*',
        headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }],
      },
      {
        // The 3D companions' shapes and still pictures (ADR-425), under the version of
        // their model (scripts/assets/package_model_art.mjs): a new shape is a new URL.
        source: '/avatars/:companion([a-z]+3d)/:version(v\\d+)/:file',
        headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }],
      },
      {
        // Every route EXCEPT the widget airlock (negative lookahead): the
        // airlock carries its own permissive CSP below, and two CSP headers
        // on one response would enforce their intersection.
        source: APP_HEADERS_SOURCE,
        headers: [
          // SEC-025: HSTS on the frontend (the public HTTPS response lacked it;
          // the API already sends it). Production only — see hstsMaxAge above.
          // Starts with a short max-age and NO includeSubDomains/preload.
          ...(isDev ? [] : [{ key: 'Strict-Transport-Security', value: buildHsts(hstsMaxAge) }]),
          {
            key: 'X-DNS-Prefetch-Control',
            value: 'on',
          },
          {
            key: 'X-Frame-Options',
            value: 'SAMEORIGIN',
          },
          {
            key: 'X-Content-Type-Options',
            value: 'nosniff',
          },
          {
            key: 'Referrer-Policy',
            value: 'origin-when-cross-origin',
          },
          // COOP/COEP headers for WASM SharedArrayBuffer (Sherpa-onnx voice mode)
          // Note: OAuth uses redirect flow (not popups), so COOP won't break auth
          // require-corp enables crossOriginIsolated on ALL browsers including Safari iOS.
          // Cross-origin resources (Google Fonts, Google profile images) are handled via:
          // - Google Fonts: crossOrigin="anonymous" attribute (CORS-enabled by Google)
          // - Google profile images: proxied via /api/v1/auth/profile-image-proxy
          // - MCP App iframes: same-origin airlock shell (sends its own COEP
          //   below); its CDN subresources proved COEP-compatible pre-CSP
          {
            key: 'Cross-Origin-Embedder-Policy',
            value: coepMode,
          },
          {
            key: 'Cross-Origin-Opener-Policy',
            value: 'same-origin',
          },
          // Strict CSP (audit A4) — see src/lib/csp.ts for the rationale of
          // each directive
          {
            key: 'Content-Security-Policy',
            value: buildAppCsp(isDev, process.env.NEXT_PUBLIC_API_URL),
          },
        ],
      },
      // Routes kept out of the index (src/lib/public-pages.ts) say so on the
      // wire: robots.txt forbids a crawl, it cannot forbid indexing an
      // address someone else linked, and several of these carry a token.
      ...nonIndexedHeaderSources().map(source => ({
        source,
        headers: [{ key: 'X-Robots-Tag', value: 'noindex, nofollow' }],
      })),
      {
        // Widget airlock (see src/lib/csp.ts + ADR-098): third-party MCP App
        // widgets are bootstrapped into this same-origin shell so they get a
        // dedicated permissive CSP while the app policy above stays strict.
        // Isolation comes from the iframe sandbox (opaque origin), not CSP.
        source: WIDGET_FRAME_PATH,
        headers: [
          {
            key: 'Content-Security-Policy',
            value: buildWidgetFrameCsp(),
          },
          // Parent responses carry a COEP value (see coepMode above); a nested
          // document must itself enable COEP or the browser refuses to load it
          // in the frame. The shell takes the app's own posture: a fixed
          // `require-corp` refused every widget CDN script without a CORP header
          // (AllTrails' Mapbox, 2026-12-11) — see widgetFrameCoep in src/lib/csp.ts.
          {
            key: 'Cross-Origin-Embedder-Policy',
            value: widgetFrameCoep(coepMode),
          },
          // Framed sandboxed, the shell is another origin to Firefox, which refuses it
          // under COEP without this (measured 2026-12-12) — see WIDGET_FRAME_CORP.
          {
            key: 'Cross-Origin-Resource-Policy',
            value: WIDGET_FRAME_CORP,
          },
          {
            key: 'X-Content-Type-Options',
            value: 'nosniff',
          },
          // Legacy twin of frame-ancestors 'self' (belt and braces)
          {
            key: 'X-Frame-Options',
            value: 'SAMEORIGIN',
          },
          // The shell never needs to leak the app's URLs to widget CDNs
          {
            key: 'Referrer-Policy',
            value: 'no-referrer',
          },
        ],
      },
    ];
  },

  // API Rewrites for BFF Pattern
  // In development: Proxy /api/v1/* to backend container
  // This enables cross-port cookie sharing (SameSite=Lax) in development
  // In production: Use reverse proxy (nginx/Traefik) instead
  async rewrites() {
    // Match the configured API listener. A legacy HTTP alias may coexist with
    // an HTTPS-only dev API; choosing the alias makes every proxy call reset.
    const apiUrl =
      process.env.API_URL_SERVER || process.env.API_URL_SERVER_HTTP || 'http://api:8000';

    return [
      {
        source: '/api/v1/:path*',
        destination: `${apiUrl}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;

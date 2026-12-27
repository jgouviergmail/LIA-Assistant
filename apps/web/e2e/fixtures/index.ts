/**
 * Extended Playwright test with hermetic API isolation + auth mocking (F031).
 *
 * Every test gets the API catch-all installed automatically (auto fixture, so
 * it is the lowest-priority route). `mockApi` registers higher-priority
 * specific mocks; `authenticate` seeds a session cookie and mocks `/auth/me`
 * with a deterministic user so authenticated pages render without a backend.
 *
 * Every test also runs at the suite's present: its pages' `Date` is shifted to
 * E2E_NOW before the journey begins (`./clock`), unless it declares `realClock`;
 * timers and `requestAnimationFrame` stay the browser's own.
 */
import { test as base, expect } from '@playwright/test';
import { installApiCatchAll, registerRoutes, stopApiRequests, type MockRoute } from './api-mock';
import { createApiNetworkGuard, type ApiNetworkGuard } from './api-network-guard';
import { pinSuiteClock, releaseSuiteClock } from './clock';
import { minimizeCompanionOnPhones } from './companion';
import { dashboardShellMocks } from './dashboard-shell';
import { makeTestUser, type TestUser } from './test-user';
import { installDevHmr } from './dev-hmr';

interface Options {
  /**
   * Why this journey's pages read the real date instead of the suite's present,
   * or null (the default): their `Date` is then shifted to E2E_NOW, flowing,
   * before the journey begins. A reason is a sentence; the clock guard holds it.
   */
  realClock: string | null;
}

interface Fixtures {
  apiNetworkGuard: ApiNetworkGuard;
  /** Auto-installed: the context's `Date` at the suite's present (see `realClock`). */
  _suiteClock: void;
  /** Auto-installed lowest-priority catch-all (un-mocked API → 501). */
  _apiIsolation: void;
  /** Register specific API mocks (win over the catch-all). */
  mockApi: (routes: MockRoute[]) => Promise<void>;
  /**
   * Seed a session cookie and mock /auth/me so the app renders as signed-in;
   * on a phone, the companion starts minimized aside unless the spec stored its
   * own preference (`minimizeCompanionOnPhones`).
   */
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>;
}

export const test = base.extend<Options & Fixtures>({
  realClock: [null, { option: true }],
  _suiteClock: [
    async ({ context, realClock }, provide) => {
      if (realClock === null) await pinSuiteClock(context);
      else releaseSuiteClock();
      await provide();
    },
    { auto: true },
  ],
  apiNetworkGuard: async ({ baseURL }, provide) => {
    if (baseURL && new URL(baseURL).protocol !== 'http:') {
      throw new Error('Hermetic E2E requires an HTTP app server; set E2E_BASE_URL to http://...');
    }
    const guard = await createApiNetworkGuard();
    try {
      await provide(guard);
    } finally {
      await guard.close();
    }
  },
  proxy: async ({ apiNetworkGuard }, provide) => {
    await provide(apiNetworkGuard.proxy);
  },
  _apiIsolation: [
    async ({ page, apiNetworkGuard, baseURL }, provide) => {
      const stopHmr = await installDevHmr(page, baseURL);
      try {
        await installApiCatchAll(page);
        await provide();
      } finally {
        stopHmr();
        apiNetworkGuard.quarantine();
        await stopApiRequests(page);
      }
    },
    { auto: true, timeout: 10_000 },
  ],

  mockApi: async ({ page }, provide) => {
    await provide(routes => registerRoutes(page, routes));
  },

  authenticate: async ({ page, context, baseURL }, provide) => {
    await provide(async overrides => {
      if (!baseURL) throw new Error('Hermetic authentication requires the configured app URL');
      const user = makeTestUser(overrides);
      // The real session cookie is HTTP-only and validated server-side; here
      // /auth/me is intercepted, so the value is irrelevant — we only seed a
      // cookie so any client code that merely checks for its presence is happy.
      await context.addCookies([
        { name: 'lia_session', value: 'e2e-session', url: new URL('/', baseURL).href },
      ]);
      // Shell mocks FIRST so any spec-registered mock (and /auth/me below)
      // takes precedence — Playwright routes are LIFO. The 501 catch-all
      // still guards everything not listed here or by the spec.
      await registerRoutes(page, dashboardShellMocks);
      await registerRoutes(page, [{ url: '**/api/v1/auth/me', json: user }]);
      await minimizeCompanionOnPhones(page);
      return user;
    });
  },
});

export { expect };
export { E2E_NOW, e2eIso, joinSuiteClock, suiteIso, suiteNow } from './clock';
export { makeTestUser } from './test-user';
export type { TestUser } from './test-user';
export type { MockRoute } from './api-mock';
export { idleNotificationStream, waitForMockGate } from './api-mock';
export { waitForHydration, waitForClockedHydration } from './hydration';
export { briefingCardsMock, briefingWindowsMock } from './dashboard-shell';
export { chatRoutes, loadedChatRoutes } from './chat';
export { openListFilters } from './list-filters';
export { openSettingsGroup, settingsGroupBand, unfoldSettingsRail } from './settings-rail';
export {
  expectMultipartFile,
  expectSessionCookie,
  fulfillRedirect,
  observesSubframeDownloads,
} from './engine-introspection';
export type { ChatBody } from './chat';

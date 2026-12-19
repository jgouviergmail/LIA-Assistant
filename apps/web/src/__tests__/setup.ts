/**
 * Vitest Setup File
 *
 * Configures test environment with:
 * - jest-dom matchers for DOM assertions
 * - Mocks for Next.js router
 * - i18n mock for translations
 *
 * LOT 10: Frontend Tests for LOT 8 Modal Edit
 */

import '@testing-library/jest-dom';
import { configure } from '@testing-library/react';
import React from 'react';
import { afterEach, vi } from 'vitest';

import { dismissAllToasts } from './toasts';

// Testing Library waits 1 s in `findBy*` and `waitFor` by default — a framework
// default nobody here calibrated, like Vitest's 5 s per-test default before it
// (`testTimeout` in vitest.config.mts). Under full-suite parallelism WITH
// coverage instrumentation the suite runs about 5x slower, so a re-render that
// lands in a few hundred milliseconds alone can miss 1 s: an optimistic
// rollback in AdminUsersSection did, in one full coverage run of two
// (2026-10-25), and passed 3/3 alone. 5 s keeps the headroom `testTimeout`
// keeps; a wait that succeeds still resolves as soon as its condition holds,
// only a failing one reports later.
configure({ asyncUtilTimeout: 5_000 });

// A toast a test leaves drawn is removed before the test lets go, in EVERY file.
// Sonner removes a dismissed toast from a raw timer it never clears
// (`TIME_BEFORE_UNMOUNT`, 200 ms); left running past the file's jsdom, it set
// state with no `window` and failed a whole CI run (2026-12-14). Registered after
// Testing Library's own cleanup, so it runs first (hooks unwind in reverse), while
// the toaster is still mounted. Only a test with a toast still drawn waits; a fake
// timer never fires after its test, so it cannot leak (`./toasts.ts`).
afterEach(async () => {
  if (typeof document === 'undefined' || vi.isFakeTimers()) return;
  if (document.querySelector('[data-sonner-toast]')) await dismissAllToasts();
});

// Mock Next.js router
vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
  }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
}));

// STABLE translation stub — built ONCE and shared by both i18n mocks below.
//
// Identity stability is not cosmetic here: a hook mock that hands back a fresh
// `t` on every call re-triggers every effect depending on it. A component that
// holds `t` in a `useCallback`/`useEffect` dependency array (e.g.
// `AdminUsersSection`'s fetch effect) then spins in an infinite
// render → fetch → render loop and the test hangs instead of failing. The real
// `useTranslation` memoizes `t` through react-i18next, so pinning the identity
// here is what makes the mock faithful rather than merely convenient
// (GUIDE_TESTING → Pièges connus, « stabilité des mocks de hooks »).
const { i18nStub } = vi.hoisted(() => ({
  i18nStub: {
    t: (key: string) => key,
    // `getResourceBundle`: a route-scoped `TranslationScope` reads the
    // catalogue it inherits; the stub holds none.
    i18n: { language: 'fr', changeLanguage: vi.fn(), getResourceBundle: () => ({}) },
  },
}));

// Mock react-i18next
vi.mock('react-i18next', () => ({
  useTranslation: () => i18nStub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
  // A provider changes which instance `useTranslation` reads; under the stub
  // every component reads the stub, so a provider only renders its children.
  I18nextProvider: ({ children }: { children: React.ReactNode }) => children,
  // Same echoing `t` as the hook, injected as props — `FeatureErrorBoundary`
  // is a class component and consumes the HOC form.
  withTranslation:
    () =>
    <P extends object>(Component: React.ComponentType<P>) =>
      function WithTranslationStub(props: P) {
        return React.createElement(Component, { ...props, t: i18nStub.t, i18n: i18nStub.i18n });
      },
  initReactI18next: {
    type: '3rdParty',
    init: vi.fn(),
  },
}));

// Mock the app's client-side i18n wrapper (`@/i18n/client`).
// 67 client components consume `useTranslation` from this module instead of
// `react-i18next` directly. The real wrapper spins up a live i18next instance
// in a `useEffect` (dynamic `import()` of locale JSON) — a non-deterministic
// side effect in jsdom. Mocking it here mirrors the `react-i18next` mock above
// (`t` echoes the key) so every consumer renders deterministically with zero
// network/timer side effects. A test can still override this per-file with its
// own `vi.mock('@/i18n/client', ...)` when it needs bespoke translations.
vi.mock('@/i18n/client', () => ({
  useTranslation: () => i18nStub,
}));

// Mock next-themes. The real `ThemeProvider` injects an inline anti-FOUC
// `<script>` into the tree (it pollutes `container` in tests) and reads
// `matchMedia`/`localStorage` on mount. Replacing it with a passthrough plus a
// deterministic `useTheme` keeps rendered output clean and stable for the ~6
// components that branch on the resolved theme. A test can still override the
// resolved theme per-file with its own `vi.mock('next-themes', ...)`.
vi.mock('next-themes', () => ({
  ThemeProvider: ({ children }: { children: React.ReactNode }) => children,
  useTheme: () => ({
    theme: 'light',
    resolvedTheme: 'light',
    systemTheme: 'light',
    themes: ['light', 'dark'],
    setTheme: vi.fn(),
  }),
}));

// Mock window.matchMedia
// Guarded: test files may opt into `@vitest-environment node` (e.g. to cover
// SSR branches where `typeof window === 'undefined'`); this setup file runs
// for every environment.
if (typeof window !== 'undefined') {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    // Keep the initial implementation through resetAllMocks; browser APIs must
    // still return their declared shape after a suite resets its own spies.
    value: vi.fn((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

// jsdom has no 2D renderer. Its getContext() implementation writes a
// "Not implemented" message to stderr even when production code correctly
// handles the missing context. Return the browser API's ordinary `null`
// failure value by default; canvas-specific suites replace this with their
// own context double and still test actual draw calls.
if (typeof HTMLCanvasElement !== 'undefined') {
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
    configurable: true,
    writable: true,
    value: () => null,
  });
}

// `scrollIntoView` does not exist in jsdom — it has no layout to scroll. The
// same gap as ResizeObserver below, so it is filled the same way: once, here,
// rather than in every suite that renders a component which follows its own
// content. Deliberately an inert no-op and NOT a shared `vi.fn()`: a shared spy
// accumulates calls across tests, so a suite asserting a call count would read
// its neighbours'. Tests that need to observe it install their own spy (see
// `SlashCommandMenu.test.tsx`, `useFollowLatest.test.tsx`).
if (typeof Element !== 'undefined' && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView(): void {};
}

// Mock ResizeObserver / IntersectionObserver as real CLASS constructors (not
// `vi.fn(() => ({...}))`): floating-ui's `autoUpdate` (used by Radix Tooltip /
// Select / Popover / DropdownMenu positioning) does `new ResizeObserver(...)`
// on a code path that rejects a plain-object-returning mock with
// "X is not a constructor", surfacing as an intermittent uncaught exception.
// Classes satisfy it and let those Radix primitives open in tests.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
global.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;

// Constructor arguments are ACCEPTED and reflected, unlike a bare default
// constructor: production code calls `new IntersectionObserver(cb, { rootMargin })`,
// and a stub that takes none made every such call read as passing superfluous
// arguments (7 CodeQL js/superfluous-trailing-arguments alerts) while silently
// dropping the callback — which is why `ChatMessageList.test.tsx` had to ship its
// own observer double to test anything.
//
// The callback is stored, never invoked: nothing here fires an intersection on
// its own. Components that only act when their sentinel scrolls into view
// (AnimatedCounter, FadeInOnScroll, ChapterRail…) therefore keep the exact
// behaviour they had under the old stub. A test that WANTS an intersection
// installs its own double via `vi.stubGlobal`.
class IntersectionObserverStub implements IntersectionObserver {
  readonly root: Element | Document | null;
  readonly rootMargin: string;
  readonly scrollMargin: string;
  readonly thresholds: ReadonlyArray<number>;

  constructor(
    readonly callback: IntersectionObserverCallback,
    options?: IntersectionObserverInit
  ) {
    this.root = options?.root ?? null;
    this.rootMargin = options?.rootMargin ?? '';
    this.scrollMargin = options?.scrollMargin ?? '';
    this.thresholds = options?.threshold === undefined ? [] : [options.threshold].flat();
  }

  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
  takeRecords(): IntersectionObserverEntry[] {
    return [];
  }
}
global.IntersectionObserver = IntersectionObserverStub;

// jsdom lacks the pointer-capture and scroll APIs that Radix primitives
// (DropdownMenu, Select, Popover…) call when opening/closing. Stub them so those
// components can be exercised in tests instead of throwing.
if (typeof window !== 'undefined') {
  if (!Element.prototype.hasPointerCapture) {
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  }
  if (!Element.prototype.setPointerCapture) {
    Element.prototype.setPointerCapture = vi.fn();
  }
  if (!Element.prototype.releasePointerCapture) {
    Element.prototype.releasePointerCapture = vi.fn();
  }
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = vi.fn();
  }
}

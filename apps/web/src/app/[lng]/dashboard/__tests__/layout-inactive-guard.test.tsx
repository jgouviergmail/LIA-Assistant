/**
 * The dashboard shell must not mount for an account that is not active.
 *
 * The layout already redirects such an account to /account-inactive, but it does
 * so from an effect — and until that client-side navigation completes it still
 * RENDERS its children. That window is not free: the shell mounts the broadcast
 * provider and the navbar, which each open an EventSource on
 * /api/v1/notifications/stream, plus the pages' polling hooks and the avatar
 * proxy.
 *
 * EventSource cannot read an HTTP status: a 403 surfaces as a bare `onerror`,
 * which the hook treats as a dropped connection and retries five times. A
 * permanent verdict is therefore replayed as if it were a network blip.
 *
 * Measured in production over 7 days (2026-07-29 → 2026-08-05), for five
 * accounts that were verified but not yet activated — one of them 225 times in a
 * single day::
 *
 *     /api/v1/notifications/stream        82
 *     /api/v1/agents/runs/active          57
 *     /api/v1/auth/profile-image-proxy    56
 *     /api/v1/notifications/broadcasts/unread  40
 *     /api/v1/personalities               35
 *
 * Four of those five accounts were created in the three days before the
 * measurement, so this is the standard sign-up path, not an edge case: the
 * newcomer sees an application that looks broken while the server refuses every
 * one of its calls.
 *
 * Not rendering the shell closes all of them at once — a component that never
 * mounts cannot poll.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { act, fireEvent, renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { AppConfig } from '@/hooks/useAppConfig';
import type { ConnectorHealthResponse, ConnectorHealthSettings } from '@/hooks/useConnectorHealth';
import type { AvatarConfig } from '@/lib/avatars/types';
import type { PersonalityListResponse, UserPersonalityResponse } from '@/types/personality';
import { usePersonalityStore } from '@/stores/personalityStore';
import {
  CompanionPresence,
  LAUNCHER_CLEARANCE_CLASS,
} from '@/components/companion/CompanionPresence';
import { usePsycheStore } from '@/stores/psycheStore';
import { ThemeModeProvider } from '@/lib/theme-preferences';

const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));

const { push, address } = vi.hoisted(() => ({
  push: vi.fn(),
  address: { pathname: '/fr/dashboard' },
}));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => address.pathname,
  useSearchParams: () => new URLSearchParams(),
}));

// The two components that open an EventSource as soon as the shell mounts.
// Spying on them is the whole point: the assertion is that they never render.
const { broadcastProviderSpy, broadcastModalSpy } = vi.hoisted(() => ({
  broadcastProviderSpy: vi.fn(),
  broadcastModalSpy: vi.fn(),
}));
vi.mock('@/lib/broadcast', () => ({
  BroadcastProvider: ({ children }: { children: React.ReactNode }) => {
    broadcastProviderSpy();
    return <>{children}</>;
  },
  useBroadcast: () => ({ unreadCount: 0, broadcasts: [] }),
}));
vi.mock('@/components/broadcast/BroadcastModal', () => ({
  BroadcastModal: () => {
    broadcastModalSpy();
    return null;
  },
}));

import DashboardLayout from '../DashboardLayoutClient';

const { applicationEyesSpy } = vi.hoisted(() => ({ applicationEyesSpy: vi.fn() }));
vi.mock('@/components/eyes/ApplicationEyes', () => ({
  ApplicationEyes: () => {
    applicationEyesSpy();
    return (
      <>
        <CompanionPresence isAuthenticated renderAvatar={false} />
        <div data-testid="application-avatar" />
      </>
    );
  },
}));

const ACTIVE_USER = {
  id: 'u1',
  email: 'someone@example.org',
  is_active: true,
  onboarding_completed: true,
};
const PENDING_USER = { ...ACTIVE_USER, is_active: false };

const CHILD_MARKER = 'dashboard-child-content';

// Exercise the real child queries against controlled successful responses.
// A layout test must not open a real stream or issue an unhandled host fetch.
const responses = new Map<string, unknown>([
  [
    '/api/v1/config',
    {
      sse: { heartbeat_interval_seconds: 30 },
      rate_limits: { enabled: false, per_minute: 60, burst: 10 },
      i18n: { supported_languages: ['fr'], default_language: 'fr' },
      features: {
        tool_approval_enabled: false,
        attachments_enabled: false,
        rag_spaces_enabled: false,
        rag_spaces_embedding_model: 'test',
        journals_enabled: false,
        meetings_enabled: false,
        radio_enabled: false,
        live_enabled: false,
      },
      api_version: 'test',
    } satisfies AppConfig,
  ],
  [
    '/api/v1/avatars/config',
    {
      available: false,
      enabled: false,
      connected: false,
      face_id: null,
      connector_version: null,
      session_length_seconds: 300,
      connect_timeout_seconds: 10,
    } satisfies AvatarConfig,
  ],
  [
    '/api/v1/connectors/health/settings',
    {
      polling_interval_ms: 60000,
      critical_cooldown_ms: 60000,
    } satisfies ConnectorHealthSettings,
  ],
  [
    '/api/v1/connectors/health',
    {
      connectors: [],
      has_issues: false,
      critical_count: 0,
      warning_count: 0,
      checked_at: '2026-10-05T08:00:00Z',
    } satisfies ConnectorHealthResponse,
  ],
  ['/api/v1/personalities', { personalities: [], total: 0 } satisfies PersonalityListResponse],
  [
    '/api/v1/personalities/current',
    {
      personality_id: null,
      personality: null,
    } satisfies UserPersonalityResponse,
  ],
  ['/api/v1/agents/runs/active', { active: false }],
  ['/api/v1/auth/me/onboarding-preference', {}],
]);

class FakeEventSource extends EventTarget {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  close = vi.fn();

  constructor(
    readonly url: string,
    readonly options?: EventSourceInit
  ) {
    super();
    FakeEventSource.instances.push(this);
  }
}

async function renderLayout() {
  // Async route params and the shell's initial API reads must settle before
  // asserting that a redirect kept every stream-opening child unmounted.
  return act(async () =>
    renderWithProviders(
      <ThemeModeProvider>
        <DashboardLayout params={Promise.resolve({ lng: 'fr' })}>
          <div data-testid={CHILD_MARKER} />
        </DashboardLayout>
      </ThemeModeProvider>
    )
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  address.pathname = '/fr/dashboard';
  usePersonalityStore.getState().reset();
  usePsycheStore.getState().reset();
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const endpoint = new URL(String(input), 'http://localhost').pathname;
      if (!responses.has(endpoint)) throw new Error(`Unexpected API read: ${endpoint}`);
      return Response.json(responses.get(endpoint));
    })
  );
});

afterEach(() => vi.unstubAllGlobals());

describe('Dashboard shell — account awaiting activation', () => {
  it('does not render the shell while the redirect is in flight', async () => {
    useAuth.mockReturnValue({ user: PENDING_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    expect(screen.queryByTestId(CHILD_MARKER)).not.toBeInTheDocument();
  });

  it('never mounts the components that open a notifications stream', async () => {
    useAuth.mockReturnValue({ user: PENDING_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    // Each of these opens an EventSource on /notifications/stream, and a 403
    // reaches onerror without a status — so the hook retries it five times.
    expect(broadcastProviderSpy).not.toHaveBeenCalled();
    expect(broadcastModalSpy).not.toHaveBeenCalled();
    expect(FakeEventSource.instances).toHaveLength(0);
    expect(applicationEyesSpy).not.toHaveBeenCalled();
  });

  it('still sends the account to the page that explains the situation', async () => {
    useAuth.mockReturnValue({ user: PENDING_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    expect(push).toHaveBeenCalledWith(expect.stringContaining('account-inactive'));
  });
});

describe('Dashboard shell — active account', () => {
  it('derives onboarding from the account and keeps confirmed completion scoped to its owner', async () => {
    const newcomer = { ...ACTIVE_USER, onboarding_completed: false };
    const auth = {
      user: newcomer,
      isLoading: false,
      logout: vi.fn(),
      refreshUser: vi.fn().mockResolvedValue(true),
    };
    useAuth.mockReturnValue(auth);
    const view = await renderLayout();
    // The tour is loaded apart, and opens once the instance has answered: it arrives a turn later.
    expect(await screen.findByRole('dialog')).toBeInTheDocument();

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'onboarding.skip' })));
    expect(
      vi
        .mocked(fetch)
        .mock.calls.some(
          ([input, init]) =>
            String(input).endsWith('/auth/me/onboarding-preference') && init?.method === 'PATCH'
        )
    ).toBe(true);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    const rerender = async () =>
      act(async () =>
        view.rerender(
          <ThemeModeProvider>
            <DashboardLayout params={Promise.resolve({ lng: 'fr' })}>
              <div data-testid={CHILD_MARKER} />
            </DashboardLayout>
          </ThemeModeProvider>
        )
      );
    // A stale profile refresh must not reopen a completion already confirmed.
    useAuth.mockReturnValue({ ...auth, user: { ...newcomer } });
    await rerender();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    // Another account has its own onboarding, even in the same mounted shell.
    useAuth.mockReturnValue({ ...auth, user: { ...newcomer, id: 'another-account' } });
    await rerender();
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    useAuth.mockReturnValue({
      ...auth,
      user: { ...newcomer, id: 'another-account', onboarding_completed: true },
    });
    await rerender();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('releases the previous account mood even on pages without a psyche query', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    usePsycheStore.setState({ ownerId: 'previous-account', moodLabel: 'serene', enabled: true });
    await renderLayout();
    expect(usePsycheStore.getState().ownerId).toBe(ACTIVE_USER.id);
    expect(usePsycheStore.getState().moodLabel).toBe('neutral');
    expect(usePsycheStore.getState().enabled).toBe(false);
    expect(vi.mocked(fetch).mock.calls.map(([input]) => String(input))).not.toContain(
      '/api/v1/psyche/state'
    );
  });

  it('preserves the current account mood when the shell mounts', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    usePsycheStore.setState({ ownerId: ACTIVE_USER.id, moodLabel: 'serene', enabled: true });
    await renderLayout();
    expect(usePsycheStore.getState().moodLabel).toBe('serene');
    expect(usePsycheStore.getState().enabled).toBe(true);
  });
  it('renders the shell and its children', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });

    const { unmount } = await renderLayout();

    expect(screen.getByTestId(CHILD_MARKER)).toBeInTheDocument();
    expect(broadcastProviderSpy).toHaveBeenCalled();
    expect(screen.getAllByTestId('application-avatar')).toHaveLength(1);
    expect(FakeEventSource.instances).toHaveLength(1);
    unmount();
    expect(FakeEventSource.instances[0].close).toHaveBeenCalledOnce();
  });

  it("paints the landing's cosmos as the page ground, under an opaque header", async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    // The cosmos layers are fixed on a negative z-index of the root stacking
    // context: any in-flow background between them and <body> would cover them.
    const cosmos = screen.getByTestId('app-cosmos');
    expect(cosmos).toHaveClass('cosmos');
    for (let el = cosmos.parentElement; el && el !== document.body; el = el.parentElement) {
      expect(el.className).not.toMatch(/(^|\s)bg-/);
    }
    // Nor does the shell wrap the page in a panel of its own: the pages' panels
    // and cards are the only opaque surfaces, so the cosmos shows around them.
    for (
      let el = screen.getByTestId(CHILD_MARKER).parentElement;
      el && el !== document.body;
      el = el.parentElement
    ) {
      expect(el.className).not.toMatch(/(^|\s)bg-/);
    }
    expect(screen.getByRole('banner')).toHaveClass('bg-background');
  });

  it('does not redirect an active account', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    expect(push).not.toHaveBeenCalled();
  });

  /**
   * Owner rules: the header's destinations are icons alone, even on the widest
   * screen (2026-10-31), each named by its label for assistive technology. A
   * sighted reader meets the name in the title the row draws under the pointed
   * icon (2026-11-26, `DashboardHeaderNav.dock.test.tsx`), so no destination
   * carries a browser tooltip, which would double it a second later.
   */
  it('draws every destination as its icon alone, named for assistive technology and by the row', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });

    await renderLayout();

    const nav = within(screen.getByRole('banner')).getByRole('navigation');
    const links = within(nav).getAllByRole('link');
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) {
      const name = link.getAttribute('aria-label');
      expect(name).toBeTruthy();
      expect(link).not.toHaveAttribute('title');
      expect(link.textContent).toBe('');
    }
    // The row's own title stays out of the accessible names: each icon is named once.
    expect(nav.querySelector('[data-dock-label]')).toHaveAttribute('aria-hidden', 'true');
  });
});

/**
 * Owner requests (2026-11-04): on a computer the « Tools » section runs the whole
 * window, every other page stands on the centred rail, and the header stands on
 * that rail on every page, so that its icons never move from one to the next. This
 * is WHICH address gets which frame; what the frames measure is proven in a browser
 * (`e2e/smoke/desktop-widths.spec.ts`, `e2e/smoke/workbench-matrix.spec.ts`). A
 * default-language address carries no prefix.
 */
describe('Dashboard shell — active navigation across equivalent locale paths', () => {
  it.each([
    { pathname: '/dashboard', href: '/dashboard' },
    { pathname: '/fr/dashboard', href: '/dashboard' },
    { pathname: '/fr/dashboard/', href: '/dashboard' },
    { pathname: '/dashboard/chat', href: '/dashboard/chat' },
    { pathname: '/fr/dashboard/chat', href: '/dashboard/chat' },
    { pathname: '/fr/dashboard/settings/profile', href: '/dashboard/settings' },
    { pathname: '/en/dashboard/chat', href: '/en/dashboard/chat' },
    { pathname: '/de/dashboard/settings/profile', href: '/de/dashboard/settings' },
  ])(
    'announces the same destination on desktop and mobile at $pathname',
    async ({ pathname, href }) => {
      useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
      address.pathname = pathname;
      const { user } = await renderLayout();
      const nav = within(screen.getByRole('banner')).getByRole('navigation');
      const desktopCurrent = within(nav).getAllByRole('link', { current: 'page' });
      expect(desktopCurrent).toHaveLength(1);
      expect(desktopCurrent[0]).toHaveAttribute('href', href);

      await user.click(screen.getByRole('button', { name: 'common.menu' }));
      const menu = await screen.findByRole('menu');
      const mobileCurrent = within(menu).getAllByRole('menuitem', { current: 'page' });
      expect(mobileCurrent).toHaveLength(1);
      expect(mobileCurrent[0]).toHaveAttribute('href', href);
      expect(mobileCurrent[0]).toHaveAccessibleName(/\S+/);
    }
  );

  it('does not mark a route whose name merely begins with a destination', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    address.pathname = '/fr/dashboard/chatty';
    const { user } = await renderLayout();
    const nav = within(screen.getByRole('banner')).getByRole('navigation');
    expect(within(nav).queryByRole('link', { current: 'page' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'common.menu' }));
    expect(
      within(await screen.findByRole('menu')).queryByRole('menuitem', { current: 'page' })
    ).not.toBeInTheDocument();
  });
});

describe('Dashboard shell — the frame of a page', () => {
  it.each([
    '/dashboard/tools',
    '/dashboard/tools/mail',
    '/fr/dashboard/tools',
    '/fr/dashboard/tools/mail',
    '/en/dashboard/tools',
    '/en/dashboard/tools/calendar',
    '/en/dashboard/tools/lights/',
  ])('runs the whole window on %s', async pathname => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    address.pathname = pathname;

    await renderLayout();

    expect(screen.getByRole('main')).not.toHaveClass('max-w-page');
    expect(screen.getByRole('main')).toHaveClass('lg:px-4');
  });

  it.each([
    '/dashboard',
    '/dashboard/chat',
    '/dashboard/toolshed',
    '/en/dashboard/sms',
    '/en/dashboard/settings',
  ])('keeps the rail on %s', async pathname => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    address.pathname = pathname;

    await renderLayout();

    expect(screen.getByRole('main')).toHaveClass('max-w-page', 'mx-auto', 'gutter-page');
  });

  it.each(['/dashboard', '/en/dashboard/settings', '/fr/dashboard/radio'])(
    'keeps room for the floating launcher under the last row on %s',
    async pathname => {
      useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
      address.pathname = pathname;

      await renderLayout();

      expect(screen.getByRole('main')).toHaveClass(LAUNCHER_CLEARANCE_CLASS);
    }
  );

  it.each(['/fr/dashboard/chat', '/en/dashboard/tools/mail', '/en/dashboard/world'])(
    'gives %s no launcher room: no launcher, or a page that runs the whole window',
    async pathname => {
      useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
      address.pathname = pathname;

      await renderLayout();

      expect(screen.getByRole('main')).not.toHaveClass(LAUNCHER_CLEARANCE_CLASS);
    }
  );

  it('leaves the world its own scene', async () => {
    useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
    address.pathname = '/en/dashboard/world';

    await renderLayout();

    expect(screen.getByRole('main')).toHaveClass('px-2', 'sm:px-4');
    expect(screen.getByRole('main')).not.toHaveClass('max-w-page');
  });

  it.each(['/dashboard', '/dashboard/tools/mail', '/en/dashboard/world'])(
    'stands the header on the rail on %s',
    async pathname => {
      useAuth.mockReturnValue({ user: ACTIVE_USER, isLoading: false, logout: vi.fn() });
      address.pathname = pathname;

      await renderLayout();

      expect(screen.getByRole('banner').firstElementChild).toHaveClass(
        'max-w-page',
        'mx-auto',
        'gutter-page'
      );
    }
  );
});

describe('Dashboard shell — signed out', () => {
  it('renders nothing and sends the visitor to the login page', async () => {
    useAuth.mockReturnValue({ user: null, isLoading: false, logout: vi.fn() });

    await renderLayout();

    expect(screen.queryByTestId(CHILD_MARKER)).not.toBeInTheDocument();
    expect(broadcastProviderSpy).not.toHaveBeenCalled();
    expect(applicationEyesSpy).not.toHaveBeenCalled();
    expect(push).toHaveBeenCalledWith(expect.stringContaining('login'));
  });
});

/**
 * AuthProvider — the session boundary of the whole app (BFF pattern: the
 * session lives in an HTTP-only cookie, never in JS).
 *
 * Four properties carry real consequences and are pinned explicitly:
 *  - the mount check is **skipped on the public auth pages**, with or without a
 *    locale prefix — calling `/auth/me` there would 401 and risk a redirect
 *    loop on the very page that is supposed to let the user in;
 *  - `logout` clears the session and leaves for the login page **even when the
 *    API call fails** — a user who clicked "log out" must never stay logged in
 *    because the network hiccupped;
 *  - `refreshUser` keeps the **same object reference** when the payload has not
 *    changed, so a poll cannot re-render every consumer of the context;
 *  - `refreshUser` never throws (it is called from background paths), while
 *    `login`, `register` and the OAuth start all propagate their failure to the
 *    form that must display it.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { act, waitFor, renderHook } from '@/__tests__/test-utils';
import { makeUser } from '@/__tests__/factories';
import { CHAT_DRAFT_STORAGE_KEY_PREFIX } from '@/lib/constants';
import { keepFeed, readKeptFeed } from '@/lib/feed/kept';

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { get, post } }));

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('@/hooks/useLocalizedRouter', () => ({
  useLocalizedRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
}));

// A4 attestation: login() dynamically imports these; controllable per test.
const { getNotificationPermission, requestNotificationPermission, getExistingFcmToken } =
  vi.hoisted(() => ({
    getNotificationPermission: vi.fn<() => string>(() => 'denied'),
    requestNotificationPermission: vi.fn<() => Promise<string | null>>(async () => null),
    // SEC-039: logout dynamically imports this to revoke the device push token.
    // It MUST be on the mock — without it the dynamic import rejects, the
    // best-effort catch swallows it, and every assertion below would pass while
    // the revocation never ran.
    getExistingFcmToken: vi.fn<() => Promise<string | null>>(async () => null),
  }));
vi.mock('@/lib/firebase', () => ({
  getNotificationPermission,
  requestNotificationPermission,
  getExistingFcmToken,
}));

import { AuthProvider } from '../auth';
import { useAuth } from '@/hooks/useAuth';

/**
 * Renders the provider and hands back the context it exposes. `renderHook`
 * with a wrapper is used rather than a probe component: capturing the context
 * into a module variable during render would be a side effect in render
 * (`react-hooks/globals`), the very thing the codebase forbids in production.
 */
function renderAuth() {
  const rendered = renderHook(() => useAuth(), {
    wrapper: ({ children }) => <AuthProvider>{children}</AuthProvider>,
  });
  return { ...rendered, context: () => rendered.result.current };
}

/** Waits for the mount-time session check to settle. */
async function settled(rendered: ReturnType<typeof renderAuth>) {
  await waitFor(() => expect(rendered.result.current.isLoading).toBe(false));
  return rendered;
}

/** The signed-in identity the context currently exposes. */
const identity = (rendered: ReturnType<typeof renderAuth>) =>
  rendered.result.current.user?.email ?? 'anonymous';

/** Puts the browser on a given path for the mount-time check. */
function browseTo(pathname: string) {
  Object.defineProperty(window, 'location', {
    value: { pathname, href: '' },
    writable: true,
    configurable: true,
  });
}

let originalLocation: Location;

beforeEach(() => {
  vi.clearAllMocks();
  originalLocation = window.location;
  browseTo('/fr/dashboard');
  get.mockResolvedValue(makeUser({ email: 'user@test.dev' }));
  post.mockResolvedValue({ user: makeUser({ email: 'user@test.dev' }) });
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

afterEach(() => {
  Object.defineProperty(window, 'location', { value: originalLocation, configurable: true });
  vi.restoreAllMocks();
});

describe('AuthProvider — session check on mount', () => {
  it('loads the session on a protected page', async () => {
    const rendered = await settled(renderAuth());

    expect(get).toHaveBeenCalledWith('/auth/me');
    expect(identity(rendered)).toBe('user@test.dev');
  });

  it('settles as anonymous when there is no valid session', async () => {
    get.mockRejectedValue(new Error('401'));
    const rendered = await settled(renderAuth());

    expect(identity(rendered)).toBe('anonymous');
  });

  it.each([
    '/login',
    '/register',
    '/oauth-callback',
    '/fr/login',
    '/en/register',
    '/de/oauth-callback',
  ])('never calls the session endpoint on %s', async pathname => {
    browseTo(pathname);
    const rendered = await settled(renderAuth());

    // Asking for the session here would 401 and risk a redirect loop.
    expect(get).not.toHaveBeenCalled();
    expect(identity(rendered)).toBe('anonymous');
  });

  it.each([
    '/fr/dashboard/settings',
    '/blog/login-tips',
    // Guards against a prefix match: these only *start* with a skipped word.
    // (`/registration-success` is safe by luck — `register` and `registration`
    // diverge at the 7th character — but a `/register-*` route would not be.)
    '/fr/loginbrand',
    '/fr/registration-success',
    '/register-help',
  ])('still checks the session on %s', async pathname => {
    browseTo(pathname);
    renderAuth();

    await waitFor(() => expect(get).toHaveBeenCalledWith('/auth/me'));
  });

  it('still skips the check on a sub-path of an auth page', async () => {
    browseTo('/fr/login/reset');
    await settled(renderAuth());

    expect(get).not.toHaveBeenCalled();
  });
});

describe('AuthProvider — signing in', () => {
  it('sends the credentials with the session length the user asked for', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().login('user@test.dev', 'Sup3rSecret!!', true);
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/login',
      {
        email: 'user@test.dev',
        password: 'Sup3rSecret!!',
        remember_me: true,
        // A4: no push permission granted in jsdom → attestation token absent.
        fcm_token: null,
      },
      // No bot-check token, no header (ADR-364).
      undefined
    );
    expect(identity(rendered)).toBe('user@test.dev');
  });

  it('sends the bot check token in its header (ADR-364)', async () => {
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.result.current.login('user@test.dev', 'Sup3rSecret!!', false, 'token-1');
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/login',
      expect.objectContaining({ email: 'user@test.dev' }),
      { headers: { 'X-LIA-Turnstile-Response': 'token-1' } }
    );
  });

  it('attests the device with its FCM token when push permission is already granted', async () => {
    getNotificationPermission.mockReturnValue('granted');
    requestNotificationPermission.mockResolvedValue('fcm-token-abc');
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.result.current.login('user@test.dev', 'Sup3rSecret!!', false);
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/login',
      expect.objectContaining({ fcm_token: 'fcm-token-abc' }),
      undefined
    );
  });

  it('returns the pending token instead of a session when TOTP is active', async () => {
    browseTo('/login'); // anonymous mount — no session probe
    post.mockResolvedValueOnce({ mfa_required: true, mfa_token: 'pending-tok' });
    const rendered = await settled(renderAuth());

    let result!: Awaited<ReturnType<typeof rendered.result.current.login>>;
    await act(async () => {
      result = await rendered.result.current.login('user@test.dev', 'Sup3rSecret!!', false);
    });

    expect(result).toEqual({ user: null, mfaRequired: true, mfaToken: 'pending-tok' });
    // No session was created: the two-step login stays anonymous until verifyMfa.
    expect(identity(rendered)).toBe('anonymous');
  });

  it('normalizes a missing pending token to null', async () => {
    post.mockResolvedValueOnce({ mfa_required: true });
    const rendered = await settled(renderAuth());

    let result!: Awaited<ReturnType<typeof rendered.result.current.login>>;
    await act(async () => {
      result = await rendered.result.current.login('user@test.dev', 'Sup3rSecret!!', false);
    });

    expect(result.mfaToken).toBeNull();
  });

  it('verifyMfa exchanges the pending token + code for a session', async () => {
    const user = makeUser({ email: 'user@test.dev' });
    post.mockResolvedValueOnce({ user });
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.result.current.verifyMfa('pending-tok', '123456');
    });

    expect(post).toHaveBeenCalledWith('/auth/mfa/verify', {
      mfa_token: 'pending-tok',
      code: '123456',
    });
    expect(identity(rendered)).toBe('user@test.dev');
  });

  it('fails safe toward notifying when the push plumbing throws', async () => {
    getNotificationPermission.mockReturnValue('granted');
    requestNotificationPermission.mockRejectedValue(new Error('fcm down'));
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.result.current.login('user@test.dev', 'Sup3rSecret!!', false);
    });

    // The login must proceed with a null token — never block on push plumbing.
    expect(post).toHaveBeenCalledWith(
      '/auth/login',
      expect.objectContaining({ fcm_token: null }),
      undefined
    );
  });

  it('defaults to a short session', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().login('user@test.dev', 'Sup3rSecret!!');
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/login',
      expect.objectContaining({ remember_me: false }),
      undefined
    );
  });

  it('propagates a refused login to the form', async () => {
    post.mockRejectedValue(new Error('Invalid credentials'));
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await expect(context().login('user@test.dev', 'wrong')).rejects.toThrow('Invalid credentials');
    expect(identity(rendered)).toBe('user@test.dev');
  });
});

describe('AuthProvider — registering', () => {
  it('sends the profile fields the account needs', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().register(
        'new@test.dev',
        'Sup3rSecret!!',
        'Jean Dupont',
        true,
        'Europe/Paris',
        'fr'
      );
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/register',
      {
        email: 'new@test.dev',
        password: 'Sup3rSecret!!',
        full_name: 'Jean Dupont',
        remember_me: true,
        timezone: 'Europe/Paris',
        language: 'fr',
      },
      undefined
    );
  });

  it('sends the bot check token in its header (ADR-364)', async () => {
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.result.current.register(
        'new@test.dev',
        'Sup3rSecret!!',
        undefined,
        false,
        undefined,
        undefined,
        undefined,
        'token-1'
      );
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/register',
      expect.objectContaining({ email: 'new@test.dev' }),
      { headers: { 'X-LIA-Turnstile-Response': 'token-1' } }
    );
  });

  it('publishes a consented registration before its first confirmed icon update', async () => {
    browseTo('/register');
    const created = makeUser({ id: 'new-account', email: 'new@test.dev', icon_style: 'fluent' });
    post.mockResolvedValueOnce({ user: created });
    const { context } = await settled(renderAuth());

    await act(async () => {
      const registered = await context().register(
        created.email,
        'Sup3rSecret!!',
        undefined,
        false,
        undefined,
        undefined,
        true
      );
      expect(registered).toBe(created);
      // A successful sign-up owns its profile before React flushes the batch.
      expect(context().applyUserUpdate({ id: created.id, icon_style: 'flex' })).toBe(true);
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/register',
      expect.objectContaining({ email: created.email, terms_accepted: true }),
      undefined
    );
    expect(context().user).toEqual({ ...created, icon_style: 'flex' });
    expect(get).not.toHaveBeenCalled();
  });

  it('lets the optional fields through as undefined', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().register('new@test.dev', 'Sup3rSecret!!');
    });

    expect(post).toHaveBeenCalledWith(
      '/auth/register',
      {
        email: 'new@test.dev',
        password: 'Sup3rSecret!!',
        full_name: undefined,
        remember_me: false,
        timezone: undefined,
        language: undefined,
      },
      undefined
    );
  });

  it('propagates a refused registration', async () => {
    post.mockRejectedValue(new Error('Email already used'));
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await expect(context().register('new@test.dev', 'x')).rejects.toThrow('Email already used');
  });
});

describe('AuthProvider — signing out', () => {
  it('ends the session and leaves for the login page', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().logout();
    });

    expect(post).toHaveBeenCalledWith('/auth/logout');
    expect(identity(rendered)).toBe('anonymous');
    expect(push).toHaveBeenCalledWith('/login');
  });

  it('logs the user out locally even when the server refuses', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;
    post.mockRejectedValue(new Error('gateway down'));

    await act(async () => {
      await context().logout();
    });

    // Staying logged in because the network hiccupped would be the real bug.
    expect(identity(rendered)).toBe('anonymous');
    expect(push).toHaveBeenCalledWith('/login');
  });

  it('purges the persisted chat draft of the departing account (UXR A7)', async () => {
    // A shared computer must not leak one account's draft to the next session.
    localStorage.setItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}u1`, 'brouillon privé');
    localStorage.setItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}other`, 'autre compte');
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.context().logout();
    });

    expect(localStorage.getItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}u1`)).toBeNull();
    expect(localStorage.getItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}other`)).toBe('autre compte');
  });

  it('removes the feed the page kept for the next visit (ADR-422 amendment 2026-12-19)', async () => {
    // « Nothing of yours stays on the device » (FAQ, privacy): the last feed shown included.
    const now = Date.parse('2026-12-19T09:00:00Z');
    keepFeed(
      'u1',
      {
        cards: [],
        totals: [],
        built_at: '2026-12-19T08:30:00Z',
        next_refresh_at: null,
        seen_at: null,
        refresh_minutes: 60,
        depth_days: 7,
        cut: false,
        grounds: {},
      },
      now
    );
    const rendered = await settled(renderAuth());
    // Signing in as its own account keeps it: it is there for the next visit.
    expect(readKeptFeed('u1', now)).not.toBeNull();

    await act(async () => {
      await rendered.context().logout();
    });

    expect(readKeptFeed('u1', now)).toBeNull();
  });

  it('has no draft to purge when signing out from an anonymous state', async () => {
    get.mockRejectedValue(new Error('401'));
    localStorage.setItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}u1`, 'reste intact');
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.context().logout();
    });

    // No signed-in user → nothing purged, navigation still happens.
    expect(localStorage.getItem(`${CHAT_DRAFT_STORAGE_KEY_PREFIX}u1`)).toBe('reste intact');
    expect(push).toHaveBeenCalledWith('/login');
  });

  it('revokes this device push token BEFORE ending the session (SEC-039)', async () => {
    // The ordering is the fix. `/notifications/unregister-token` needs an
    // authenticated session, so the same call placed after `/auth/logout`
    // answers 401 and revokes nothing — the device keeps receiving this
    // account's notifications, readable on the lock screen by whoever uses the
    // computer next.
    getExistingFcmToken.mockResolvedValueOnce('device-fcm-token');
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.context().logout();
    });

    const calls = post.mock.calls.map(([endpoint]) => endpoint);
    expect(calls).toContain('/notifications/unregister-token');
    expect(post).toHaveBeenCalledWith('/notifications/unregister-token', {
      token: 'device-fcm-token',
    });
    expect(calls.indexOf('/notifications/unregister-token')).toBeLessThan(
      calls.indexOf('/auth/logout')
    );
  });

  it('skips the revocation when this device has no push token', async () => {
    // Notifications never enabled, or permission denied: nothing to revoke, and
    // a call with an empty token would just be noise the API has to reject.
    getExistingFcmToken.mockResolvedValueOnce(null);
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.context().logout();
    });

    const calls = post.mock.calls.map(([endpoint]) => endpoint);
    expect(calls).not.toContain('/notifications/unregister-token');
    expect(calls).toContain('/auth/logout');
  });

  it('still signs the user out when the revocation fails', async () => {
    // Best effort by design: failing to revoke is a degradation, refusing to
    // sign out is an outage — and the user already clicked "log out".
    getExistingFcmToken.mockRejectedValueOnce(new Error('messaging unavailable'));
    const rendered = await settled(renderAuth());

    await act(async () => {
      await rendered.context().logout();
    });

    expect(post).toHaveBeenCalledWith('/auth/logout');
    expect(identity(rendered)).toBe('anonymous');
    expect(push).toHaveBeenCalledWith('/login');
  });
});

describe('AuthProvider — Google OAuth', () => {
  it('hands the browser over to the consent screen', async () => {
    get.mockImplementation((endpoint: string) =>
      endpoint === '/auth/google/login'
        ? Promise.resolve({ authorization_url: 'https://accounts.google.com/o/oauth2/auth' })
        : Promise.resolve(makeUser())
    );
    const rendered = await settled(renderAuth());
    const { context } = rendered;

    await act(async () => {
      await context().initiateGoogleOAuth();
    });

    expect(window.location.href).toBe('https://accounts.google.com/o/oauth2/auth');
  });

  it('propagates a failed OAuth start', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;
    get.mockRejectedValue(new Error('provider down'));

    await expect(context().initiateGoogleOAuth()).rejects.toThrow('provider down');
  });
});

describe('AuthProvider — refreshing the user', () => {
  it('does not request private profile data without a signed-in account', async () => {
    browseTo('/login');
    const { context } = await settled(renderAuth());

    await expect(context().refreshUser()).resolves.toBe(false);
    expect(get).not.toHaveBeenCalled();
    expect(context().user).toBeNull();
  });

  it('picks up a profile change', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;
    get.mockResolvedValue(makeUser({ email: 'user@test.dev', full_name: 'Nouveau nom' }));

    await act(async () => {
      await context().refreshUser();
    });

    expect(context().user?.full_name).toBe('Nouveau nom');
  });

  it('keeps the very same object when nothing changed', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;
    const before = context().user;

    // The server answers with an equal — but not identical — payload.
    get.mockResolvedValue(makeUser({ email: 'user@test.dev' }));
    await act(async () => {
      await context().refreshUser();
    });

    // Reference equality is the point: a poll must not re-render every consumer.
    expect(context().user).toBe(before);
  });

  it('never throws, so a background refresh cannot break the page', async () => {
    const rendered = await settled(renderAuth());
    const { context } = rendered;
    get.mockRejectedValue(new Error('offline'));

    await expect(context().refreshUser()).resolves.toBe(false);
    expect(context().user?.email).toBe('user@test.dev');
  });

  it('rejects a profile returned for a different account', async () => {
    const { context } = await settled(renderAuth());
    const before = context().user;
    get.mockResolvedValue(makeUser({ id: 'another-account', full_name: 'Private' }));
    await act(async () => {
      expect(await context().refreshUser()).toBe(false);
    });
    expect(context().user).toBe(before);
  });

  it('cannot restore a signed-out account from a late refresh response', async () => {
    const { context } = await settled(renderAuth());
    let finish: (value: ReturnType<typeof makeUser>) => void = () => {};
    get.mockImplementationOnce(
      () =>
        new Promise<ReturnType<typeof makeUser>>(resolve => {
          finish = resolve;
        })
    );
    const pending = context().refreshUser();
    await act(async () => {
      await context().logout();
    });
    await act(async () => {
      finish(makeUser({ email: 'user@test.dev' }));
      expect(await pending).toBe(false);
    });
    expect(context().user).toBeNull();
  });

  it('keeps the newest response when two refresh requests finish out of order', async () => {
    const { context } = await settled(renderAuth());
    let finish: (value: ReturnType<typeof makeUser>) => void = () => {};
    get.mockImplementationOnce(
      () =>
        new Promise<ReturnType<typeof makeUser>>(resolve => {
          finish = resolve;
        })
    );
    const old = context().refreshUser();
    get.mockResolvedValue(makeUser({ email: 'user@test.dev', font_size: 18 }));
    await act(async () => {
      expect(await context().refreshUser()).toBe(true);
    });
    await act(async () => {
      finish(makeUser({ email: 'user@test.dev', font_size: 16 }));
      expect(await old).toBe(false);
    });
    expect(context().user?.font_size).toBe(18);
  });
});

describe('AuthProvider — adopting a confirmed icon preference', () => {
  it('applies the confirmed preference without a second network request', async () => {
    const { context } = await settled(renderAuth());
    const before = context().user;
    const updated = { id: makeUser().id, icon_style: 'flex' } as const;
    get.mockClear();

    act(() => {
      expect(context().applyUserUpdate(updated)).toBe(true);
    });

    expect(context().user).toEqual({ ...before, icon_style: 'flex' });
    expect(get).not.toHaveBeenCalled();
  });

  it('rejects another account without changing the current profile', async () => {
    const { context } = await settled(renderAuth());
    const before = context().user;

    act(() => {
      expect(context().applyUserUpdate({ id: 'another-account', icon_style: 'flex' })).toBe(false);
    });

    expect(context().user).toBe(before);
  });

  it('does not create a session when no account is signed in', async () => {
    browseTo('/login');
    const { context } = await settled(renderAuth());

    act(() => {
      expect(context().applyUserUpdate({ id: makeUser().id, icon_style: 'flex' })).toBe(false);
    });

    expect(context().user).toBeNull();
  });

  it('adopts an older refresh for other preferences while preserving the confirmed icon', async () => {
    const { context } = await settled(renderAuth());
    const { promise, resolve } = Promise.withResolvers<ReturnType<typeof makeUser>>();
    get.mockReturnValueOnce(promise);
    const pending = context().refreshUser();
    const updated = { id: makeUser().id, icon_style: 'lucide' } as const;

    act(() => {
      expect(context().applyUserUpdate(updated)).toBe(true);
    });
    await act(async () => {
      resolve(makeUser({ email: 'user@test.dev', icon_style: 'fluent', color_theme: 'emerald' }));
      expect(await pending).toBe(true);
    });

    expect(context().user).toEqual(
      makeUser({ email: 'user@test.dev', icon_style: 'lucide', color_theme: 'emerald' })
    );
  });

  it('keeps newer unrelated preferences when a delayed icon confirmation is applied', async () => {
    const { context } = await settled(renderAuth());
    const delayedIconUpdate = { id: makeUser().id, icon_style: 'flex' } as const;
    get.mockResolvedValue(
      makeUser({ email: 'user@test.dev', color_theme: 'emerald', font_size: 18 })
    );

    await act(async () => {
      expect(await context().refreshUser()).toBe(true);
    });
    act(() => {
      expect(context().applyUserUpdate(delayedIconUpdate)).toBe(true);
    });

    expect(context().user).toEqual(
      makeUser({
        email: 'user@test.dev',
        color_theme: 'emerald',
        font_size: 18,
        icon_style: 'flex',
      })
    );
  });

  it('rejects a late mutation response immediately after logout', async () => {
    const { context } = await settled(renderAuth());
    const applyUserUpdate = context().applyUserUpdate;

    await act(async () => {
      await context().logout();
      expect(applyUserUpdate({ id: makeUser().id, icon_style: 'flex' })).toBe(false);
    });

    expect(context().user).toBeNull();
  });

  it('rejects a previous account response after another account signs in', async () => {
    const { context } = await settled(renderAuth());
    const applyUserUpdate = context().applyUserUpdate;
    const next = makeUser({ id: 'next-account', email: 'next@test.dev' });
    post.mockResolvedValueOnce({ user: next });

    await act(async () => {
      await context().login(next.email, 'password');
      // The sign-in promise can resolve before React commits the queued state.
      expect(applyUserUpdate({ id: makeUser().id, icon_style: 'flex' })).toBe(false);
    });

    expect(context().user).toBe(next);
  });
});

describe('useAuth', () => {
  it('refuses to be used outside the provider', () => {
    // The context default is `undefined` precisely so this is loud rather than
    // a silent `null` user that every consumer would misread as "logged out".
    expect(() => renderHook(() => useAuth())).toThrow(/must be used within an AuthProvider/);
  });
});

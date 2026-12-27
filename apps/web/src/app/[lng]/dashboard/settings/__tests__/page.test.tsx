/**
 * Settings page — the master-detail shell, integrated.
 *
 * The pieces are unit-tested on their own (model, rail, overview, pane); what
 * only the page can prove is the ORCHESTRATION: the overview is the landing,
 * a rail pick opens exactly one section and writes `?section=` so the URL
 * stays shareable, a `?section=` arrival opens the pane directly, and the
 * back path returns to the overview with a clean URL.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { waitFor } from '@testing-library/react';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';

import SettingsPage from '../page';
import apiClient from '@/lib/api-client';
import { LIA_VOICES_ENDPOINT } from '@/hooks/useLiaVoices';
import type { LiaVoices } from '@/types/lia-voices';
import { ThemeModeProvider } from '@/lib/theme-preferences';
import { useLiaMailboxStore } from '@/stores/liaMailboxStore';

const LIA_VOICES: LiaVoices = {
  available: true,
  engine: 'test-engine',
  provider: 'edge',
  voices: [],
  male: null,
  female: null,
  default_male: { voice_id: 'test-male', label: 'Test male', gender: 'male', language: 'en' },
  default_female: {
    voice_id: 'test-female',
    label: 'Test female',
    gender: 'female',
    language: 'en',
  },
};

const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

// The portrait shortcut is unit-tested on its own; a real read would fetch
// `/journals/portrait` into the void. What only the page decides is WHETHER
// the shortcut may ask: recorded here.
const portrait = vi.hoisted(() => ({ asked: [] as boolean[] }));
vi.mock('@/hooks/useJournalPortrait', () => ({
  useJournalPortrait: (enabled = true) => {
    portrait.asked.push(enabled);
    return { hasPortrait: false };
  },
}));

const authState = vi.hoisted(() => ({
  user: { id: 'u1', email: 'u@example.test', is_superuser: false } as {
    id: string;
    email: string;
    is_superuser: boolean;
  } | null,
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: authState.user }),
}));

const navState = vi.hoisted(() => ({ params: new URLSearchParams(), push: vi.fn() }));
// The feed's way back while the settings are a card's destination (`FeedVisit.tsx`), and the
// width the rail and the pane stand side by side from.
const feed = vi.hoisted(() => ({
  back: null as { href: string; label: string } | null,
  claims: [] as boolean[],
  wide: false,
}));
vi.mock('@/components/feed/FeedVisit', () => ({
  useFeedReturn: (claim: boolean) => {
    feed.claims.push(claim);
    return feed.back;
  },
}));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => feed.wide }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: navState.push,
    replace: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
  }),
  usePathname: () => '/en/dashboard/settings',
  useSearchParams: () => navState.params,
}));

vi.mock('@/hooks/useDebugPanelEnabled', () => ({
  useDebugPanelEnabled: () => ({ userAccessAvailable: false }),
}));

/** The band of the rail's first group: every group is folded until its band is pressed. */
const PERSONALIZATION = 'settings.groups.personalization';

/** What this deployment mounts: no journals, unless a case says so. */
const MOUNTED = { open_loops_enabled: true, habits_enabled: true, peers_enabled: true };
const configState = vi.hoisted(() => ({ features: {} as Record<string, boolean> }));
// The module's other exports (its seed context) stay real: sections read them.
vi.mock('@/hooks/useAppConfig', async importOriginal => ({
  ...(await importOriginal<typeof import('@/hooks/useAppConfig')>()),
  useAppConfig: () => ({ config: { features: configState.features } }),
}));

function renderPage() {
  return renderWithProviders(
    <ThemeModeProvider>
      <SettingsPage params={Promise.resolve({ lng: 'en' })} />
    </ThemeModeProvider>
  );
}

describe('Settings page — master-detail shell', () => {
  beforeEach(() => {
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    // Keep the selected sections real while routing their reads to account
    // fixtures. A shell navigation must never start live network requests.
    vi.spyOn(apiClient, 'get').mockImplementation(async endpoint => {
      if (endpoint === '/chat/shortcuts') return { shortcuts: [], max_count: 4 };
      if (endpoint === '/connectors') return { connectors: [] };
      if (endpoint === LIA_VOICES_ENDPOINT) return LIA_VOICES;
      if (endpoint === '/auth/me/voice-mode-preference') {
        return { stt_remote_available: true };
      }
      // The MCP pane a return lands on stays loading: only its toast is under test.
      if (endpoint.startsWith('/mcp/')) return new Promise<never>(() => {});
      throw new Error(`Unexpected settings request: ${endpoint}`);
    });
    window.history.replaceState({}, '', '/en/dashboard/settings');
    navState.params = new URLSearchParams();
    navState.push.mockReset();
    feed.back = null;
    feed.claims = [];
    feed.wide = false;
    authState.user = { id: 'u1', email: 'u@example.test', is_superuser: false };
    configState.features = { ...MOUNTED };
    portrait.asked = [];
    useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: false });
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('lands on the overview with the rail alongside', async () => {
    renderPage();
    expect(
      await screen.findByRole('navigation', { name: 'settings.shell.nav_label' })
    ).toBeInTheDocument();
    // Overview cards carry descriptions; the rail does not.
    expect(screen.getByText('settings.theme.description')).toBeInTheDocument();
    // No section pane is mounted.
    expect(document.querySelector('[id^="settings-section-"]')).toBeNull();
  });

  it('lets the portrait shortcut ask only where the journals are offered', async () => {
    // The page holds the verdict that lists the journals section, and hands
    // it over: the shortcut reads no configuration of its own.
    renderPage();
    await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });

    expect(portrait.asked.length).toBeGreaterThan(0);
    expect([...new Set(portrait.asked)]).toEqual([false]);
  });

  it('lets the portrait shortcut ask where the deployment mounts the journals', async () => {
    configState.features = { ...MOUNTED, journals_enabled: true };

    renderPage();
    await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });

    expect([...new Set(portrait.asked)]).toEqual([true]);
  });

  it('returns mobile focus and scroll to the rail entry after viewing a section', async () => {
    const { user } = renderPage();
    const nav = await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });
    await user.click(within(nav).getByText(PERSONALIZATION));
    const pick = within(nav).getByRole('button', { name: /settings\.chat_shortcuts\.title/ });
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(430);
    await user.click(pick);
    await user.click(screen.getByRole('button', { name: 'settings.shell.back' }));
    await waitFor(() => expect(pick).toHaveFocus());
    // The group the reader opened is still open: the row the focus came back to shows.
    expect(pick).toBeVisible();
    expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 430 });
  });

  it('hands the focus to the rail when the section left was reached by a link', async () => {
    // No row was pressed to come here (a deep link, a shortcut, a card of the feed), so there
    // is no row to go back to. The focus must still land on something a keyboard can use: the
    // rail's first band — never a row of a folded group, which no browser can focus.
    navState.params = new URLSearchParams('section=voice-mode');
    const { user } = renderPage();
    await waitFor(() => {
      expect(document.querySelector('#settings-section-voice-mode')).not.toBeNull();
    });

    await user.click(screen.getByRole('button', { name: 'settings.shell.back' }));

    const nav = screen.getByRole('navigation', { name: 'settings.shell.nav_label' });
    await waitFor(() =>
      expect(within(nav).getByText(PERSONALIZATION).closest('summary')).toHaveFocus()
    );
    // The group of the section just left stays unfolded: the reader sees where they were.
    expect(within(nav).getByRole('button', { name: /settings\.voice_mode\.title/ })).toBeVisible();
    expect(
      within(nav).getByRole('button', { name: /settings\.theme\.title/, hidden: true })
    ).not.toBeVisible();
  });

  it('opens the picked section and records it in the URL', async () => {
    const { user } = renderPage();
    const nav = await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });
    await user.click(within(nav).getByText(PERSONALIZATION));
    await user.click(within(nav).getByRole('button', { name: /settings\.chat_shortcuts\.title/ }));

    await waitFor(() => {
      expect(document.querySelector('#settings-section-chat-shortcuts')).not.toBeNull();
    });
    expect(window.location.search).toBe('?section=chat-shortcuts');
    // The overview is gone; the rail stays.
    expect(screen.queryByText('settings.theme.description')).not.toBeInTheDocument();
    expect(nav).toBeInTheDocument();
  });

  it('resolves a ?section= arrival straight into the pane', async () => {
    navState.params = new URLSearchParams('section=voice-mode');
    renderPage();
    await waitFor(() => {
      expect(document.querySelector('#settings-section-voice-mode')).not.toBeNull();
    });
    expect(
      await screen.findByRole('combobox', { name: 'settings.voice_mode.lia_voices.male' })
    ).toBeInTheDocument();
    expect(apiClient.get).toHaveBeenCalledWith(
      LIA_VOICES_ENDPOINT,
      expect.objectContaining({ signal: expect.any(AbortSignal) })
    );
  });

  it('goes back to the feed from the section a card opened, holding the way back on a phone', async () => {
    navState.params = new URLSearchParams('section=voice-mode');
    feed.back = { href: '/en/dashboard/feed', label: 'feed.return.label' };
    const { user } = renderPage();
    await waitFor(() => {
      expect(document.querySelector('#settings-section-voice-mode')).not.toBeNull();
    });

    expect(feed.claims.at(-1)).toBe(true);
    await user.click(screen.getByRole('button', { name: 'feed.return.label' }));
    expect(navState.push).toHaveBeenCalledWith('/en/dashboard/feed', { scroll: false });
  });

  it('leaves the frame’s way back on a wide screen, where the pane has none of its own', async () => {
    navState.params = new URLSearchParams('section=voice-mode');
    feed.back = { href: '/en/dashboard/feed', label: 'feed.return.label' };
    feed.wide = true;
    renderPage();
    await waitFor(() => {
      expect(document.querySelector('#settings-section-voice-mode')).not.toBeNull();
    });

    expect(feed.claims.every(claim => !claim)).toBe(true);
  });

  it('ignores an unknown ?section= token and lands on the overview', async () => {
    navState.params = new URLSearchParams('section=does-not-exist');
    renderPage();
    expect(await screen.findByText('settings.theme.description')).toBeInTheDocument();
    expect(document.querySelector('[id^="settings-section-"]')).toBeNull();
  });

  it('returns to the overview with a clean URL', async () => {
    const { user } = renderPage();
    const nav = await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });
    await user.click(within(nav).getByText(PERSONALIZATION));
    await user.click(within(nav).getByRole('button', { name: /settings\.chat_shortcuts\.title/ }));
    await waitFor(() => {
      expect(document.querySelector('#settings-section-chat-shortcuts')).not.toBeNull();
    });

    await user.click(screen.getByRole('button', { name: /settings\.shell\.back/ }));
    expect(await screen.findByText('settings.theme.description')).toBeInTheDocument();
    expect(window.location.search).toBe('');
  });

  it('closes the pane when a router navigation lands on the bare settings URL', async () => {
    // On `?section=theme`, clicking "Settings" in the dashboard nav pushes the
    // bare URL: the pane must yield back to the overview, or the nav entry
    // silently does nothing.
    navState.params = new URLSearchParams('section=theme');
    const { rerender } = renderPage();
    await waitFor(() => {
      expect(document.querySelector('#settings-section-theme')).not.toBeNull();
    });

    navState.params = new URLSearchParams();
    rerender(<SettingsPage params={Promise.resolve({ lng: 'en' })} />);

    expect(await screen.findByText('settings.theme.description')).toBeInTheDocument();
    expect(document.querySelector('[id^="settings-section-"]')).toBeNull();
  });

  it('shows the administration rail entries to a superuser', async () => {
    authState.user = { id: 'u1', email: 'u@example.test', is_superuser: true };
    const { user } = renderPage();
    const nav = await screen.findByRole('navigation', { name: 'settings.shell.nav_label' });
    await user.click(within(nav).getByText('settings.groups.users_access'));
    expect(
      within(nav).getByRole('button', { name: /settings\.admin\.users\.title/ })
    ).toBeVisible();
  });

  it('reports partial grouped consent and opens connectors without replaying the toast', async () => {
    navState.params = new URLSearchParams(
      'oauth_bulk_provider=google&oauth_bulk_activated=1&oauth_bulk_denied=2'
    );
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.connectors.bulk_reconnect.partial')
    );
    expect(window.location.search).toBe('?section=connectors');
  });

  it('reports a grouped first connection as connected services', async () => {
    navState.params = new URLSearchParams(
      'oauth_bulk_provider=microsoft&oauth_bulk_mode=connect&oauth_bulk_activated=3&oauth_bulk_denied=1'
    );
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.connectors.bulk_connect.partial')
    );
    expect(window.location.search).toBe('?section=connectors');
  });

  it('says when a personal MCP server changed during its authorization, and cleans the URL', async () => {
    navState.params = new URLSearchParams('mcp_oauth=changed');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('settings.mcp.oauth_changed'));
    expect(window.location.search).not.toContain('mcp_oauth');
  });

  it('announces a connector just added, cleans its parameters and opens the connectors', async () => {
    navState.params = new URLSearchParams(
      'connector_added=true&connector_type=google_gmail&connector_id=c1'
    );
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.connectors.connected_success')
    );
    expect(window.location.search).toBe('?section=connectors');
  });

  it.each([
    ['invalid_state', 'settings.connectors.oauth_errors.invalid_state'],
    ['something_else', 'settings.connectors.oauth_errors.default'],
  ])('says an authorization error %s and cleans it, staying where it is', async (error, key) => {
    navState.params = new URLSearchParams(`error=${error}`);
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(key));
    expect(window.location.search).toBe('');
  });

  it('says how a Composio return went and keeps the MCP pane it landed on', async () => {
    navState.params = new URLSearchParams('section=mcp-servers&composio=connected&toolkit=gmail');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.mcp.composio.return.connected')
    );
    expect(window.location.search).toBe('?section=mcp-servers');
  });

  it('says a failed MCP authorization as the MCP one, never as a connector error', async () => {
    toast.error.mockClear();
    // What the API sends when a personal MCP server's authorization fails.
    navState.params = new URLSearchParams('mcp_oauth=error&error=oauth_failed');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('settings.mcp.oauth_error'));
    expect(toast.error).toHaveBeenCalledTimes(1);
    expect(window.location.search).toBe('');
  });

  it('announces one return only: the first it recognises', async () => {
    toast.error.mockClear();
    navState.params = new URLSearchParams('connector_error=account_mismatch&mcp_oauth=changed');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.connectors.bulk_reconnect.account_mismatch'
      )
    );
    expect(toast.error).toHaveBeenCalledTimes(1);
  });

  it('says why a Google account may not be LIA’s mailbox, by its own sentence', async () => {
    toast.error.mockClear();
    navState.params = new URLSearchParams('connector_error=owner_sending_identity');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.connectors.oauth_errors.owner_sending_identity'
      )
    );
    expect(window.location.search).toBe('?section=connectors');
    expect(useLiaMailboxStore.getState().awaitingExistingMailConfirmation).toBe(false);
  });

  it('asks, rather than says, when the mailbox authorised already holds e-mails', async () => {
    toast.error.mockClear();
    navState.params = new URLSearchParams('connector_error=existing_mail_unacknowledged');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    // The mailbox's card asks the question: the page hands it over and opens its pane.
    await waitFor(() =>
      expect(useLiaMailboxStore.getState().awaitingExistingMailConfirmation).toBe(true)
    );
    expect(window.location.search).toBe('?section=connectors');
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('explains a known-account mismatch and keeps the connector pane selected', async () => {
    navState.params = new URLSearchParams('connector_error=account_mismatch');
    window.history.replaceState({}, '', `/en/dashboard/settings?${navState.params}`);
    renderPage();
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.connectors.bulk_reconnect.account_mismatch'
      )
    );
    expect(window.location.search).toBe('?section=connectors');
  });
});

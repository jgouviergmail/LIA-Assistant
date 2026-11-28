/**
 * UserConnectorsSection — the connector hub's orchestration (the individual
 * cards have their own suites). Covers the loading state, the collapsed-by-
 * default family sections, and the disconnect journey: expand → confirm →
 * delete → **optimistic prune of the cached list**, plus the dismissal and the
 * failure paths.
 *
 * Only the OAuth/bulk/preferences hooks are stubbed — the real cards render, so
 * the affordances asserted here are the ones a user actually sees. The stubs
 * return frozen identities (see the hook-mock stability pitfall in
 * GUIDE_TESTING).
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { within } from '@testing-library/react';

import { act, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { makeConnector } from '@/__tests__/factories';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { INITIAL_REVISIONS, useRevisionStore } from '@/stores/revisionStore';
import {
  queryResult,
  mutationResult,
  mutateSpy,
  setDataSpy,
  takeUpdater,
} from '@/__tests__/api-mocks';
import type { Connector, ConnectorsResponse } from '../connectors/types';

const { oauthStub, bulkStub, prefsStub } = vi.hoisted(() => ({
  oauthStub: { connect: vi.fn() },
  bulkStub: {
    bulkConnecting: false,
    canConnectGoogle: true,
    canConnectMicrosoft: true,
    accountDialogProvider: null,
    knownAccounts: [],
    closeAccountDialog: vi.fn(),
    confirmAccount: vi.fn(),
    connectAllGoogle: vi.fn(),
    connectAllMicrosoft: vi.fn(),
  },
  prefsStub: { savedPrefs: {}, savingPreference: null, selectPreference: vi.fn() },
}));
// Keep every real card/constant from the barrel; stub only the side-effecting hooks.
vi.mock('../connectors', async importOriginal => {
  const actual = await importOriginal<typeof import('../connectors')>();
  return {
    ...actual,
    useGoogleOAuth: () => oauthStub,
    useMicrosoftOAuth: () => oauthStub,
    useBulkConnect: () => bulkStub,
    useConnectorPreferences: () => prefsStub,
  };
});
const { useApiQuery } = vi.hoisted(() => ({ useApiQuery: vi.fn() }));
vi.mock('@/hooks/useApiQuery', () => ({ useApiQuery }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'current-account' } }) }));
vi.mock('@/hooks/useApplicationConnectors', () => ({
  useApplicationConnectors: () => ({ ...useApiQuery(), ownerId: 'current-account' }),
}));
const { useApiMutation } = vi.hoisted(() => ({ useApiMutation: vi.fn() }));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation }));
const { get, post, del } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), del: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { get, post, delete: del } }));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
const { navigateToAuthorizationUrl } = vi.hoisted(() => ({ navigateToAuthorizationUrl: vi.fn() }));
vi.mock('@/lib/safe-navigation', () => ({ navigateToAuthorizationUrl }));

import UserConnectorsSection from '../UserConnectorsSection';

const GOOGLE_SECTION = /connected_google/;
const DISCONNECT = 'settings.connectors.google.disconnect';

let setData: ReturnType<typeof setDataSpy<ConnectorsResponse>>;
let deleteConnector: ReturnType<typeof mutateSpy>;

function stub(connectors: Connector[], loading = false) {
  setData = setDataSpy<ConnectorsResponse>();
  useApiQuery.mockReturnValue(
    queryResult<ConnectorsResponse>({ data: { connectors }, loading, setData })
  );
}

function render() {
  return renderWithProviders(<UserConnectorsSection lng="en" />);
}

/**
 * The connector list, on an instance that mounts telephony and whose `/config`
 * carries the operator's verdict on it: the group of ONE capability decides
 * its own presence from both.
 */
function stubWithTelephony(enabled: boolean, connectors: Connector[]) {
  setData = setDataSpy<ConnectorsResponse>();
  useApiQuery.mockImplementation((endpoint: string) =>
    endpoint === '/config'
      ? queryResult({
          data: appConfigFixture({
            features: { telephony_enabled: true },
            capabilities: { telephony: { enabled, family: 'media' } },
          }),
        })
      : queryResult<ConnectorsResponse>({ data: { connectors }, setData })
  );
}

/** Expands the "connected Google" family so its cards mount. */
async function openGoogleFamily(user: ReturnType<typeof render>['user']) {
  await user.click(await screen.findByRole('button', { name: GOOGLE_SECTION }));
}

beforeEach(() => {
  vi.clearAllMocks();
  useRevisionStore.setState({ revisions: { ...INITIAL_REVISIONS } });
  deleteConnector = mutateSpy().mockResolvedValue(undefined);
  useApiMutation.mockReturnValue(mutationResult({ mutate: deleteConnector }));
  // The preference dropdown inside a connected card fetches its items.
  get.mockResolvedValue({ items: [] });
  stub([makeConnector({ id: 'c1', connector_type: 'google_calendar' })]);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('UserConnectorsSection — shell', () => {
  it('shows the loading state before the connector list arrives', () => {
    stub([], true);
    render();
    expect(screen.getByRole('status', { name: 'common.loading' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: GOOGLE_SECTION })).not.toBeInTheDocument();
  });

  it('keeps the connected family collapsed until the user opens it', async () => {
    const { user } = render();
    expect(await screen.findByRole('button', { name: GOOGLE_SECTION })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: DISCONNECT })).not.toBeInTheDocument();
    await openGoogleFamily(user);
    expect(await screen.findByRole('button', { name: DISCONNECT })).toBeInTheDocument();
  });

  it('names every group trigger by its label, count and state — never by its icon', async () => {
    stubWithTelephony(true, [makeConnector({ id: 'c1', connector_type: 'google_calendar' })]);
    render();
    const connected = await screen.findByRole('button', { name: GOOGLE_SECTION });
    expect(connected).toHaveAccessibleName(
      'settings.connectors.connected_google(1)settings.connectors.group_state.connected'
    );
    expect(
      screen.getByRole('button', {
        name: 'settings.connectors.available_telephony(1)settings.connectors.group_state.available',
      })
    ).toBeInTheDocument();
    // The domain emojis left the triggers: an icon names the group, decoratively.
    for (const glyph of ['💡', '📞', '🎙️']) {
      expect(screen.queryByText(glyph)).not.toBeInTheDocument();
    }
  });

  it('offers no telephony connection where the operator switched telephony off', async () => {
    // Connecting a key creates an agent at the vendor: an act the switch closed (ADR-280).
    stubWithTelephony(false, [makeConnector({ id: 'c1', connector_type: 'google_calendar' })]);

    render();

    expect(await screen.findByRole('button', { name: GOOGLE_SECTION })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /telephony/ })).not.toBeInTheDocument();
  });

  it('keeps a stored telephony key in the list under the switch', async () => {
    // The key is the person's record: the switch closes calling, never its removal.
    stubWithTelephony(false, [
      makeConnector({ id: 'c1', connector_type: 'google_calendar' }),
      makeConnector({ id: 'c2', connector_type: 'elevenlabs_telephony' }),
    ]);

    render();

    expect(
      await screen.findByRole('button', { name: /settings\.connectors\.connected_telephony/ })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /settings\.connectors\.available_telephony/ })
    ).not.toBeInTheDocument();
  });

  it('shows the connected telephony connector where telephony is offered', async () => {
    stubWithTelephony(true, [makeConnector({ id: 'c2', connector_type: 'elevenlabs_telephony' })]);

    render();

    expect(
      await screen.findByRole('button', { name: /settings\.connectors\.connected_telephony/ })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /settings\.connectors\.available_telephony/ })
    ).not.toBeInTheDocument();
  });
});

/**
 * W4a: the confirmation is now an in-app AlertDialog, not `window.confirm`.
 * The card's button OPENS it; the destructive action lives inside. Every test
 * therefore goes through both steps, which is also what the user does.
 */
const CONFIRM = 'settings.connectors.disconnect';

/** Click the card's disconnect button, then confirm in the dialog. */
async function disconnectAndConfirm(user: ReturnType<typeof render>['user']) {
  await user.click(await screen.findByRole('button', { name: DISCONNECT }));
  await user.click(await screen.findByText(CONFIRM));
}

describe('UserConnectorsSection — disconnect', () => {
  it('does nothing when the confirmation is dismissed', async () => {
    const { user } = render();
    await openGoogleFamily(user);
    await user.click(await screen.findByRole('button', { name: DISCONNECT }));
    // The dialog is up; cancelling must leave everything alone.
    await user.click(await screen.findByText('common.cancel'));
    expect(deleteConnector).not.toHaveBeenCalled();
    expect(setData).not.toHaveBeenCalled();
  });

  it('does nothing while the dialog is merely open', async () => {
    // Opening the confirmation must not act on its own — the whole point of
    // replacing a blocking `confirm` is that nothing happens until the user
    // chooses.
    const { user } = render();
    await openGoogleFamily(user);
    await user.click(await screen.findByRole('button', { name: DISCONNECT }));
    expect(await screen.findByRole('alertdialog')).toBeInTheDocument();
    expect(deleteConnector).not.toHaveBeenCalled();
  });

  it('deletes the connector and prunes it from the cached list', async () => {
    const { user } = render();
    await openGoogleFamily(user);
    await disconnectAndConfirm(user);
    await waitFor(() => expect(deleteConnector).toHaveBeenCalledWith('/connectors/c1'));
    // Optimistic prune: the updater drops exactly the disconnected row.
    const next = takeUpdater(setData)({
      connectors: [
        makeConnector({ id: 'c1', connector_type: 'google_calendar' }),
        makeConnector({ id: 'c2', connector_type: 'gmail' }),
      ],
    });
    expect(next?.connectors.map(c => c.id)).toEqual(['c2']);
    // A calendar is not a live connector: the header's voice menu has nothing to re-read.
    expect(useRevisionStore.getState().revisions.live_connectors).toBe(0);
  });

  it('declares a LIVE disconnect to the header voice menu (owner request 2026-09-19)', async () => {
    // The live group needs the instance capability, read from `/config`.
    setData = setDataSpy<ConnectorsResponse>();
    useApiQuery.mockImplementation((endpoint: string) =>
      endpoint === '/config'
        ? queryResult({ data: { features: { live_enabled: true } } })
        : queryResult<ConnectorsResponse>({
            data: {
              connectors: [makeConnector({ id: 'live1', connector_type: 'gemini_live' })],
            },
            setData,
          })
    );
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: /connected_live/ }));
    await disconnectAndConfirm(user);
    await waitFor(() => expect(deleteConnector).toHaveBeenCalledWith('/connectors/live1'));
    await waitFor(() => expect(useRevisionStore.getState().revisions.live_connectors).toBe(1));
  });

  it('says a disconnection on its own card alone; the other cards refuse meanwhile', async () => {
    // What the mutation says: its request leaves with the confirmation's press.
    const request = { loading: false };
    deleteConnector.mockImplementation(() => {
      request.loading = true;
      return new Promise(() => {});
    });
    useApiMutation.mockImplementation(() =>
      mutationResult({ mutate: deleteConnector, loading: request.loading })
    );
    stub([
      makeConnector({ id: 'c1', connector_type: 'google_calendar' }),
      makeConnector({ id: 'c2', connector_type: 'gmail' }),
    ]);
    const { user } = render();
    await openGoogleFamily(user);
    // The group orders its cards: the first one is pressed, whichever it is.
    const [pressed, other] = await screen.findAllByRole('button', { name: DISCONNECT });

    await user.click(pressed);
    await user.click(await screen.findByText(CONFIRM));

    await waitFor(() => expect(deleteConnector).toHaveBeenCalledOnce());
    await waitFor(() => expect(pressed).toHaveAttribute('aria-busy', 'true'));
    expect(other).not.toHaveAttribute('aria-busy');
    expect(other).toHaveAttribute('aria-disabled', 'true');
    expect(other).not.toBeDisabled();
    await user.click(other);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('hands the focus to the next card when the disconnected one leaves', async () => {
    const restore = emulateChromeBlur();
    try {
      let connectors = [
        makeConnector({ id: 'c1', connector_type: 'google_calendar' }),
        makeConnector({ id: 'c2', connector_type: 'gmail' }),
      ];
      setData = setDataSpy<ConnectorsResponse>();
      useApiQuery.mockImplementation(() =>
        queryResult<ConnectorsResponse>({ data: { connectors }, setData })
      );
      const { user, rerender } = render();
      await openGoogleFamily(user);
      // The group orders its cards: the first one is pressed, whichever it is.
      const [pressed, other] = await screen.findAllByRole('button', { name: DISCONNECT });
      await user.click(pressed);
      await user.click(await screen.findByText(CONFIRM));
      // The closing confirmation gives the focus back to the card's button.
      await waitFor(() => expect(pressed).toHaveFocus());

      // The disconnection lands: the card leaves the list it was pruned from.
      await waitFor(() => expect(setData).toHaveBeenCalled());
      connectors = takeUpdater(setData)({ connectors })?.connectors ?? [];
      rerender(<UserConnectorsSection lng="en" />);
      await act(async () => {});

      expect(pressed).not.toBeInTheDocument();
      expect(other).toHaveFocus();
    } finally {
      restore();
    }
  });

  it('reports a failed disconnect and leaves the cache untouched', async () => {
    deleteConnector.mockRejectedValue(new Error('boom'));
    const { user } = render();
    await openGoogleFamily(user);
    await disconnectAndConfirm(user);
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.connectors.disconnect_error')
    );
    expect(setData).not.toHaveBeenCalled();
  });
});

describe('UserConnectorsSection — shared OAuth reconnection', () => {
  it('starts one Google authorization immediately when all expired services share one known account', async () => {
    stub([
      makeConnector({
        id: 'mail',
        connector_type: 'google_gmail',
        status: 'error',
        oauth_grant_id: 'same',
        bulk_reconnect_provider: 'google',
      }),
      makeConnector({
        id: 'calendar',
        connector_type: 'google_calendar',
        status: 'error',
        oauth_grant_id: 'same',
        bulk_reconnect_provider: 'google',
      }),
    ]);
    post.mockResolvedValue({ authorization_url: 'https://accounts.google.com/oauth' });
    const { user } = render();
    await user.click(screen.getByRole('button', { name: /critical_title/ }));
    await user.click(
      screen.getByRole('button', { name: 'settings.connectors.bulk_reconnect.google_action' })
    );
    await waitFor(() => expect(post).toHaveBeenCalledOnce());
    expect(post).toHaveBeenCalledWith('/connectors/oauth-bulk/google/authorize', {
      connector_types: ['google_gmail', 'google_calendar'],
    });
    expect(navigateToAuthorizationUrl).toHaveBeenCalledWith(
      'https://accounts.google.com/oauth',
      'bulk-reconnect'
    );
  });

  it('keeps the reconnect button focused while the authorization is requested: busy, never disabled', async () => {
    stub([
      makeConnector({
        id: 'mail',
        connector_type: 'google_gmail',
        status: 'error',
        oauth_grant_id: 'same',
        bulk_reconnect_provider: 'google',
      }),
    ]);
    let answer: (value: { authorization_url: string }) => void = () => {};
    post.mockReturnValueOnce(
      new Promise<{ authorization_url: string }>(resolve => {
        answer = resolve;
      })
    );
    const { user } = render();
    await user.click(screen.getByRole('button', { name: /critical_title/ }));
    const action = screen.getByRole('button', {
      name: 'settings.connectors.bulk_reconnect.google_action',
    });

    await user.click(action);

    await waitFor(() => expect(action).toHaveAttribute('aria-disabled', 'true'));
    expect(action).not.toBeDisabled();
    expect(action).toHaveFocus();
    await user.click(action);
    expect(post).toHaveBeenCalledOnce();

    answer({ authorization_url: 'https://accounts.google.com/oauth' });
    await waitFor(() => expect(navigateToAuthorizationUrl).toHaveBeenCalledOnce());
    await waitFor(() => expect(action).not.toHaveAttribute('aria-disabled'));
  });

  it('makes the user choose services before one Microsoft authorization when accounts differ', async () => {
    stub([
      makeConnector({
        id: 'outlook',
        connector_type: 'microsoft_outlook',
        status: 'error',
        oauth_grant_id: 'first',
        bulk_reconnect_provider: 'microsoft',
      }),
      makeConnector({
        id: 'calendar',
        connector_type: 'microsoft_calendar',
        status: 'error',
        oauth_grant_id: 'second',
        bulk_reconnect_provider: 'microsoft',
      }),
    ]);
    post.mockResolvedValue({ authorization_url: 'https://login.microsoftonline.com/common/oauth' });
    const { user } = render();
    await user.click(screen.getByRole('button', { name: /critical_title/ }));
    await user.click(
      screen.getByRole('button', { name: 'settings.connectors.bulk_reconnect.microsoft_action' })
    );
    expect(post).not.toHaveBeenCalled();
    await user.click(screen.getByRole('checkbox', { name: /Outlook/ }));
    await user.click(
      screen.getByRole('button', { name: 'settings.connectors.bulk_reconnect.confirm' })
    );
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/connectors/oauth-bulk/microsoft/authorize', {
        connector_types: ['microsoft_outlook'],
      })
    );
  });
});

/**
 * ADR-307: the connectors that ask nothing of the person (Wikipedia, page
 * browsing, Google Places / Weather / Environment) belong to the instance —
 * « My connectors » neither lists nor offers them, and what it does offer is
 * activated with the person's own key.
 */
describe('UserConnectorsSection — keyless services are not the account’s', () => {
  const KEYLESS = ['wikipedia', 'browser', 'google_places', 'google_weather', 'google_environment'];
  const EXTERNAL_FAMILY = /settings\.connectors\.available_external/;

  it('offers only the connectors that take a personal key', async () => {
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: EXTERNAL_FAMILY }));

    for (const type of ['perplexity', 'brave_search', 'simli']) {
      expect(await screen.findByText(`settings.connectors.${type}.label`)).toBeInTheDocument();
    }
    for (const type of KEYLESS) {
      expect(screen.queryByText(`settings.connectors.${type}.label`)).not.toBeInTheDocument();
    }
    expect(screen.getAllByLabelText('settings.connectors.api_key.key_placeholder')).toHaveLength(3);
  });

  it('never lists a keyless row the API still returned', async () => {
    stub(KEYLESS.map((connector_type, i) => makeConnector({ id: `k${i}`, connector_type })));
    render();

    expect(await screen.findByRole('button', { name: EXTERNAL_FAMILY })).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /settings\.connectors\.connected_api_key/ })
    ).not.toBeInTheDocument();
  });

  it('activates with the key the person typed, on the one activation endpoint', async () => {
    post.mockResolvedValue(makeConnector({ id: 'pplx', connector_type: 'perplexity' }));
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: EXTERNAL_FAMILY }));

    const [perplexityKey] = screen.getAllByLabelText('settings.connectors.api_key.key_placeholder');
    await user.type(perplexityKey, '  pplx-personal-key  ');
    await user.click(screen.getAllByTitle('settings.connectors.api_key.activate')[0]);

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/connectors/api-key/activate', {
        connector_type: 'perplexity',
        api_key: 'pplx-personal-key',
        key_name: 'perplexity_key',
      })
    );
    expect(takeUpdater(setData)({ connectors: [] })).toEqual({
      connectors: [expect.objectContaining({ id: 'pplx' })],
    });
  });

  it('connects Simli through encrypted-key activation and refreshes the avatar readers', async () => {
    post.mockResolvedValue(makeConnector({ id: 'simli-1', connector_type: 'simli' }));
    const previous = useRevisionStore.getState().revisions.avatar;
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: EXTERNAL_FAMILY }));
    const group = within(screen.getByRole('group', { name: 'settings.connectors.simli.label' }));
    await user.type(
      group.getByLabelText('settings.connectors.api_key.key_placeholder'),
      'simli-personal-test-key'
    );
    await user.click(group.getByTitle('settings.connectors.api_key.activate'));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/connectors/api-key/activate', {
        connector_type: 'simli',
        api_key: 'simli-personal-test-key',
        key_name: 'simli_key',
      })
    );
    expect(useRevisionStore.getState().revisions.avatar).toBe(previous + 1);
    expect(group.getByLabelText('settings.connectors.api_key.key_placeholder')).toHaveValue('');
  });
});

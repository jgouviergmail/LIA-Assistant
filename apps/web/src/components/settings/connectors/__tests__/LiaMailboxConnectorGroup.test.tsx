/**
 * LiaMailboxConnectorGroup — the mailbox a person connects for LIA.
 *
 * The connector's own row says whether a mailbox is connected (as for every card of the
 * section); the mailbox's view adds what only its connection knows. Connecting is an ACT
 * the operator's switch closes; a mailbox already connected is a RECORD, shown and
 * removable whatever the switch says. The reads are the real ones (`useApiQuery`): only
 * the API client, the boundary, is controlled — « asks nothing » means no request leaves.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { makeConnector } from '@/__tests__/factories';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { Accordion } from '@/components/ui/accordion';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type { Language } from '@/i18n/settings';
import type { TextTranslationOptions, TextTranslator } from '@/i18n/types';
import { useLiaMailboxStore } from '@/stores/liaMailboxStore';
import type { LiaMailboxView } from '@/types/lia-mailbox';

import type { Connector } from '../types';

const { api } = vi.hoisted(() => ({ api: { get: vi.fn() } }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
const { navigateToAuthorizationUrl } = vi.hoisted(() => ({ navigateToAuthorizationUrl: vi.fn() }));
vi.mock('@/lib/safe-navigation', () => ({ navigateToAuthorizationUrl }));
const { account } = vi.hoisted(() => ({
  account: { id: 'current-account', email: 'paul@example.com', is_verified: true },
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));

import { LiaMailboxConnectorGroup } from '../LiaMailboxConnectorGroup';

const AUTHORIZE = '/connectors/lia-mailbox/authorize';
const VIEW = '/lia-mailbox';
const GROUP = /settings\.connectors\.lia_mailbox\.group/;
const CONNECT = 'settings.connectors.lia_mailbox.connect';
const RECONNECT = 'settings.connectors.health.reconnect';
const DISCONNECT = 'settings.connectors.google.disconnect';
const CONFIRM = 'settings.connectors.lia_mailbox.existing_mail.confirm';

const MAILBOX = (over: Partial<Connector> = {}): Connector =>
  makeConnector({
    id: 'mailbox-1',
    connector_type: 'google_lia_mailbox',
    metadata: { oauth_account_email: 'lia.of.paul@gmail.com' },
    ...over,
  });

/** What the server answers for a connected mailbox: every key it sends, as it sends it. */
const VIEW_OF = (over: Partial<LiaMailboxView> = {}): LiaMailboxView => ({
  state: 'active',
  address: 'lia.of.paul@gmail.com',
  identity_check: 'clear',
  counts: { received: 0, answered: 0, set_aside: 0, unproven: 0 },
  ...over,
});

/** The instance mounts the mailbox; the operator's switch says whether it is offered. */
const config = (offered: boolean, mounted = true): AppConfig =>
  appConfigFixture({
    features: { lia_mailbox_enabled: mounted },
    capabilities: { lia_mailbox: { enabled: offered, family: 'reach' } },
  });

const onDisconnect = vi.fn();

/** A key alone reads as itself; a key with values shows them, so a test sees what was said. */
const told: TextTranslator = (key: string, options?: TextTranslationOptions) =>
  options ? `${key} ${JSON.stringify(options)}` : key;

function mount(
  connectors: Connector[],
  appConfig: AppConfig | null = config(true),
  lng: Language = 'en'
) {
  return renderWithProviders(
    <AppConfigSeedContext.Provider value={appConfig}>
      <Accordion type="multiple">
        <LiaMailboxConnectorGroup
          connectors={connectors}
          t={told}
          lng={lng}
          onDisconnect={onDisconnect}
        />
      </Accordion>
    </AppConfigSeedContext.Provider>
  );
}

/** What the API answers, by path; the configuration is the one the page was seeded with. */
function serve(appConfig: AppConfig, view: unknown = undefined) {
  api.get.mockImplementation(async (endpoint: string) => {
    if (endpoint === '/config') return appConfig;
    if (endpoint === VIEW) return view;
    if (endpoint === AUTHORIZE) return { authorization_url: 'https://accounts.google.com/o' };
    throw new Error(`unexpected read of ${endpoint}`);
  });
}

const reads = (endpoint: string) => api.get.mock.calls.filter(call => call[0] === endpoint);

beforeEach(() => {
  vi.clearAllMocks();
  account.is_verified = true;
  useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: false });
  serve(config(true));
});

describe('LiaMailboxConnectorGroup — nothing connected', () => {
  it('offers to connect, says the rules, and leaves for Google on the press', async () => {
    const { user } = mount([]);

    await user.click(await screen.findByRole('button', { name: GROUP }));
    // The two rules a person must know BEFORE choosing an account at Google.
    await user.click(screen.getByText('settings.connectors.lia_mailbox.how_it_works'));
    expect(screen.getByText('settings.connectors.lia_mailbox.rule_others')).toBeInTheDocument();
    expect(screen.getByText('settings.connectors.lia_mailbox.rule_account')).toBeInTheDocument();
    // A picture pasted in an e-mail's text is not read: said before the first e-mail.
    expect(screen.getByText('settings.connectors.lia_mailbox.rule_files')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: CONNECT }));

    await waitFor(() =>
      expect(navigateToAuthorizationUrl).toHaveBeenCalledWith(
        'https://accounts.google.com/o',
        'oauth-google_lia_mailbox'
      )
    );
    expect(reads(AUTHORIZE)).toEqual([
      [AUTHORIZE, { params: { acknowledge_existing_mail: false } }],
    ]);
    // Nothing is connected: the mailbox has nothing to say of itself yet.
    expect(reads(VIEW)).toEqual([]);
  });

  it('says so when the journey could not start, and stays ready', async () => {
    api.get.mockImplementation(async (endpoint: string) => {
      if (endpoint === '/config') return config(true);
      throw new Error('refused');
    });
    const { user } = mount([]);

    await user.click(await screen.findByRole('button', { name: GROUP }));
    await user.click(screen.getByRole('button', { name: CONNECT }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.connectors.lia_mailbox.connect_error')
    );
    expect(navigateToAuthorizationUrl).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: CONNECT })).not.toHaveAttribute('aria-busy', 'true');
  });

  it('says an unverified account address before leaving for Google', async () => {
    // LIA writes to a verified address only: Google would say it on the way back.
    account.is_verified = false;
    const { user } = mount([]);

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(
      screen.getByText('settings.connectors.oauth_errors.owner_address_unverified')
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: CONNECT })).toBeDisabled();
    expect(reads(AUTHORIZE)).toEqual([]);
  });

  it.each([
    ['the operator switched it off', config(false)],
    ['the instance does not mount it', config(true, false)],
    ['the configuration has not answered', null],
  ])('offers nothing when %s', async (_label, appConfig) => {
    if (appConfig) serve(appConfig);
    // No seed and a read that never lands: nothing is known of the instance yet.
    else api.get.mockImplementation(() => new Promise(() => {}));
    mount([], appConfig);
    await waitFor(() => expect(api.get).toHaveBeenCalled());

    expect(screen.queryByRole('button', { name: GROUP })).not.toBeInTheDocument();
    expect(reads(AUTHORIZE)).toEqual([]);
    expect(reads(VIEW)).toEqual([]);
  });
});

describe('LiaMailboxConnectorGroup — a mailbox connected', () => {
  it('shows the address to write to and lets the person disconnect it', async () => {
    serve(config(true), VIEW_OF());
    const { user } = mount([MAILBOX()]);

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(screen.getByText('lia.of.paul@gmail.com')).toBeInTheDocument();
    await waitFor(() => expect(reads(VIEW)).toHaveLength(1));
    expect(
      screen.queryByText('settings.connectors.lia_mailbox.identity_unknown')
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: DISCONNECT }));
    expect(onDisconnect).toHaveBeenCalledWith('mailbox-1');
    expect(screen.queryByRole('button', { name: CONNECT })).not.toBeInTheDocument();
  });

  it('says when the person’s own Gmail could not be checked', async () => {
    serve(config(true), VIEW_OF({ identity_check: 'unknown' }));
    const { user } = mount([MAILBOX()]);

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(
      await screen.findByText('settings.connectors.lia_mailbox.identity_unknown')
    ).toBeInTheDocument();
  });

  it('stays shown and removable when the operator switched the mailbox off', async () => {
    serve(config(false), VIEW_OF());
    const { user } = mount([MAILBOX()], config(false));

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(screen.getByText('lia.of.paul@gmail.com')).toBeInTheDocument();
    expect(screen.getByText('settings.connectors.lia_mailbox.switched_off')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: DISCONNECT })).toBeInTheDocument();
  });

  it('reconnects the same journey when its authorization no longer works', async () => {
    serve(config(true), VIEW_OF({ state: 'error' }));
    const { user } = mount([MAILBOX({ status: 'error' })]);

    await user.click(await screen.findByRole('button', { name: GROUP }));
    await user.click(screen.getByRole('button', { name: RECONNECT }));

    await waitFor(() => expect(navigateToAuthorizationUrl).toHaveBeenCalledTimes(1));
    expect(reads(AUTHORIZE)).toHaveLength(1);
    expect(screen.getByRole('button', { name: DISCONNECT })).toBeInTheDocument();
  });

  it('offers no reconnection the operator’s switch would refuse', async () => {
    serve(config(false), VIEW_OF({ state: 'error', identity_check: null }));
    const { user } = mount([MAILBOX({ status: 'error' })], config(false));

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(screen.queryByRole('button', { name: RECONNECT })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: DISCONNECT })).toBeInTheDocument();
  });
});

describe('LiaMailboxConnectorGroup — what arrived in the mailbox', () => {
  const K = 'settings.connectors.lia_mailbox.counts';
  /** The figure a label names: label and figure are one entry of the list. */
  const figure = async (label: string) => {
    const term = await screen.findByText(`${K}.${label}`);
    return within(term.parentElement as HTMLElement).getByRole('definition');
  };

  it('counts what was received, answered and set aside, in the app’s language', async () => {
    serve(
      config(true),
      VIEW_OF({ counts: { received: 1234, answered: 1200, set_aside: 30, unproven: 0 } })
    );
    const { user } = mount([MAILBOX()], config(true), 'fr');

    await user.click(await screen.findByRole('button', { name: GROUP }));

    // The three figures are one group, named by what they count since.
    const group = await screen.findByRole('group', { name: `${K}.since` });
    expect(within(group).getAllByRole('definition')).toHaveLength(3);
    // French groups its thousands with a space, whatever the browser's own language.
    expect(await figure('received')).toHaveTextContent('1 234');
    expect(await figure('answered')).toHaveTextContent('1 200');
    expect(await figure('set_aside')).toHaveTextContent('30');
    // Nothing named the person without proving it: nothing is said apart.
    expect(screen.queryByText(new RegExp(`${K}\\.unproven`))).not.toBeInTheDocument();
  });

  it('says apart the e-mails that named the person without proving it', async () => {
    serve(
      config(true),
      VIEW_OF({ counts: { received: 9, answered: 4, set_aside: 5, unproven: 2 } })
    );
    const { user } = mount([MAILBOX()]);

    await user.click(await screen.findByRole('button', { name: GROUP }));

    // What explains an e-mail of theirs that got no answer: its count, and the person's address.
    expect(
      await screen.findByText(
        `${K}.unproven {"count":2,"formatted":"2","address":"paul@example.com"}`
      )
    ).toBeInTheDocument();
    expect(await figure('set_aside')).toHaveTextContent('5');
  });

  it('keeps the counts of a mailbox in error or switched off: they are the person’s record', async () => {
    serve(
      config(false),
      VIEW_OF({
        state: 'error',
        counts: { received: 3, answered: 1, set_aside: 2, unproven: 1 },
      })
    );
    const { user } = mount([MAILBOX({ status: 'error' })], config(false));

    await user.click(await screen.findByRole('button', { name: GROUP }));

    expect(await figure('received')).toHaveTextContent('3');
    expect(await screen.findByText(new RegExp(`${K}\\.unproven `))).toBeInTheDocument();
  });

  it('shows no figure for a mailbox the server counts nothing of', async () => {
    // The row the connectors list holds and the mailbox's own read are two answers: one
    // may say « connected » while the other already says there is none.
    serve(config(true), VIEW_OF({ state: 'absent', address: null, counts: null }));
    const { user } = mount([MAILBOX()]);

    await user.click(await screen.findByRole('button', { name: GROUP }));
    await waitFor(() => expect(reads(VIEW)).toHaveLength(1));

    expect(screen.queryByText(`${K}.received`)).not.toBeInTheDocument();
    expect(screen.queryByRole('definition')).not.toBeInTheDocument();
  });
});

describe('LiaMailboxConnectorGroup — a mailbox that already holds e-mails', () => {
  it('asks before connecting it, and says the confirmation to the server', async () => {
    useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: true });
    const { user } = mount([]);

    const dialog = await screen.findByRole('alertdialog');
    expect(dialog).toHaveTextContent('settings.connectors.lia_mailbox.existing_mail.description');
    await user.click(screen.getByRole('button', { name: CONFIRM }));

    await waitFor(() => expect(navigateToAuthorizationUrl).toHaveBeenCalledTimes(1));
    expect(reads(AUTHORIZE)).toEqual([
      [AUTHORIZE, { params: { acknowledge_existing_mail: true } }],
    ]);
    expect(useLiaMailboxStore.getState().awaitingExistingMailConfirmation).toBe(false);
  });

  it('connects nothing when the person declines', async () => {
    useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: true });
    const { user } = mount([]);

    await screen.findByRole('alertdialog');
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(reads(AUTHORIZE)).toEqual([]);
    expect(useLiaMailboxStore.getState().awaitingExistingMailConfirmation).toBe(false);
  });
});

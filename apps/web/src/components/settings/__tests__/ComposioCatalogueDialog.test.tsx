/**
 * ComposioCatalogueDialog — the person's Composio catalogue (ADR-413): each app says how
 * it connects and where the person stands with it, and offers the acts that state
 * allows. Connecting sends the person to the vendor's page when an account must be
 * authorized, through the one door every OAuth departure takes; a refusal is said in
 * the person's language; disconnecting asks first and says when Composio could not be
 * told.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { ComposioCataloguePage, ComposioToolkit } from '@/lib/composio';

const catalogue = vi.hoisted(() => ({ read: vi.fn() }));
const actions = vi.hoisted(() => ({
  connect: vi.fn(),
  verify: vi.fn(),
  repair: vi.fn(),
  chooseTools: vi.fn(),
  disconnect: vi.fn(),
  createSetup: vi.fn(),
}));
const tools = vi.hoisted(() => ({ read: vi.fn() }));
const setup = vi.hoisted(() => ({ read: vi.fn() }));
vi.mock('@/hooks/useComposio', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useComposio')>();
  return {
    ...original,
    useComposioCatalogue: catalogue.read,
    useComposioActions: () => actions,
    useComposioTools: tools.read,
    useComposioSetup: setup.read,
  };
});
const { navigateToAuthorizationUrl } = vi.hoisted(() => ({ navigateToAuthorizationUrl: vi.fn() }));
vi.mock('@/lib/safe-navigation', () => ({ navigateToAuthorizationUrl }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import en from '../../../../locales/en/translation.json';
import { ComposioCatalogueDialog } from '../ComposioCatalogueDialog';

const english = createInstance();
await english.init({
  lng: 'en',
  interpolation: { escapeValue: false },
  resources: { en: { translation: en } },
});
const t = english.t;
const C = en.settings.mcp.composio;

function kit(over: Partial<ComposioToolkit> = {}): ComposioToolkit {
  return {
    slug: 'gmail',
    name: 'Gmail',
    description: 'Send and read mail.',
    logo: 'https://logos.composio.dev/api/gmail',
    tools_count: 61,
    categories: ['communication'],
    connection: 'managed',
    state: 'available',
    server_id: null,
    ...over,
  };
}

function page(items: ComposioToolkit[], total = items.length): ComposioCataloguePage {
  return {
    items,
    total,
    offset: 0,
    limit: 48,
    categories: [{ name: 'communication', count: total }],
  };
}

function answer(data: ComposioCataloguePage | undefined, over: object = {}) {
  return {
    data,
    loading: false,
    refreshing: false,
    error: null,
    refetch: vi.fn(),
    ...over,
  };
}

const onChanged = vi.fn();

function render(items: ComposioToolkit[]) {
  catalogue.read.mockReturnValue(answer(page(items)));
  return renderWithProviders(
    <ComposioCatalogueDialog
      ownerId="owner"
      lng="en"
      onChanged={onChanged}
      onClose={vi.fn()}
      t={t}
    />
  );
}

const tile = (name: string) => screen.getByRole('listitem', { name });

beforeEach(() => {
  vi.clearAllMocks();
  tools.read.mockReturnValue({ data: undefined, loading: true, refreshing: false, error: null });
});

describe('ComposioCatalogueDialog', () => {
  it('says how each app connects, where the person stands, in the vendor words', () => {
    render([kit(), kit({ slug: 'slack', name: 'Slack', state: 'connected', server_id: 's1' })]);

    expect(within(tile('Gmail')).getByText(new RegExp(C.connection.managed))).toBeTruthy();
    expect(within(tile('Slack')).getByText(C.states.connected)).toBeTruthy();
    expect(within(tile('Gmail')).getByText('Send and read mail.').getAttribute('lang')).toBe('en');
  });

  it('sends the person to the vendor page when an account must be authorized', async () => {
    actions.connect.mockResolvedValue({
      server_id: 's1',
      status: 'authorize',
      redirect_url: 'https://connect.composio.dev/link/lk_1',
    });
    const { user } = render([kit()]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.connect }));

    await waitFor(() =>
      expect(navigateToAuthorizationUrl).toHaveBeenCalledWith(
        'https://connect.composio.dev/link/lk_1',
        'composio'
      )
    );
    expect(actions.connect).toHaveBeenCalledWith('gmail');
    expect(onChanged).not.toHaveBeenCalled();
  });

  it('says a connection done at once and reads the lists again', async () => {
    actions.connect.mockResolvedValue({ server_id: 's1', status: 'connected' });
    const { user } = render([kit({ connection: 'none' })]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.connect }));

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Gmail is connected.'));
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it('says a refusal by its reason, never the words it carries', async () => {
    actions.connect.mockRejectedValue(
      new ApiError('Bad', 409, { detail: { error_code: 'COMPOSIO_SERVER_LIMIT' } })
    );
    const { user } = render([kit()]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.connect }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(C.errors.composio_server_limit));
  });

  it('asks for the project auth config a toolkit lacks, then connects it', async () => {
    actions.connect
      .mockRejectedValueOnce(
        new ApiError('Bad', 409, { detail: { error_code: 'COMPOSIO_SETUP_REQUIRED' } })
      )
      .mockResolvedValueOnce({
        server_id: 's1',
        status: 'authorize',
        redirect_url: 'https://connect.composio.dev/link/lk_2',
      });
    // Already set up meanwhile (in the dashboard): the form offers to connect at once.
    setup.read.mockReturnValue({
      data: { slug: 'gmail', name: 'Gmail', configured: true, schemes: [] },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    const { user } = render([kit({ connection: 'setup' })]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.connect }));
    const form = await screen.findByRole('dialog', {
      name: C.setup.title.replace('{{name}}', 'Gmail'),
    });
    expect(toast.error).not.toHaveBeenCalled();
    await user.click(within(form).getByRole('button', { name: C.setup.connect }));

    await waitFor(() =>
      expect(navigateToAuthorizationUrl).toHaveBeenCalledWith(
        'https://connect.composio.dev/link/lk_2',
        'composio'
      )
    );
    expect(actions.connect).toHaveBeenCalledTimes(2);
  });

  it('gives the keyboard back to the tile when the form is cancelled', async () => {
    actions.connect.mockRejectedValue(
      new ApiError('Bad', 409, { detail: { error_code: 'COMPOSIO_SETUP_REQUIRED' } })
    );
    setup.read.mockReturnValue({
      data: {
        slug: 'gmail',
        name: 'Gmail',
        configured: false,
        schemes: [
          {
            mode: 'OAUTH2',
            redirect_uri: null,
            fields: [
              {
                name: 'client_id',
                label: 'Client id',
                description: null,
                required: true,
                secret: false,
                default: null,
              },
            ],
          },
        ],
      },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    const { user } = render([kit({ connection: 'setup' })]);
    const connect = within(tile('Gmail')).getByRole('button', { name: C.actions.connect });

    await user.click(connect);
    const form = await screen.findByRole('dialog', {
      name: C.setup.title.replace('{{name}}', 'Gmail'),
    });
    await user.click(within(form).getByRole('button', { name: en.common.cancel }));

    await waitFor(() => expect(connect).toHaveFocus());
    expect(actions.connect).toHaveBeenCalledTimes(1);
  });

  it('asks for the missing auth config on a repair too, then repairs', async () => {
    actions.repair
      .mockRejectedValueOnce(
        new ApiError('Bad', 409, { detail: { error_code: 'COMPOSIO_SETUP_REQUIRED' } })
      )
      .mockResolvedValueOnce(undefined);
    setup.read.mockReturnValue({
      data: { slug: 'gmail', name: 'Gmail', configured: true, schemes: [] },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    const { user } = render([kit({ connection: 'setup', state: 'error', server_id: 's1' })]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.repair }));
    const form = await screen.findByRole('dialog', {
      name: C.setup.title.replace('{{name}}', 'Gmail'),
    });
    await user.click(within(form).getByRole('button', { name: C.setup.connect }));

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(C.repaired.replace('{{name}}', 'Gmail'))
    );
    expect(actions.repair).toHaveBeenCalledTimes(2);
    expect(actions.connect).not.toHaveBeenCalled();
  });

  it('says a refusal met again after the form, never opening it twice', async () => {
    actions.connect.mockRejectedValue(
      new ApiError('Bad', 409, { detail: { error_code: 'COMPOSIO_SETUP_REQUIRED' } })
    );
    setup.read.mockReturnValue({
      data: { slug: 'gmail', name: 'Gmail', configured: true, schemes: [] },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    const { user } = render([kit({ connection: 'setup' })]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.connect }));
    const form = await screen.findByRole('dialog', {
      name: C.setup.title.replace('{{name}}', 'Gmail'),
    });
    await user.click(within(form).getByRole('button', { name: C.setup.connect }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(C.errors.composio_setup_required));
    expect(
      screen.queryByRole('dialog', { name: C.setup.title.replace('{{name}}', 'Gmail') })
    ).toBeNull();
    expect(actions.connect).toHaveBeenCalledTimes(2);
  });

  it('asks before disconnecting, and says when Composio could not be told', async () => {
    actions.disconnect.mockResolvedValue(false);
    const { user } = render([kit({ state: 'connected', server_id: 's1' })]);

    await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.disconnect }));
    expect(actions.disconnect).not.toHaveBeenCalled();
    const confirm = await screen.findByRole('alertdialog');
    await user.click(within(confirm).getByRole('button', { name: C.actions.disconnect }));

    await waitFor(() => expect(actions.disconnect).toHaveBeenCalledWith('s1'));
    expect(toast.info).toHaveBeenCalledWith(C.disconnected_local.replace('{{name}}', 'Gmail'));
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['auth_required', 'info', C.not_authorized],
    ['active', 'success', C.connected],
    ['error', 'error', C.unreadable],
  ] as const)(
    'checks a pending authorization and says what it found (%s)',
    async (status, kind, sentence) => {
      actions.verify.mockResolvedValue(status);
      const { user } = render([kit({ state: 'pending', server_id: 's1' })]);

      await user.click(within(tile('Gmail')).getByRole('button', { name: C.actions.verify }));

      await waitFor(() => expect(actions.verify).toHaveBeenCalledWith('s1'));
      expect(toast[kind]).toHaveBeenCalledWith(sentence.replace('{{name}}', 'Gmail'));
    }
  );

  it('offers a repair, not a connection, for a server in error', () => {
    render([kit({ state: 'error', server_id: 's1' })]);

    const actionsOf = within(tile('Gmail'));
    expect(actionsOf.getByRole('button', { name: C.actions.repair })).toBeTruthy();
    expect(actionsOf.queryByRole('button', { name: C.actions.connect })).toBeNull();
  });

  it('switches a server switched off back on by connecting it', () => {
    render([kit({ state: 'disabled', server_id: 's1' })]);

    expect(within(tile('Gmail')).getByRole('button', { name: C.actions.enable })).toBeTruthy();
  });

  it('narrows to a state from the first page, and back', async () => {
    const { user } = render([kit()]);

    await user.click(screen.getByRole('button', { name: C.states.connected }));

    expect(catalogue.read).toHaveBeenLastCalledWith(
      expect.objectContaining({ state: 'connected', page: 1 }),
      true,
      0
    );
  });

  it('says a failed read by its reason and offers to read again', () => {
    catalogue.read.mockReturnValue(
      answer(undefined, {
        error: new ApiError('No', 409, {
          detail: { error_code: 'COMPOSIO_PLATFORM_UNAVAILABLE' },
        }),
      })
    );
    renderWithProviders(
      <ComposioCatalogueDialog
        ownerId="owner"
        lng="en"
        onChanged={onChanged}
        onClose={vi.fn()}
        t={t}
      />
    );

    const alert = screen.getByRole('alert');
    expect(within(alert).getByText(C.errors.composio_platform_unavailable)).toBeTruthy();
    expect(within(alert).getByRole('button', { name: en.common.retry })).toBeTruthy();
  });
});

import type { ComponentProps } from 'react';
import { act } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import { ApplicationPersonalMCPConfigurationCard as Card } from '../ApplicationPersonalMCPConfigurationCard';
import type { ApplicationCommandStatus } from '@/types/application-commands';
import type { RequestConfig } from '@/lib/api-client';
import en from '../../../../locales/en/translation.json';

const calls = vi.hoisted(() => ({
  auth: vi.fn(),
  get: vi.fn(),
  post: vi.fn(),
  publish: vi.fn(),
  known: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: calls.auth }));
// The picker inside the form reads the catalogue through its own hook: held
// here, so that `calls.get` stays what the CARD itself asks of the API.
vi.mock('@/hooks/useKnownMCPServers', () => ({ useKnownMCPServers: calls.known }));
vi.mock('@/lib/api-client', () => ({ default: { get: calls.get, post: calls.post } }));
vi.mock('@/lib/application-resources', () => ({ publishApplicationResources: calls.publish }));
const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));
/** The layout's read of `/config` the card stands under; null until it answers. */
const layout = { config: null as AppConfig | null };
/** A configuration that has answered, with the operator's verdict on the personal servers. */
const serversOffered = (enabled: boolean): AppConfig =>
  appConfigFixture({ capabilities: { mcp: { enabled, family: 'reach' } } });

/** The card as the chat mounts it: under the dashboard layout's configuration. */
function ApplicationPersonalMCPConfigurationCard(props: ComponentProps<typeof Card>) {
  return (
    <AppConfigSeedContext.Provider value={layout.config}>
      <Card {...props} />
    </AppConfigSeedContext.Provider>
  );
}

const command = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const server = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const check = vi.fn(async () => {});

function waiting(serverId: string | null = null, knownServer?: string): ApplicationCommandStatus {
  const expires = new Date(Date.now() + 60_000).toISOString();
  const interaction = { interaction_id: command, kind: 'device' as const, expires_at: expires };
  return {
    schema_version: 1,
    command_id: command,
    operation_id: 'personal_mcp.configuration',
    phase: 'waiting',
    expires_at: expires,
    interaction,
    outcome: {
      success: false,
      phase: 'waiting',
      committed: false,
      no_op: false,
      error_code: null,
      interaction,
      values: {
        personal_mcp_configuration: {
          server_id: serverId,
          creating: serverId === null,
          requires_private_browser_form: true,
          ...(knownServer && { known_server: knownServer }),
        },
      },
    },
  };
}

function saved(status: ApplicationCommandStatus): ApplicationCommandStatus {
  return {
    ...status,
    phase: 'committed',
    interaction: null,
    outcome: {
      success: true,
      phase: 'committed',
      committed: true,
      no_op: false,
      error_code: null,
      interaction: null,
      values: {
        personal_mcp_configuration: {
          server_id: server,
          configuration_saved: true,
          connection_verified: false,
        },
      },
    },
  };
}

function source() {
  return {
    id: server,
    name: 'Saved server',
    url: 'https://example.org/mcp?private=value',
    auth_type: 'api_key',
    header_name: 'X-API-Key',
    oauth_scopes: null,
    domain_description: 'Saved description',
    timeout_seconds: 30,
    iterative_mode: false,
    has_credentials: true,
    has_oauth_credentials: false,
  };
}

function render(status = waiting()) {
  return renderWithProviders(
    <ApplicationPersonalMCPConfigurationCard status={status} checkResult={check} readError={null} />
  );
}

async function open(user: ReturnType<typeof render>['user']) {
  await user.click(screen.getByRole('button', { name: 'Open the private form' }));
  return screen.findByRole('textbox', { name: 'Name' });
}

async function fill(user: ReturnType<typeof render>['user']) {
  await user.type(await open(user), 'New server');
  await user.type(screen.getByRole('textbox', { name: 'Server URL' }), 'https://example.org/mcp');
}

beforeEach(() => {
  vi.clearAllMocks();
  layout.config = serversOffered(true);
  calls.auth.mockReturnValue({ user: { id: 'owner' } });
  calls.get.mockResolvedValue({ servers: [source()], total: 1 });
  calls.known.mockReturnValue({ servers: [], loading: false });
});

describe('a known server the assistant proposed to add', () => {
  const NOTION = {
    key: 'notion',
    name: 'Notion',
    url: 'https://mcp.notion.com/mcp',
    auth_type: 'oauth2',
    domain_description: "The person's Notion workspace: pages, databases and comments.",
  };

  it('opens the private form filled with its public name, address and sign-in method', async () => {
    calls.get.mockResolvedValue({ servers: [NOTION] });
    calls.post.mockResolvedValue(saved(waiting(null, 'notion')));
    const { user } = render(waiting(null, 'notion'));

    expect(await open(user)).toHaveValue('Notion');

    expect(calls.get).toHaveBeenCalledWith(
      '/mcp/servers/known',
      expect.objectContaining({ cache: 'no-store' })
    );
    expect(screen.getByRole('textbox', { name: 'Server URL' })).toHaveValue(
      'https://mcp.notion.com/mcp'
    );
    // Nothing is saved by opening: the person still saves, and what leaves is the form.
    expect(calls.post).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(calls.post.mock.calls[0][1]).toEqual({
      values: {
        name: 'Notion',
        url: 'https://mcp.notion.com/mcp',
        auth_type: 'oauth2',
        timeout_seconds: 30,
        iterative_mode: false,
        domain_description: "The person's Notion workspace: pages, databases and comments.",
      },
    });
  });

  it.each([
    ['the catalogue cannot be read', () => calls.get.mockRejectedValue(new Error('offline'))],
    ['the catalogue no longer lists it', () => calls.get.mockResolvedValue({ servers: [] })],
  ])('opens the empty form when %s: the address can still be typed', async (_label, arrange) => {
    arrange();
    const { user } = render(waiting(null, 'notion'));

    expect(await open(user)).toHaveValue('');

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('approved private MCP browser configuration', () => {
  it('keeps input local and submits exactly once after explicit save, preserving focus while busy', async () => {
    let finish: (value: unknown) => void = () => {};
    calls.post.mockImplementation(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const status = waiting();
    const { user } = render(status);
    await fill(user);
    expect(calls.get).not.toHaveBeenCalled();
    expect(calls.post).not.toHaveBeenCalled();
    const save = screen.getByRole('button', { name: 'Save' });
    save.focus();
    await user.keyboard('{Enter}');
    expect(save).toHaveFocus();
    await user.click(save);
    expect(calls.post).toHaveBeenCalledOnce();
    expect(calls.post.mock.calls[0][0]).toBe(`/application-commands/${command}/personal-mcp`);
    expect(calls.post.mock.calls[0][1]).toEqual({
      values: {
        name: 'New server',
        url: 'https://example.org/mcp',
        auth_type: 'none',
        timeout_seconds: 30,
        iterative_mode: false,
      },
    });
    expect(calls.post.mock.calls[0][2]).toMatchObject({ cache: 'no-store' });
    await act(async () => {
      finish(saved(status));
    });
    expect(
      await screen.findByText('Configuration saved. The connection has not been tested.')
    ).toBeInTheDocument();
    expect(calls.publish).toHaveBeenCalledWith('owner', new Set(['user_mcp']));
    expect(check).toHaveBeenCalledOnce();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Check result' })).toHaveFocus();
  });
  it('reuses the owned settings read, preserves local edits on status refresh and sends only the changed private field', async () => {
    calls.post.mockResolvedValue(saved(waiting(server)));
    const status = waiting(server);
    const view = render(status);
    const name = await open(view.user);
    expect(name).toHaveValue('Saved server');
    expect(calls.get).toHaveBeenCalledWith(
      '/mcp/servers',
      expect.objectContaining({ cache: 'no-store' })
    );
    const key = screen.getByLabelText('API Key');
    await view.user.type(key, 'private-key');
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...status }}
        checkResult={check}
        readError={new Error('temporary read outage')}
      />
    );
    expect(key).toHaveValue('private-key');
    await view.user.click(screen.getByRole('button', { name: 'Save' }));
    expect(calls.post.mock.calls[0][1]).toEqual({ values: { api_key: 'private-key' } });
    expect(screen.queryByDisplayValue('private-key')).not.toBeInTheDocument();
  });
  it('does not offer an unconfirmed, malformed or completed interaction', () => {
    const status = waiting();
    status.phase = 'pending';
    status.interaction = null;
    status.outcome = null;
    const view = render(status);
    expect(screen.queryByRole('button', { name: 'Open the private form' })).not.toBeInTheDocument();
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...waiting(), outcome: null }}
        checkResult={check}
        readError={null}
      />
    );
    expect(screen.queryByRole('button', { name: 'Open the private form' })).not.toBeInTheDocument();
    expect(calls.get).not.toHaveBeenCalled();
    expect(calls.post).not.toHaveBeenCalled();
  });
  it('refuses a missing or malformed owned target without exposing provider data', async () => {
    calls.get.mockResolvedValue({ servers: [{ ...source(), id: command }], total: 1 });
    const { user } = render(waiting(server));
    await user.click(screen.getByRole('button', { name: 'Open the private form' }));
    await waitFor(() => expect(screen.getAllByRole('alert')).not.toHaveLength(0));
    expect(screen.queryByRole('textbox', { name: 'Name' })).not.toBeInTheDocument();
    expect(screen.queryByText('private=value', { exact: false })).not.toBeInTheDocument();
    expect(calls.post).not.toHaveBeenCalled();
  });
  it('retires input, aborts transport and ignores late responses after an account change', async () => {
    let finish: (value: unknown) => void = () => {};
    calls.post.mockImplementation(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const status = waiting();
    const view = render(status);
    await fill(view.user);
    await view.user.click(screen.getByRole('button', { name: 'Save' }));
    const request = calls.post.mock.calls[0][2] as RequestConfig;
    calls.auth.mockReturnValue({ user: { id: 'other' } });
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={status}
        checkResult={check}
        readError={null}
      />
    );
    expect(request.signal?.aborted).toBe(true);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await act(async () => {
      finish(saved(status));
    });
    expect(check).not.toHaveBeenCalled();
    expect(calls.publish).not.toHaveBeenCalled();
  });
  it('never retries an uncertain submission and clears private inputs', async () => {
    calls.post.mockRejectedValue(new Error('network timeout: private-key'));
    const { user } = render();
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(
      await screen.findByText(
        'The result is not yet confirmed. Check it without submitting the action again.'
      )
    ).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Open the private form' })).not.toBeInTheDocument();
    expect(screen.queryByText('private-key', { exact: false })).not.toBeInTheDocument();
    expect(calls.post).toHaveBeenCalledOnce();
  });
  it('retires typed secrets when the original confirmation expires', async () => {
    const status = waiting(server);
    const view = render(status);
    await open(view.user);
    await view.user.type(screen.getByLabelText('API Key'), 'private-key');
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...status, expires_at: new Date(Date.now() - 1).toISOString() }}
        checkResult={check}
        readError={null}
      />
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.queryByDisplayValue('private-key')).not.toBeInTheDocument();
    expect(calls.post).not.toHaveBeenCalled();
  });
  it('aborts an expired submission and leaves observation available without another write', async () => {
    calls.post.mockImplementation(() => new Promise(() => {}));
    const status = waiting();
    const view = render(status);
    await fill(view.user);
    await view.user.click(screen.getByRole('button', { name: 'Save' }));
    const request = calls.post.mock.calls[0][2] as RequestConfig;
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...status, expires_at: new Date(Date.now() - 1).toISOString() }}
        checkResult={check}
        readError={null}
      />
    );
    await waitFor(() => expect(request.signal?.aborted).toBe(true));
    await view.user.click(screen.getByRole('button', { name: 'Check result' }));
    expect(check).toHaveBeenCalledOnce();
    expect(calls.post).toHaveBeenCalledOnce();
  });
  it('can retry only a failed initial private read, without replaying a save', async () => {
    calls.get
      .mockRejectedValueOnce(new Error('private diagnostics'))
      .mockResolvedValueOnce({ servers: [source()], total: 1 });
    const { user } = render(waiting(server));
    await user.click(screen.getByRole('button', { name: 'Open the private form' }));
    await user.click(await screen.findByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('textbox', { name: 'Name' })).toHaveValue('Saved server');
    expect(calls.get).toHaveBeenCalledTimes(2);
    expect(calls.post).not.toHaveBeenCalled();
    expect(screen.queryByText('private diagnostics')).not.toBeInTheDocument();
  });
  it('keeps a failed read said while its retry reads, asks once, then hands the keyboard on', async () => {
    const answer = Promise.withResolvers<{ servers: ReturnType<typeof source>[]; total: number }>();
    calls.get
      .mockRejectedValueOnce(new Error('private diagnostics'))
      .mockReturnValueOnce(answer.promise);
    const { user } = render(waiting(server));
    await user.click(screen.getByRole('button', { name: 'Open the private form' }));
    const retry = await screen.findByRole('button', { name: 'Retry' });
    await user.click(retry);

    // The failure stays said while the read runs: its Retry says so and refuses a second read.
    expect(screen.getByRole('button', { name: 'Retry' })).toBe(retry);
    expect(retry).toHaveFocus();
    expect(retry).toHaveAttribute('aria-busy', 'true');
    await user.click(retry);
    expect(calls.get).toHaveBeenCalledTimes(2);

    await act(async () => answer.resolve({ servers: [source()], total: 1 }));
    expect(await screen.findByRole('textbox', { name: 'Name' })).toHaveValue('Saved server');
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    expect(document.body).not.toHaveFocus();
  });
  it('refuses a committed result belonging to another command', async () => {
    calls.post.mockResolvedValue({ ...saved(waiting()), command_id: server });
    const { user } = render();
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(
      await screen.findByText(
        'The result is not yet confirmed. Check it without submitting the action again.'
      )
    ).toBeInTheDocument();
    expect(calls.publish).not.toHaveBeenCalled();
  });
});

describe('a private MCP configuration the instance no longer offers', () => {
  const OPEN = 'Open the private form';

  it('offers no form where the operator closed the personal servers, and says the action cannot complete', () => {
    // Confirmed while the servers were offered, read after the switch: the
    // form could only open on a refused read and end on a refused save.
    layout.config = serversOffered(false);

    render(waiting(server));

    expect(screen.queryByRole('button', { name: OPEN })).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(
      en.settings.application_tools.secure_failed
    );
    // The result stays checkable: the command may have completed elsewhere.
    expect(screen.getByRole('button', { name: 'Check result' })).toBeInTheDocument();
    expect(calls.get).not.toHaveBeenCalled();
    expect(calls.post).not.toHaveBeenCalled();
  });

  it('offers the form again once the servers are offered again', () => {
    layout.config = serversOffered(false);
    const view = render(waiting());
    expect(screen.queryByRole('button', { name: OPEN })).not.toBeInTheDocument();

    layout.config = serversOffered(true);
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={waiting()}
        checkResult={check}
        readError={null}
      />
    );

    expect(screen.getByRole('button', { name: OPEN })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(
      en.settings.application_tools.mcp_configuration_waiting
    );
  });

  it('closes a form the switch overtook, with what was typed in it', async () => {
    // The SAME confirmation, re-read under a configuration that closed the
    // servers: nothing else may explain the form going away.
    const status = waiting();
    const view = render(status);
    await fill(view.user);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...status }}
        checkResult={check}
        readError={null}
      />
    );
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    layout.config = serversOffered(false);
    view.rerender(
      <ApplicationPersonalMCPConfigurationCard
        status={{ ...status }}
        checkResult={check}
        readError={null}
      />
    );

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.queryByDisplayValue('New server')).not.toBeInTheDocument();
    expect(calls.post).not.toHaveBeenCalled();
  });

  it('claims nothing before the configuration has answered: no form yet, and no failure either', () => {
    layout.config = null;

    render(waiting());

    expect(screen.queryByRole('button', { name: OPEN })).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(
      en.settings.application_tools.mcp_configuration_waiting
    );
  });
});

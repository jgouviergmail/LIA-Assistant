/**
 * MCPServersSettings — the user's MCP server list: loading, empty, the rendered
 * row, the enable/disable toggle, the on-demand connection test (both the
 * success wording and the server-provided failure reason), and the confirm-gated
 * deletion with its failure path. Errors thrown by the hook must surface the
 * server's own message rather than a generic one.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';

// Nested capability controls need a stable instance configuration; this
// fixture tests the component, not useAppConfig's network/error lifecycle.
vi.mock('@/hooks/useAppConfig', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useAppConfig')>();
  const { appConfigFixture } = await import('@/__tests__/fixtures/app-config');
  const config = appConfigFixture();
  const useAppConfig: typeof original.useAppConfig = (enabled = true) => ({
    config: enabled ? config : null,
    loading: false,
    error: null,
  });
  return { ...original, useAppConfig };
});

const { useUserMCPServers } = vi.hoisted(() => ({ useUserMCPServers: vi.fn() }));
vi.mock('@/hooks/useUserMCPServers', () => ({ useUserMCPServers }));
type BehaviorQuery = ReturnType<typeof import('@/hooks/useMCPServerBehavior').useMCPServerBehavior>;

// The page reads each server's synthesis and previews changes (spec 2026-10-30);
// these tests leave it empty and every preview without a question lost.
const { useMCPServerBehavior, useMCPBehaviorPreview, useMCPToolChoice, useMCPToolState } =
  vi.hoisted(() => {
    const previews = {
      previewServer: vi.fn(async () => ({ behavior: undefined, questions_lost: [] })),
      previewStrategy: vi.fn(async () => ({ questions_lost: [] })),
    };
    return {
      useMCPServerBehavior: vi.fn((): BehaviorQuery => ({
        behavior: undefined,
        loading: false,
        error: null,
        refetch: vi.fn(),
      })),
      useMCPBehaviorPreview: vi.fn(() => previews),
      // Each hook's whole public shape: one tool, or every tool in one request.
      useMCPToolChoice: vi.fn(() => ({ setToolChoice: vi.fn(), setToolChoices: vi.fn() })),
      useMCPToolState: vi.fn(() => ({ setToolState: vi.fn(), setToolStates: vi.fn() })),
    };
  });
vi.mock('@/hooks/useMCPServerBehavior', () => ({
  useMCPServerBehavior,
  useMCPBehaviorPreview,
  useMCPToolChoice,
  useMCPToolState,
}));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import {
  mcpBehaviorFixture,
  mcpDefaultsFixture,
  mcpToolBehaviorFixture,
} from '@/__tests__/fixtures/mcp-behavior';
import { userMCPServerFixture as server } from '@/__tests__/fixtures/mcp-servers';
import { ApiError } from '@/lib/api-client';
import { MCPServersSettings } from '../MCPServersSettings';
import type { MCPToolBehavior } from '@/lib/mcp-behavior';
import type { useUserMCPServers as useUserMCPServersFn } from '@/hooks/useUserMCPServers';

type McpHook = ReturnType<typeof useUserMCPServersFn>;

function hook(over: Partial<McpHook> = {}) {
  return {
    ownerId: 'owner',
    servers: [],
    total: 0,
    defaults: mcpDefaultsFixture(),
    loading: false,
    refetch: vi.fn(),
    createServer: vi.fn(),
    updateServer: vi.fn(),
    deleteServer: vi.fn(),
    toggleServer: vi.fn(),
    testConnection: vi.fn(),
    initiateOAuth: vi.fn(),
    disconnectOAuth: vi.fn(),
    generateDescription: vi.fn(),
    creating: false,
    updating: false,
    deleting: false,
    testing: false,
    disconnecting: false,
    generatingDescription: false,
    // The managed platforms the listing tells (ADR-413): none here.
    platforms: [],
    ...over,
  };
}

function render() {
  return renderWithProviders(<MCPServersSettings lng="en" />);
}

const TOGGLE = 'settings.mcp.toggle_server';
// A state chip's name: its label and how many servers it keeps.
const ACTIVE_CHIP = /^settings\.mcp\.list\.only_active common\.count_parenthesized$/;
const INACTIVE_CHIP = /^settings\.mcp\.list\.only_inactive common\.count_parenthesized$/;
const TOOLS = 'settings.mcp.tools.action';
const TEST = 'settings.mcp.test_connection';
const DELETE = 'common.delete';

beforeEach(() => vi.clearAllMocks());

describe('MCPServersSettings — list states', () => {
  it('shows a loading spinner while servers load', () => {
    useUserMCPServers.mockReturnValue(hook({ loading: true }));
    render();
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('invites the user to add a server when the list is empty', () => {
    useUserMCPServers.mockReturnValue(hook({ loading: false, servers: [] }));
    render();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.getByText('settings.mcp.empty')).toBeInTheDocument();
  });

  it('renders a configured server with its endpoint', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], total: 1 }));
    render();
    expect(screen.getByText('Weather MCP')).toBeInTheDocument();
    expect(screen.getByText('https://mcp.example.com/sse')).toBeInTheDocument();
    expect(screen.queryByText('settings.mcp.empty')).not.toBeInTheDocument();
  });
});

describe('MCPServersSettings — enable toggle', () => {
  it('toggles a server by id', async () => {
    const toggleServer = vi.fn().mockResolvedValue(undefined);
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], toggleServer }));
    const { user } = render();
    await user.click(screen.getByRole('switch', { name: TOGGLE }));
    await waitFor(() => expect(toggleServer).toHaveBeenCalledWith('s1'));
  });

  it('surfaces the server message when the toggle is refused', async () => {
    const toggleServer = vi.fn().mockRejectedValue(new Error('server is locked'));
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], toggleServer }));
    const { user } = render();
    await user.click(screen.getByRole('switch', { name: TOGGLE }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('server is locked'));
  });
});

describe('MCPServersSettings — connection test', () => {
  it('confirms a successful test', async () => {
    const testConnection = vi.fn().mockResolvedValue({ success: true, tool_count: 4, tools: [] });
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], testConnection }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));
    await waitFor(() => expect(testConnection).toHaveBeenCalledWith('s1'));
    expect(toast.success).toHaveBeenCalledWith('settings.mcp.test_success');
  });

  it('reports the reason the server gave for a failed test', async () => {
    const testConnection = vi
      .fn()
      .mockResolvedValue({ success: false, tool_count: 0, tools: [], error: 'handshake refused' });
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], testConnection }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('handshake refused'));
  });

  it('falls back to the generic wording when the test throws', async () => {
    const testConnection = vi.fn().mockRejectedValue({ notAnError: true });
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], testConnection }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('settings.mcp.test_failed'));
  });

  it('points at the authorization when an OAuth server awaits it, not at the technical text', async () => {
    const testConnection = vi.fn().mockResolvedValue({
      success: false,
      tool_count: 0,
      tools: [],
      error: 'OAuth authorization required',
      error_code: 'oauth_authorization_required',
      domain_description: null,
    });
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ auth_type: 'oauth2', status: 'error' })], testConnection })
    );
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.mcp.test_oauth_required')
    );
    // The result the test opens says the same, never the server's technical English.
    const results = await screen.findByRole('dialog');
    expect(results).toHaveTextContent('settings.mcp.test_oauth_required');
    expect(results).not.toHaveTextContent('OAuth authorization required');
  });
});

describe('MCPServersSettings — deletion', () => {
  /** Opens the row's delete confirmation; the action shares the trigger label. */
  async function confirmDelete(user: ReturnType<typeof render>['user']) {
    await user.click(screen.getByRole('button', { name: DELETE }));
    const buttons = await screen.findAllByRole('button', { name: DELETE });
    await user.click(buttons[buttons.length - 1]);
  }

  it('deletes a server only after the confirmation is validated', async () => {
    const deleteServer = vi.fn().mockResolvedValue(undefined);
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], deleteServer }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: DELETE }));
    expect(deleteServer).not.toHaveBeenCalled();
    const buttons = await screen.findAllByRole('button', { name: DELETE });
    await user.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(deleteServer).toHaveBeenCalledWith('s1'));
    expect(toast.success).toHaveBeenCalledWith('settings.mcp.server_deleted');
  });

  it('surfaces the server message when a deletion is refused', async () => {
    const deleteServer = vi.fn().mockRejectedValue(new Error('still in use'));
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], deleteServer }));
    const { user } = render();
    await confirmDelete(user);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('still in use'));
  });

  it('keeps the confirmation opened while a deletion runs focusable, refusing, then acting on its own server', async () => {
    let release: () => void = () => {};
    const deleteServer = vi.fn(
      (id: string) =>
        new Promise<void>(resolve => {
          if (id === 's1') release = resolve;
          else resolve();
        })
    );
    const servers = [server(), server({ id: 's2', name: 'Calendar MCP' })];
    useUserMCPServers.mockReturnValue(hook({ servers, deleteServer }));
    const { user, rerender } = render();
    // By card, never by position: the list is ordered by name.
    const cardOf = (name: string) => screen.getByRole('heading', { name }).closest('li')!;
    const first = within(cardOf('Weather MCP')).getByRole('button', { name: DELETE });
    const second = within(cardOf('Calendar MCP')).getByRole('button', { name: DELETE });
    await user.click(first);
    await user.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: DELETE })
    );
    expect(deleteServer).toHaveBeenCalledWith('s1');
    // The hook says the first deletion is on its way.
    useUserMCPServers.mockReturnValue(hook({ servers, deleteServer, deleting: true }));
    rerender(<MCPServersSettings lng="en" />);

    await user.click(second);
    const dialog = await screen.findByRole('alertdialog');
    // Its spinner joins the name while it runs: the confirm is the dialog's button saying delete.
    const confirm = within(dialog).getByRole('button', { name: /common\.delete/ });
    expect(confirm).toHaveAttribute('aria-disabled', 'true');
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    expect(confirm).toHaveFocus();
    expect(deleteServer).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    // The first deletion lands: the question asked about the other server stays open.
    await act(async () => release());
    useUserMCPServers.mockReturnValue(hook({ servers, deleteServer }));
    rerender(<MCPServersSettings lng="en" />);
    expect(toast.success).toHaveBeenCalledWith('settings.mcp.server_deleted');
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: DELETE }));
    expect(deleteServer).toHaveBeenLastCalledWith('s2');
  });
});

describe('MCPServersSettings — plugin-owned server lock (ADR-225 arbitrage F)', () => {
  it('refuses deletion of a plugin server with an informative toast', async () => {
    const deleteServer = vi.fn();
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ plugin_id: 'plugin-1' })], deleteServer })
    );
    const { user } = render();

    await user.click(screen.getByRole('button', { name: DELETE }));

    expect(toast.info).toHaveBeenCalledWith('settings.plugins.component_locked');
    expect(deleteServer).not.toHaveBeenCalled();
    expect(screen.queryByText('settings.mcp.delete_confirm_title')).not.toBeInTheDocument();
  });

  it('shows the provenance badge on a plugin-owned server', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [server({ plugin_id: 'plugin-1' })] }));
    render();

    expect(screen.getByText('settings.plugins.via_plugin')).toBeInTheDocument();
  });
});

describe('MCPServersSettings — the tools of a tested server', () => {
  // After a test the dialog shows what the server will do: its tools come from the
  // synthesis, which replaced the bare list (spec 2026-10-30 § 4) and keeps what it
  // showed — the declared title, the technical name, the description.
  function toolTest(tools: Partial<MCPToolBehavior>[]) {
    const testConnection = vi
      .fn()
      .mockResolvedValue({ success: true, tool_count: tools.length, tools: [] });
    useMCPServerBehavior.mockReturnValue({
      behavior: mcpBehaviorFixture({ tools: tools.map(tool => mcpToolBehaviorFixture(tool)) }),
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    useUserMCPServers.mockReturnValue(hook({ servers: [server()], testConnection }));
  }

  it('shows the human title the server declares', async () => {
    // Raw MCP tool names are machine identifiers: a list of
    // "accounts__list_financial_accounts" tells the user nothing about what the
    // server can do. The spec publishes a display name for exactly this.
    toolTest([
      {
        tool_name: 'accounts__list_financial_accounts',
        description: 'List all linked bank accounts',
        title: 'Financial accounts',
      },
    ]);
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));

    expect(await screen.findByText('Financial accounts')).toBeInTheDocument();
  });

  it('keeps the technical name visible beside the title', async () => {
    // The identifier still matters — it is what appears in logs and rules — so
    // the title adds a name rather than hiding one.
    toolTest([
      {
        tool_name: 'accounts__list_financial_accounts',
        description: 'List all linked bank accounts',
        title: 'Financial accounts',
      },
    ]);
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));

    expect(await screen.findByText('accounts__list_financial_accounts')).toBeInTheDocument();
  });

  it('falls back to the technical name when the server declares none', async () => {
    toolTest([{ tool_name: 'search_threads', description: 'Search', title: null }]);
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));

    expect(await screen.findByText('search_threads')).toBeInTheDocument();
  });

  it('shows each tool description', async () => {
    toolTest([
      { tool_name: 'a', description: 'Alpha does things' },
      { tool_name: 'b', description: 'Beta does others' },
    ]);
    const { user } = render();
    await user.click(screen.getByRole('button', { name: TEST }));

    expect(await screen.findByText('Alpha does things')).toBeInTheDocument();
    expect(screen.getByText('Beta does others')).toBeInTheDocument();
  });
});

describe('MCPServersSettings — the server cards', () => {
  const LONG =
    'Reads the household accounts, lists the transactions of a period and answers spending questions.';

  it('lays the servers out as a list, one card per server', () => {
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server(), server({ id: 's2', name: 'Notes MCP' })], total: 2 })
    );
    render();

    const list = screen.getByRole('list');
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
    expect(within(list).getByText('Weather MCP')).toBeInTheDocument();
    expect(within(list).getByText('Notes MCP')).toBeInTheDocument();
  });

  it('shows the description the router reads, on the card itself', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [server({ domain_description: LONG })] }));
    render();

    const description = screen.getByText(LONG);
    // The whole text stays available to a pointer even while clamped.
    expect(description).toHaveAttribute('title', LONG);
  });

  it('draws no description block when the server has none', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [server({ domain_description: null })] }));
    render();
    expect(screen.queryByRole('button', { name: 'common.show_more' })).not.toBeInTheDocument();
  });

  it('says when LIA last used a server, and nothing when it has not (2026-12-18)', () => {
    useUserMCPServers.mockReturnValue(
      hook({
        servers: [
          server({ id: 'used', name: 'Used MCP', last_used_at: '2026-12-17T21:30:00Z' }),
          server({ id: 'idle', name: 'Idle MCP', last_used_at: null }),
        ],
        total: 2,
      })
    );
    render();

    const card = (name: string) =>
      within(screen.getByRole('list'))
        .getAllByRole('listitem')
        .find(item => item.textContent?.includes(name));
    expect(card('Used MCP')).toHaveTextContent('settings.mcp.last_used');
    expect(card('Idle MCP')).not.toHaveTextContent('settings.mcp.last_used');
  });

  it('names every row action, none of them revealed by hover', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [server()] }));
    render();

    const card = screen.getByRole('listitem');
    expect(
      within(card).getByRole('button', { name: 'settings.mcp.behavior.action' })
    ).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: TEST })).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: 'common.edit' })).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: DELETE })).toBeInTheDocument();
    // The phone menu names the row it belongs to.
    expect(within(card).getByRole('button', { name: 'common.actions_for' })).toBeInTheDocument();
  });

  it('keeps the OAuth connect action on the card of a server that asks for it', async () => {
    const initiateOAuth = vi.fn().mockResolvedValue(undefined);
    useUserMCPServers.mockReturnValue(
      hook({
        servers: [server({ auth_type: 'oauth2', status: 'auth_required' })],
        initiateOAuth,
      })
    );
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'settings.mcp.connect_oauth' }));

    expect(initiateOAuth).toHaveBeenCalledWith('s1');
  });

  it('offers the authorization to an OAuth server left in error, its one way back', async () => {
    // 2026-11-13: a server switched to OAuth by an edit went to `error` on its first
    // test, and with no connect action its owner could only delete it.
    const initiateOAuth = vi.fn().mockResolvedValue(undefined);
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ auth_type: 'oauth2', status: 'error' })], initiateOAuth })
    );
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'settings.mcp.connect_oauth' }));

    expect(initiateOAuth).toHaveBeenCalledWith('s1');
    expect(screen.queryByRole('button', { name: 'settings.mcp.disconnect_oauth' })).toBeNull();
  });

  it('offers no authorization to a server that does not use OAuth, even in error', () => {
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ auth_type: 'api_key', status: 'error' })] })
    );
    render();
    expect(screen.queryByRole('button', { name: 'settings.mcp.connect_oauth' })).toBeNull();
  });

  it('states a refused authorization by its reason, in the words of the page', async () => {
    // 2026-11-18: the toast printed whatever the catch received — in production the
    // browser's own « Failed to fetch », where the API had named a reason.
    const initiateOAuth = vi
      .fn()
      .mockRejectedValue(
        new ApiError('Request failed', 424, { detail: { code: 'mcp_oauth_metadata_unavailable' } })
      );
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ auth_type: 'oauth2', status: 'auth_required' })], initiateOAuth })
    );
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'settings.mcp.connect_oauth' }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.mcp.oauth_failures.metadata_unavailable')
    );
  });

  it('never shows the browser’s own text when the authorization request fails', async () => {
    const initiateOAuth = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));
    useUserMCPServers.mockReturnValue(
      hook({ servers: [server({ auth_type: 'oauth2', status: 'auth_required' })], initiateOAuth })
    );
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'settings.mcp.connect_oauth' }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('settings.mcp.oauth_error'));
    expect(toast.error).not.toHaveBeenCalledWith('Failed to fetch');
  });

  it('says which other host a server’s authorization goes through', () => {
    // Owner request 2026-11-18: an authorization server that answers on another host is
    // followed, and the card names that host.
    useUserMCPServers.mockReturnValue(
      hook({
        servers: [
          server({
            id: 'redirected',
            name: 'Redirected',
            auth_type: 'oauth2',
            oauth_redirections: [
              { asked_host: 'vendor.example', contacted_host: 'www.vendor.example' },
            ],
          }),
          server({ id: 'direct', name: 'Direct', auth_type: 'oauth2' }),
        ],
      })
    );
    render();

    const note = screen.getByRole('note');
    expect(note).toHaveTextContent('settings.mcp.oauth_redirection');
    expect(note.closest('li')).toHaveTextContent('Redirected');
    // One note for the one server that was redirected: the other card says nothing.
    expect(screen.getAllByRole('note')).toHaveLength(1);
  });

  describe('a description longer than its clamp', () => {
    /** Reports the observed box once, as a real observer does on `observe()`. */
    class FakeResizeObserver implements ResizeObserver {
      constructor(private readonly callback: ResizeObserverCallback) {}
      observe(): void {
        this.callback([], this);
      }
      unobserve(): void {}
      disconnect(): void {}
    }

    beforeEach(() => {
      // jsdom lays nothing out: the clamp "hides" text when the box is shorter
      // than its content, which is exactly what these two numbers state.
      vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(120);
      vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(60);
      vi.stubGlobal('ResizeObserver', FakeResizeObserver);
    });

    afterEach(() => {
      vi.restoreAllMocks();
      vi.unstubAllGlobals();
    });

    it('offers to show the whole text, and to fold it back', async () => {
      useUserMCPServers.mockReturnValue(hook({ servers: [server({ domain_description: LONG })] }));
      const { user } = render();

      const more = await screen.findByRole('button', { name: 'common.show_more' });
      expect(more).toHaveAttribute('aria-expanded', 'false');
      await user.click(more);

      const less = screen.getByRole('button', { name: 'common.show_less' });
      expect(less).toHaveAttribute('aria-expanded', 'true');
    });
  });
});

describe('MCPServersSettings — narrowing the list', () => {
  const ON = server({ id: 'on', name: 'Notes', is_enabled: true });
  const OFF = server({ id: 'off', name: 'Bank', is_enabled: false, status: 'inactive' });

  function names() {
    return screen.getAllByRole('heading', { level: 4 }).map(heading => heading.textContent);
  }

  it('keeps the servers switched on, or the ones switched off', async () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [ON, OFF], total: 2 }));
    const { user } = render();

    await user.click(screen.getByRole('button', { name: ACTIVE_CHIP }));
    expect(names()).toEqual(['Notes']);

    await user.click(screen.getByRole('button', { name: INACTIVE_CHIP }));
    expect(names()).toEqual(['Bank']);
    expect(screen.getByRole('button', { name: ACTIVE_CHIP })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
  });

  it('says when nothing matches, and its action brings every server back', async () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [ON, OFF], total: 2 }));
    const { user } = render();

    await user.type(screen.getByRole('searchbox'), 'zzz');
    expect(await screen.findByText('settings.mcp.list.no_matches')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'settings.mcp.list.clear' }));
    expect(names()).toEqual(['Bank', 'Notes']);
  });
});

describe('MCPServersSettings — the page as the owner asked it (2026-12-09)', () => {
  const ON = server({ id: 'on', name: 'Notes', is_enabled: true, status: 'active' });
  const OFF = server({ id: 'off', name: 'Bank', is_enabled: false, status: 'inactive' });

  it('counts no servers on a line of its own', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [ON, OFF], total: 2 }));
    render();

    expect(screen.queryByText('settings.mcp.server_count')).toBeNull();
  });

  it('says on each state filter how many servers it keeps, for the words searched', async () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [ON, OFF], total: 2 }));
    const { user } = render();

    const active = screen.getByRole('button', { name: ACTIVE_CHIP });
    expect(within(active).getByText('common.count_parenthesized')).toBeInTheDocument();
    await user.type(screen.getByRole('searchbox'), 'Notes');

    await waitFor(() =>
      expect(screen.getByRole('button', { name: INACTIVE_CHIP })).toHaveAttribute('data-count', '0')
    );
    expect(screen.getByRole('button', { name: ACTIVE_CHIP })).toHaveAttribute('data-count', '1');
  });

  it('shows no state badge the switch already says, and keeps the one that asks for a fix', () => {
    const failing = server({ id: 'err', name: 'Broken', is_enabled: true, status: 'error' });
    useUserMCPServers.mockReturnValue(hook({ servers: [ON, OFF, failing], total: 3 }));
    render();

    expect(screen.queryByText('settings.mcp.status_active')).toBeNull();
    expect(screen.queryByText('settings.mcp.status_disabled')).toBeNull();
    expect(screen.getByText('settings.mcp.status_error')).toBeInTheDocument();
  });

  it('orders the card acts as the owner reads them', () => {
    useUserMCPServers.mockReturnValue(hook({ servers: [ON], total: 1 }));
    render();

    const card = screen.getByRole('listitem');
    const named = (name: string) => within(card).getByRole('button', { name });
    const order = [TEST, TOOLS, 'common.edit', 'settings.mcp.behavior.action', DELETE].map(named);
    for (const [earlier, later] of order.slice(0, -1).map((button, i) => [button, order[i + 1]])) {
      expect(
        earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING
      ).toBeTruthy();
    }
  });

  it('offers every server its tools, each switch saying what it does', async () => {
    const setToolState = vi.fn().mockResolvedValue(undefined);
    useMCPToolState.mockReturnValue({ setToolState, setToolStates: vi.fn() });
    useMCPServerBehavior.mockReturnValue({
      behavior: mcpBehaviorFixture({
        tools: [
          mcpToolBehaviorFixture({ tool_name: 'delete_note', title: 'Delete a note' }),
          mcpToolBehaviorFixture({ tool_name: 'read_note', enabled: false }),
        ],
      }),
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    useUserMCPServers.mockReturnValue(hook({ servers: [ON], total: 1 }));
    const { user } = render();

    await user.click(within(screen.getByRole('listitem')).getByRole('button', { name: TOOLS }));

    const dialog = await screen.findByRole('dialog', { name: 'settings.mcp.tools.title' });
    expect(within(dialog).getByText('settings.mcp.tools.description')).toBeInTheDocument();
    expect(within(dialog).getAllByText('settings.mcp.tools.use')).toHaveLength(2);
    expect(within(dialog).getByText('settings.mcp.behavior.tool_state.off')).toBeInTheDocument();
    const switches = within(dialog).getAllByRole('switch');
    expect(switches.map(control => control.getAttribute('aria-checked'))).toEqual([
      'true',
      'false',
    ]);

    await user.click(switches[0]);

    expect(setToolState).toHaveBeenCalledWith('on', 'delete_note', false);
    // A server that is not a platform's offers no platform picker.
    expect(
      within(dialog).queryByRole('button', { name: 'settings.mcp.tools.composio' })
    ).toBeNull();
  });

  it('switches every tool on or off in ONE request (owner request 2026-12-18)', async () => {
    const setToolStates = vi.fn().mockResolvedValue(undefined);
    useMCPToolState.mockReturnValue({ setToolState: vi.fn(), setToolStates });
    useMCPServerBehavior.mockReturnValue({
      behavior: mcpBehaviorFixture({
        tools: [
          mcpToolBehaviorFixture({ tool_name: 'delete_note' }),
          mcpToolBehaviorFixture({ tool_name: 'read_note', enabled: false }),
        ],
      }),
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    useUserMCPServers.mockReturnValue(hook({ servers: [ON], total: 1 }));
    const { user } = render();

    await user.click(within(screen.getByRole('listitem')).getByRole('button', { name: TOOLS }));
    const dialog = await screen.findByRole('dialog', { name: 'settings.mcp.tools.title' });

    await user.click(
      within(dialog).getByRole('button', { name: 'settings.mcp.behavior.bulk.use_all' })
    );
    await user.click(
      within(dialog).getByRole('button', { name: 'settings.mcp.behavior.bulk.use_none' })
    );

    expect(setToolStates.mock.calls).toEqual([
      ['on', { delete_note: true, read_note: true }],
      ['on', { delete_note: false, read_note: false }],
    ]);
  });
});

/**
 * MCPServersSettings — Composio (ADR-413): « + MCP Composio » stands first, left of
 * « + Known MCPs », only while the person's Composio platform is usable; a Composio
 * server is badged, never shared, and leaves through « MCP Composio » (which tells
 * Composio too), never through LIA's delete.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';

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
const known = vi.hoisted(() => ({ read: vi.fn() }));
vi.mock('@/hooks/useKnownMCPServers', () => ({ useKnownMCPServers: known.read }));
type BehaviorQuery = ReturnType<typeof import('@/hooks/useMCPServerBehavior').useMCPServerBehavior>;
const { useMCPServerBehavior, useMCPBehaviorPreview, useMCPToolChoice, useMCPToolState } =
  vi.hoisted(() => ({
    useMCPServerBehavior: vi.fn((): BehaviorQuery => ({
      behavior: undefined,
      loading: false,
      error: null,
      refetch: vi.fn(),
    })),
    useMCPBehaviorPreview: vi.fn(() => ({
      previewServer: vi.fn(async () => ({ behavior: undefined, questions_lost: [] })),
      previewStrategy: vi.fn(async () => ({ questions_lost: [] })),
    })),
    useMCPToolChoice: vi.fn(() => ({ setToolChoice: vi.fn() })),
    useMCPToolState: vi.fn(() => ({ setToolState: vi.fn() })),
  }));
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
const composio = vi.hoisted(() => ({ catalogue: vi.fn() }));
vi.mock('@/hooks/useComposio', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useComposio')>();
  return { ...original, useComposioCatalogue: composio.catalogue };
});

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { mcpDefaultsFixture } from '@/__tests__/fixtures/mcp-behavior';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { userMCPServerFixture } from '@/__tests__/fixtures/mcp-servers';
import type { useUserMCPServers as useUserMCPServersFn } from '@/hooks/useUserMCPServers';
import type { MCPPlatform } from '@/hooks/useUserMCPServers';
import { MCPServersSettings } from '../MCPServersSettings';

type McpHook = ReturnType<typeof useUserMCPServersFn>;

const COMPOSIO_ON: MCPPlatform[] = [{ platform: 'composio', label: 'Composio', available: true }];
const COMPOSIO_OFF: MCPPlatform[] = [{ platform: 'composio', label: 'Composio', available: false }];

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
    lookUpIcon: vi.fn(),
    creating: false,
    updating: false,
    deleting: false,
    testing: false,
    disconnecting: false,
    generatingDescription: false,
    platforms: COMPOSIO_ON,
    ...over,
  };
}

/** The layout's configuration: the personal servers mounted, Composio's switch as given. */
function seed(composioOn = true) {
  return appConfigFixture({
    features: { mcp_user_enabled: true, composio_enabled: true },
    capabilities: { composio: { enabled: composioOn, family: 'reach' } },
  });
}

function render(over: Partial<McpHook> = {}, config = seed()) {
  useUserMCPServers.mockReturnValue(hook(over));
  return renderWithProviders(
    <AppConfigSeedContext.Provider value={config}>
      <MCPServersSettings lng="en" />
    </AppConfigSeedContext.Provider>
  );
}

const COMPOSIO_BUTTON = 'settings.mcp.composio.button';
// By card, never by position: a card is the list item holding its title.
const cardOf = (name: string): HTMLElement => {
  const card = screen.getByRole('heading', { name }).closest('li');
  if (!card) throw new Error(`no card for ${name}`);
  return card;
};
const composioServer = userMCPServerFixture({
  id: 'c1',
  name: 'Gmail',
  url: 'https://backend.composio.dev/tool_router/trs_1/mcp',
  auth_type: 'managed',
  managed_by: 'composio',
  managed_item: 'gmail',
  platform_available: true,
  platform_logo: 'https://logos.composio.dev/api/gmail',
});

beforeEach(() => {
  vi.clearAllMocks();
  known.read.mockReturnValue({ servers: [], loading: true, oauthRedirectUri: null });
  composio.catalogue.mockReturnValue({
    data: undefined,
    loading: true,
    refreshing: false,
    error: null,
    refetch: vi.fn(),
  });
});

describe('Composio in the MCP settings', () => {
  it('offers « MCP Composio » first, left of « Known MCPs », while the platform is usable', () => {
    render();

    const buttons = screen.getAllByRole('button').map(button => button.textContent);
    const composio = buttons.indexOf(COMPOSIO_BUTTON);
    expect(composio).toBeGreaterThanOrEqual(0);
    expect(composio).toBeLessThan(buttons.indexOf('settings.mcp.known.button'));
  });

  it.each([
    ["the person's connector is off", COMPOSIO_OFF],
    ['the listing names no platform', []],
  ])('offers nothing of Composio when %s', (_case, platforms) => {
    render({ platforms });

    expect(screen.queryByRole('button', { name: COMPOSIO_BUTTON })).toBeNull();
  });

  it('offers nothing of Composio once the operator switched it off', () => {
    render({}, seed(false));

    expect(screen.queryByRole('button', { name: COMPOSIO_BUTTON })).toBeNull();
  });

  it("opens the person's Composio catalogue", async () => {
    const { user } = render();

    await user.click(screen.getByRole('button', { name: COMPOSIO_BUTTON }));

    expect(
      await screen.findByRole('dialog', { name: 'settings.mcp.composio.title' })
    ).toBeInTheDocument();
    expect(composio.catalogue).toHaveBeenCalled();
  });

  it("badges a Composio server and draws its toolkit's logo", () => {
    render({ servers: [composioServer], total: 1 });

    const card = cardOf('Gmail');
    expect(within(card).getByText('settings.mcp.composio.badge')).toBeInTheDocument();
    expect(card.querySelector('img')?.getAttribute('src')).toBe(
      'https://logos.composio.dev/api/gmail'
    );
    expect(card.querySelector('img')?.getAttribute('referrerpolicy')).toBe('no-referrer');
  });

  it('shows no session address and names its access, never a raw value', () => {
    render({ servers: [composioServer], total: 1 });

    const card = cardOf('Gmail');
    expect(within(card).queryByText(/tool_router/)).toBeNull();
    expect(within(card).getByText(/settings\.mcp\.auth_managed/)).toBeInTheDocument();
    expect(within(card).queryByText(/: managed/)).toBeNull();
  });

  it('shows the Composio badge where the state stood, the switch saying the state', () => {
    render({ servers: [composioServer], total: 1 });

    const card = cardOf('Gmail');
    expect(within(card).getByText('settings.mcp.composio.badge')).toBeInTheDocument();
    expect(within(card).queryByText('settings.mcp.status_active')).toBeNull();
  });

  it("opens a Composio server's own picker from its tools", async () => {
    const { user } = render({ servers: [composioServer], total: 1 });

    await user.click(
      within(cardOf('Gmail')).getByRole('button', { name: 'settings.mcp.tools.action' })
    );
    const tools = await screen.findByRole('dialog', { name: 'settings.mcp.tools.title' });
    await user.click(within(tools).getByRole('button', { name: 'settings.mcp.tools.composio' }));

    expect(
      await screen.findByRole('dialog', { name: 'settings.mcp.composio.tools_title' })
    ).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'settings.mcp.tools.title' })).toBeNull();
  });

  it('offers no Composio picker once the operator switched Composio off', async () => {
    const { user } = render({ servers: [composioServer], total: 1 }, seed(false));

    await user.click(
      within(cardOf('Gmail')).getByRole('button', { name: 'settings.mcp.tools.action' })
    );
    const tools = await screen.findByRole('dialog', { name: 'settings.mcp.tools.title' });

    expect(within(tools).queryByRole('button', { name: 'settings.mcp.tools.composio' })).toBeNull();
  });

  it("never deletes a Composio server from LIA's list: it says where it leaves", async () => {
    const deleteServer = vi.fn();
    const { user } = render({ servers: [composioServer], total: 1, deleteServer });

    const card = cardOf('Gmail');
    await user.click(within(card).getByRole('button', { name: 'common.delete' }));

    expect(toast.info).toHaveBeenCalledWith('settings.mcp.composio.managed_locked');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(deleteServer).not.toHaveBeenCalled();
  });
});

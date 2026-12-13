import { mcpDefaultsFixture } from '@/__tests__/fixtures/mcp-behavior';
import { userMCPServerFixture as server } from '@/__tests__/fixtures/mcp-servers';
/**
 * useUserMCPServers — the CRUD layer for the user's own MCP servers, mocked out
 * by the settings-panel tests and therefore only pinned here.
 *
 * Beyond the usual optimistic updaters, two operations are not plain writes and
 * carry their own rule: an **answered** connection test refetches (the server
 * stored a status, and on success a new tool list, so the local copy is stale),
 * and an OAuth initiation hands the browser over — but only when the server
 * actually returned a URL.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { renderHook, act } from '@/__tests__/test-utils';
import {
  mutateSpy,
  mutationResult,
  queryResult,
  setDataSpy,
  takeUpdater,
} from '@/__tests__/api-mocks';

const { useApplicationAccountQuery } = vi.hoisted(() => ({ useApplicationAccountQuery: vi.fn() }));
vi.mock('@/hooks/useApplicationAccountQuery', () => ({ useApplicationAccountQuery }));
const { useApiMutation } = vi.hoisted(() => ({ useApiMutation: vi.fn() }));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation }));

import { useUserMCPServers } from '../useUserMCPServers';
import type { UserMCPServerListResponse } from '@/hooks/useUserMCPServers';

const ENDPOINT = '/mcp/servers';

/** The nine mutations, in the order the hook declares them. */
const mutate = {
  create: mutateSpy(),
  update: mutateSpy(),
  remove: mutateSpy(),
  toggle: mutateSpy(),
  test: mutateSpy(),
  oauth: mutateSpy(),
  oauthDisconnect: mutateSpy(),
  describe: mutateSpy(),
  icon: mutateSpy(),
};
const ORDER = [
  mutate.create,
  mutate.update,
  mutate.remove,
  mutate.toggle,
  mutate.test,
  mutate.oauth,
  mutate.oauthDisconnect,
  mutate.describe,
  mutate.icon,
];

const setData = setDataSpy<UserMCPServerListResponse>();
const refetch = vi.fn();

function cache(over: Partial<UserMCPServerListResponse> = {}): UserMCPServerListResponse {
  return { servers: [server()], total: 1, defaults: mcpDefaultsFixture(), ...over };
}

function setupWith(data: UserMCPServerListResponse | undefined) {
  useApplicationAccountQuery.mockReturnValue({
    ...queryResult<UserMCPServerListResponse>({ data, setData, refetch }),
    ownerId: 'owner',
    isCurrent: () => true,
  });
  return renderHook(() => useUserMCPServers());
}

const setup = (data: UserMCPServerListResponse = cache()) => setupWith(data);

function applyUpdater(previous: UserMCPServerListResponse | undefined) {
  return takeUpdater<UserMCPServerListResponse>(setData)(previous);
}

let originalLocation: Location;

beforeEach(() => {
  vi.clearAllMocks();
  let cursor = 0;
  useApiMutation.mockImplementation(() =>
    mutationResult({ mutate: ORDER[cursor++ % ORDER.length] })
  );
  Object.values(mutate).forEach(m => m.mockResolvedValue(undefined));
  originalLocation = window.location;
  Object.defineProperty(window, 'location', {
    value: { href: '' },
    writable: true,
    configurable: true,
  });
});

afterEach(() => {
  Object.defineProperty(window, 'location', { value: originalLocation, configurable: true });
});

describe('useUserMCPServers — reading', () => {
  it('reads the collection and exposes it', () => {
    const { result } = setup();

    expect(useApplicationAccountQuery).toHaveBeenCalledWith(ENDPOINT, 'UserMCPServers', true);
    expect(result.current.servers).toHaveLength(1);
    expect(result.current.total).toBe(1);
  });

  it('degrades to an empty list on a missing payload', () => {
    const { result } = setupWith(undefined);

    expect(result.current.servers).toEqual([]);
    expect(result.current.total).toBe(0);
  });
});

describe('useUserMCPServers — writing', () => {
  const draft = { name: 'New', url: 'https://x/sse', auth_type: 'none' as const };

  it('appends a created server and counts it, keeping the defaults the page reads', async () => {
    const created = server({ id: 's2', name: 'New' });
    mutate.create.mockResolvedValue(created);
    const { result } = setup();

    await act(async () => {
      await result.current.createServer(draft);
    });

    expect(mutate.create).toHaveBeenCalledWith(ENDPOINT, draft);
    expect(applyUpdater(cache())).toEqual({
      servers: [server(), created],
      total: 2,
      defaults: mcpDefaultsFixture(),
    });
  });

  it('replaces only the updated server', async () => {
    const updated = server({ name: 'Renamed' });
    mutate.update.mockResolvedValue(updated);
    const { result } = setup();

    await act(async () => {
      await result.current.updateServer('s1', { name: 'Renamed' });
    });

    expect(mutate.update).toHaveBeenCalledWith(`${ENDPOINT}/s1`, { name: 'Renamed' });
    const next = applyUpdater(cache({ servers: [server(), server({ id: 's2' })], total: 2 }));
    expect(next?.servers).toEqual([updated, server({ id: 's2' })]);
  });

  it('removes a deleted server and decrements the count, keeping the defaults', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteServer('s1');
    });

    expect(mutate.remove).toHaveBeenCalledWith(`${ENDPOINT}/s1`);
    expect(applyUpdater(cache({ servers: [server(), server({ id: 's2' })], total: 2 }))).toEqual({
      servers: [server({ id: 's2' })],
      total: 1,
      defaults: mcpDefaultsFixture(),
    });
  });

  it('swaps the server in after a toggle', async () => {
    const toggled = server({ is_enabled: false });
    mutate.toggle.mockResolvedValue(toggled);
    const { result } = setup();

    await act(async () => {
      await result.current.toggleServer('s1');
    });

    expect(mutate.toggle).toHaveBeenCalledWith(`${ENDPOINT}/s1/toggle`);
    expect(applyUpdater(cache())?.servers).toEqual([toggled]);
  });

  it.each([
    ['create', (h: ReturnType<typeof useUserMCPServers>) => h.createServer(draft)],
    ['update', (h: ReturnType<typeof useUserMCPServers>) => h.updateServer('s1', { name: 'x' })],
    ['toggle', (h: ReturnType<typeof useUserMCPServers>) => h.toggleServer('s1')],
  ])('writes nothing when %s is refused', async (_label, run) => {
    const { result } = setup();

    await act(async () => {
      await run(result.current);
    });

    expect(setData).not.toHaveBeenCalled();
  });
});

describe('useUserMCPServers — connection test', () => {
  it('refreshes the list when the handshake succeeds', async () => {
    mutate.test.mockResolvedValue({ success: true, tool_count: 4, tools: [] });
    const { result } = setup();

    await act(async () => {
      await result.current.testConnection('s1');
    });

    expect(mutate.test).toHaveBeenCalledWith(`${ENDPOINT}/s1/test`);
    // The server just refreshed its tool cache: the local copy is stale.
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('refreshes the list when the handshake fails too: the server stored its new status', async () => {
    // A failed test leaves the server `error` or `auth_required`; the card must show it,
    // or an OAuth server awaiting its authorization never offers « Connect via OAuth ».
    mutate.test.mockResolvedValue({
      success: false,
      tool_count: 0,
      tools: [],
      error: 'OAuth authorization required',
      error_code: 'oauth_authorization_required',
    });
    const { result } = setup();

    await act(async () => {
      await result.current.testConnection('s1');
    });

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('leaves the list alone when the test got no answer', async () => {
    mutate.test.mockResolvedValue(undefined);
    const { result } = setup();

    await act(async () => {
      await result.current.testConnection('s1');
    });

    expect(refetch).not.toHaveBeenCalled();
  });
});

describe('useUserMCPServers — OAuth', () => {
  it('hands the browser over to the authorization server', async () => {
    mutate.oauth.mockResolvedValue({ authorization_url: 'https://auth.example/oauth' });
    const { result } = setup();

    await act(async () => {
      await result.current.initiateOAuth('s1');
    });

    expect(mutate.oauth).toHaveBeenCalledWith(`${ENDPOINT}/s1/oauth/authorize`);
    expect(window.location.href).toBe('https://auth.example/oauth');
  });

  it('stays put when no authorization URL comes back', async () => {
    mutate.oauth.mockResolvedValue({ authorization_url: '' });
    const { result } = setup();

    await act(async () => {
      await result.current.initiateOAuth('s1');
    });

    expect(window.location.href).toBe('');
  });

  it('swaps the disconnected server back in', async () => {
    const disconnected = server({ has_oauth_credentials: false });
    mutate.oauthDisconnect.mockResolvedValue(disconnected);
    const { result } = setup();

    await act(async () => {
      await result.current.disconnectOAuth('s1');
    });

    expect(mutate.oauthDisconnect).toHaveBeenCalledWith(`${ENDPOINT}/s1/oauth/disconnect`);
    expect(applyUpdater(cache())?.servers).toEqual([disconnected]);
  });
});

describe('useUserMCPServers — generated description', () => {
  it('writes the generated description onto the server, keeping the rest', async () => {
    mutate.describe.mockResolvedValue({ domain_description: 'Weather and forecasts' });
    const { result } = setup();

    await act(async () => {
      await result.current.generateDescription('s1');
    });

    expect(mutate.describe).toHaveBeenCalledWith(`${ENDPOINT}/s1/generate-description`);
    const next = applyUpdater(cache());
    expect(next?.servers[0]).toEqual(server({ domain_description: 'Weather and forecasts' }));
  });

  it('leaves the server untouched when nothing was generated', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.generateDescription('s1');
    });

    expect(setData).not.toHaveBeenCalled();
  });
});

describe('useUserMCPServers — product icon', () => {
  const ICON = 'data:image/webp;base64,UklGRg==';

  it('asks the lookup and draws what it found at once, no longer due', async () => {
    mutate.icon.mockResolvedValue({ icon: ICON });
    const { result } = setup(cache({ servers: [server({ icon_due: true })] }));

    await act(async () => {
      await result.current.lookUpIcon('s1');
    });

    expect(mutate.icon).toHaveBeenCalledWith(`${ENDPOINT}/s1/icon`);
    const next = applyUpdater(cache({ servers: [server({ icon_due: true })] }));
    expect(next?.servers[0]).toEqual(server({ icon: ICON, icon_due: false }));
  });

  it('keeps the default icon when nothing was found, and is no longer due', async () => {
    mutate.icon.mockResolvedValue({ icon: null });
    const { result } = setup(cache({ servers: [server({ icon_due: true })] }));

    await act(async () => {
      await result.current.lookUpIcon('s1');
    });

    const next = applyUpdater(cache({ servers: [server({ icon_due: true })] }));
    expect(next?.servers[0]).toEqual(server({ icon_due: false }));
  });
});

describe('useUserMCPServers — updaters on an empty cache', () => {
  it.each([
    [
      'create',
      (h: ReturnType<typeof useUserMCPServers>) =>
        h.createServer({ name: 'n', url: 'u', auth_type: 'none' as const }),
    ],
    ['update', (h: ReturnType<typeof useUserMCPServers>) => h.updateServer('s1', { name: 'n' })],
    ['delete', (h: ReturnType<typeof useUserMCPServers>) => h.deleteServer('s1')],
    ['toggle', (h: ReturnType<typeof useUserMCPServers>) => h.toggleServer('s1')],
    ['disconnect', (h: ReturnType<typeof useUserMCPServers>) => h.disconnectOAuth('s1')],
    ['describe', (h: ReturnType<typeof useUserMCPServers>) => h.generateDescription('s1')],
    ['icon', (h: ReturnType<typeof useUserMCPServers>) => h.lookUpIcon('s1')],
  ])('%s leaves an empty cache untouched', async (_label, run) => {
    Object.values(mutate).forEach(m =>
      m.mockResolvedValue({ ...server(), domain_description: 'd' })
    );
    const { result } = setup();

    await act(async () => {
      await run(result.current);
    });

    expect(applyUpdater(undefined)).toBeUndefined();
  });
});

/**
 * The Operations screen's readings and acts (ADR-408), at the hook's edge.
 *
 * What is held here: which request each reading makes; that a deployment with
 * operations switched off is told apart from a failed read; that an act on a
 * host is waited for as long as the API says it may take; and that an act
 * answers with a result the screen can word — never by throwing at it.
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { errorQuery, mutateSpy, queryResult } from '@/__tests__/api-mocks';
import { ApiError } from '@/lib/api-client';
import type { OperationsOverview } from '@/lib/operations';

const { useApiQuery, useApiMutation } = vi.hoisted(() => ({
  useApiQuery: vi.fn(),
  useApiMutation: vi.fn(),
}));
vi.mock('@/hooks/useApiQuery', () => ({ useApiQuery }));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation }));

import {
  useOperationsActs,
  useOperationsHost,
  useOperationsOverview,
  useOperationsRun,
  useOperationsRuns,
} from '@/hooks/useAdminOperations';

const OVERVIEW: OperationsOverview = {
  servers: [{ name: 'prod', description: 'The production host.', transport: 'ssh' }],
  declaration_defect: null,
  defect_fields: [],
  credential: {
    configured: true,
    kind: 'oauth_token',
    source: 'database',
    usable: true,
    updated_at: '2026-12-08T06:30:00Z',
  },
  credential_rule: { min_chars: 16, max_chars: 4096, pattern: '[A-Za-z0-9._~+/=-]+' },
  waiting: { open: 0, oldest_open_seconds: 0, untold: 0 },
  host_act_wait_seconds: 80,
};

/** The mutation spies, by HTTP method. */
function mutations() {
  const spies = { POST: mutateSpy(), PUT: mutateSpy(), DELETE: mutateSpy() };
  useApiMutation.mockImplementation(({ method }: { method: keyof typeof spies }) => ({
    mutate: spies[method],
    loading: false,
    error: null,
    reset: vi.fn(),
    data: null,
  }));
  return spies;
}

beforeEach(() => {
  useApiQuery.mockReset();
  useApiMutation.mockReset();
  useApiQuery.mockReturnValue(queryResult());
});

describe('useOperationsOverview', () => {
  it('reads what is declared and set', () => {
    useApiQuery.mockReturnValue(queryResult({ data: OVERVIEW }));

    const { result } = renderHook(() => useOperationsOverview());

    expect(useApiQuery.mock.calls[0][0]).toBe('/admin/devops');
    expect(result.current.overview).toEqual(OVERVIEW);
    expect(result.current.off).toBe(false);
    expect(result.current.failed).toBe(false);
  });

  it('tells a deployment with operations switched off from a failed read', () => {
    useApiQuery.mockReturnValue(
      queryResult<OperationsOverview>({ error: new ApiError('Not Found', 404) })
    );
    const off = renderHook(() => useOperationsOverview()).result.current;
    expect([off.off, off.failed]).toEqual([true, false]);

    useApiQuery.mockReturnValue(errorQuery<OperationsOverview>('boom'));
    const failed = renderHook(() => useOperationsOverview()).result.current;
    expect([failed.off, failed.failed]).toEqual([false, true]);
  });

  it('keeps what is on screen when a re-read fails', () => {
    useApiQuery.mockReturnValue(
      queryResult<OperationsOverview>({ data: OVERVIEW, error: new Error('boom') })
    );

    const { result } = renderHook(() => useOperationsOverview());

    expect(result.current.overview).toEqual(OVERVIEW);
    expect(result.current.failed).toBe(true);
  });
});

describe('the other readings', () => {
  it('reads one host by its name', () => {
    renderHook(() => useOperationsHost('prod'));

    expect(useApiQuery.mock.calls[0][0]).toBe('/admin/devops/servers/prod');
  });

  it('reads a page of the journal with its filter', () => {
    renderHook(() => useOperationsRuns({ page: 3, pageSize: 20, openOnly: true, revision: 0 }));

    const [endpoint, options] = useApiQuery.mock.calls[0];
    expect(endpoint).toBe('/admin/devops/runs');
    expect(options.params).toEqual({ page: 3, page_size: 20, open_only: true });
  });

  it('reads the same page again in place when an act may have added a run', () => {
    renderHook(() => useOperationsRuns({ page: 1, pageSize: 20, openOnly: false, revision: 4 }));

    // A revision re-reads the SAME request: what is on screen stays meanwhile.
    expect(useApiQuery.mock.calls[0][1].refreshOn).toEqual([4]);
    expect(useApiQuery.mock.calls[0][1].deps).toBeUndefined();
  });

  it('reads one run only once it is opened', () => {
    renderHook(() => useOperationsRun(null));
    expect(useApiQuery.mock.calls[0][1].enabled).toBe(false);

    useApiQuery.mockClear();
    renderHook(() => useOperationsRun('6f0f3c1e'));
    const [endpoint, options] = useApiQuery.mock.calls[0];
    expect(endpoint).toBe('/admin/devops/runs/6f0f3c1e');
    expect(options.enabled).toBe(true);
  });
});

describe('useOperationsActs', () => {
  it('sets the credential, and says a refusal apart from a failure', async () => {
    const { PUT } = mutations();
    const { result } = renderHook(() => useOperationsActs());

    PUT.mockResolvedValueOnce({ configured: true });
    await expect(result.current.setCredential('api_key', ' sk-secret ')).resolves.toBe('saved');
    expect(PUT).toHaveBeenCalledWith('/admin/devops/credential', {
      kind: 'api_key',
      value: 'sk-secret',
    });

    PUT.mockRejectedValueOnce(new ApiError('Unprocessable', 422));
    await expect(result.current.setCredential('api_key', 'x')).resolves.toBe('refused');

    PUT.mockRejectedValueOnce(new Error('network'));
    await expect(result.current.setCredential('api_key', 'x')).resolves.toBe('failed');
  });

  it('removes the credential', async () => {
    const { DELETE } = mutations();
    const { result } = renderHook(() => useOperationsActs());

    await expect(result.current.clearCredential()).resolves.toBe(true);
    expect(DELETE).toHaveBeenCalledWith('/admin/devops/credential');

    DELETE.mockRejectedValueOnce(new Error('network'));
    await expect(result.current.clearCredential()).resolves.toBe(false);
  });

  it('waits for a self-test as long as the API may take', async () => {
    const { POST } = mutations();
    const answer = { state: 'passed', error_code: null };
    POST.mockResolvedValueOnce(answer);
    const { result } = renderHook(() => useOperationsActs());

    let outcome: unknown;
    await act(async () => {
      outcome = await result.current.runSelfTest('prod', 80);
    });

    expect(outcome).toEqual(answer);
    expect(POST).toHaveBeenCalledWith('/admin/devops/servers/prod/selftest', undefined, {
      timeout: 90_000,
    });
  });

  it('tells an act that brought nothing back from one the server refused — never throwing', async () => {
    const { POST } = mutations();
    const { result } = renderHook(() => useOperationsActs());

    // Nothing came back — the network, or the page's own wait ran out: whether the
    // act left is not known.
    for (const lost of [new Error('network'), new DOMException('waited', 'TimeoutError')]) {
      POST.mockRejectedValue(lost);
      await expect(result.current.runSelfTest('prod', 80)).resolves.toEqual({ miss: 'no_answer' });
      await expect(result.current.updateCli('prod', null, 80)).resolves.toEqual({
        miss: 'no_answer',
      });
    }

    // The server answered, with an error of its own: never read as a lost connection
    // (measured 2026-12-08: a 429 was said « check your connection »).
    for (const status of [429, 500]) {
      POST.mockRejectedValue(new ApiError('Refused', status));
      await expect(result.current.runSelfTest('prod', 80)).resolves.toEqual({ miss: 'error' });
      await expect(result.current.updateCli('prod', null, 80)).resolves.toEqual({
        miss: 'error',
      });
    }

    POST.mockRejectedValue(new Error('network'));
    await expect(result.current.closeRun('6f0f3c1e')).resolves.toBeNull();
  });

  it('asks for the CLI own update, or for a named version', async () => {
    const { POST } = mutations();
    POST.mockResolvedValue({ state: 'updated' });
    const { result } = renderHook(() => useOperationsActs());

    await result.current.updateCli('prod', null, 80);
    await result.current.updateCli('prod', '2.1.287', 80);

    expect(POST.mock.calls).toEqual([
      ['/admin/devops/servers/prod/cli-update', { version: null }, { timeout: 90_000 }],
      ['/admin/devops/servers/prod/cli-update', { version: '2.1.287' }, { timeout: 90_000 }],
    ]);
  });

  it('closes a run and hands back what the decision came to', async () => {
    const { POST } = mutations();
    POST.mockResolvedValueOnce({ outcome: 'abandoned' });
    const { result } = renderHook(() => useOperationsActs());

    await expect(result.current.closeRun('6f0f3c1e')).resolves.toEqual({ outcome: 'abandoned' });
    expect(POST).toHaveBeenCalledWith('/admin/devops/runs/6f0f3c1e/close');
  });
});

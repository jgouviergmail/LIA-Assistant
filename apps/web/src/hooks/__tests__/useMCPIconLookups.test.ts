/**
 * useMCPIconLookups — the page asks, once per server, for the icon lookups the listing
 * says are due: one at a time (each reaches out to the public web), never twice for a
 * server while the page lives, a failure leaving the default icon and the others asked.
 */

import { describe, expect, it, vi } from 'vitest';

import { userMCPServerFixture as server } from '@/__tests__/fixtures/mcp-servers';
import { act, renderHook, waitFor } from '@/__tests__/test-utils';

import { useMCPIconLookups } from '../useMCPIconLookups';

function deferred() {
  let resolve: () => void = () => undefined;
  const promise = new Promise<void>(done => {
    resolve = done;
  });
  return { promise, resolve };
}

const DUE = [
  server({ id: 'a', icon_due: true }),
  server({ id: 'b', icon_due: false }),
  server({ id: 'c', icon_due: true }),
];

describe('useMCPIconLookups', () => {
  it('asks only the due servers, and never twice', async () => {
    const lookUp = vi.fn(async (_serverId: string) => undefined);
    const { rerender } = renderHook(({ list }) => useMCPIconLookups(list, lookUp), {
      initialProps: { list: DUE },
    });

    await waitFor(() => expect(lookUp).toHaveBeenCalledTimes(2));
    expect(lookUp.mock.calls.map(([id]) => id)).toEqual(['a', 'c']);

    rerender({ list: [...DUE] });
    await act(async () => undefined);
    expect(lookUp).toHaveBeenCalledTimes(2);
  });

  it('asks one at a time', async () => {
    const first = deferred();
    const lookUp = vi.fn((id: string) => (id === 'a' ? first.promise : Promise.resolve()));
    renderHook(() => useMCPIconLookups(DUE, lookUp));

    await waitFor(() => expect(lookUp).toHaveBeenCalledTimes(1));
    await act(async () => undefined);
    expect(lookUp).toHaveBeenCalledTimes(1);

    await act(async () => first.resolve());
    await waitFor(() => expect(lookUp).toHaveBeenCalledTimes(2));
  });

  it('a failed lookup leaves the others asked', async () => {
    const lookUp = vi.fn((id: string) =>
      id === 'a' ? Promise.reject(new Error('offline')) : Promise.resolve()
    );
    renderHook(() => useMCPIconLookups(DUE, lookUp));

    await waitFor(() => expect(lookUp).toHaveBeenCalledTimes(2));
  });

  it('asks nothing more once the page has left', async () => {
    const first = deferred();
    const lookUp = vi.fn((id: string) => (id === 'a' ? first.promise : Promise.resolve()));
    const { unmount } = renderHook(() => useMCPIconLookups(DUE, lookUp));
    await waitFor(() => expect(lookUp).toHaveBeenCalledTimes(1));

    unmount();
    await act(async () => first.resolve());

    expect(lookUp).toHaveBeenCalledTimes(1);
  });
});

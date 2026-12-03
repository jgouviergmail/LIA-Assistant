/** The actual query/mutation hooks share one typed writer across mounted surfaces. */
import { act } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { MediaWatchlistProvider, useMediaWatchlist } from '../MediaWatchlistProvider';

const { get, put, del, toastError } = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  toastError: vi.fn(),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get, put, delete: del } };
});
vi.mock('sonner', () => ({ toast: { error: toastError } }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'one' } }) }));

function Surface({ name, kind }: { name: string; kind: 'movie' | 'tv' }) {
  const { writer } = useMediaWatchlist();
  const ref = { kind, tmdb_id: 42 };
  return (
    <button
      aria-pressed={writer.has(ref)}
      disabled={!writer.ready}
      onClick={() => writer.toggle(ref)}
    >
      {name}
    </button>
  );
}

function view() {
  return (
    <MediaWatchlistProvider scope="stream" enabled>
      <Surface name="Cinema" kind="movie" />
      <Surface name="Stream movie" kind="movie" />
      <Surface name="Stream series" kind="tv" />
    </MediaWatchlistProvider>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  get.mockResolvedValue({ refs: [], total: 0, maximum: 2 });
  put.mockResolvedValue({});
  del.mockResolvedValue(undefined);
});

describe('one account, one watchlist writer', () => {
  it('keeps the same film independently in Cinema and Stream, including removal and failure', async () => {
    const { user } = renderWithProviders(
      <>
        <MediaWatchlistProvider scope="cinema" enabled>
          <Surface name="Cinema list" kind="movie" />
        </MediaWatchlistProvider>
        <MediaWatchlistProvider scope="stream" enabled>
          <Surface name="Stream list" kind="movie" />
        </MediaWatchlistProvider>
      </>
    );
    const cinema = screen.getByRole('button', { name: 'Cinema list' });
    const stream = screen.getByRole('button', { name: 'Stream list' });
    await waitFor(() => expect(cinema).toBeEnabled());
    await waitFor(() => expect(stream).toBeEnabled());
    await user.click(cinema);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][0]).toBe('/media/watchlist/42');
    expect(stream).toHaveAttribute('aria-pressed', 'false');
    await user.click(stream);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(2));
    expect(put.mock.calls[1][0]).toBe('/media/watchlist/works/movie/42');
    await user.click(cinema);
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    expect(del.mock.calls[0][0]).toBe('/media/watchlist/42');
    expect(stream).toHaveAttribute('aria-pressed', 'true');
    put.mockRejectedValueOnce(new ApiError('down', 503));
    await user.click(cinema);
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(cinema).toHaveAttribute('aria-pressed', 'false');
    expect(stream).toHaveAttribute('aria-pressed', 'true');
    expect(get.mock.calls.map(call => call[1]?.params.scope)).toEqual([
      'cinema',
      'stream',
      'cinema',
    ]);
  });
  it('updates both film surfaces at once, keeps a same-number series independent, and rolls back failure', async () => {
    const { user } = renderWithProviders(view());
    const cinema = screen.getByRole('button', { name: 'Cinema' });
    await waitFor(() => expect(cinema).toBeEnabled());
    await user.click(cinema);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('button', { name: 'Stream movie' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'Stream series' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    expect(put.mock.calls[0][0]).toBe('/media/watchlist/works/movie/42');
    get.mockResolvedValue({ refs: [{ kind: 'movie', tmdb_id: 42 }], total: 1, maximum: 2 });
    put.mockRejectedValueOnce(new ApiError('down', 503));
    await user.click(screen.getByRole('button', { name: 'Stream series' }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(cinema).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Stream series' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('serializes last words for one identity even when a keep answers late', async () => {
    let finish: () => void = () => undefined;
    put.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          finish = resolve;
        })
    );
    const { user } = renderWithProviders(view());
    await waitFor(() => expect(screen.getByRole('button', { name: 'Cinema' })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: 'Cinema' }));
    await user.click(screen.getByRole('button', { name: 'Stream movie' }));
    expect(screen.getByRole('button', { name: 'Cinema' })).toHaveAttribute('aria-pressed', 'false');
    expect(del).not.toHaveBeenCalled();
    await act(async () => finish());
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('button', { name: 'Cinema' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('waits for a series removal before spending its shared quota place on a film', async () => {
    get.mockResolvedValue({ refs: [{ kind: 'tv', tmdb_id: 42 }], total: 1, maximum: 1 });
    let finish: () => void = () => undefined;
    del.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          finish = resolve;
        })
    );
    const { user } = renderWithProviders(view());
    await waitFor(() => expect(screen.getByRole('button', { name: 'Cinema' })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: 'Stream series' }));
    await user.click(screen.getByRole('button', { name: 'Cinema' }));
    expect(put).not.toHaveBeenCalled();
    await act(async () => finish());
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('button', { name: 'Stream series' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    expect(screen.getByRole('button', { name: 'Cinema' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('does not send a queued later word after its owner unmounts', async () => {
    let finish: () => void = () => undefined;
    put.mockImplementationOnce(
      () =>
        new Promise<void>(resolve => {
          finish = resolve;
        })
    );
    const { user, unmount } = renderWithProviders(view());
    await waitFor(() => expect(screen.getByRole('button', { name: 'Cinema' })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: 'Cinema' }));
    await user.click(screen.getByRole('button', { name: 'Stream movie' }));
    unmount();
    await act(async () => finish());
    expect(del).not.toHaveBeenCalled();
  });

  it('reconciles a lost mutation response from the durable record', async () => {
    const { user } = renderWithProviders(view());
    const cinema = screen.getByRole('button', { name: 'Cinema' });
    await waitFor(() => expect(cinema).toBeEnabled());
    // The server committed the keep, but its response was lost on the network.
    put.mockRejectedValueOnce(new ApiError('lost', 503));
    get.mockResolvedValue({ refs: [{ kind: 'movie', tmdb_id: 42 }], total: 1, maximum: 2 });
    await user.click(cinema);
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(cinema).toHaveAttribute('aria-pressed', 'true'));
    expect(put).toHaveBeenCalledTimes(1);
  });

  it('sends the last removal even when the preceding keep has an unknown outcome', async () => {
    let fail: (error: Error) => void = () => undefined;
    put.mockImplementationOnce(
      () =>
        new Promise<void>((_, reject) => {
          fail = reject;
        })
    );
    const { user } = renderWithProviders(view());
    const cinema = screen.getByRole('button', { name: 'Cinema' });
    await waitFor(() => expect(cinema).toBeEnabled());
    await user.click(cinema);
    await user.click(screen.getByRole('button', { name: 'Stream movie' }));
    await act(async () => fail(new ApiError('lost after commit', 503)));
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    expect(cinema).toHaveAttribute('aria-pressed', 'false');
  });
});

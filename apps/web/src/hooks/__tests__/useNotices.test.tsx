import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const { useAuth, get, del, post } = vi.hoisted(() => ({
  useAuth: vi.fn(),
  get: vi.fn(),
  del: vi.fn(),
  post: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, delete: del, post },
}));

import { useNotices } from '../useNotices';
import { useNoticeSignalStore } from '@/stores/noticeStore';
import type { Notice, NoticePage } from '@/types/notifications';

function notice(id: string): Notice {
  return {
    id,
    event: 'reminder',
    created_at: '2026-12-07T10:00:00Z',
    preview: `Notice ${id}`,
    preview_truncated: false,
    sensitive: false,
    target: {
      kind: 'chat',
      conversation_id: 'c1',
      main: true,
      message_id: `m-${id}`,
      message_created_at: '2026-12-07T10:00:00Z',
    },
  };
}

function page(ids: string[], total = ids.length): NoticePage {
  return { items: ids.map(notice), total, as_of: '2026-12-07T10:05:00Z' };
}

beforeEach(() => {
  vi.clearAllMocks();
  get.mockReset();
  del.mockReset();
  post.mockReset();
  useAuth.mockReturnValue({ user: { id: 'owner' } });
  useNoticeSignalStore.setState({ refreshRequests: 0, total: null });
});

it('reads the page and publishes its exact total while mounted', async () => {
  get.mockResolvedValueOnce(page(['a', 'b'], 5));
  const { result, unmount } = renderHook(() => useNotices(true));

  await waitFor(() => expect(result.current.page?.total).toBe(5));
  expect(useNoticeSignalStore.getState().total).toBe(5);

  unmount();
  expect(useNoticeSignalStore.getState().total).toBeNull();
});

it('reads again when the server says the banner changed', async () => {
  get.mockResolvedValueOnce(page(['a'])).mockResolvedValueOnce(page(['b', 'a']));
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(1));

  act(() => useNoticeSignalStore.getState().requestRefresh());

  await waitFor(() => expect(result.current.page?.items.map(item => item.id)).toEqual(['b', 'a']));
});

it('takes a notice out at once and keeps it out once the server agrees', async () => {
  get.mockResolvedValueOnce(page(['a', 'b']));
  del.mockResolvedValueOnce(undefined);
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(2));

  await act(() => result.current.dismiss(notice('a')));

  expect(del).toHaveBeenCalledWith('/notifications/notices/a', expect.anything());
  expect(result.current.page?.items.map(item => item.id)).toEqual(['b']);
  expect(result.current.page?.total).toBe(1);
});

it('takes nothing more off the total when the same notice is pressed twice', async () => {
  get.mockResolvedValueOnce(page(['a', 'b'], 9));
  del.mockResolvedValue(undefined);
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(9));

  await act(async () => {
    await Promise.all([result.current.dismiss(notice('a')), result.current.dismiss(notice('a'))]);
  });

  expect(result.current.page?.total).toBe(8);
});

it('reads the next notices once the last one loaded is gone and more remain', async () => {
  get.mockResolvedValueOnce(page(['a'], 3)).mockResolvedValueOnce(page(['b', 'c'], 2));
  del.mockResolvedValueOnce(undefined);
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(3));

  await act(() => result.current.dismiss(notice('a')));

  await waitFor(() => expect(result.current.page?.items.map(item => item.id)).toEqual(['b', 'c']));
  expect(get).toHaveBeenCalledTimes(2);
});

it('reads the server again when it refused to take a notice out', async () => {
  get.mockResolvedValueOnce(page(['a', 'b'])).mockResolvedValueOnce(page(['a', 'b']));
  del.mockRejectedValueOnce(new Error('offline'));
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(2));

  await act(() => result.current.dismiss(notice('a')));

  await waitFor(() => expect(result.current.page?.total).toBe(2));
  expect(get).toHaveBeenCalledTimes(2);
});

it('marks all as read up to the instant the page was read', async () => {
  get.mockResolvedValueOnce(page(['a', 'b'], 30));
  post.mockResolvedValueOnce({ dismissed: 30 });
  const { result } = renderHook(() => useNotices(true));
  await waitFor(() => expect(result.current.page?.total).toBe(30));

  await act(() => result.current.dismissAll());

  expect(post).toHaveBeenCalledWith(
    '/notifications/notices/dismiss',
    { up_to: '2026-12-07T10:05:00Z' },
    undefined
  );
  expect(result.current.page?.total).toBe(0);
});

it('reads nothing while the instance offers no banner', async () => {
  const { result } = renderHook(() => useNotices(false));
  await act(async () => {});

  expect(get).not.toHaveBeenCalled();
  expect(result.current.page).toBeUndefined();
  expect(useNoticeSignalStore.getState().total).toBeNull();
});

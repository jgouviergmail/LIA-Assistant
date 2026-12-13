/**
 * Where the notice banner stands (ADR-406): nothing without the instance's banner or an
 * unread notice, the page read through the API, and the keyboard handed on when the last
 * notice is read — the press still said once the banner is gone.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const { useAuth, get, del } = vi.hoisted(() => ({
  useAuth: vi.fn(),
  get: vi.fn(),
  del: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/hooks/useLocalizedRouter', () => ({ useLocalizedRouter: () => ({ push: vi.fn() }) }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, delete: del, post: vi.fn() },
}));

import { NoticeBannerSlot } from '@/components/notices/NoticeBannerSlot';
import { useNoticeSignalStore } from '@/stores/noticeStore';
import type { NoticePage } from '@/types/notifications';

function page(ids: string[]): NoticePage {
  return {
    items: ids.map(id => ({
      id,
      event: 'routine',
      created_at: '2026-12-07T10:00:00Z',
      preview: `Words of ${id}`,
      preview_truncated: false,
      sensitive: false,
      target: {
        kind: 'chat',
        conversation_id: 'c1',
        main: true,
        message_id: `m-${id}`,
        message_created_at: '2026-12-07T10:00:00Z',
      },
      snooze: null,
    })),
    total: ids.length,
    as_of: '2026-12-07T10:05:00Z',
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  get.mockReset();
  del.mockReset();
  useAuth.mockReturnValue({ user: { id: 'owner', timezone: 'UTC' } });
  useNoticeSignalStore.setState({ refreshRequests: 0, total: null });
});

it('shows nothing and reads nothing while the instance offers no banner', async () => {
  render(<NoticeBannerSlot lng="fr" enabled={false} smsOffered />);
  await act(async () => {});

  expect(get).not.toHaveBeenCalled();
  expect(screen.queryByRole('region')).not.toBeInTheDocument();
  expect(useNoticeSignalStore.getState().total).toBeNull();
});

it('shows nothing while nothing is unread', async () => {
  get.mockResolvedValueOnce(page([]));
  render(<NoticeBannerSlot lng="fr" enabled smsOffered />);

  await waitFor(() => expect(useNoticeSignalStore.getState().total).toBe(0));
  expect(screen.queryByRole('region', { name: 'notices.region' })).not.toBeInTheDocument();
});

it('hands the keyboard on when the last notice is read, and still says so', async () => {
  get.mockResolvedValueOnce(page(['n1']));
  del.mockResolvedValueOnce(undefined);
  render(
    <main>
      <NoticeBannerSlot lng="fr" enabled smsOffered />
      <button type="button">Page action</button>
    </main>
  );
  const dismiss = await screen.findByRole('button', { name: 'notices.dismiss' });
  dismiss.focus();

  await act(async () => fireEvent.click(dismiss));

  expect(screen.queryByRole('region', { name: 'notices.region' })).not.toBeInTheDocument();
  expect(del).toHaveBeenCalledWith('/notifications/notices/n1', expect.anything());
  await waitFor(() => expect(screen.getByRole('button', { name: 'Page action' })).toHaveFocus());
  expect(screen.getByText('notices.dismissed_last')).toBeInTheDocument();
  expect(useNoticeSignalStore.getState().total).toBe(0);
});

import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const { useAuth, get, patch } = vi.hoisted(() => ({
  useAuth: vi.fn(),
  get: vi.fn(),
  patch: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, patch },
}));

import { switchKey, useNotificationPreferences } from '../useNotificationPreferences';
import type { NotificationPreferences } from '@/types/notifications';

// As the server answers a grid nobody touched: the app's three channels on, the e-mail off
// and not offered (the account has no mailbox for LIA).
const grid: NotificationPreferences = {
  banner_enabled: true,
  email_available: false,
  events: [
    { event: 'interest', group: 'initiative', push: true, toast: true, banner: true, email: false },
    { event: 'sms', group: 'messages', push: true, toast: true, banner: true, email: false },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  get.mockReset();
  patch.mockReset();
  useAuth.mockReturnValue({ user: { id: 'owner' } });
});

it('flips one switch at once and keeps the row the server stored', async () => {
  get.mockResolvedValueOnce(grid);
  let answer: (value: unknown) => void = () => {};
  patch.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)));
  const { result } = renderHook(() => useNotificationPreferences());
  await waitFor(() => expect(result.current.preferences).toBeDefined());

  let saved: Promise<boolean> = Promise.resolve(false);
  act(() => {
    saved = result.current.setChannel('interest', 'push', false);
  });

  expect(result.current.preferences?.events[0].push).toBe(false);
  expect(result.current.busy.has(switchKey('interest', 'push'))).toBe(true);
  expect(patch).toHaveBeenCalledWith(
    '/notifications/preferences',
    { event: 'interest', channel: 'push', enabled: false },
    undefined
  );

  await act(async () => {
    answer({
      event: 'interest',
      group: 'initiative',
      push: false,
      toast: true,
      banner: true,
      email: false,
    });
    expect(await saved).toBe(true);
  });
  expect(result.current.busy.size).toBe(0);
  expect(result.current.preferences?.events[1]).toEqual(grid.events[1]);
});

it('keeps both switches of a row when their answers come back in reverse order', async () => {
  get.mockResolvedValueOnce(grid);
  const answers: Array<(value: unknown) => void> = [];
  patch.mockImplementation(() => new Promise(resolve => answers.push(resolve)));
  const { result } = renderHook(() => useNotificationPreferences());
  await waitFor(() => expect(result.current.preferences).toBeDefined());

  let first: Promise<boolean> = Promise.resolve(false);
  let second: Promise<boolean> = Promise.resolve(false);
  act(() => {
    first = result.current.setChannel('sms', 'push', false);
    second = result.current.setChannel('sms', 'banner', false);
  });
  await act(async () => {
    // The later write answers first; the earlier one's row does not carry it yet.
    const row = { event: 'sms', group: 'messages', push: false, toast: true, email: false };
    answers[1]({ ...row, banner: false });
    answers[0]({ ...row, banner: true });
    await Promise.all([first, second]);
  });

  expect(result.current.preferences?.events[1]).toMatchObject({ push: false, banner: false });
});

it('shows what the server keeps when it refused the switch', async () => {
  get.mockResolvedValueOnce(grid).mockResolvedValueOnce(grid);
  patch.mockRejectedValueOnce(new Error('refused'));
  const { result } = renderHook(() => useNotificationPreferences());
  await waitFor(() => expect(result.current.preferences).toBeDefined());

  let saved = true;
  await act(async () => {
    saved = await result.current.setChannel('sms', 'banner', false);
  });

  expect(saved).toBe(false);
  await waitFor(() => expect(result.current.preferences?.events[1].banner).toBe(true));
  expect(get).toHaveBeenCalledTimes(2);
});

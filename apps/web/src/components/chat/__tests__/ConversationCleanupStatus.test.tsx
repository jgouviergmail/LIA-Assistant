/**
 * ConversationCleanupStatus — a read of the cleanup that failed stays said, with its Retry,
 * through the polls that follow: a poll is a re-read, never a reason to take away the button
 * the keyboard is on (owner rule 2026-11-26, the read door's contract — ADR-206 amendment).
 */
import { act } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import type { ConversationOperationResult } from '@/types/conversation';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, post: vi.fn() },
}));

import { ConversationCleanupStatus } from '../ConversationCleanupStatus';

const RECEIPT: ConversationOperationResult = {
  operation_id: 'op-1',
  conversation_id: 'c-1',
  old_revision: 3,
  new_revision: 4,
  previous_message_count: 12,
  state: 'pending',
  logical_applied: true,
  cleanup_complete: false,
  replayed: false,
};

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe('ConversationCleanupStatus', () => {
  it('keeps the failed read said, and its focused Retry, through the next poll', async () => {
    get.mockRejectedValue(new Error('offline'));
    renderWithProviders(<ConversationCleanupStatus receipt={RECEIPT} onComplete={vi.fn()} />);
    const retry = await screen.findByRole('button', { name: 'common.retry' });
    act(() => retry.focus());
    const polled = get.mock.calls.length;
    const poll = Promise.withResolvers<ConversationOperationResult>();
    get.mockReturnValueOnce(poll.promise);

    // The poll leaves while the failure is on screen: it stays said while the read runs…
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    await waitFor(() => expect(get.mock.calls.length).toBeGreaterThan(polled));
    expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
    expect(retry).toHaveFocus();

    // …and after it failed again.
    await act(async () => {
      poll.reject(new Error('offline'));
      await Promise.resolve();
    });
    expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
    expect(retry).toHaveFocus();
  });

  it('reads once while its Retry is on its way, then hands the keyboard on', async () => {
    get.mockRejectedValueOnce(new Error('offline'));
    // As in the chat, the status line stands before the controls that follow it.
    const { user } = renderWithProviders(
      <main>
        <ConversationCleanupStatus receipt={RECEIPT} onComplete={vi.fn()} />
        <button type="button">Composer</button>
      </main>
    );
    const retry = await screen.findByRole('button', { name: 'common.retry' });
    const answer = Promise.withResolvers<ConversationOperationResult>();
    get.mockReturnValueOnce(answer.promise);
    await user.click(retry);
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));

    // Busy, never disabled: a second press is refused and the keyboard stays.
    expect(retry).toHaveAttribute('aria-busy', 'true');
    expect(retry).toHaveFocus();
    await user.click(retry);
    expect(get).toHaveBeenCalledTimes(2);

    await act(async () => {
      answer.resolve(RECEIPT);
      await Promise.resolve();
    });
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'common.retry' })).not.toBeInTheDocument()
    );
    expect(document.body).not.toHaveFocus();
  });
});

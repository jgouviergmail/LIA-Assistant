/**
 * Erasing ONE SMS (ADR-357): the command proposed for that message alone, its scope checked,
 * then confirmed — the page's trash and a notification's « Delete » share it (Task 12).
 */
import { describe, expect, it, vi } from 'vitest';

import { eraseOneSms } from '../erase';

const MESSAGE = '5f0c3a1e-2b4d-4c6e-8f9a-0b1c2d3e4f5a';
const COMMAND = '9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d';
const NOW = Date.parse('2026-11-19T10:00:00Z');
const DIGEST = 'a'.repeat(64);

function proposal(overrides: Record<string, unknown> = {}) {
  return {
    command_id: COMMAND,
    operation_id: 'sms_messages.delete',
    content_digest: DIGEST,
    expires_at: '2026-11-19T10:05:00Z',
    after: {},
    before: {
      sms_messages_to_delete: {
        count: 1,
        all_messages: false,
        sender_id: null,
        from_ts: null,
        to_ts: null,
        message_ids: [MESSAGE],
      },
    },
    ...overrides,
  };
}

const DONE = { outcome: { success: true, committed: true, phase: 'committed' }, secret: null };

function poster(answers: unknown[]) {
  const post = vi.fn(async (_endpoint: string, _body: Record<string, unknown>) => {
    const next = answers.shift();
    if (next instanceof Error) throw next;
    return next;
  });
  return post;
}

describe('eraseOneSms', () => {
  it('proposes the erasure of that one message, then confirms it', async () => {
    const post = poster([proposal(), DONE]);

    await expect(eraseOneSms(post, MESSAGE, { now: () => NOW })).resolves.toBe('erased');

    expect(post.mock.calls).toEqual([
      [
        '/sms/commands',
        { operation_id: 'sms_messages.delete', payload: { message_ids: [MESSAGE] } },
      ],
      [`/sms/commands/${COMMAND}/confirm`, { content_digest: DIGEST }],
    ]);
  });

  it('confirms nothing for a proposal about another message', async () => {
    const other = proposal();
    other.before.sms_messages_to_delete.message_ids = ['11111111-2222-4333-8444-555555555555'];
    const post = poster([other, DONE]);

    await expect(eraseOneSms(post, MESSAGE, { now: () => NOW })).resolves.toBe('refused');
    expect(post).toHaveBeenCalledOnce();
  });

  it('confirms nothing for an expired proposal', async () => {
    const post = poster([proposal({ expires_at: '2026-11-19T09:59:59Z' }), DONE]);

    await expect(eraseOneSms(post, MESSAGE, { now: () => NOW })).resolves.toBe('refused');
    expect(post).toHaveBeenCalledOnce();
  });

  it('confirms nothing once the caller no longer stands (an account switch)', async () => {
    const post = poster([proposal(), DONE]);

    await expect(
      eraseOneSms(post, MESSAGE, { now: () => NOW, stillCurrent: () => false })
    ).resolves.toBe('abandoned');
    expect(post).toHaveBeenCalledOnce();
  });

  it('says « refused » when nothing was proposed', async () => {
    const post = poster([new Error('403')]);

    await expect(eraseOneSms(post, MESSAGE, { now: () => NOW })).resolves.toBe('refused');
  });

  it('says « uncertain » when the confirmation may have landed', async () => {
    const post = poster([proposal(), new Error('timeout')]);

    await expect(eraseOneSms(post, MESSAGE, { now: () => NOW })).resolves.toBe('uncertain');
  });
});

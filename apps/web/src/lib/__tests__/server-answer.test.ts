/**
 * The one way a page reads what its server answered.
 *
 * An answer the schema accepts comes back as the schema shaped it; one it refuses
 * is said to the caller (a typed failure, never a half-read value) and to the
 * server (by the telemetry door), since a refused 200 is otherwise invisible to
 * everyone but the person looking at the screen. A page that runs another build
 * than its server serves is the exception: what it refuses, a reload reads, so
 * the server is not told of a defect neither build has.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

const { trackAnswerRefusal, checkPageFreshness, remindStalePage } = vi.hoisted(() => ({
  trackAnswerRefusal: vi.fn(),
  checkPageFreshness: vi.fn(async (_maxAgeMs?: number) => false),
  remindStalePage: vi.fn(),
}));
vi.mock('@/lib/product-telemetry', () => ({ trackAnswerRefusal }));
vi.mock('@/lib/page-freshness', () => ({ checkPageFreshness, remindStalePage }));

import { z } from '@/lib/zod';
import {
  AnswerRefused,
  jsonText,
  peekAnswer,
  peekItems,
  readAnswer,
  tryReadAnswer,
  tryReadPart,
} from '@/lib/server-answer';

const answer = z.object({
  kind: z.enum(['mail', 'sms']),
  count: z.number().int().nonnegative().default(0),
});
const origin = { method: 'GET', endpoint: '/things' } as const;

/** Let the freshness verdict a refusal waits for settle. */
async function verdictSettles(): Promise<void> {
  await vi.waitFor(() => expect(checkPageFreshness).toHaveBeenCalled());
  await checkPageFreshness.mock.results[0]?.value;
}

beforeEach(() => {
  vi.clearAllMocks();
  checkPageFreshness.mockResolvedValue(false);
});

describe('readAnswer', () => {
  it('returns the answer as its schema shaped it, asks nothing and reports nothing', () => {
    expect(readAnswer(answer, { kind: 'mail' }, origin)).toEqual({ kind: 'mail', count: 0 });
    expect(checkPageFreshness).not.toHaveBeenCalled();
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });

  it('refuses a member the page does not know, says so and reports the first issue', async () => {
    let thrown: unknown;
    try {
      readAnswer(answer, { kind: 'focus', count: -1 }, origin);
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(AnswerRefused);
    expect(thrown).toMatchObject({
      name: 'AnswerRefused',
      method: 'GET',
      endpoint: '/things',
      code: 'invalid_value',
    });
    // The failure carries facts about the schema, never the value that was refused.
    expect((thrown as Error).message).not.toContain('focus');
    await verdictSettles();
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith('GET', '/things', 'invalid_value');
    expect(remindStalePage).not.toHaveBeenCalled();
  });

  it('refuses an absent answer like any other', async () => {
    expect(() => readAnswer(answer, undefined, { method: 'POST', endpoint: '/things' })).toThrow(
      AnswerRefused
    );
    await verdictSettles();
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith('POST', '/things', 'invalid_type');
  });

  it('refuses the same on a stale page, tells the person again and leaves the server out', async () => {
    checkPageFreshness.mockResolvedValue(true);

    expect(() => readAnswer(answer, { kind: 'focus' }, origin)).toThrow(AnswerRefused);
    await verdictSettles();

    expect(trackAnswerRefusal).not.toHaveBeenCalled();
    // The notice may have been closed: the screen that now fails for that reason says it again.
    expect(remindStalePage).toHaveBeenCalledTimes(1);
  });

  it('tells the person once per screen that fails, never at each refusal of a polled read', async () => {
    checkPageFreshness.mockResolvedValue(true);

    for (const endpoint of ['/polled?after=1', '/polled?after=2', '/polled', '/another']) {
      expect(() => readAnswer(answer, { kind: 'focus' }, { method: 'GET', endpoint })).toThrow(
        AnswerRefused
      );
    }
    await vi.waitFor(() => expect(checkPageFreshness).toHaveBeenCalledTimes(4));
    await Promise.all(checkPageFreshness.mock.results.map(result => result.value));

    // A notice the person closed comes back for a screen that fails anew, not every few seconds.
    expect(remindStalePage).toHaveBeenCalledTimes(2);
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });

  it('falls back to nothing for a caller that can, and still says the refusal', async () => {
    const part = { method: 'GET', endpoint: '/conversations/me/messages', part: 'habit' } as const;

    expect(tryReadAnswer(answer, { kind: 'mail' }, part)).toEqual({ kind: 'mail', count: 0 });
    expect(checkPageFreshness).not.toHaveBeenCalled();

    expect(tryReadAnswer(answer, { kind: 'focus' }, part)).toBeNull();
    await verdictSettles();
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith(
      'GET',
      '/conversations/me/messages',
      'invalid_value',
      'habit'
    );
  });

  it('reads a part an answer may not carry: absent is nothing, refused is said', async () => {
    const part = { method: 'POST', endpoint: '/agents/chat/stream', part: 'activity' } as const;

    expect(tryReadPart(answer, undefined, part)).toBeNull();
    expect(tryReadPart(answer, null, part)).toBeNull();
    expect(checkPageFreshness).not.toHaveBeenCalled();
    expect(tryReadPart(answer, { kind: 'sms' }, part)).toEqual({ kind: 'sms', count: 0 });

    expect(tryReadPart(answer, { kind: 'focus' }, part)).toBeNull();
    await verdictSettles();
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith(
      'POST',
      '/agents/chat/stream',
      'invalid_value',
      'activity'
    );
  });

  it('reads without saying anything, for a reader that says it elsewhere', () => {
    expect(peekAnswer(answer, { kind: 'sms' })).toEqual({
      read: true,
      data: { kind: 'sms', count: 0 },
    });
    expect(peekAnswer(answer, { kind: 'focus' })).toEqual({ read: false, code: 'invalid_value' });
    expect(checkPageFreshness).not.toHaveBeenCalled();
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });

  it('reads a list item by item: a refused item is left out and named, the others kept', () => {
    expect(peekItems(answer, undefined)).toEqual({ items: [], refused: null });
    expect(peekItems(answer, { kind: 'sms' })).toEqual({ items: [], refused: 'invalid_type' });
    expect(
      peekItems(answer, [{ kind: 'sms' }, { kind: 'fax' }, { kind: 'mail', count: 2 }])
    ).toEqual({
      items: [
        { kind: 'sms', count: 0 },
        { kind: 'mail', count: 2 },
      ],
      refused: 'invalid_value',
    });
    expect(checkPageFreshness).not.toHaveBeenCalled();
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });

  it('hands a card attribute to the schema, which refuses what is not its JSON', () => {
    expect(jsonText(undefined, 64)).toBeUndefined();
    expect(peekAnswer(answer, jsonText('{"kind":"sms"}', 64))).toEqual({
      read: true,
      data: { kind: 'sms', count: 0 },
    });
    // Neither text past the bound nor text that is no JSON is dropped: the schema says it.
    expect(peekAnswer(answer, jsonText('{"kind":"sms"}', 8))).toEqual({
      read: false,
      code: 'invalid_type',
    });
    expect(peekAnswer(answer, jsonText('{"kind":', 64))).toEqual({
      read: false,
      code: 'invalid_type',
    });
  });

  it('asks for a verdict newer than the one a tab return is content with', async () => {
    const { VERDICT_TRUST_MS } =
      await vi.importActual<typeof import('@/lib/page-freshness')>('@/lib/page-freshness');

    expect(() => readAnswer(answer, { kind: 'focus' }, origin)).toThrow(AnswerRefused);
    await verdictSettles();

    const accepted = checkPageFreshness.mock.calls[0]?.[0];
    expect(accepted).toBeGreaterThan(0);
    expect(accepted).toBeLessThan(VERDICT_TRUST_MS);
  });
});

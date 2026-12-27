/**
 * sse-handlers — a spend ceiling's refusal is read in the reader's language.
 *
 * The server names a ceiling by its code and sends technical English beside it
 * (the limit's name): the page words the refusal from the code, in the toast
 * and in the thread alike, as a refused POST says it. The instance's pause is
 * not the visitor's quota: a personal limit says "you reached your quota,
 * contact your administrator", which is wrong twice when the whole deployment
 * paused until the next UTC day, so each ceiling has its own sentence.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { toast } from 'sonner';

import { handleError } from '@/lib/sse-handlers/handlers';
import type { ChatStreamChunk } from '@/types/chat';
import { buildHandlerContext, dispatchedOfType, testTranslator } from './context-fixture';

vi.mock('sonner', () => ({
  toast: Object.assign(vi.fn(), {
    error: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
    loading: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

beforeEach(() => {
  vi.clearAllMocks();
});

/** The instance's pause, as the server sends it: a technical sentence, English only. */
const instancePause: ChatStreamChunk = {
  type: 'error',
  content: 'Instance daily budget exhausted',
  metadata: { error_code: 'instance_budget_exhausted', limit: 'instance_daily_budget' },
};

/** The account's limit, as the server sends it: the limit's name in English. */
const accountLimit: ChatStreamChunk = {
  type: 'error',
  content: 'Usage limit exceeded: absolute_cost',
  metadata: { error_code: 'usage_limit_exceeded', limit: 'absolute_cost' },
};

describe('instance budget exhausted', () => {
  it('shows the localized instance message, never the raw backend string', () => {
    const { context } = buildHandlerContext();

    handleError(instancePause, context);

    // The backend content is technical and English-only; the visitor reads
    // the translated key instead.
    expect(toast.error).toHaveBeenCalledExactlyOnceWith('errors.chat.instance_budget_exhausted');
  });

  it('says the same sentence in the thread, never the code', () => {
    const { context, dispatch } = buildHandlerContext();

    handleError(instancePause, context);

    expect(dispatchedOfType(dispatch, 'STREAM_ERROR')).toEqual([
      { error: 'errors.chat.instance_budget_exhausted' },
    ]);
  });

  it('stays silent on replay, like every other already-seen error', () => {
    const { context, dispatch } = buildHandlerContext({ isReplay: true });

    handleError(instancePause, context);

    expect(toast.error).not.toHaveBeenCalled();
    // The thread is rebuilt by the replay: it still reads the translated sentence.
    expect(dispatchedOfType(dispatch, 'STREAM_ERROR')).toEqual([
      { error: 'errors.chat.instance_budget_exhausted' },
    ]);
  });
});

describe('account usage limit reached', () => {
  it('says the limit in the reader’s language, in the toast and in the thread', () => {
    const t = testTranslator({
      translation: { errors: { chat: { usage_limit_exceeded: 'Tu as atteint ta limite.' } } },
    });
    const { context, dispatch } = buildHandlerContext({ t });

    handleError(accountLimit, context);

    expect(toast.error).toHaveBeenCalledExactlyOnceWith('Tu as atteint ta limite.');
    expect(dispatchedOfType(dispatch, 'STREAM_ERROR')).toEqual([
      { error: 'Tu as atteint ta limite.' },
    ]);
  });

  it('never shows the limit’s technical name', () => {
    const { context, dispatch } = buildHandlerContext();

    handleError(accountLimit, context);

    expect(toast.error).toHaveBeenCalledExactlyOnceWith('errors.chat.usage_limit_exceeded');
    expect(JSON.stringify(dispatchedOfType(dispatch, 'STREAM_ERROR'))).not.toContain(
      'absolute_cost'
    );
  });

  it('is not the instance’s pause', () => {
    const { context } = buildHandlerContext();

    handleError(accountLimit, context);

    expect(toast.error).not.toHaveBeenCalledWith('errors.chat.instance_budget_exhausted');
  });
});

/**
 * What a refusal of the Media section's AI is told as: each code its own sentence, a pause
 * with its wait, a switch closed between two clicks, a moment's limit, and the unknown — and
 * whether another click may get past it.
 */
import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api-client';
import { MEDIA_AI_ERROR_CODES, mediaAiRefusal } from '../ai-errors';

function refused(status: number, detail: unknown): ApiError {
  return new ApiError('refused', status, { detail });
}

describe('a refusal of the Media AI', () => {
  it.each(MEDIA_AI_ERROR_CODES)('names its own sentence for %s', code => {
    expect(mediaAiRefusal(refused(422, { code })).key).toBe(`media.ai.errors.${code}`);
  });

  it('offers another try only where a click may get past it', () => {
    expect(mediaAiRefusal(refused(502, { code: 'media_ai_failed' })).retryable).toBe(true);
    for (const code of ['media_ai_quota', 'media_ai_too_large', 'media_ai_nothing_to_translate']) {
      expect(mediaAiRefusal(refused(429, { code })).retryable).toBe(false);
    }
  });

  it('says how long the instance is paused, in whole minutes', () => {
    const refusal = mediaAiRefusal(refused(429, { code: 'media_ai_paused', retry_after: 61 }));

    expect(refusal).toEqual({
      key: 'media.ai.errors.media_ai_paused_wait',
      values: { minutes: 2 },
      retryable: false,
    });
    expect(mediaAiRefusal(refused(429, { code: 'media_ai_paused' })).key).toBe(
      'media.ai.errors.media_ai_paused'
    );
  });

  it('tells a switch closed between two clicks', () => {
    // The route guard's own body (`feature_switches/guard.require_capability`).
    const refusal = mediaAiRefusal(
      refused(403, {
        error: 'Capability disabled',
        error_code: 'capability_disabled',
        capability: 'media_ai',
      })
    );

    expect(refusal).toEqual({ key: 'media.ai.errors.switched_off', retryable: false });
  });

  it('tells a moment s limit and the unknown, both worth another try', () => {
    expect(mediaAiRefusal(refused(429, 'Too many requests'))).toEqual({
      key: 'media.ai.errors.rate_limited',
      retryable: true,
    });
    expect(mediaAiRefusal(new Error('offline'))).toEqual({
      key: 'media.ai.errors.generic',
      retryable: true,
    });
    expect(mediaAiRefusal(refused(404, { code: 'not_ours' })).key).toBe('media.ai.errors.generic');
  });
});

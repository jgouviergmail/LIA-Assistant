/**
 * What a refusal of the Media section's AI means, in the reader's words.
 *
 * The API names each refusal with a stable code (`domains/media/ai/errors.py`); a backend
 * test holds {@link MEDIA_AI_ERROR_CODES} equal to it, and every code has its sentence in the
 * six locales. A switch closed between two clicks answers the capability's own refusal; a
 * read the page's route refuses (a film TMDB does not know, a broadcast the guide dropped)
 * and anything else get the plain sentence.
 */
import { getApiCommandErrorCode, getApiErrorFields, getApiErrorStatus } from '@/lib/api-error';
import { MediaAiRequestError } from './ai-request';

/** Every code the section's AI refuses with — `domains/media/ai/errors.py`. */
export const MEDIA_AI_ERROR_CODES = [
  'media_ai_quota',
  'media_ai_paused',
  'media_ai_failed',
  'media_ai_too_large',
  'media_ai_nothing_to_translate',
  'media_ai_request_conflict',
  'media_ai_request_required',
] as const;

export type MediaAiErrorCode = (typeof MEDIA_AI_ERROR_CODES)[number];

/** A refusal's sentence: its key, the figures it quotes, and whether asking again may help. */
export interface MediaAiRefusal {
  key: string;
  values?: Record<string, number>;
  /** A model that failed or a moment's limit may answer next time; a ceiling or a bound won't. */
  retryable: boolean;
}

/** The refusals another click may get past: a failed model, a moment's limit, the unknown. */
const RETRYABLE: ReadonlySet<MediaAiErrorCode> = new Set(['media_ai_failed']);

/** What a route guard answers for a switch closed between two clicks (`CAPABILITY_DISABLED_ERROR_CODE`). */
export const CAPABILITY_DISABLED_CODE = 'capability_disabled';

const CODES: ReadonlySet<string> = new Set(MEDIA_AI_ERROR_CODES);
const SECONDS_PER_MINUTE = 60;
const HTTP_TOO_MANY_REQUESTS = 429;

function isCode(value: unknown): value is MediaAiErrorCode {
  return typeof value === 'string' && CODES.has(value);
}

/** The wait a pause carries, in whole minutes, when it carries one. */
function waitMinutes(facts: Readonly<Record<string, unknown>>): number | null {
  const seconds = facts.retry_after;
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) return null;
  return Math.max(1, Math.ceil(seconds / SECONDS_PER_MINUTE));
}

/**
 * The sentence of a refusal of the section's AI.
 *
 * @param error - Anything a `catch` block received.
 * @returns Its sentence; the plain one when the API named none of the AI's own.
 */
export function mediaAiRefusal(error: unknown): MediaAiRefusal {
  if (error instanceof MediaAiRequestError) {
    if (error.code === CAPABILITY_DISABLED_CODE)
      return { key: 'media.ai.errors.switched_off', retryable: false };
    if (error.reason === 'failed' && isCode(error.code)) {
      return { key: `media.ai.errors.${error.code}`, retryable: RETRYABLE.has(error.code) };
    }
    return { key: `media.ai.requests.${error.reason}`, retryable: error.reason === 'pending' };
  }
  const fields = getApiErrorFields(error);
  const code = fields?.code;
  if (fields && isCode(code)) {
    const minutes = code === 'media_ai_paused' ? waitMinutes(fields) : null;
    return minutes
      ? { key: 'media.ai.errors.media_ai_paused_wait', values: { minutes }, retryable: false }
      : { key: `media.ai.errors.${code}`, retryable: RETRYABLE.has(code) };
  }
  if (getApiCommandErrorCode(error) === CAPABILITY_DISABLED_CODE) {
    return { key: 'media.ai.errors.switched_off', retryable: false };
  }
  if (getApiErrorStatus(error) === HTTP_TOO_MANY_REQUESTS) {
    return { key: 'media.ai.errors.rate_limited', retryable: true };
  }
  return { key: 'media.ai.errors.generic', retryable: true };
}

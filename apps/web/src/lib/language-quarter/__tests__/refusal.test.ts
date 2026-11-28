import { describe, expect, it } from 'vitest';

import { ApiError } from '@/lib/api-client';
import { languageRefusalKey } from '../refusal';

const WORDED = new Set(['languageQuarter.errors.language_learner_revision_conflict']);
const known = (key: string) => WORDED.has(key);

function refused(status: number, code: string): ApiError {
  return new ApiError('refused', status, { detail: { error_code: code } });
}

describe('the sentence of a refused language request', () => {
  it('is the refusal own sentence when the locales word its code', () => {
    expect(languageRefusalKey(refused(409, 'language_learner_revision_conflict'), known)).toBe(
      'languageQuarter.errors.language_learner_revision_conflict'
    );
  });

  it('is the general one for a code no sentence words yet', () => {
    expect(languageRefusalKey(refused(409, 'language_review_conflict'), known)).toBe(
      'languageQuarter.errors.generic'
    );
  });

  it('asks to wait when the person went faster than the door allows', () => {
    const limited = new ApiError('limited', 429, { detail: { error: 'rate_limit_exceeded' } });

    expect(languageRefusalKey(limited, known)).toBe('languageQuarter.errors.rate_limited');
  });

  it('is the general one when the request never got an answer', () => {
    expect(languageRefusalKey(new TypeError('Failed to fetch'), known)).toBe(
      'languageQuarter.errors.generic'
    );
  });
});

/**
 * A refused document creation names its cause: a library at its ceiling is not a broken file,
 * and a file too large is not one to try again.
 */
import { describe, expect, it } from 'vitest';

import { ApiError } from '@/lib/api-client';
import { writingSourceRefusal } from '../source-refusal';

function refused(code: string, status: number): ApiError {
  return new ApiError(code, status, { detail: { error_code: code } });
}

describe('writingSourceRefusal', () => {
  it.each([
    ['writing_document_quota', 429, 'writing.sourceRefusal.documentLimit'],
    ['writing_storage_quota', 429, 'writing.sourceRefusal.storageLimit'],
    ['writing_file_too_large', 413, 'writing.sourceRefusal.tooLarge'],
    ['writing_word_package_too_large', 413, 'writing.sourceRefusal.tooLarge'],
    ['writing_word_too_many_blocks', 413, 'writing.sourceRefusal.tooLarge'],
    ['writing_word_unavailable', 403, 'writing.sourceRefusal.wordUnavailable'],
    ['writing_invalid_encoding', 409, 'writing.fileError'],
    ['writing_invalid_file', 409, 'writing.fileError'],
    ['writing_unsupported_format', 409, 'writing.fileError'],
    ['writing_word_invalid', 409, 'writing.fileError'],
    ['writing_word_invalid_text', 409, 'writing.fileError'],
    ['writing_word_unsupported', 415, 'writing.fileError'],
  ])('names %s as a refusal trying again cannot lift', (code, status, key) => {
    expect(writingSourceRefusal(refused(code, status))).toEqual({ key, retryable: false });
  });

  it('lets a request that came too fast be tried again', () => {
    const busy = { key: 'writing.sourceRefusal.busy', retryable: true };
    expect(writingSourceRefusal(refused('writing_command_quota', 429))).toEqual(busy);
    // The shared per-minute limiter answers with no command code of its own.
    const limited = new ApiError('Too many', 429, { detail: { error: 'rate_limit_exceeded' } });
    expect(writingSourceRefusal(limited)).toEqual(busy);
  });

  it('names no cause for a failure that carries none, rather than guess one', () => {
    expect(writingSourceRefusal(new Error('Connection lost'))).toBeNull();
    expect(writingSourceRefusal(new ApiError('Server', 500, { detail: 'Internal' }))).toBeNull();
    expect(writingSourceRefusal(refused('writing_revision_conflict', 409))).toBeNull();
    expect(writingSourceRefusal(undefined)).toBeNull();
  });

  it('never reads a code inherited from the prototype as a known one', () => {
    expect(writingSourceRefusal(refused('toString', 409))).toBeNull();
  });
});

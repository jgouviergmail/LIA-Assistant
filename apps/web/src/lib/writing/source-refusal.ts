/**
 * What a refused document creation says to the person.
 *
 * Four doors make a document: a blank one, an imported file, a copy of a
 * generated file and a duplicate. The API refuses each with a stable code
 * (`detail.error_code`, `domains/writing/errors.refuse`) or, past the shared
 * per-minute limiter, with a bare 429. Each door used to print one sentence for
 * every failure, so a library at its document ceiling told the person to check
 * the « format and encoding » of a blank document, and a refused duplicate to
 * check its saved version.
 */

import { getApiCommandErrorCode, getApiErrorStatus } from '@/lib/api-error';

/** The sentence a refusal is shown with, and whether trying again unchanged can succeed. */
export interface WritingSourceRefusal {
  /** i18n key of the sentence. */
  key: string;
  /** False when the same act is bound to be refused again: a ceiling, a file. */
  retryable: boolean;
}

function settled(key: string): WritingSourceRefusal {
  return { key, retryable: false };
}

const BUSY: WritingSourceRefusal = { key: 'writing.sourceRefusal.busy', retryable: true };

/** Refusals that name their cause, by the code the API sends. */
const NAMED: Readonly<Record<string, WritingSourceRefusal>> = {
  writing_document_quota: settled('writing.sourceRefusal.documentLimit'),
  writing_storage_quota: settled('writing.sourceRefusal.storageLimit'),
  writing_file_too_large: settled('writing.sourceRefusal.tooLarge'),
  writing_word_package_too_large: settled('writing.sourceRefusal.tooLarge'),
  writing_word_too_many_blocks: settled('writing.sourceRefusal.tooLarge'),
  writing_word_unavailable: settled('writing.sourceRefusal.wordUnavailable'),
  // A file the readers could not decode: its format or its encoding is the cause.
  writing_invalid_encoding: settled('writing.fileError'),
  writing_invalid_file: settled('writing.fileError'),
  writing_unsupported_format: settled('writing.fileError'),
  writing_word_invalid: settled('writing.fileError'),
  writing_word_invalid_text: settled('writing.fileError'),
  writing_word_unsupported: settled('writing.fileError'),
  // Command receipts awaiting their expiry: the same act passes later.
  writing_command_quota: BUSY,
};

/**
 * The cause a refused creation, import or duplicate names, when it names one.
 *
 * @param error - What the request rejected with.
 * @returns The named refusal, or `null` for a failure that names no cause (a lost
 *   answer, a conflict, a server error): the door then says its own failure, never
 *   a guess about the file.
 */
export function writingSourceRefusal(error: unknown): WritingSourceRefusal | null {
  const code = getApiCommandErrorCode(error);
  if (code !== undefined && Object.hasOwn(NAMED, code)) return NAMED[code];
  // The shared limiter answers a bare 429: creations and imports went too fast.
  if (getApiErrorStatus(error) === 429) return BUSY;
  return null;
}

/**
 * Reading the detail a failed API call carries.
 *
 * The backend answers every error with FastAPI's envelope — `{"detail": ...}`
 * — and both HTTP clients surface it the same way: `ApiError` (browser,
 * `@/lib/api-client`) and `ServerApiError` (Server Actions, `@/lib/api-server`)
 * both expose the parsed body on `.data`. Neither wraps it in a `.response`
 * field: that shape belongs to axios, which this app dropped for native fetch.
 *
 * This module is the single place that knows the envelope. It duck-types on
 * `.data` rather than importing either error class, so a Server Action can use
 * it without pulling browser-only code into the server bundle.
 *
 * `detail` has three shapes on the wire:
 * - a plain string — the common case (`ResourceNotFoundError`, `ConflictError`…);
 * - `{"errors": [{"field": ..., "message": ...}]}` — `ConnectorValidationError`;
 * - a list of `{"loc": ..., "msg": ...}` — Pydantic/`StructuredValidationError`;
 * - `{"code": ..., "message": ...}` — a coded refusal (live mode, ADR-299);
 * - `{"error_code": ...}` — a refused command (application commands, training).
 *
 * @module api-error
 */

/** Narrow to an indexable object (arrays included — callers check first). */
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/** Human-readable text of one error entry, whatever key the layer used. */
function entryMessage(entry: unknown): string | undefined {
  if (typeof entry === 'string') {
    return entry.trim() || undefined;
  }
  if (!isRecord(entry)) {
    return undefined;
  }
  const candidate = entry.message ?? entry.msg;
  return typeof candidate === 'string' ? candidate.trim() || undefined : undefined;
}

/** Join the entries that carry a message; `undefined` when none does. */
function joinEntries(entries: readonly unknown[]): string | undefined {
  const messages = entries
    .map(entryMessage)
    .filter((message): message is string => message !== undefined);
  return messages.length > 0 ? messages.join(', ') : undefined;
}

/**
 * Read the human-readable reason out of a parsed error BODY.
 *
 * Used by both HTTP clients to build `ApiError.message`: a `detail` that is a
 * Pydantic list would otherwise be handed to `new Error(...)`, which stringifies
 * it to `[object Object]` — the literal text a user then reads on a refused
 * form.
 *
 * @param data - Parsed response body (anything the server sent).
 * @returns The reason, or `undefined` when the body carries none.
 */
export function readErrorDetail(data: unknown): string | undefined {
  // An Error is not a response body. `ServerApiError` stores the original
  // exception on `.data` when the transport itself failed, and reading its
  // `.message` would surface "fetch failed" to the user instead of the
  // caller's translated fallback.
  if (!isRecord(data) || data instanceof Error) {
    return undefined;
  }

  // `message` first: a few endpoints answer with that key instead of `detail`.
  if (typeof data.message === 'string' && data.message.trim()) {
    return data.message.trim();
  }

  const detail = data.detail;

  if (typeof detail === 'string') {
    return detail.trim() || undefined;
  }
  if (Array.isArray(detail)) {
    return joinEntries(detail);
  }
  if (isRecord(detail) && Array.isArray(detail.errors)) {
    return joinEntries(detail.errors);
  }
  // A coded refusal (`{code, message}`) carries its translated sentence beside
  // the code the caller may prefer to translate itself (`getApiErrorCode`).
  if (isRecord(detail) && typeof detail.message === 'string') {
    return detail.message.trim() || undefined;
  }

  return undefined;
}

/**
 * Extract the server-provided error text from a rejected API call.
 *
 * Returns `undefined` — never a fabricated string — when the failure carries
 * no usable detail (network error, HTML error page, empty body). Call sites
 * keep their own translated fallback:
 *
 * ```ts
 * toast.error(getApiErrorDetail(error) ?? t('settings.connectors.error'));
 * ```
 *
 * @param error - Anything a `catch` block received.
 * @returns The detail text, or `undefined` when there is none.
 */
export function getApiErrorDetail(error: unknown): string | undefined {
  if (!isRecord(error)) {
    return undefined;
  }

  return readErrorDetail((error as { data?: unknown }).data);
}

/**
 * The stable code a refusal names itself with (`detail: { code }`), when any.
 *
 * A coded refusal is translated by the caller (`drive_folder_nested`,
 * `document_managed_by_drive`); a string or a validation list carries none.
 *
 * @param error - Anything a `catch` block received.
 * @returns The code, or `undefined` when the refusal is not coded.
 */
export function getApiErrorCode(error: unknown): string | undefined {
  const code = getApiErrorFields(error)?.code;
  return typeof code === 'string' ? code : undefined;
}

/**
 * The facts a coded refusal carries beside its code (`detail: { code, max_minutes }`).
 *
 * A bound the API enforces travels with the refusal that names it, so the
 * sentence can quote it rather than a number the page would have to guess.
 *
 * @param error - Anything a `catch` block received.
 * @returns The coded refusal's `detail`, or `undefined` when the refusal is not coded.
 */
export function getApiErrorFields(error: unknown): Readonly<Record<string, unknown>> | undefined {
  if (!isRecord(error)) {
    return undefined;
  }
  const data = (error as { data?: unknown }).data;
  if (!isRecord(data) || !isRecord(data.detail)) {
    return undefined;
  }
  const code = data.detail.code;
  return typeof code === 'string' && code.trim() ? data.detail : undefined;
}

/**
 * The code a route guard answers with (403) when the capability its act needs is switched off
 * (`CAPABILITY_DISABLED_ERROR_CODE`, `feature_switches/guard.py`): read through
 * `getApiCommandErrorCode`.
 */
export const CAPABILITY_DISABLED = 'capability_disabled';

/**
 * The code of a service this instance has not set up (`raise_service_not_set_up`, held equal
 * to `SERVICE_NOT_SET_UP_ERROR_CODE` by `test_media_frontend_sync.py`): a retry cannot change
 * the answer, only the operator can, so a page says so and offers no Retry.
 */
export const SERVICE_NOT_SET_UP = 'service_not_set_up';

/**
 * The code of a refusal written in the COMMAND envelope (`detail: { error_code }`),
 * the shape the application-command and training doors answer with
 * (`domains/training/errors.refuse`).
 *
 * Kept apart from `getApiErrorCode` on purpose: its callers translate the
 * `detail.code` family, and are never handed another one unasked.
 *
 * @param error - Anything a `catch` block received.
 * @returns The code, or `undefined` when the refusal names none in that envelope.
 */
export function getApiCommandErrorCode(error: unknown): string | undefined {
  if (!isRecord(error)) {
    return undefined;
  }
  const data = (error as { data?: unknown }).data;
  if (!isRecord(data) || !isRecord(data.detail)) {
    return undefined;
  }
  const code = data.detail.error_code;
  return typeof code === 'string' && code.trim() ? code : undefined;
}

/** A request failed validation solely within this body field, including its nested values. */
export function onlyBodyFieldInvalid(error: unknown, field: string): boolean {
  if (!isRecord(error) || !isRecord(error.data)) return false;
  const details = error.data.detail;
  return (
    Array.isArray(details) &&
    details.length > 0 &&
    details.every(
      issue =>
        isRecord(issue) &&
        Array.isArray(issue.loc) &&
        issue.loc[0] === 'body' &&
        issue.loc[1] === field
    )
  );
}

/**
 * The HTTP status a rejected API call carries, when it carries one.
 *
 * Duck-typed like the rest of this module, so it serves the browser client's
 * `ApiError` without importing it.
 *
 * @param error - Anything a `catch` block received.
 * @returns The status, or `undefined` for a transport failure.
 */
export function getApiErrorStatus(error: unknown): number | undefined {
  const status = isRecord(error) ? error.status : undefined;
  return typeof status === 'number' ? status : undefined;
}

/**
 * The refusals whose `detail` the API translated for the reader (a ceiling, an
 * operator's switch). Any other failure keeps the caller's own sentence: a
 * 404's or a 500's detail is an English fallback nobody should read.
 */
const TRANSLATED_REFUSALS: ReadonlySet<number> = new Set([403, 409]);

/**
 * The sentence to show for a refused mutation.
 *
 * Duck-typed on `.status` like the rest of this module, so it serves the
 * browser client's `ApiError` without importing it.
 *
 * @param error - What the mutation rejected with.
 * @param fallback - The caller's own translated sentence.
 * @returns The server's translated sentence when it carries one, else the fallback.
 */
export function refusalSentence(error: unknown, fallback: string): string {
  const status = getApiErrorStatus(error);
  if (status !== undefined && TRANSLATED_REFUSALS.has(status)) {
    return getApiErrorDetail(error) ?? fallback;
  }
  return fallback;
}

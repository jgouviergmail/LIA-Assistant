import { getApiCommandErrorCode, getApiErrorCode } from '@/lib/api-error';

/**
 * The code a refused training request names itself with.
 *
 * The training doors answer in the command envelope (`detail: { error_code }`,
 * `domains/training/errors.refuse`); a Live start they open answers in the Live
 * one (`detail: { code }`). Both are read here, so a refusal that has words of
 * its own is never shown as the general one.
 *
 * @param error - Anything a `catch` block received.
 * @returns The code, or `undefined` when the refusal names none.
 */
export function trainingRefusalCode(error: unknown): string | undefined {
  return getApiCommandErrorCode(error) ?? getApiErrorCode(error);
}

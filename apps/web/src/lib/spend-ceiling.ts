/**
 * A spend ceiling's refusal, worded from its code (ADR-272).
 *
 * The server names a refusal by a spend ceiling with a stable code and sends
 * technical English beside it (the limit's name, for the logs). The sentence
 * lives here, in six languages, and it is the same whichever road the refusal
 * took: a refused POST, or an error event before or during the turn. The
 * instance's daily pause is not the account's limit: « contact your
 * administrator » is wrong when the whole deployment waits for the next UTC
 * day, so each ceiling has its own sentence.
 */

/** The account reached one of its own limits. */
export const USAGE_LIMIT_EXCEEDED = 'usage_limit_exceeded';

/** The instance reached its daily budget: nothing is wrong with the account. */
export const INSTANCE_BUDGET_EXHAUSTED = 'instance_budget_exhausted';

/** The chat sentence each ceiling's refusal is read in, by the server's code. */
export const CEILING_MESSAGE_KEYS = {
  [USAGE_LIMIT_EXCEEDED]: 'errors.chat.usage_limit_exceeded',
  [INSTANCE_BUDGET_EXHAUSTED]: 'errors.chat.instance_budget_exhausted',
} as const;

/** A code the server names a spend ceiling by. */
export type CeilingCode = keyof typeof CEILING_MESSAGE_KEYS;

/**
 * The translation key a ceiling's refusal is read in.
 *
 * @param code - The `error_code` a refusal carries, whatever it holds.
 * @returns The key, or undefined when the code names no spend ceiling.
 */
export function ceilingMessageKey(code: unknown): string | undefined {
  return typeof code === 'string' && Object.hasOwn(CEILING_MESSAGE_KEYS, code)
    ? CEILING_MESSAGE_KEYS[code as CeilingCode]
    : undefined;
}

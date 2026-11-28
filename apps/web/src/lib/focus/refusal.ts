/**
 * What a Focus refusal says about itself, and what an invitation became.
 *
 * The Focus API refuses with a stable code (`detail: { error_code }`) and no
 * wording: the client translates it. Until this module the client dropped the
 * code and printed one generic sentence, so inviting the same person twice read
 * as a breakdown when it is a plain rule.
 */

import { getApiCommandErrorCode } from '@/lib/api-error';

/**
 * The code a Focus refusal names itself with, read through the one door that
 * knows the command envelope (`lib/api-error`).
 *
 * @param error - Anything a `catch` block received.
 * @returns The code, or `null` when the failure carries none (a lost answer, a
 *   refusal from another layer).
 */
export function focusRefusalCode(error: unknown): string | null {
  return getApiCommandErrorCode(error) ?? null;
}

/**
 * What became of one invitation, as the row of the invited person states it.
 *
 * - `sent`: the server acknowledged it.
 * - `used`: this person already received an invitation to this session; the
 *   server never renews one that was declined, left or left to expire.
 * - `unavailable`: they are not connected to every participant.
 * - `limit`: no invitation is left to give.
 * - `failed`: anything else, a lost answer included; the act may be tried again.
 */
export type InviteOutcome = 'sent' | 'used' | 'unavailable' | 'limit' | 'failed';

const REFUSED_INVITES: Readonly<Record<string, InviteOutcome>> = {
  focus_invitation_already_used: 'used',
  focus_shared_unavailable: 'unavailable',
  focus_invitation_limit: 'limit',
};

/**
 * The outcome of an invitation from the command's answer.
 *
 * @param accepted - Whether the server acknowledged the command.
 * @param refusal - The refusal's code when it did not, or `null`.
 * @returns The outcome; an unknown code is a plain failure, never a guess.
 */
export function inviteOutcome(accepted: boolean, refusal: string | null): InviteOutcome {
  if (accepted) return 'sent';
  return (refusal && REFUSED_INVITES[refusal]) || 'failed';
}

/** An outcome after which inviting that person again cannot succeed. */
export function inviteIsSettled(outcome: InviteOutcome | undefined): boolean {
  return outcome === 'sent' || outcome === 'used' || outcome === 'unavailable';
}

import { describe, expect, it } from 'vitest';
import { focusRefusalCode, inviteIsSettled, inviteOutcome } from '../refusal';

/** The shape `ApiError` gives a refused Focus write: the parsed body under `data`. */
function refused(detail: unknown) {
  return { status: 409, data: { detail } };
}

describe('the code a Focus refusal names itself with', () => {
  it('is read from the refusal the API sends', () => {
    expect(focusRefusalCode(refused({ error_code: 'focus_invitation_already_used' }))).toBe(
      'focus_invitation_already_used'
    );
  });

  it.each([
    ['a refusal worded by another layer', refused('Not found')],
    ['a detail that names no code', refused({ reason: 'nope' })],
    ['a code that is not a string', refused({ error_code: 409 })],
    ['a blank code', refused({ error_code: '  ' })],
    ['a lost answer', new Error('network')],
    ['nothing at all', undefined],
  ])('is null for %s, never a guess', (_label, error) => {
    expect(focusRefusalCode(error)).toBeNull();
  });
});

describe('what became of an invitation', () => {
  it('is sent when the server acknowledged it, whatever an earlier refusal said', () => {
    expect(inviteOutcome(true, null)).toBe('sent');
    expect(inviteOutcome(true, 'focus_invitation_already_used')).toBe('sent');
  });

  it('says the rule that refused it', () => {
    expect(inviteOutcome(false, 'focus_invitation_already_used')).toBe('used');
    expect(inviteOutcome(false, 'focus_shared_unavailable')).toBe('unavailable');
    expect(inviteOutcome(false, 'focus_invitation_limit')).toBe('limit');
  });

  it('is a plain failure for a lost answer or a code this build does not know', () => {
    expect(inviteOutcome(false, null)).toBe('failed');
    expect(inviteOutcome(false, 'focus_revision_conflict')).toBe('failed');
  });

  it('closes the act only when asking again cannot succeed', () => {
    expect(inviteIsSettled('sent')).toBe(true);
    expect(inviteIsSettled('used')).toBe(true);
    expect(inviteIsSettled('unavailable')).toBe(true);
    // A limit may lift and a lost answer may be retried: the act stays offered.
    expect(inviteIsSettled('limit')).toBe(false);
    expect(inviteIsSettled('failed')).toBe(false);
    expect(inviteIsSettled(undefined)).toBe(false);
  });
});

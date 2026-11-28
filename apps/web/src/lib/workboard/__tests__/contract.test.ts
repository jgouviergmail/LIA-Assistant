/**
 * What a ticket's contract says on screen (lot 29b).
 *
 * Each test is a way the panel could mislead: a decision the backend added shown
 * as a raw key, a point with an unknown status painted as kept, a « not
 * verified » that hides WHY when the reason is one the person can act on.
 */
import { describe, expect, it } from 'vitest';

import {
  criterionStatus,
  hasContract,
  metCount,
  verdictHeadline,
  waitsOn,
} from '@/lib/workboard/contract';
import type { ContractVerdict } from '@/types/workboard';

function verdict(over: Partial<ContractVerdict> = {}): ContractVerdict {
  return {
    outcome: 'unmet',
    criteria: [
      { text: 'The venue is booked', status: 'met', evidence: 'Booking confirmed' },
      { text: 'Paul has the list', status: 'missing', evidence: 'No e-mail to Paul' },
    ],
    question: '',
    reason: null,
    passes: 0,
    ...over,
  };
}

describe('whether a ticket carries a contract', () => {
  it('does when its owner wrote at least one point', () => {
    expect(hasContract({ done_when: '- The venue is booked' })).toBe(true);
  });

  it.each([null, '', '   \n  '])('does not for %j', text => {
    expect(hasContract({ done_when: text })).toBe(false);
  });
});

describe('what the verdict says first', () => {
  it.each([
    ['met', 'workboard.contract.verdict.met'],
    ['retry', 'workboard.contract.verdict.retry'],
    ['unmet', 'workboard.contract.verdict.unmet'],
    ['blocked', 'workboard.contract.verdict.blocked'],
  ])('words the decision « %s »', (outcome, key) => {
    expect(verdictHeadline(verdict({ outcome })).key).toBe(key);
  });

  it('counts the points kept, for the sentences that name them', () => {
    expect(verdictHeadline(verdict()).values).toMatchObject({ met: 1, total: 2 });
  });

  it('names the pass an automatic retry is on', () => {
    expect(verdictHeadline(verdict({ outcome: 'retry', passes: 2 })).values).toMatchObject({
      pass: 2,
    });
  });

  it.each([
    ['quota', 'workboard.contract.unverified.quota'],
    ['changed', 'workboard.contract.unverified.changed'],
    ['judge_failed', 'workboard.contract.unverified.failed'],
    ['malformed', 'workboard.contract.unverified.failed'],
    ['record_unreadable', 'workboard.contract.unverified.failed'],
  ])('says why nothing was judged: « %s »', (reason, key) => {
    expect(verdictHeadline(verdict({ outcome: 'unverified', criteria: [], reason })).key).toBe(key);
  });

  it('falls back to the plain « not verified » for a reason it does not know', () => {
    expect(
      verdictHeadline(verdict({ outcome: 'unverified', criteria: [], reason: 'something' })).key
    ).toBe('workboard.contract.unverified.failed');
  });

  it('reads a decision it does not know as « not verified », never as kept', () => {
    expect(verdictHeadline(verdict({ outcome: 'something' })).key).toBe(
      'workboard.contract.unverified.failed'
    );
  });
});

describe('what one point shows', () => {
  it.each(['met', 'missing', 'blocked'] as const)('keeps the status « %s »', status => {
    expect(criterionStatus(status)).toBe(status);
  });

  it('reads an unknown status as missing: a point nobody proved is not kept', () => {
    expect(criterionStatus('something')).toBe('missing');
  });

  it('counts only the points kept', () => {
    expect(metCount(verdict())).toBe(1);
    expect(metCount(verdict({ criteria: [] }))).toBe(0);
  });
});

describe('how many open tickets a card waits on', () => {
  it('reads the exact aggregate the page carries', () => {
    expect(waitsOn({ id: 'b', status: 'todo' }, { b: 2 })).toBe(2);
  });

  it('waits on nothing when the page says nothing of it', () => {
    expect(waitsOn({ id: 'b', status: 'todo' }, {})).toBe(0);
    expect(waitsOn({ id: 'b', status: 'todo' }, undefined)).toBe(0);
  });

  it('says nothing on a closed ticket: it is not waiting for anything', () => {
    expect(waitsOn({ id: 'b', status: 'done' }, { b: 2 })).toBe(0);
  });
});

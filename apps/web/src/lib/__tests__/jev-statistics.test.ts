/**
 * What a JEV threshold concludes, read from the buckets alone (ADR-374).
 *
 * The backend files a confidence at floor(score × 100) and a margin's judgement at its
 * distance to certainty, ceil(min(p, 1 − p) × 100) (`jev_gates.judgement_bucket`). A
 * confidence then concludes from bucket t × 100 up, a margin up to bucket m × 100 —
 * exactly, which `test_a_bucket_concludes_exactly_when_its_score_passes` proves on the
 * server. These are the screen's twin of that rule.
 */
import { describe, expect, it } from 'vitest';
import {
  agreementBands,
  bucketConcludes,
  comparedAgreement,
  concludedShare,
  thresholdBands,
} from '@/lib/jev-statistics';

function buckets(entries: Record<number, number>): number[] {
  const list = new Array<number>(101).fill(0);
  for (const [bucket, count] of Object.entries(entries)) list[Number(bucket)] = count;
  return list;
}

describe('bucketConcludes', () => {
  it('concludes a confidence from its threshold up, inclusively', () => {
    expect(bucketConcludes('choice_concentration', 80, 0.8)).toBe(true);
    expect(bucketConcludes('choice_concentration', 79, 0.8)).toBe(false);
    expect(bucketConcludes('choice_confidence', 100, 1)).toBe(true);
  });

  it('concludes a margin up to its threshold, inclusively', () => {
    expect(bucketConcludes('margin', 16, 0.16)).toBe(true);
    expect(bucketConcludes('margin', 17, 0.16)).toBe(false);
    expect(bucketConcludes('margin', 0, 0.02)).toBe(true);
  });

  it('holds a probability from its threshold up, across the whole range', () => {
    expect(bucketConcludes('probability', 35, 0.35)).toBe(true);
    expect(bucketConcludes('probability', 34, 0.35)).toBe(false);
    // The two ends: at 0 every judgement holds, at 1 only a certain one.
    expect(bucketConcludes('probability', 0, 0)).toBe(true);
    expect(bucketConcludes('probability', 99, 1)).toBe(false);
    expect(bucketConcludes('probability', 100, 1)).toBe(true);
  });

  it('reads a threshold at the hundredth whatever its floating-point spelling', () => {
    // 0.29 * 100 is 28.999999999999996 in floating point.
    expect(bucketConcludes('choice_confidence', 29, 0.29)).toBe(true);
    expect(bucketConcludes('margin', 29, 0.29)).toBe(true);
  });
});

describe('concludedShare', () => {
  it('counts what concludes at the threshold over every judgement', () => {
    const counts = buckets({ 50: 1, 79: 2, 80: 3, 100: 4 });
    expect(concludedShare('choice_confidence', counts, 0.8)).toEqual({ concluded: 7, total: 10 });
    expect(concludedShare('choice_confidence', counts, 0.81)).toEqual({ concluded: 4, total: 10 });
  });

  it('counts a margin from certainty outward', () => {
    const counts = buckets({ 0: 5, 16: 1, 17: 2, 50: 2 });
    expect(concludedShare('margin', counts, 0.16)).toEqual({ concluded: 6, total: 10 });
  });

  it('says nothing concluded when nothing was judged', () => {
    expect(concludedShare('choice_confidence', buckets({}), 0.8)).toEqual({
      concluded: 0,
      total: 0,
    });
  });
});

describe('comparedAgreement', () => {
  // Unapplied answers the existing processing decided itself, by the bucket JEV scored them in.
  const agreement = {
    agreed: buckets({ 95: 4, 90: 3, 70: 1 }),
    disagreed: buckets({ 90: 1, 70: 5 }),
  };

  it('reads, among what a threshold would let through, what the existing processing confirmed', () => {
    expect(comparedAgreement('choice_confidence', agreement, 0.9)).toEqual({
      agreed: 7,
      compared: 8,
      total: 14,
    });
    // Lowering the threshold lets in the answers that mostly disagreed.
    expect(comparedAgreement('choice_confidence', agreement, 0.7)).toEqual({
      agreed: 8,
      compared: 14,
      total: 14,
    });
  });

  it('says nothing was compared at a threshold above every compared answer', () => {
    expect(comparedAgreement('choice_confidence', agreement, 0.96)).toEqual({
      agreed: 0,
      compared: 0,
      total: 14,
    });
  });

  it('reads a margin from certainty outward', () => {
    const lines = { agreed: buckets({ 1: 6, 30: 1 }), disagreed: buckets({ 30: 3 }) };
    expect(comparedAgreement('margin', lines, 0.16)).toEqual({ agreed: 6, compared: 6, total: 10 });
    expect(comparedAgreement('margin', lines, 0.3)).toEqual({ agreed: 7, compared: 10, total: 10 });
  });
});

describe('agreementBands', () => {
  it('folds the compared answers into the bands of the judgements, most conclusive first', () => {
    const bands = agreementBands('choice_confidence', {
      agreed: buckets({ 100: 2, 85: 1 }),
      disagreed: buckets({ 84: 3, 3: 1 }),
    });
    expect(bands).toHaveLength(10);
    expect(bands[0]).toEqual({ from: 0.9, to: 1, agreed: 2, disagreed: 0 });
    expect(bands[1]).toEqual({ from: 0.8, to: 0.89, agreed: 1, disagreed: 3 });
    expect(bands[9]).toEqual({ from: 0, to: 0.09, agreed: 0, disagreed: 1 });
  });

  it("shares the judgements' own bands for a margin", () => {
    const counts = { agreed: buckets({ 0: 1, 16: 2 }), disagreed: buckets({ 17: 3, 50: 4 }) };
    const judged = thresholdBands('margin', buckets({}), 0.16);
    const compared = agreementBands('margin', counts);
    expect(compared.map(band => [band.from, band.to])).toEqual(
      judged.map(band => [band.from, band.to])
    );
    expect(compared[3]).toEqual({ from: 0.15, to: 0.19, agreed: 2, disagreed: 3 });
  });
});

describe('thresholdBands', () => {
  it('folds a confidence into ten bands, most confident first, split at the threshold', () => {
    const bands = thresholdBands(
      'choice_confidence',
      buckets({ 100: 1, 85: 2, 84: 3, 3: 4 }),
      0.85
    );
    expect(bands).toHaveLength(10);
    expect(bands[0]).toEqual({ from: 0.9, to: 1, concludes: 1, handsBack: 0 });
    expect(bands[1]).toEqual({ from: 0.8, to: 0.89, concludes: 2, handsBack: 3 });
    expect(bands[9]).toEqual({ from: 0, to: 0.09, concludes: 0, handsBack: 4 });
    expect(bands.reduce((sum, band) => sum + band.concludes + band.handsBack, 0)).toBe(10);
  });

  it('folds a margin into ten bands of distance, closest to certainty first', () => {
    const bands = thresholdBands('margin', buckets({ 0: 1, 16: 2, 17: 3, 50: 4 }), 0.16);
    expect(bands).toHaveLength(10);
    expect(bands[0]).toEqual({ from: 0, to: 0.04, concludes: 1, handsBack: 0 });
    expect(bands[3]).toEqual({ from: 0.15, to: 0.19, concludes: 2, handsBack: 3 });
    expect(bands[9]).toEqual({ from: 0.45, to: 0.5, concludes: 0, handsBack: 4 });
  });
});

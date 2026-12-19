/**
 * What a JEV threshold concludes, read from the buckets the server counted (ADR-374).
 *
 * The server files a confidence at `floor(score × 100)` and a margin's judgement at its
 * distance to a certain answer, `ceil(min(p, 1 − p) × 100)` (`jev_gates.judgement_bucket`).
 * With those buckets a confidence concludes from bucket `t × 100` up and a margin up to
 * bucket `m × 100`, exactly: the screen computes the share a slider position concludes
 * without asking the server, and agrees with it at every threshold the slider offers.
 * A probability (ADR-415) is filed and read like a confidence: its condition holds from
 * bucket `t × 100` up.
 *
 * An answer that was not applied is filed in the same bucket, beside what the existing
 * processing then decided (`jev_fallback_agreement`): what a slider position would let
 * through is read against that decision the same way. Each answer counts at its own score,
 * even when another answer or another gate of the same call held the call back: a
 * precision by score, not what the call would then have applied.
 */
import type { JevGateAgreement, JevGateKind } from '@/types/jev';

/** One band of buckets, split at the threshold being read. */
export interface ThresholdBand {
  /** Lowest score (a confidence) or distance (a margin) the band holds. */
  from: number;
  /** Highest one, inclusive. */
  to: number;
  concludes: number;
  handsBack: number;
}

/** One band of buckets of the unapplied answers the existing processing decided. */
export interface AgreementBand {
  from: number;
  to: number;
  agreed: number;
  disagreed: number;
}

/** A threshold as the integer hundredth the buckets count in. */
function hundredths(threshold: number): number {
  return Math.round(threshold * 100);
}

/** Whether a judgement in `bucket` concludes at `threshold` — the server's own rule. */
export function bucketConcludes(kind: JevGateKind, bucket: number, threshold: number): boolean {
  return kind === 'margin' ? bucket <= hundredths(threshold) : bucket >= hundredths(threshold);
}

/** How many judgements conclude at `threshold`, out of how many were judged. */
export function concludedShare(
  kind: JevGateKind,
  buckets: readonly number[],
  threshold: number
): { concluded: number; total: number } {
  let concluded = 0;
  let total = 0;
  buckets.forEach((count, bucket) => {
    total += count;
    if (bucketConcludes(kind, bucket, threshold)) concluded += count;
  });
  return { concluded, total };
}

/**
 * Among the unapplied answers a threshold would let through, how many the existing processing
 * confirmed; `total` is every compared answer of the window, whatever the threshold.
 */
export function comparedAgreement(
  kind: JevGateKind,
  agreement: JevGateAgreement,
  threshold: number
): { agreed: number; compared: number; total: number } {
  let agreed = 0;
  let compared = 0;
  let total = 0;
  agreement.agreed.forEach((confirmed, bucket) => {
    const count = confirmed + (agreement.disagreed[bucket] ?? 0);
    total += count;
    if (bucketConcludes(kind, bucket, threshold)) {
      agreed += confirmed;
      compared += count;
    }
  });
  return { agreed, compared, total };
}

/**
 * The ten bands of the buckets a gate can reach, as bucket ranges, the most conclusive
 * first: confidences from 1.00 down by tenths, distances from certainty (0.00) out by
 * twentieths.
 */
function bandRanges(kind: JevGateKind): { low: number; high: number }[] {
  const width = kind === 'margin' ? 5 : 10;
  const last = kind === 'margin' ? 50 : 100;
  return Array.from({ length: 10 }, (_, index) => {
    const band = kind === 'margin' ? index : 9 - index;
    const low = band * width;
    return { low, high: band === 9 ? last : low + width - 1 };
  });
}

/** The judgements of each band, split at the threshold being read. */
export function thresholdBands(
  kind: JevGateKind,
  buckets: readonly number[],
  threshold: number
): ThresholdBand[] {
  return bandRanges(kind).map(({ low, high }) => {
    let concludes = 0;
    let handsBack = 0;
    for (let bucket = low; bucket <= high; bucket += 1) {
      const count = buckets[bucket] ?? 0;
      if (bucketConcludes(kind, bucket, threshold)) concludes += count;
      else handsBack += count;
    }
    return { from: low / 100, to: high / 100, concludes, handsBack };
  });
}

/** The compared answers of each band of the judgements: confirmed, or decided otherwise. */
export function agreementBands(kind: JevGateKind, agreement: JevGateAgreement): AgreementBand[] {
  return bandRanges(kind).map(({ low, high }) => {
    let agreed = 0;
    let disagreed = 0;
    for (let bucket = low; bucket <= high; bucket += 1) {
      agreed += agreement.agreed[bucket] ?? 0;
      disagreed += agreement.disagreed[bucket] ?? 0;
    }
    return { from: low / 100, to: high / 100, agreed, disagreed };
  });
}

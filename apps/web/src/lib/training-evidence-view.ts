import type { TFunction } from 'i18next';
import type { TrainingEvidence } from '@/types/training';

/** The readable limits of a voice passage travel with it on screen and in mail. */
export function liveEvidenceLabel(piece: TrainingEvidence, t: TFunction): string {
  if (!piece.live) return '';
  return [
    t(`theatre.live.extent.${piece.live.status}`),
    t(`theatre.live.finality.${piece.live.finality}`),
    piece.speaker === 'actor' ? t(`theatre.live.playback.${piece.live.playback}`) : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

/**
 * Where a conversation says a reply was written without its beginning, which its model's window
 * could not hold: once, on the first such reply. -1 when every reply read the whole exchange.
 */
export function firstWindowedReply(evidence: readonly TrainingEvidence[]): number {
  return evidence.findIndex(piece => (piece.omitted_turns ?? 0) > 0);
}

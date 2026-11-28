import type { TrainingEvidence } from '@/types/training';

/** Provider finality and heard partner audio are required for a spoken practice passage. */
export function admittedLanguageEvidence(piece: TrainingEvidence): boolean {
  const live = piece.live;
  return (
    !live ||
    (live.status === 'complete' &&
      live.finality === 'provider_turn_complete' &&
      (piece.speaker === 'person' || live.playback === 'played'))
  );
}

export function languagePassage(evidence: TrainingEvidence[]): boolean {
  const replaced = new Set(evidence.map(piece => piece.confirmed_from).filter(Boolean));
  return (
    evidence.length > 0 &&
    evidence.every(piece => replaced.has(piece.id) || admittedLanguageEvidence(piece))
  );
}

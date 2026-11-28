/**
 * What a language session offers at each moment, read from the session alone (ADR-396).
 *
 * The same rules as the server's admission: a card is prepared before a carded session starts,
 * help runs while a written session runs (a spoken one only while paused), a translation needs
 * a partner line the learner was shown, a debrief needs the learner's own words. The server
 * stays the authority; these rules only decide what the screen offers.
 */
import { admittedLanguageEvidence, languagePassage } from '@/lib/training-language';
import type {
  CefrLevel,
  DebriefRecord,
  ImmersionProfile,
  InlineNote,
  LanguageActivity,
} from '@/types/language';
import type { TrainingAttempt, TrainingEvidence } from '@/types/training';

/** CEFR levels in order. */
export const CEFR_LEVELS: readonly CefrLevel[] = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'];

/** Activities whose session starts from a situation card the coach prepares. */
export const CARDED: ReadonlySet<LanguageActivity> = new Set(['situation', 'custom', 'review']);

type Session = Pick<
  TrainingAttempt,
  | 'phase'
  | 'modality'
  | 'preparation'
  | 'evidence'
  | 'card'
  | 'drill'
  | 'drill_answers'
  | 'inline_notes'
  | 'debriefs'
>;

export type SessionStep = 'prepare' | 'ready' | 'practise' | 'debrief' | 'closed';

/** The session's frozen profile; every language session carries one. */
export function sessionProfile(attempt: Pick<TrainingAttempt, 'preparation'>) {
  return attempt.preparation.immersion ?? null;
}

function unprepared(profile: ImmersionProfile, attempt: Session): boolean {
  if (profile.activity === 'drill') return !attempt.drill;
  return CARDED.has(profile.activity) && !attempt.card;
}

/** Where the session stands, as the screen walks the learner through it. */
export function sessionStep(attempt: Session): SessionStep {
  const profile = sessionProfile(attempt);
  if (attempt.phase === 'preparing')
    return profile && unprepared(profile, attempt) ? 'prepare' : 'ready';
  if (attempt.phase === 'review') return 'debrief';
  if (attempt.phase === 'closed') return 'closed';
  return 'practise';
}

/** The dialogue as the coach reads it: a confirmed restatement replaces its caption. */
export function admittedDialogue(evidence: TrainingEvidence[]): TrainingEvidence[] {
  const restated = new Map(
    evidence.filter(piece => piece.confirmed_from).map(piece => [piece.confirmed_from, piece])
  );
  const present = new Set(evidence.map(piece => piece.id));
  return evidence
    .filter(piece => !(piece.confirmed_from && present.has(piece.confirmed_from)))
    .map(piece => restated.get(piece.id) ?? piece)
    .filter(admittedLanguageEvidence);
}

/** Whether the coach can help now, and whether there is a partner line to translate. */
export function helpOffer(attempt: Session): { available: boolean; translate: boolean } {
  const profile = sessionProfile(attempt);
  const running =
    attempt.phase === 'paused' ||
    (attempt.phase === 'practising' && attempt.modality === 'written');
  const available = Boolean(profile) && profile?.activity !== 'drill' && running;
  const translate =
    available && admittedDialogue(attempt.evidence).some(piece => piece.speaker === 'actor');
  return { available, translate };
}

/** A debrief reads the learner's own words, once the session has stopped. */
export function canDebrief(attempt: Session): boolean {
  const profile = sessionProfile(attempt);
  return (
    attempt.phase === 'review' &&
    profile !== null &&
    profile.activity !== 'drill' &&
    admittedDialogue(attempt.evidence).some(piece => piece.speaker === 'person')
  );
}

export type TurnAction = 'retry' | 'correct';

/**
 * What one turn of a stopped exchange offers: a new session replaying everything up to it, once
 * every line so far was admitted; and, under a spoken line of the learner's own that nobody
 * restated yet, saying what it meant (paused or under review, never once closed).
 *
 * @param attempt - The session.
 * @param index - The turn's position in the dialogue.
 * @param settled - Whether the exchange may be acted on (`exchangeSettled`).
 * @returns The actions, in the order the menu lists them.
 */
export function turnActions(
  attempt: Pick<Session, 'phase' | 'evidence'>,
  index: number,
  settled: boolean
): TurnAction[] {
  if (!settled) return [];
  const piece = attempt.evidence[index];
  const actions: TurnAction[] = [];
  if (languagePassage(attempt.evidence.slice(0, index + 1))) actions.push('retry');
  if (restatable(piece, attempt)) actions.push('correct');
  return actions;
}

function restatable(piece: TrainingEvidence, attempt: Pick<Session, 'phase' | 'evidence'>) {
  const open = attempt.phase === 'paused' || attempt.phase === 'review';
  const restated = attempt.evidence.some(item => item.confirmed_from === piece.id);
  return open && Boolean(piece.live) && piece.speaker === 'person' && !restated;
}

/**
 * Whether the coach may grade an exercise set's translations: the answers are in (the set is
 * under review) and one translation at least waits for its verdict. One paid request.
 */
export function coachAwaited(attempt: Pick<Session, 'phase' | 'drill_answers'>): boolean {
  return (
    attempt.phase === 'review' &&
    (attempt.drill_answers ?? []).some(
      answer => answer.grade === 'pending' && answer.verdict === null
    )
  );
}

/** Each private note, under the learner turn it corrects. */
export function notesByTurn(attempt: Pick<Session, 'inline_notes'>): Map<string, InlineNote> {
  return new Map((attempt.inline_notes ?? []).map(note => [note.evidence_id, note]));
}

/** The newest debrief of the session, if any. */
export function latestDebrief(attempt: Pick<Session, 'debriefs'>): DebriefRecord | null {
  const debriefs = attempt.debriefs ?? [];
  return debriefs.length ? debriefs[debriefs.length - 1] : null;
}

export type LevelFit = 'below' | 'match' | 'stretch' | 'above';

/** Where a situation's entry level stands against the declared one; one step up is the stretch. */
export function levelFit(declared: CefrLevel, entry: CefrLevel): LevelFit {
  const gap = CEFR_LEVELS.indexOf(entry) - CEFR_LEVELS.indexOf(declared);
  if (gap < 0) return 'below';
  if (gap === 0) return 'match';
  return gap === 1 ? 'stretch' : 'above';
}

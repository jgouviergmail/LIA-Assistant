import { describe, expect, it } from 'vitest';
import {
  admittedDialogue,
  canDebrief,
  helpOffer,
  latestDebrief,
  levelFit,
  notesByTurn,
  coachAwaited,
  sessionStep,
  turnActions,
} from '../session';
import type { DebriefRecord, DrillAnswer, ImmersionProfile } from '@/types/language';
import type { TrainingAttempt, TrainingEvidence, TrainingPhase } from '@/types/training';
import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';

const PROFILE: ImmersionProfile = {
  language: 'it',
  variant: 'it-IT',
  level: 'B1',
  explanation: 'fr',
  activity: 'situation',
  situation: 'change_ticket',
  custom: null,
  npc: null,
  corrections: 'after',
  review_targets: [],
  focus: '',
  goals: '',
};

function turn(speaker: 'person' | 'actor', id: string, extra: Partial<TrainingEvidence> = {}) {
  return {
    id,
    sequence: 1,
    speaker,
    provenance: speaker === 'person' ? 'typed' : 'generated',
    text: `${speaker} ${id}`,
    created_at: '2026-11-19T10:00:00Z',
    ...extra,
  } satisfies TrainingEvidence;
}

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

function session(overrides: Partial<Session> & { profile?: Partial<ImmersionProfile> } = {}) {
  const { profile, ...rest } = overrides;
  const base: Session = {
    phase: 'practising' as TrainingPhase,
    modality: 'written',
    preparation: { ...EMPTY_TRAINING_PREPARATION, immersion: { ...PROFILE, ...profile } },
    evidence: [],
    card: null,
    drill: null,
    drill_answers: [],
    inline_notes: [],
    debriefs: [],
  };
  return { ...base, ...rest };
}

const CARD = {
  partner_name: 'Marco',
  partner_role: 'Guichetier',
  setting: 'La gare',
  objectives: ['a', 'b'],
  vocabulary: [],
  culture: ['c'],
  starter: '',
};

describe('sessionStep', () => {
  it('asks for a card before a carded session can start, and not before an encounter', () => {
    expect(sessionStep(session({ phase: 'preparing' }))).toBe('prepare');
    expect(sessionStep(session({ phase: 'preparing', card: CARD }))).toBe('ready');
    const encounter = session({
      phase: 'preparing',
      profile: { activity: 'encounter', situation: null, npc: 'keeper.cafe' },
    });
    expect(sessionStep(encounter)).toBe('ready');
  });

  it('follows the phases once the session has started', () => {
    expect(sessionStep(session({ phase: 'paused' }))).toBe('practise');
    expect(sessionStep(session({ phase: 'review' }))).toBe('debrief');
    expect(sessionStep(session({ phase: 'closed' }))).toBe('closed');
  });
});

describe('helpOffer', () => {
  it('helps a written session while it runs and translates only what the partner said', () => {
    expect(helpOffer(session())).toEqual({ available: true, translate: false });
    const answered = session({ evidence: [turn('person', 'p'), turn('actor', 'a')] });
    expect(helpOffer(answered)).toEqual({ available: true, translate: true });
  });

  it('helps a spoken session only while it is paused, and never an exercise set', () => {
    expect(helpOffer(session({ modality: 'live' })).available).toBe(false);
    expect(helpOffer(session({ modality: 'live', phase: 'paused' })).available).toBe(true);
    const drill = session({ profile: { activity: 'drill', situation: null, focus: 'x' } });
    expect(helpOffer(drill).available).toBe(false);
    expect(helpOffer(session({ phase: 'review' })).available).toBe(false);
  });

  it('never translates a partner line the learner has not been shown', () => {
    const unplayed = turn('actor', 'a', {
      provenance: 'transcribed',
      live: {
        session_id: 's',
        generation: 1,
        segment_id: 'g',
        sequence: 1,
        status: 'complete',
        finality: 'provider_turn_complete',
        playback: 'not_played',
      },
    });
    expect(helpOffer(session({ phase: 'paused', evidence: [unplayed] })).translate).toBe(false);
  });
});

describe('canDebrief', () => {
  it('needs the review phase and the learner own words', () => {
    expect(canDebrief(session({ phase: 'review' }))).toBe(false);
    expect(canDebrief(session({ phase: 'review', evidence: [turn('person', 'p')] }))).toBe(true);
    expect(canDebrief(session({ evidence: [turn('person', 'p')] }))).toBe(false);
  });

  it('never debriefs an exercise set', () => {
    const drill = session({
      phase: 'review',
      evidence: [turn('person', 'p')],
      profile: { activity: 'drill', situation: null, focus: 'x' },
    });
    expect(canDebrief(drill)).toBe(false);
  });
});

describe('admittedDialogue', () => {
  it('reads a confirmed restatement in place of its caption', () => {
    const caption = turn('person', 'c', {
      provenance: 'transcribed',
      live: {
        session_id: 's',
        generation: 1,
        segment_id: 'g',
        sequence: 1,
        status: 'partial',
        finality: 'client_quiet',
        playback: 'unknown',
      },
    });
    const restated = turn('person', 'r', { confirmed_from: 'c' });
    expect(admittedDialogue([caption, restated]).map(piece => piece.id)).toEqual(['r']);
  });
});

describe('notesByTurn and latestDebrief', () => {
  it('finds each note under the turn it corrects', () => {
    const note = { evidence_id: 'p', quote: 'Io voglio', correction: 'Vorrei', explanation: 'x' };
    expect(notesByTurn(session({ inline_notes: [note] })).get('p')).toEqual(note);
  });

  it('shows the newest debrief', () => {
    const record = (id: string): DebriefRecord => ({
      execution_id: id,
      created_at: '2026-11-19T10:00:00Z',
      evidence_ids: [],
      evidence_revision: 1,
      added_entry_ids: [],
      existing_entry_ids: [],
      skipped_entries: 0,
      debrief: {
        summary: 'x',
        objectives: [],
        strengths: [],
        corrections: [],
        upgrades: [],
        vocabulary: [],
        grammar_focus: null,
        culture_note: '',
        reuse: [],
        next_steps: ['x'],
        challenge: 'right',
      },
    });
    expect(latestDebrief(session({ debriefs: [record('1'), record('2')] }))?.execution_id).toBe(
      '2'
    );
    expect(latestDebrief(session())).toBeNull();
  });
});

describe('levelFit', () => {
  it('places a situation against the declared level, one step above being the stretch', () => {
    expect(levelFit('B1', 'A2')).toBe('below');
    expect(levelFit('B1', 'B1')).toBe('match');
    expect(levelFit('B1', 'B2')).toBe('stretch');
    expect(levelFit('B1', 'C1')).toBe('above');
  });
});

describe('turnActions', () => {
  const spoken = (id: string, extra: Partial<TrainingEvidence> = {}) =>
    turn('person', id, {
      provenance: 'transcribed',
      live: {
        session_id: 's',
        generation: 1,
        segment_id: id,
        sequence: 1,
        status: 'partial',
        finality: 'client_quiet',
        playback: 'unknown',
      },
      ...extra,
    });

  it('offers nothing while the exchange is not settled', () => {
    expect(
      turnActions(session({ phase: 'review', evidence: [turn('person', 'p')] }), 0, false)
    ).toEqual([]);
  });

  it('replays from a turn when every line up to it was admitted', () => {
    const typed = session({ phase: 'review', evidence: [turn('person', 'p'), turn('actor', 'a')] });

    expect(turnActions(typed, 1, true)).toEqual(['retry']);
  });

  it('offers to say what a spoken line meant, until it was restated', () => {
    const caption = spoken('c');
    const paused = session({ phase: 'paused', modality: 'live', evidence: [caption] });
    expect(turnActions(paused, 0, true)).toEqual(['correct']);

    const restated = session({
      phase: 'paused',
      modality: 'live',
      evidence: [caption, turn('person', 'r', { confirmed_from: 'c' })],
    });
    expect(turnActions(restated, 0, true)).not.toContain('correct');
  });

  it('never restates a partner line, nor once the session is closed', () => {
    const partner = turn('actor', 'a', { provenance: 'transcribed', live: spoken('x').live });
    expect(turnActions(session({ phase: 'paused', evidence: [partner] }), 0, true)).not.toContain(
      'correct'
    );
    expect(
      turnActions(session({ phase: 'closed', evidence: [spoken('c')] }), 0, true)
    ).not.toContain('correct');
  });
});

describe('coachAwaited', () => {
  const answer = (
    index: number,
    grade: DrillAnswer['grade'],
    verdict: DrillAnswer['verdict'] = null
  ) => ({
    index,
    given: 'x',
    grade,
    verdict,
    correction: '',
    explanation: '',
  });

  it('asks the coach once a translation waits and nothing graded it yet', () => {
    expect(
      coachAwaited(
        session({ phase: 'review', drill_answers: [answer(0, 'exact'), answer(1, 'pending')] })
      )
    ).toBe(true);
  });

  it('asks nothing once every translation has its verdict, or before the answers are in', () => {
    expect(
      coachAwaited(session({ phase: 'review', drill_answers: [answer(1, 'pending', 'partial')] }))
    ).toBe(false);
    expect(coachAwaited(session({ phase: 'practising', drill_answers: [] }))).toBe(false);
  });
});

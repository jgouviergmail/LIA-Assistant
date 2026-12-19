/**
 * Typed Language Quarter payloads (ADR-396): the catalogue's identities, the quarter of one
 * language, a learner, and the pieces a coach writes. No provider is involved: the journeys
 * replace HTTP alone.
 */
import type {
  DebriefRecord,
  ImmersionProfile,
  LanguageLearner,
  NotebookEntry,
  QuarterView,
  ReviewQueue,
  SituationCardView,
} from '../../src/types/language';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { PracticeLanguage, TrainingAttempt } from '../../src/types/training';
import { EMPTY_TRAINING_PREPARATION } from '../../src/lib/training-preparation';
import { quarterVenues } from '../../src/features/world/language-quarter';
import { QUARTER_RESIDENTS } from '../../src/features/world/quarter-folk';
import { theatreAttempt } from './training';
import { suiteIso } from './clock';

export { ITALIAN_QUARTER, LANGUAGE_CATALOG } from './language-catalog';

/** The server's cast file, read as `catalog.py` reads it: one `key|text` line each. */
const CAST: ReadonlyMap<string, string> = new Map(
  readFileSync(
    path.join(__dirname, '../../../api/src/domains/agents/prompts/v1/language_cast.txt'),
    'utf8'
  )
    .split(/\r?\n/)
    .filter(line => line.includes('|') && !line.startsWith('#'))
    .map(line => [line.slice(0, line.indexOf('|')), line.slice(line.indexOf('|') + 1)] as const)
);
function castLine(key: string): string {
  const text = CAST.get(key);
  if (text === undefined) throw new Error('No cast line ' + key);
  return text;
}
const PRACTICE: readonly PracticeLanguage[] = ['fr', 'en', 'es', 'de', 'it', 'zh-CN'];
export function isPracticeLanguage(value: string | null): value is PracticeLanguage {
  return PRACTICE.some(language => language === value);
}
/** The whole quarter in one language, as `catalog.quarter_view` writes it from the same file. */
export function quarterFromCast(language: PracticeLanguage): QuarterView {
  return {
    language,
    venues: quarterVenues().map(venue => ({
      id: venue,
      sign: castLine(`venue.${venue}.sign.${language}`),
      keeper: {
        id: `keeper.${venue}`,
        name: castLine(`keeper.${venue}.name.${language}`),
        greeting: castLine(`keeper.${venue}.greeting.${language}`),
      },
    })),
    residents: QUARTER_RESIDENTS.map(role => ({
      id: `resident.${role}`,
      role,
      name: castLine(`resident.${role}.name.${language}`),
      greeting: castLine(`resident.${role}.greeting.${language}`),
    })),
  };
}

export function learner(overrides: Partial<LanguageLearner> = {}): LanguageLearner {
  return {
    language: 'it',
    level: 'A2',
    explanation_language: 'en',
    variant: 'it-IT',
    goals: 'A week in Bologna',
    revision: 1,
    created_at: '2026-11-19T10:00:00Z',
    practised_at: null,
    ...overrides,
  };
}

export const COFFEE_CARD: SituationCardView = {
  partner_name: 'Giulia',
  partner_role: 'Barista',
  setting: 'A busy café near the station, at eight in the morning.',
  objectives: ['Order a drink', 'Ask for something to eat', 'Pay at the till'],
  vocabulary: [
    { term: 'un cornetto', gloss: 'a croissant', kind: 'word' },
    { term: 'vorrei', gloss: 'I would like', kind: 'expression' },
  ],
  culture: ['In Italy you often pay at the till first, then order at the counter.'],
  starter: 'Buongiorno! Cosa le preparo?',
};

/** A session's frozen profile for a café situation in Italian. */
export function coffeeProfile(overrides: Partial<ImmersionProfile> = {}): ImmersionProfile {
  return {
    language: 'it',
    variant: 'it-IT',
    level: 'A2',
    explanation: 'en',
    activity: 'situation',
    situation: 'order_coffee',
    custom: null,
    npc: null,
    corrections: 'inline',
    review_targets: [],
    focus: '',
    goals: 'A week in Bologna',
    ...overrides,
  };
}

/** A language session through the Theatre's typed attempt, with its profile. */
export function languageAttempt(overrides: Partial<TrainingAttempt> = {}): TrainingAttempt {
  const base = theatreAttempt({ feature: 'language', phase: 'preparing', started_at: null });
  return {
    ...base,
    // A language session keeps the Theatre's fields at the empty defaults the API requires.
    preparation: {
      ...EMPTY_TRAINING_PREPARATION,
      title: 'Order at the café',
      goal: 'Order a drink and something to eat, handle a sold-out item and pay.',
      immersion: coffeeProfile(),
    },
    card: null,
    help: [],
    inline_notes: [],
    debriefs: [],
    ...overrides,
  };
}

export function coffeeDebrief(revision: number): DebriefRecord {
  return {
    execution_id: 'debrief-1',
    created_at: suiteIso(),
    evidence_ids: ['learner-1'],
    evidence_revision: revision,
    added_entry_ids: ['entry-1', 'entry-2'],
    existing_entry_ids: [],
    skipped_entries: 0,
    debrief: {
      summary: 'Your order got through and Giulia understood you at once.',
      objectives: [
        {
          index: 0,
          verdict: 'met',
          evidence_id: 'learner-1',
          quote: 'Vorrei un caffè',
          comment: '',
        },
        {
          index: 1,
          verdict: 'partial',
          evidence_id: 'learner-1',
          quote: 'cornetto',
          comment: 'Ask politely.',
        },
        { index: 2, verdict: 'no_evidence', evidence_id: null, quote: '', comment: '' },
      ],
      strengths: [
        { evidence_id: 'learner-1', quote: 'Buongiorno', comment: 'A fitting greeting.' },
      ],
      corrections: [
        {
          evidence_id: 'learner-1',
          quote: 'Io voglio un cornetto',
          corrected: 'Vorrei un cornetto',
          explanation: 'The conditional is the polite way to ask.',
          category: 'register',
          severity: 'minor',
        },
      ],
      upgrades: [
        {
          evidence_id: 'learner-1',
          quote: 'Un caffè',
          better: 'Un caffè, per favore',
          why: 'Per favore softens the request.',
        },
      ],
      vocabulary: [
        {
          term: 'il cornetto',
          gloss: 'the croissant',
          kind: 'word',
          example: 'Un cornetto alla crema.',
          note: '',
        },
        {
          term: 'alla cassa',
          gloss: 'at the till',
          kind: 'expression',
          example: 'Si paga alla cassa.',
          note: '',
        },
      ],
      grammar_focus: {
        title: 'The polite conditional',
        explanation: 'Vorrei softens a request where voglio sounds blunt.',
        examples: ['Vorrei un cappuccino.', 'Vorrei pagare.'],
      },
      culture_note: 'In many bars you pay at the till first, then show the receipt at the counter.',
      reuse: [],
      next_steps: ['Order again, this time paying at the till first.'],
      challenge: 'right',
    },
  };
}

/** A notebook entry due now, as a debrief left it. */
export function notebookEntry(id: string, term: string, gloss: string): NotebookEntry {
  return {
    id,
    language: 'it',
    kind: 'word',
    term,
    gloss,
    example: '',
    note: '',
    origin: 'debrief',
    source_attempt_id: null,
    status: 'learning',
    due_at: '2026-11-19T08:00:00Z',
    last_review_at: '2026-11-18T08:00:00Z',
    reps: 2,
    lapses: 0,
    revision: 1,
    created_at: '2026-11-17T08:00:00Z',
  };
}

/** The review queue: nothing due unless a journey says otherwise. */
export function reviewQueue(items: NotebookEntry[] = []): ReviewQueue {
  return { language: 'it', due_total: items.length, new_total: 0, new_allowance: 15, items };
}

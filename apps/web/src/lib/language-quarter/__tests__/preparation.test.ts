import { describe, expect, it } from 'vitest';
import { immersionFor, languagePreparation } from '../preparation';
import type { LanguageLearner } from '@/types/language';

const LEARNER: LanguageLearner = {
  language: 'es',
  level: 'A2',
  explanation_language: 'fr',
  variant: 'es-MX',
  goals: 'Voyager au Mexique cet été.',
  revision: 3,
  created_at: '2026-11-19T10:00:00Z',
  practised_at: null,
};
const SETTINGS = { level: 'B1' as const, corrections: 'inline' as const };
const TARGET = { entry_id: 'e1', term: 'el andén', gloss: 'le quai' };

describe('immersionFor', () => {
  it('carries the learner own language, variant, explanation and goals', () => {
    const profile = immersionFor(
      LEARNER,
      { activity: 'situation', situation: 'buy_ticket' },
      SETTINGS
    );
    expect(profile).toMatchObject({
      language: 'es',
      variant: 'es-MX',
      explanation: 'fr',
      goals: 'Voyager au Mexique cet été.',
      level: 'B1',
      corrections: 'inline',
      activity: 'situation',
      situation: 'buy_ticket',
      custom: null,
      npc: null,
      review_targets: [],
      focus: '',
    });
  });

  it('names exactly what each kind of session needs, and only that', () => {
    const custom = { setting: 'Un entretien', objective: 'Négocier' };
    expect(immersionFor(LEARNER, { activity: 'custom', custom }, SETTINGS)).toMatchObject({
      situation: null,
      custom,
      npc: null,
    });
    expect(
      immersionFor(LEARNER, { activity: 'encounter', npc: 'keeper.cafe' }, SETTINGS)
    ).toMatchObject({ situation: null, custom: null, npc: 'keeper.cafe' });
    expect(
      immersionFor(LEARNER, { activity: 'review', targets: [TARGET] }, SETTINGS)
    ).toMatchObject({
      situation: null,
      review_targets: [TARGET],
    });
    expect(
      immersionFor(
        LEARNER,
        { activity: 'drill', focus: 'Ser et estar', targets: [TARGET] },
        SETTINGS
      )
    ).toMatchObject({ situation: null, focus: 'Ser et estar', review_targets: [TARGET] });
  });
});

describe('languagePreparation', () => {
  it('keeps the Theatre fields empty and holds the words to their bounds, each cut marked', () => {
    const immersion = immersionFor(LEARNER, { activity: 'situation', situation: 'x' }, SETTINGS);
    const preparation = languagePreparation(
      { title: '  Acheter un billet de train  ', goal: 'g'.repeat(30), opener: 'actor', immersion },
      { title_chars: 10, goal_chars: 20 }
    );
    expect(preparation).toMatchObject({
      title: 'Acheter…',
      goal: 'g'.repeat(19) + '…',
      opener: 'actor',
      immersion,
      context: '',
      scenario: 'boundary',
      resistance: 'balanced',
      situation: '',
      documents: [],
      research_before: false,
      research_during: false,
      exchange_language: null,
    });
  });
});

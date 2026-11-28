import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { DebriefRecord, ImmersionProfile, SituationCardView } from '@/types/language';
import { LanguageDebriefReport } from '../LanguageDebriefReport';
import { SituationCard } from '../SituationCard';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars && 'count' in vars ? `${key}:${String(vars.count)}` : key,
  }),
}));
afterEach(cleanup);

const PROFILE: ImmersionProfile = {
  language: 'it',
  variant: 'it-IT',
  level: 'B1',
  explanation: 'fr',
  activity: 'review',
  situation: null,
  custom: null,
  npc: null,
  corrections: 'after',
  review_targets: [{ entry_id: 'e1', term: 'il binario', gloss: 'le quai' }],
  focus: '',
  goals: '',
};

const CARD: SituationCardView = {
  partner_name: 'Marco',
  partner_role: 'Guichetier',
  setting: 'La gare de Bologne.',
  objectives: ['Expliquer ton problème', 'Comparer les options'],
  vocabulary: [
    { term: 'il supplemento', gloss: 'le supplément', kind: 'word' },
    { term: 'vorrei cambiare', gloss: 'je voudrais changer', kind: 'expression' },
  ],
  culture: ['On composte encore certains billets.'],
  starter: 'Buongiorno!',
};

function record(): DebriefRecord {
  return {
    execution_id: 'x1',
    created_at: '2026-11-19T10:00:00Z',
    evidence_ids: ['p1'],
    evidence_revision: 4,
    added_entry_ids: ['n1', 'n2'],
    existing_entry_ids: [],
    skipped_entries: 1,
    debrief: {
      summary: 'La communication est passée.',
      objectives: [
        { index: 0, verdict: 'met', evidence_id: 'p1', quote: 'Vorrei cambiare', comment: '' },
        { index: 1, verdict: 'no_evidence', evidence_id: null, quote: '', comment: '' },
      ],
      strengths: [{ evidence_id: 'p1', quote: 'Buonasera', comment: 'Salutation adaptée.' }],
      corrections: [
        {
          evidence_id: 'p1',
          quote: 'Io voglio',
          corrected: 'Vorrei',
          explanation: 'Le conditionnel est plus poli.',
          category: 'conjugation',
          severity: 'blocking',
        },
      ],
      upgrades: [],
      vocabulary: [
        {
          term: 'il binario',
          gloss: 'le quai',
          kind: 'word',
          example: 'Dal binario tre.',
          note: '',
        },
      ],
      grammar_focus: null,
      culture_note: '',
      reuse: [{ entry_id: 'e1', verdict: 'correct', evidence_id: 'p1', quote: 'binario' }],
      next_steps: ['Rejoue la scène.'],
      challenge: 'too_hard',
    },
  };
}

describe('a debrief report', () => {
  it('states each objective of the card with its verdict and the words that prove it', () => {
    render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );

    const objectives = screen.getByRole('heading', { name: 'languageQuarter.debrief.objectives' })
      .parentElement as HTMLElement;
    expect(within(objectives).getByText('Expliquer ton problème')).toBeInTheDocument();
    expect(
      within(objectives).getByText('languageQuarter.debrief.verdicts.met')
    ).toBeInTheDocument();
    expect(within(objectives).getByText('Vorrei cambiare')).toHaveAttribute('lang', 'it');
    expect(
      within(objectives).getByText('languageQuarter.debrief.verdicts.no_evidence')
    ).toBeInTheDocument();
  });

  it('corrects an error with its category and says when it hindered understanding', () => {
    render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );

    expect(screen.getByText('languageQuarter.debrief.categories.conjugation')).toBeInTheDocument();
    expect(screen.getByText('languageQuarter.debrief.blocking')).toBeInTheDocument();
    expect(screen.getByText('Io voglio')).toHaveAttribute('lang', 'it');
    expect(screen.getByText('Le conditionnel est plus poli.')).toHaveAttribute('lang', 'fr');
  });

  it('says what went into the notebook and what a full notebook left out', () => {
    render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );

    expect(
      screen.getByText('languageQuarter.debrief.added:2 · languageQuarter.debrief.skipped:1')
    ).toBeInTheDocument();
  });

  it('names each word brought back and how it was used', () => {
    render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );

    const reuse = screen.getByRole('heading', { name: 'languageQuarter.debrief.reuse' })
      .parentElement as HTMLElement;
    expect(within(reuse).getByText('il binario')).toBeInTheDocument();
    expect(
      within(reuse).getByText('languageQuarter.debrief.reuseVerdicts.correct')
    ).toBeInTheDocument();
  });

  it('reads a correct form aloud only where the device has a voice', () => {
    const speak = vi.fn();
    const { rerender } = render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );
    expect(screen.queryAllByRole('button', { name: 'languageQuarter.card.listen' })).toHaveLength(
      0
    );

    rerender(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={speak}
      />
    );
    fireEvent.click(screen.getAllByRole('button', { name: 'languageQuarter.card.listen' })[0]);
    expect(speak).toHaveBeenCalledWith('Vorrei');
  });

  it('heads its rubriques one level below the heading it sits under', () => {
    const { rerender } = render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );
    expect(
      screen.getByRole('heading', { level: 3, name: 'languageQuarter.debrief.corrections' })
    ).toBeInTheDocument();

    rerender(
      <LanguageDebriefReport
        level={4}
        record={record()}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );
    expect(
      screen.getByRole('heading', { level: 4, name: 'languageQuarter.debrief.corrections' })
    ).toBeInTheDocument();
  });

  it('has no objectives without a card', () => {
    render(
      <LanguageDebriefReport
        level={3}
        record={record()}
        profile={PROFILE}
        card={null}
        lng="fr"
        speak={null}
      />
    );

    expect(
      screen.queryByRole('heading', { name: 'languageQuarter.debrief.objectives' })
    ).toBeNull();
  });
});

describe('a situation card', () => {
  it('shows the whole pre-task before the session and its objectives and words beside it', () => {
    const { rerender } = render(
      <SituationCard level={3} card={CARD} profile={PROFILE} lng="fr" speak={null} />
    );
    expect(screen.getByText('Marco')).toBeInTheDocument();
    expect(screen.getByText('Buongiorno!')).toHaveAttribute('lang', 'it');
    expect(screen.getByText('On composte encore certains billets.')).toBeInTheDocument();

    rerender(
      <SituationCard level={3} card={CARD} profile={PROFILE} lng="fr" speak={null} compact />
    );
    expect(screen.queryByText('Marco')).toBeNull();
    expect(screen.queryByText('Buongiorno!')).toBeNull();
    expect(screen.getByText('Comparer les options')).toBeInTheDocument();
    expect(screen.getByText('il supplemento')).toHaveAttribute('lang', 'it');
  });

  it('says how many earliest turns a debrief could not read, and nothing when it read them all', () => {
    const shown = (omitted?: number) => (
      <LanguageDebriefReport
        level={3}
        record={{ ...record(), omitted_turns: omitted }}
        profile={PROFILE}
        card={CARD}
        lng="fr"
        speak={null}
      />
    );
    const { rerender } = render(shown(6));
    expect(screen.getByText('theatre.window.review:6')).toBeInTheDocument();
    rerender(shown(undefined));
    expect(screen.queryByText(/theatre\.window\.review/)).toBeNull();
  });
});

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { LanguageCatalog, LanguageLearner } from '@/types/language';
import { LanguageCatalogue } from '../LanguageCatalogue';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars && 'count' in vars ? `${key}:${String(vars.count)}` : key,
  }),
}));
afterEach(cleanup);

const CATALOG: LanguageCatalog = {
  languages: ['fr', 'en', 'es', 'de', 'it', 'zh-CN'],
  levels: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  variants: {
    fr: ['fr-FR'],
    en: ['en-GB', 'en-US'],
    es: ['es-ES'],
    de: ['de-DE'],
    it: ['it-IT'],
    'zh-CN': ['zh-CN'],
  },
  venues: [
    {
      id: 'station',
      culture: 'civic',
      situations: [
        { id: 'buy_ticket', theme: 'transport', level: 'A1' },
        { id: 'missed_connection', theme: 'transport', level: 'B1' },
      ],
    },
    {
      id: 'cafe',
      culture: 'italian',
      situations: [
        { id: 'order_coffee', theme: 'food', level: 'A1' },
        { id: 'catch_up_friend', theme: 'social', level: 'A2' },
      ],
    },
    {
      id: 'coworking',
      culture: 'civic',
      situations: [{ id: 'team_meeting', theme: 'work', level: 'C1' }],
    },
  ],
  residents: ['painter'],
};

const LEARNER: LanguageLearner = {
  language: 'it',
  level: 'A2',
  explanation_language: 'fr',
  variant: 'it-IT',
  goals: '',
  revision: 1,
  created_at: '2026-11-19T10:00:00Z',
  practised_at: null,
};

function situations() {
  return screen
    .getAllByRole('button')
    .map(button => button.textContent ?? '')
    .filter(text => text.includes('languageQuarter.situations.'));
}

function renderCatalogue(props: Partial<Parameters<typeof LanguageCatalogue>[0]> = {}) {
  const onChoose = vi.fn();
  render(
    <LanguageCatalogue
      lng="fr"
      catalog={CATALOG}
      learner={LEARNER}
      dueCount={3}
      onChoose={onChoose}
      {...props}
    />
  );
  return onChoose;
}

describe('the catalogue', () => {
  it('lists every situation from the easiest, each saying how its level fits the learner', () => {
    renderCatalogue();

    const order = situations().map(text => text.match(/situations\.(\w+)\.title/)?.[1]);
    expect(order).toEqual([
      'buy_ticket',
      'order_coffee',
      'catch_up_friend',
      'missed_connection',
      'team_meeting',
    ]);
    const easy = screen.getByRole('button', { name: /buy_ticket\.title/ });
    expect(easy).toHaveTextContent('A1 · languageQuarter.catalogue.fit.below');
    expect(screen.getByRole('button', { name: /catch_up_friend\.title/ })).toHaveTextContent(
      'A2 · languageQuarter.catalogue.fit.match'
    );
    expect(screen.getByRole('button', { name: /missed_connection\.title/ })).toHaveTextContent(
      'B1 · languageQuarter.catalogue.fit.stretch'
    );
    expect(screen.getByRole('button', { name: /team_meeting\.title/ })).toHaveTextContent(
      'C1 · languageQuarter.catalogue.fit.above'
    );
  });

  it('narrows the situations to a theme, and brings them all back', () => {
    renderCatalogue();
    const food = screen.getByRole('button', { name: 'languageQuarter.themes.food' });

    fireEvent.click(food);

    expect(food).toHaveAttribute('aria-pressed', 'true');
    expect(situations()).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.catalogue.allThemes' }));
    expect(situations()).toHaveLength(5);
  });

  it('keeps to the venue the World opened, until the person clears it', () => {
    renderCatalogue({ venue: 'cafe' });

    expect(situations()).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.catalogue.onlyVenue' }));
    expect(situations()).toHaveLength(5);
  });

  it('meets the venue keeper the World opened on, anyone once the person clears it', () => {
    const onChoose = renderCatalogue({ venue: 'cafe' });
    const meet = screen.getByRole('button', { name: /catalogue\.encounter\.title/ });

    fireEvent.click(meet);
    expect(onChoose).toHaveBeenLastCalledWith({ activity: 'encounter', npc: 'keeper.cafe' });
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.catalogue.onlyVenue' }));
    fireEvent.click(meet);
    expect(onChoose).toHaveBeenLastCalledWith({ activity: 'encounter' });
  });

  it('hands over the situation chosen with its venue', () => {
    const onChoose = renderCatalogue();

    fireEvent.click(screen.getByRole('button', { name: /order_coffee\.title/ }));

    expect(onChoose).toHaveBeenCalledWith(
      expect.objectContaining({
        activity: 'situation',
        venue: 'cafe',
        situation: expect.objectContaining({ id: 'order_coffee', level: 'A1' }),
      })
    );
  });

  it('shows a review with nothing due, unavailable, saying why', () => {
    const onChoose = renderCatalogue({ dueCount: 0 });
    const review = screen.getByRole('button', { name: /catalogue\.review\.title/ });

    expect(review).toHaveAttribute('aria-disabled', 'true');
    expect(review).toHaveAccessibleDescription('languageQuarter.catalogue.review.empty');
    fireEvent.click(review);
    expect(onChoose).not.toHaveBeenCalled();
  });

  it('offers an exercise set, prepared like any other session', () => {
    const onChoose = renderCatalogue();

    fireEvent.click(screen.getByRole('button', { name: /catalogue\.drill\.title/ }));

    expect(onChoose).toHaveBeenCalledWith({ activity: 'drill' });
  });

  it('opens a review when words are due, and says how many', () => {
    const onChoose = renderCatalogue({ dueCount: 3 });
    const review = screen.getByRole('button', { name: /catalogue\.review\.title/ });

    expect(review).toHaveTextContent('languageQuarter.catalogue.review.due:3');
    fireEvent.click(review);
    expect(onChoose).toHaveBeenCalledWith({ activity: 'review' });
  });
});

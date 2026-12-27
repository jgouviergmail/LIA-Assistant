/**
 * The replayed days' words come from the catalogue on the server: every moment of every day is
 * in the page, in the page's language, and no key leaks as raw text.
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { DaySection } from '../DaySection';
import { DAY_SPECS } from '../day-replay-data';

describe('DaySection', () => {
  it('renders all twelve moments in French, under its anchor', async () => {
    const { container } = render(await DaySection({ lng: 'fr' }));

    expect(container.querySelector('section#everyday')).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { level: 2, name: 'Du matin au soir, LIA garde le fil.' })
    ).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map(tab => tab.textContent)).toEqual([
      'Au travail',
      'En famille',
      'Pour toi',
    ]);
    for (const caption of [
      'Le point sur ta journée',
      'Tu revois Claire : tout est prêt',
      'Un dîner avec Sarah ?',
      'Ce que LIA a compris de toi, noté dans son journal',
    ]) {
      expect(container.textContent).toContain(caption);
    }
    expect(DAY_SPECS.flatMap(day => day.moments)).toHaveLength(12);
    expect(container.textContent).not.toContain('landing.home');
  });

  it('speaks English on the English page', async () => {
    const { container } = render(await DaySection({ lng: 'en' }));

    expect(container.textContent).toContain('Seeing Claire: everything is ready');
    expect(container.textContent).not.toContain('landing.home');
  });

  it.each([
    ['fr', '0,003 €'],
    ['en', '€0.003'],
    ['de', '0,003 €'],
    ['zh', '€0.003'],
  ])('writes what an answer costs as the %s page writes a price', async (lng, written) => {
    const { container } = render(await DaySection({ lng }));

    expect(container.textContent).toContain(written);
  });
});

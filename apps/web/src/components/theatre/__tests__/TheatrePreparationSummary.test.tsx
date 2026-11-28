import { afterEach, describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { cleanup, render, screen } from '@testing-library/react';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import type { TrainingPreparation } from '@/types/training';
import { TheatrePreparationSummary } from '../TheatrePreparationSummary';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));
afterEach(cleanup);

function preparation(overrides: Partial<TrainingPreparation> = {}): TrainingPreparation {
  return {
    title: 'Protect Friday',
    goal: 'Decline an extra assignment',
    context: '',
    scenario: 'boundary',
    situation: '',
    opener: 'actor',
    documents: [],
    resistance: 'firm',
    research_before: false,
    research_during: false,
    exchange_language: null,
    ...overrides,
  };
}

/** Each choice as the pair a reader hears: the form's own label, then the value picked. */
function pairs(): string[] {
  const terms = screen.getAllByRole('term').map(node => node.textContent);
  const values = screen.getAllByRole('definition').map(node => node.textContent);
  return terms.map((term, index) => `${term} → ${values[index]}`);
}

describe('what was prepared, restated beside the rehearsal', () => {
  it.each(['en', 'fr'] as const)('names each choice with the form label in %s', async lng => {
    await language.changeLanguage(lng);
    const words = lng === 'en' ? en.theatre : fr.theatre;
    render(
      <TheatrePreparationSummary
        attempt={{ preparation: preparation(), modality: 'written' }}
        lng={lng}
      />
    );
    expect(pairs()).toEqual([
      `${words.scenario} → ${words.scenarios.boundary}`,
      `${words.resistance} → ${words.resistances.firm}`,
      `${words.opener} → ${words.openers.actor}`,
      `${words.modality} → ${words.written}`,
    ]);
  });

  it('says a live rehearsal is one', async () => {
    await language.changeLanguage('en');
    render(
      <TheatrePreparationSummary
        attempt={{ preparation: preparation(), modality: 'live' }}
        lng="en"
      />
    );
    expect(pairs()).toContain(`${en.theatre.modality} → ${en.theatre.live.title}`);
  });

  it.each(['en', 'fr'] as const)(
    'names the language of the exchange under its own name, only when one was chosen (%s)',
    async lng => {
      await language.changeLanguage(lng);
      const words = lng === 'en' ? en.theatre : fr.theatre;
      const { rerender } = render(
        <TheatrePreparationSummary
          attempt={{
            preparation: preparation({ exchange_language: 'zh-CN' }),
            modality: 'written',
          }}
          lng={lng}
        />
      );
      // The language's own name, whatever the reader's: it is what they will hear.
      expect(pairs()).toContain(`${words.exchange_language} → 简体中文`);

      rerender(
        <TheatrePreparationSummary
          attempt={{ preparation: preparation(), modality: 'written' }}
          lng={lng}
        />
      );
      expect(screen.queryByText(words.exchange_language)).not.toBeInTheDocument();
    }
  );

  it('shows the situation the person wrote instead of the name of the free option', async () => {
    await language.changeLanguage('en');
    render(
      <TheatrePreparationSummary
        attempt={{
          preparation: preparation({
            scenario: 'custom',
            situation: 'I am declining a request from a neighbour.',
          }),
          modality: 'written',
        }}
        lng="en"
      />
    );
    expect(screen.queryByText(en.theatre.scenarios.custom)).not.toBeInTheDocument();
    expect(pairs()).toContain(
      `${en.theatre.situation} → I am declining a request from a neighbour.`
    );
  });
});

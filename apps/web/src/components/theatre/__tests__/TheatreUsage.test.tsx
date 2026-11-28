import { describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { render, screen } from '@testing-library/react';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import type { TrainingUsage } from '@/types/training';
import { TheatreUsage } from '../TheatreUsage';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const usage: TrainingUsage = {
  recorded_runs: 2,
  pending_runs: 0,
  unavailable_runs: 0,
  prompt_tokens: 100,
  completion_tokens: 20,
  cached_tokens: 40,
  cost_eur: '0.001234',
};

describe('repetition consumption', () => {
  it('shows durable personal usage beside unchanged platform figures after remount', async () => {
    await language.changeLanguage('en');
    const stored: TrainingUsage = {
      ...usage,
      personal_live: [
        {
          session_id: 'first',
          provider: 'gemini',
          tokens: 800,
          cost_eur: '0.012',
          seconds: 90,
          finalized: true,
        },
        {
          session_id: 'second',
          provider: 'elevenlabs',
          tokens: null,
          cost_eur: '0.18',
          seconds: 30,
          finalized: true,
        },
      ],
    };
    const view = render(<TheatreUsage usage={stored} lng="en" compact />);
    expect(screen.getByText('€0.001234')).toBeVisible();
    expect(screen.getByText(/€0.192000/)).toBeVisible();
    expect(screen.getByText(en.theatre.live.personal_title)).toBeVisible();
    expect(screen.getByText(/2:00/)).toBeVisible();
    view.unmount();
    render(<TheatreUsage usage={stored} lng="en" compact />);
    expect(screen.getByText(/€0.192000/)).toBeVisible();
    expect(screen.getByText('120 tokens')).toBeVisible();
  });
  it('says an amount is partial when a provider priced the model’s share alone', async () => {
    await language.changeLanguage('en');
    const share: TrainingUsage = {
      ...usage,
      personal_live: [
        {
          session_id: 'first',
          provider: 'fishaudio',
          tokens: 37498,
          cost_eur: '0.0225',
          cost_partial: true,
          seconds: 153,
          finalized: true,
        },
      ],
    };
    const view = render(<TheatreUsage usage={share} lng="en" />);
    expect(screen.getByText(/37,498 tokens/)).toBeVisible();
    expect(screen.getByText(/€0.022500/)).toBeVisible();
    expect(screen.getByText(en.theatre.live.personal_partial)).toBeVisible();
    view.unmount();
    // A provider that stated its total is not partial.
    const whole: TrainingUsage = {
      ...usage,
      personal_live: [{ ...share.personal_live![0], cost_partial: false }],
    };
    render(<TheatreUsage usage={whole} lng="en" />);
    expect(screen.queryByText(en.theatre.live.personal_partial)).toBeNull();
  });
  it.each(['en', 'fr'] as const)(
    'shows exact native totals in %s without adding cache again',
    async lng => {
      await language.changeLanguage(lng);
      render(<TheatreUsage usage={usage} lng={lng} />);
      expect(screen.getByText('120 tokens')).toBeVisible();
      expect(screen.getByText(lng === 'en' ? '€0.001234' : '0,001234 €')).toBeVisible();
      expect(screen.queryByText(/160 tokens/)).not.toBeInTheDocument();
    }
  );
  it('keeps the figures printed and the title for the ear in a history row', async () => {
    await language.changeLanguage('en');
    render(<TheatreUsage usage={{ ...usage, unavailable_runs: 1 }} lng="en" compact />);
    expect(screen.getByText('120 tokens')).toBeVisible();
    expect(screen.getByText('€0.001234')).toBeVisible();
    // The reserve about the figures is a claim of its own: a compact row never drops it.
    expect(screen.getByText(en.theatre.costs.incomplete)).toBeVisible();
    expect(screen.getByText(en.theatre.costs.title)).toHaveClass('sr-only');
  });

  it('never presents unknown consumption as zero and labels a recovered subtotal', async () => {
    await language.changeLanguage('en');
    const { rerender } = render(
      <TheatreUsage
        lng="en"
        usage={{
          ...usage,
          recorded_runs: 0,
          pending_runs: 1,
          cost_eur: '0',
          prompt_tokens: 0,
          completion_tokens: 0,
        }}
      />
    );
    expect(screen.queryByText(/€0/)).not.toBeInTheDocument();
    expect(screen.getByText(en.theatre.costs.pending)).toBeVisible();
    rerender(<TheatreUsage lng="en" usage={{ ...usage, unavailable_runs: 1 }} />);
    expect(screen.getByText(en.theatre.costs.incomplete)).toBeVisible();
    expect(screen.getByText('€0.001234')).toBeVisible();
  });
});

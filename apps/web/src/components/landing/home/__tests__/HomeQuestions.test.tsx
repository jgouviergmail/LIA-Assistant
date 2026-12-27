/**
 * « Les questions qu'on se pose » and « Commencer » (owner's direction of 2026-12-19): the
 * cautious visitor's and the technician's answers, published as structured data that says
 * exactly what the page shows, then three steps — see, try, install.
 */

import { render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/components/landing/video/PresentationButton', () => ({
  PresentationButton: ({ label }: { label: string }) => <button type="button">{label}</button>,
}));

import { LANDING_STATS } from '@/components/landing/constants';
import { formatNumber } from '@/lib/format';

import { HomeQuestions } from '../HomeQuestions';
import { StartSection } from '../StartSection';

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => undefined))
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('HomeQuestions', () => {
  it('answers seven questions in native disclosures', async () => {
    const { container } = render(await HomeQuestions({ lng: 'fr' }));

    const items = container.querySelectorAll('details');
    expect(items).toHaveLength(7);
    expect(items[1].querySelector('summary')).toHaveTextContent(
      'En quoi est-ce différent de ChatGPT ?'
    );
  });

  it('publishes exactly the questions and answers it shows', async () => {
    const { container } = render(await HomeQuestions({ lng: 'fr' }));

    const script = container.querySelector('script[type="application/ld+json"]');
    const data = JSON.parse(script?.textContent ?? '{}') as {
      '@type': string;
      mainEntity: { name: string; acceptedAnswer: { text: string } }[];
    };
    expect(data['@type']).toBe('FAQPage');
    const shown = Array.from(container.querySelectorAll('details')).map(item => ({
      question: item.querySelector('summary')?.textContent?.trim(),
      answer: item.querySelector('[data-answer]')?.textContent?.trim(),
    }));
    expect(data.mainEntity.map(entry => entry.name)).toEqual(shown.map(item => item.question));
    expect(data.mainEntity.map(entry => entry.acceptedAnswer.text)).toEqual(
      shown.map(item => item.answer)
    );
  });

  it('shows its proofs from the figures the code owns', async () => {
    render(await HomeQuestions({ lng: 'fr' }));

    const proofs = screen.getByTestId('home-proofs');
    expect(proofs).toHaveTextContent(formatNumber(LANDING_STATS.tests, 'fr'));
    expect(proofs).toHaveTextContent(formatNumber(LANDING_STATS.releases, 'fr'));
  });
});

describe('StartSection', () => {
  it('offers three steps: see, try, install, then the full presentation', async () => {
    render(await StartSection({ lng: 'fr' }));

    const steps = screen.getAllByRole('listitem');
    expect(steps).toHaveLength(3);
    expect(within(steps[0]).getByRole('button', { name: 'Le film (3 min)' })).toBeInTheDocument();
    expect(within(steps[1]).getByRole('link', { name: 'Voir LIA en action' })).toHaveAttribute(
      'href',
      '/demo'
    );
    expect(within(steps[2]).getByRole('link', { name: 'Installer LIA' })).toHaveAttribute(
      'href',
      'https://github.com/jgouviergmail/LIA-Assistant#quick-start'
    );
    expect(screen.getByRole('link', { name: /présentation complète/ })).toHaveAttribute(
      'href',
      '/presentation'
    );
  });
});

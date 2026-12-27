/**
 * « Face aux autres assistants » on the home page: LIA against ONE contender at a time, chosen by
 * its real logo (the owner's rule for the comparison, 2026-11-15: duels only, every fact shown),
 * six questions, and where each contender's answers come from, with the day they were read.
 */

import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { DuelSection } from '../DuelSection';

describe('DuelSection', () => {
  it('opens on OpenClaw, every answer of both sides shown', async () => {
    render(await DuelSection({ lng: 'fr' }));

    const chips = screen.getAllByRole('button', { pressed: undefined });
    const names = chips.map(chip => chip.textContent);
    expect(names).toEqual(['OpenClaw', 'Hermes Agent', 'Meta Muse', 'OpenAI dots', 'Claude Duet']);
    expect(screen.getByRole('button', { name: 'OpenClaw' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );

    const table = screen.getByRole('table');
    expect(within(table).getAllByRole('row')).toHaveLength(7);
    expect(within(table).getByText('Sur ton serveur, chez toi')).toBeInTheDocument();
    expect(within(table).getByText('Sur ta machine')).toBeInTheDocument();
  });

  it('switches the whole column when another contender is chosen', async () => {
    render(await DuelSection({ lng: 'fr' }));

    fireEvent.click(screen.getByRole('button', { name: 'OpenAI dots' }));

    expect(screen.getByRole('button', { name: 'OpenAI dots' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'OpenClaw' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    const table = screen.getByRole('table');
    expect(within(table).getByText('Dans le cloud d’OpenAI')).toBeInTheDocument();
    expect(within(table).queryByText('Sur ta machine')).toBeNull();
  });

  it('names its sources and the day they were read', async () => {
    render(await DuelSection({ lng: 'fr' }));

    expect(screen.getByText(/19 décembre 2026/)).toBeInTheDocument();
    const source = screen.getByRole('link', { name: 'docs.openclaw.ai' });
    expect(source).toHaveAttribute('href', 'https://docs.openclaw.ai/');
    expect(source).toHaveAttribute('rel', expect.stringContaining('noopener'));
  });

  it('leads to the detailed comparison of the presentation', async () => {
    render(await DuelSection({ lng: 'fr' }));

    expect(screen.getByRole('link', { name: /Le comparatif détaillé/ })).toHaveAttribute(
      'href',
      '/presentation#comparison'
    );
  });
});

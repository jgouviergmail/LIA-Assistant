/**
 * ChoiceCards — one setting as native radio cards: the group is named by its legend, each card
 * by its label and described by its line, and a choice the page cannot offer stays visible,
 * disabled, saying why.
 */
import { describe, expect, it, vi } from 'vitest';

import { fireEvent, renderWithProviders, screen } from '@/__tests__/test-utils';
import { Gauge } from '@/lib/icons';

import { ChoiceCards, type Choice } from '../choice-cards';

const CHOICES: Choice<'a2' | 'b1' | 'c1'>[] = [
  { value: 'a2', label: 'A2', description: 'Everyday phrases', icon: Gauge },
  { value: 'b1', label: 'B1', description: 'Connected answers', icon: Gauge },
  { value: 'c1', label: 'C1', description: 'Nuance', icon: Gauge, unavailable: 'Not yet' },
];

describe('ChoiceCards', () => {
  it('names the group and each choice, and describes each one', () => {
    renderWithProviders(
      <ChoiceCards
        legend="Your level"
        legendIcon={Gauge}
        value="a2"
        choices={CHOICES}
        onChange={() => {}}
      />
    );

    // The legend's icon is decorative: the group's name is the legend alone.
    const group = screen.getByRole('group', { name: 'Your level' });
    expect(group.querySelector('legend > [aria-hidden="true"]')).not.toBeNull();
    const choice = screen.getByRole('radio', { name: 'B1' });
    expect(choice).toHaveAccessibleDescription('Connected answers');
    expect(screen.getByRole('radio', { name: 'A2' })).toBeChecked();
  });

  it('reports the choice the person made', () => {
    const chosen = vi.fn();
    renderWithProviders(
      <ChoiceCards
        legend="Your level"
        legendIcon={Gauge}
        value="a2"
        choices={CHOICES}
        onChange={chosen}
      />
    );

    fireEvent.click(screen.getByRole('radio', { name: 'B1' }));

    expect(chosen).toHaveBeenCalledWith('b1');
  });

  it('keeps a choice it cannot offer visible, disabled, with its reason', () => {
    renderWithProviders(
      <ChoiceCards
        legend="Your level"
        legendIcon={Gauge}
        value="a2"
        choices={CHOICES}
        onChange={() => {}}
      />
    );

    const choice = screen.getByRole('radio', { name: 'C1' });
    expect(choice).toBeDisabled();
    expect(choice).toHaveAccessibleDescription('Not yet');
  });
});

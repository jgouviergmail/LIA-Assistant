/**
 * ChoiceTile — one choice among a few, drawn as a picture above its name.
 *
 * The tile says the choice as the application's option card does: by an edge
 * and a ground AND by a check, never by a colour alone, and to assistive
 * technology as a pressed toggle or as the current value, by what the choice is.
 */
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ChoiceTile, type ChoiceTileProps } from '../ChoiceTile';

const tile = (props: Partial<ChoiceTileProps> = {}) => {
  const onClick = vi.fn();
  render(
    <ChoiceTile
      label="Oscar"
      picture={<span data-testid="picture" />}
      selected={false}
      onClick={onClick}
      {...props}
    />
  );
  return { onClick, button: screen.getByRole('button', { name: 'Oscar' }) };
};

describe('ChoiceTile', () => {
  it('is named by its label, which is also read under the picture', () => {
    const { button } = tile();

    expect(button).toHaveTextContent('Oscar');
    expect(button).toContainElement(screen.getByTestId('picture'));
  });

  it('announces a toggle among toggles as pressed or not', () => {
    const { button } = tile({ selected: true });

    expect(button).toHaveAttribute('aria-pressed', 'true');
    expect(button).not.toHaveAttribute('aria-current');
  });

  it('announces a value among values as the current one, and says nothing of the others', () => {
    const chosen = tile({ selected: true, announce: 'current' });
    expect(chosen.button).toHaveAttribute('aria-current', 'true');
    expect(chosen.button).not.toHaveAttribute('aria-pressed');
  });

  it('leaves a value that is not the current one unmarked', () => {
    const { button } = tile({ announce: 'current' });

    expect(button).not.toHaveAttribute('aria-current');
    expect(button).not.toHaveAttribute('aria-pressed');
  });

  it('stands on the card’s ground, chosen or not: the option card’s own, for the page’s ground', () => {
    const plain = tile();
    expect(plain.button).toHaveClass('border-border', 'bg-card');
    expect(plain.button).not.toHaveClass('bg-background');

    const chosen = tile({ selected: true, label: 'Moss' });
    const button = screen.getByRole('button', { name: 'Moss' });
    expect(chosen.onClick).not.toHaveBeenCalled();
    expect(button).toHaveClass('border-primary', 'bg-card', 'from-primary/10', 'to-primary/10');
    expect(button).not.toHaveClass('bg-primary/10');
  });

  it('wears the check only when it is the choice', () => {
    const { button } = tile({ selected: true });
    expect(button.querySelector('[data-choice-mark]')).not.toBeNull();
  });

  it('wears no check when it is not', () => {
    const { button } = tile();

    expect(button.querySelector('[data-choice-mark]')).toBeNull();
  });

  it('reports a press, and keeps the keyboard', async () => {
    const { button, onClick } = tile();

    await userEvent.click(button);

    expect(onClick).toHaveBeenCalledTimes(1);
    expect(button).toHaveFocus();
  });

  it('stays in the tab order while a choice is being saved: it refuses, it does not leave', () => {
    const { button } = tile({ 'aria-disabled': true, 'aria-busy': true });

    expect(button).not.toBeDisabled();
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).toHaveAttribute('aria-busy', 'true');
  });
});

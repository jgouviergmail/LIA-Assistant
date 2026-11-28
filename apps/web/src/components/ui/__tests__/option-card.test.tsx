/**
 * OptionCard: one way to say a choice — the accent's edge and ground AND a check — and the
 * caller's word on what the choice IS for assistive technology.
 */

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { OptionCard, type OptionCardProps } from '@/components/ui/option-card';

function renderCard(overrides: Partial<OptionCardProps> = {}) {
  const props: OptionCardProps = { title: 'Ocean', description: 'A calm blue', ...overrides };
  const view = render(<OptionCard {...props} />);
  return { ...view, card: screen.getByRole('button', { name: /Ocean/ }) };
}

describe('OptionCard', () => {
  it('announces a toggle with aria-pressed and draws its check only when chosen', () => {
    const { card, rerender } = renderCard({ selected: false });
    expect(card).toHaveAttribute('aria-pressed', 'false');
    expect(card).not.toHaveAttribute('aria-current');
    expect(card.querySelector('svg')).toBeNull();

    rerender(<OptionCard title="Ocean" description="A calm blue" selected />);
    expect(card).toHaveAttribute('aria-pressed', 'true');
    expect(card).toHaveClass('border-primary');
    expect(card.querySelector('svg')).not.toBeNull();
  });

  it('announces the current value with aria-current, never aria-pressed', () => {
    const { card, rerender } = renderCard({ selected: true, announce: 'current' });
    expect(card).toHaveAttribute('aria-current', 'true');
    expect(card).not.toHaveAttribute('aria-pressed');

    rerender(<OptionCard title="Ocean" selected={false} announce="current" />);
    expect(card).not.toHaveAttribute('aria-current');
  });

  it('is a plain action when no choice is given', () => {
    const onClick = vi.fn();
    const { card } = renderCard({ onClick });
    expect(card).not.toHaveAttribute('aria-pressed');
    expect(card).toHaveAttribute('type', 'button');
    return userEvent
      .setup()
      .click(card)
      .then(() => expect(onClick).toHaveBeenCalledTimes(1));
  });

  it('names itself from its words, its picture decorative, its foot read with it', () => {
    renderCard({
      icon: <svg data-testid="picture" />,
      detail: 'The quick brown fox',
      footer: 'Preview',
    });
    const card = screen.getByRole('button', {
      name: 'Ocean A calm blue The quick brown fox Preview',
    });
    expect(card).toBeInTheDocument();
    expect(screen.getByTestId('picture').parentElement).toHaveAttribute('aria-hidden', 'true');
  });

  it('alternates its ground with its parent’s: the page’s inside a card, the card’s on the page', () => {
    const { card, rerender } = renderCard();
    expect(card).toHaveClass('bg-background');
    expect(card).not.toHaveClass('bg-card');

    rerender(<OptionCard title="Ocean" surface="primary" />);
    expect(card).toHaveClass('bg-card');
    expect(card).not.toHaveClass('bg-background');
  });

  it('keeps a busy card as it is: the cursor waits, nothing dims', () => {
    const { card } = renderCard({ selected: true, 'aria-disabled': true });
    expect(card).toHaveAttribute('aria-disabled', 'true');
    expect(card.className).not.toMatch(/aria-disabled:opacity/);
  });
});

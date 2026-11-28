import { render, screen, cleanup } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { FocusDial, dialShare } from '../FocusDial';

afterEach(cleanup);

const CIRCUMFERENCE = 2 * Math.PI * 52;

describe('the share of the planned time still ahead', () => {
  it.each([
    [1500, 1500, 1],
    [750, 1500, 0.5],
    [0, 1500, 0],
  ])('reads %i s left of %i s planned as %f', (remaining, planned, share) => {
    expect(dialShare(remaining, planned)).toBe(share);
  });

  it('stays within the ring when the clock and the plan disagree', () => {
    expect(dialShare(1800, 1500)).toBe(1);
    expect(dialShare(-5, 1500)).toBe(0);
  });

  it('lights nothing when no plan is known, never a whole ring', () => {
    expect(dialShare(300, 0)).toBe(0);
    expect(dialShare(Number.NaN, 1500)).toBe(0);
  });
});

describe('the ring around the timer', () => {
  it('is hidden from the ear while the timer in its middle keeps its role and name', () => {
    render(
      <FocusDial share={0.5}>
        <span role="timer" aria-label="Time remaining">
          12:30
        </span>
      </FocusDial>
    );
    expect(screen.getByTestId('focus-dial')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('timer', { name: 'Time remaining' })).toHaveTextContent('12:30');
  });

  it('opens the spent share from the top with an offset that stays positive', () => {
    render(<FocusDial share={0.25}>00:00</FocusDial>);
    expect(screen.getByTestId('focus-dial')).toHaveAttribute('data-share', '0.250');
    const offset = Number(screen.getByTestId('focus-dial-lit').getAttribute('stroke-dashoffset'));
    // One turn of the pattern is two circumferences: 1.25 of them leaves three
    // quarters of a gap before the lit quarter that ends back at the top.
    expect(offset).toBeCloseTo(CIRCUMFERENCE * 1.25, 6);
    expect(offset).toBeGreaterThan(0);
  });

  it('draws the whole ring before the start and no lit arc once the time is spent', () => {
    const { rerender } = render(<FocusDial share={1}>25:00</FocusDial>);
    expect(
      Number(screen.getByTestId('focus-dial-lit').getAttribute('stroke-dashoffset'))
    ).toBeCloseTo(CIRCUMFERENCE * 2, 6);
    rerender(<FocusDial share={0}>00:00</FocusDial>);
    expect(screen.queryByTestId('focus-dial-lit')).not.toBeInTheDocument();
  });

  it('holds a share outside its bounds instead of drawing past the ring', () => {
    const { rerender } = render(<FocusDial share={3}>25:00</FocusDial>);
    expect(screen.getByTestId('focus-dial')).toHaveAttribute('data-share', '1.000');
    rerender(<FocusDial share={-1}>00:00</FocusDial>);
    expect(screen.getByTestId('focus-dial')).toHaveAttribute('data-share', '0.000');
  });
});

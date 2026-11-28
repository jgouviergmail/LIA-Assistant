import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CalendarDays } from '@/lib/icons';
import { FilterChip } from '../filter-chip';

afterEach(cleanup);

describe('FilterChip', () => {
  it('is a native toggle button named by its label alone, glyph or not', () => {
    const { rerender } = render(
      <FilterChip active label="Par jour" icon={CalendarDays} onToggle={() => undefined} />
    );
    expect(screen.getByRole('button', { name: 'Par jour', pressed: true })).toBeVisible();
    rerender(<FilterChip active={false} label="25 min" onToggle={() => undefined} />);
    const chip = screen.getByRole('button', { name: '25 min', pressed: false });
    expect(chip).toHaveAttribute('type', 'button');
    // A value that says itself carries no glyph: nothing but its words is drawn.
    expect(chip).toHaveTextContent(/^25 min$/);
    expect(chip.childElementCount).toBe(0);
  });

  it('asks its caller to toggle from the pointer and from the keyboard', async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();
    render(<FilterChip active={false} label="By session" onToggle={onToggle} />);
    await user.click(screen.getByRole('button', { name: 'By session' }));
    await user.tab({ shift: true });
    await user.tab();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');
    expect(onToggle).toHaveBeenCalledTimes(3);
  });
});

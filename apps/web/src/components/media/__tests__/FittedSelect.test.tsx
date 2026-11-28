/**
 * The fitted list: one list a person uses, and a twin the row measures, out of every reach.
 *
 * Its geometry (the row giving way rather than the label) is the browser's, proven by
 * `e2e/smoke/dashboard-media.spec.ts`; here, what a person and their tools meet.
 */
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';

import { FittedSelect } from '../FittedSelect';

function List({ chosen, onChange = vi.fn() }: { chosen: string; onChange?: () => void }) {
  return (
    <FittedSelect aria-label="Selection" value={chosen} chosen={chosen} onChange={onChange}>
      <option value="Now showing">Now showing</option>
      <option value="Out this week">Out this week</option>
    </FittedSelect>
  );
}

describe('FittedSelect', () => {
  it('offers ONE list, named, with every option, and lets a choice through', async () => {
    const onChange = vi.fn();
    const { user } = renderWithProviders(<List chosen="Now showing" onChange={onChange} />);

    const lists = screen.getAllByRole('combobox');
    expect(lists).toHaveLength(1);
    expect(lists[0]).toHaveAccessibleName('Selection');
    expect(screen.getAllByRole('option').map(option => option.textContent)).toEqual([
      'Now showing',
      'Out this week',
    ]);
    await user.selectOptions(lists[0], 'Out this week');
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('measures on a twin nobody reaches, holding the chosen label alone', () => {
    const { container, rerender } = renderWithProviders(<List chosen="Now showing" />);
    const twin = container.querySelector<HTMLSelectElement>('select[aria-hidden="true"]');

    expect(twin).not.toBeNull();
    expect(twin).toHaveAttribute('inert');
    expect(twin).toHaveAttribute('tabindex', '-1');
    expect(twin?.className).toContain('invisible');
    expect([...(twin?.options ?? [])].map(option => option.text)).toEqual(['Now showing']);

    // A new choice is what the row then holds.
    rerender(<List chosen="Out this week" />);
    expect([...(twin?.options ?? [])].map(option => option.text)).toEqual(['Out this week']);
  });
});

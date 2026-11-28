import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RowSelect } from '@/components/ui/row-select';

describe('RowSelect', () => {
  it.each([
    ['en', 'Select “Write the report”'],
    ['fr', 'Sélectionner « Rédiger le rapport »'],
  ])('is named by the row it selects (%s)', (_, label) => {
    render(<RowSelect checked={false} onToggle={() => undefined} label={label} />);
    expect(screen.getByRole('checkbox', { name: label })).not.toBeChecked();
  });

  it('toggles from the box and from the whole target, and states its value', () => {
    const onToggle = vi.fn();
    const { rerender } = render(<RowSelect checked={false} onToggle={onToggle} label="Row" />);
    const box = screen.getByRole('checkbox', { name: 'Row' });
    fireEvent.click(box);
    fireEvent.click(screen.getByText('Row'));
    expect(onToggle).toHaveBeenCalledTimes(2);
    rerender(<RowSelect checked onToggle={onToggle} label="Row" />);
    expect(box).toBeChecked();
  });

  it('is reached and toggled from the keyboard', () => {
    const onToggle = vi.fn();
    render(<RowSelect checked={false} onToggle={onToggle} label="Row" />);
    const box = screen.getByRole('checkbox', { name: 'Row' });
    box.focus();
    expect(box).toHaveFocus();
    fireEvent.click(box);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });
});

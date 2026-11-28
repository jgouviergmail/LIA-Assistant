/**
 * CalendarTarget — the calendar a chat card opened is said, and takes the focus once, when it
 * is first known. A re-read that fails later, or a calendar that leaves, is said by the status
 * without taking the keyboard back from where the person put it (owner rule 2026-11-26).
 */
import { describe, expect, it } from 'vitest';

import { act, renderWithProviders, screen } from '@/__tests__/test-utils';
import type { WorkbenchCalendar } from '@/lib/workbench/types';

import { CalendarTarget } from '../CalendarTarget';

const WORK: WorkbenchCalendar = {
  id: 'work',
  name: 'Work',
  color: null,
  primary: false,
  default: false,
  writable: true,
  manageable: true,
};

function Screen({ failed, target }: { failed: boolean; target: WorkbenchCalendar | undefined }) {
  return (
    <>
      <button type="button">Refresh</button>
      <CalendarTarget lng="en" requested="work" target={target} loading={false} failed={failed} />
    </>
  );
}

describe('CalendarTarget', () => {
  it('takes the focus once the calendar asked for is known', () => {
    renderWithProviders(<Screen failed={false} target={WORK} />);
    expect(screen.getByRole('status')).toHaveFocus();
  });

  it('leaves the focus where the person put it when a later re-read fails', () => {
    const view = renderWithProviders(<Screen failed={false} target={WORK} />);
    const refresh = screen.getByRole('button', { name: 'Refresh' });
    act(() => refresh.focus());

    view.rerender(<Screen failed target={undefined} />);

    expect(refresh).toHaveFocus();
    expect(screen.getByRole('status')).toHaveTextContent('workbench.calendar.failed');
  });
});

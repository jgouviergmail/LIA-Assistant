import { render, screen, cleanup } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FocusDuration } from '../FocusDuration';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
afterEach(cleanup);

describe('spent and planned duration', () => {
  it('shows independently kept work and plan with labelled units', () => {
    render(
      <FocusDuration
        duration={{ elapsed_seconds: 720, planned_seconds: 1500 }}
        plannedSeconds={900}
        lng="fr"
      />
    );
    expect(screen.getAllByRole('term').map(node => node.textContent)).toEqual([
      'focus.time_spent',
      'focus.time_planned',
    ]);
    expect(
      screen.getAllByRole('definition').map(node => node.textContent?.replace(/\s/g, ' '))
    ).toEqual(['12 min', '25 min']);
  });

  it('keeps known planned time but never substitutes zero for an unrecorded measurement', () => {
    render(<FocusDuration duration={null} plannedSeconds={1500} lng="fr" />);
    expect(
      screen.getAllByRole('definition').map(node => node.textContent?.replace(/\s/g, ' '))
    ).toEqual(['focus.time_unrecorded', '25 min']);
  });

  it('states the same terms and values on one line in a history row', () => {
    render(
      <FocusDuration compact duration={{ elapsed_seconds: 720, planned_seconds: 1500 }} lng="fr" />
    );
    expect(screen.getAllByRole('term').map(node => node.textContent)).toEqual([
      'focus.time_spent',
      'focus.time_planned',
    ]);
    expect(
      screen.getAllByRole('definition').map(node => node.textContent?.replace(/\s/g, ' '))
    ).toEqual(['12 min', '25 min']);
  });

  it('states that both values are unknown when the old source no longer exists', () => {
    render(<FocusDuration duration={null} lng="en" />);
    expect(screen.getAllByRole('definition').map(node => node.textContent)).toEqual([
      'focus.time_unrecorded',
      'focus.time_unrecorded',
    ]);
  });
});

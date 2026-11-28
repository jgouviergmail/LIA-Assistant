import { render, screen, cleanup } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FocusNextStep, FocusRecordDate } from '../FocusRecord';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
afterEach(cleanup);

const INSTANT = '2026-11-17T16:06:00Z';

describe('when a record was written', () => {
  it('states the whole date on its own, in the account zone and not the browser one', () => {
    render(<FocusRecordDate date={INSTANT} timezone="Pacific/Auckland" lng="en" />);
    // 16:06 UTC on the 17th is already the 18th in Auckland (UTC+13 in November).
    expect(screen.getByText(/^Nov 18, 2026, 5:06\sAM$/)).toBeVisible();
  });

  it('states the hour alone under a day heading and keeps the whole instant for a machine', () => {
    render(<FocusRecordDate date={INSTANT} timezone="Pacific/Auckland" lng="en" timeOnly />);
    const time = screen.getByText(/^5:06\sAM$/);
    expect(time).toHaveAttribute('datetime', INSTANT);
  });
});

describe('the next step of a record', () => {
  it.each([false, true])('keeps its term and its words when compact is %s', compact => {
    render(
      <dl>
        <FocusNextStep text="Write the conclusion." lng="en" compact={compact} />
      </dl>
    );
    expect(screen.getByRole('term')).toHaveTextContent('focus.next_step');
    expect(screen.getByRole('definition')).toHaveTextContent('Write the conclusion.');
  });
});

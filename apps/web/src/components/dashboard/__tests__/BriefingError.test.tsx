/**
 * BriefingError — the page's fallback when the briefing could not be read at all. Its Retry says
 * when its read is on its way and refuses a second one; once the briefing is read, the keyboard
 * it held goes on to the page, never to `<body>` (owner rule 2026-11-26).
 */
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { BriefingError } from '../BriefingError';

const RETRY = 'dashboard.briefing.errors.retry';

/** The page as the dashboard draws it: the fallback stands before the page's other doors. */
function Page({ failed, onRetry }: { failed: boolean; onRetry: () => Promise<void> }) {
  return (
    <main>
      {failed ? <BriefingError onRetry={onRetry} /> : <p>Briefing</p>}
      <button type="button">Quick access</button>
    </main>
  );
}

it('reads once while its Retry is on its way, then hands the keyboard on', async () => {
  const read = Promise.withResolvers<void>();
  const onRetry = vi.fn(() => read.promise);
  const user = userEvent.setup();
  const view = render(<Page failed onRetry={onRetry} />);
  const retry = screen.getByRole('button', { name: RETRY });
  await user.click(retry);
  expect(onRetry).toHaveBeenCalledOnce();

  // Busy, never disabled: the pressed Retry keeps the keyboard and refuses a second read.
  expect(retry).toHaveFocus();
  expect(retry).not.toBeDisabled();
  expect(retry).toHaveAttribute('aria-busy', 'true');
  await user.click(retry);
  expect(onRetry).toHaveBeenCalledOnce();

  // The read landed: the fallback, and its Retry, leave.
  view.rerender(<Page failed={false} onRetry={onRetry} />);
  await act(async () => read.resolve());
  expect(screen.queryByRole('button', { name: RETRY })).toBeNull();
  expect(document.body).not.toHaveFocus();
});

it('offers another read once its read failed again', async () => {
  const onRetry = vi.fn(async () => {});
  const user = userEvent.setup();
  render(<Page failed onRetry={onRetry} />);
  const retry = screen.getByRole('button', { name: RETRY });
  await user.click(retry);
  await act(async () => {});

  expect(retry).not.toHaveAttribute('aria-busy');
  await user.click(retry);
  expect(onRetry).toHaveBeenCalledTimes(2);
});

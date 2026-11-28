/**
 * RetryButton — the Retry of a failed read. The failure stays said while its retry reads, so the
 * Retry says it is on its way and refuses a second press; once the read lands, the failure leaves
 * with its Retry, and the keyboard the Retry held goes to what replaced it, never to the page
 * (owner rule 2026-11-26: a refresh never loses the focus).
 */
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import userEvent from '@testing-library/user-event';

import { act, render, screen } from '@/__tests__/test-utils';

import { RetryButton } from '../retry-button';

describe('RetryButton', () => {
  it('reads again on a press', async () => {
    const onRetry = vi.fn();
    render(
      <RetryButton busy={false} onRetry={onRetry}>
        Retry
      </RetryButton>
    );

    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));

    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('says its read is on its way and refuses another press, keeping the keyboard', async () => {
    const onRetry = vi.fn();
    render(
      <RetryButton busy onRetry={onRetry}>
        Retry
      </RetryButton>
    );
    const retry = screen.getByRole('button', { name: 'Retry' });
    act(() => retry.focus());

    await userEvent.click(retry);
    await userEvent.keyboard('{Enter}');

    expect(onRetry).not.toHaveBeenCalled();
    expect(retry).toHaveAttribute('aria-busy', 'true');
    expect(retry).toHaveAttribute('aria-disabled', 'true');
    expect(retry).not.toBeDisabled();
    expect(retry).toHaveFocus();
  });

  it('refuses a press while another act holds the screen, without saying it is on its way', async () => {
    const onRetry = vi.fn();
    render(
      <RetryButton busy={false} refused onRetry={onRetry}>
        Retry
      </RetryButton>
    );
    const retry = screen.getByRole('button', { name: 'Retry' });

    await userEvent.click(retry);

    expect(onRetry).not.toHaveBeenCalled();
    expect(retry).toHaveAttribute('aria-disabled', 'true');
    expect(retry).not.toHaveAttribute('aria-busy');
  });

  it('hands the keyboard to what the read brought once the failure leaves with it', async () => {
    // The Retry stands inside the failure it answers: both give way to the entries.
    function Section({ read }: { read: 'failed' | 'reading' | 'landed' }) {
      return (
        <section aria-label="history">
          <button type="button">Filters</button>
          {read === 'landed' ? (
            <ul>
              <li>
                <button type="button">First entry</button>
              </li>
            </ul>
          ) : (
            <div role="alert">
              <p>The history could not be read.</p>
              <RetryButton busy={read === 'reading'} onRetry={() => {}}>
                Retry
              </RetryButton>
            </div>
          )}
        </section>
      );
    }
    const view = render(<Section read="failed" />);
    act(() => screen.getByRole('button', { name: 'Retry' }).focus());

    view.rerender(<Section read="reading" />);
    expect(screen.getByRole('button', { name: 'Retry' })).toHaveFocus();

    view.rerender(<Section read="landed" />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'First entry' })).toHaveFocus();
  });

  it('keeps the keyboard where it went meanwhile', async () => {
    function Section({ failed }: { failed: boolean }) {
      const [, setSeen] = useState(0);
      return (
        <section aria-label="history">
          <button type="button" onClick={() => setSeen(seen => seen + 1)}>
            Filters
          </button>
          {failed && (
            <RetryButton busy={false} onRetry={() => {}}>
              Retry
            </RetryButton>
          )}
          <button type="button">First entry</button>
        </section>
      );
    }
    const view = render(<Section failed />);
    act(() => screen.getByRole('button', { name: 'Filters' }).focus());

    view.rerender(<Section failed={false} />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'Filters' })).toHaveFocus();
  });
});

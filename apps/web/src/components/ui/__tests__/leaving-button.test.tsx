/**
 * LeavingButton — a button its own act takes off the screen hands the keyboard to what replaced
 * it, never to the page, never to a field (owner rule 2026-11-26: a refresh never loses the focus).
 */
import { describe, expect, it, vi } from 'vitest';

import { act, render, screen } from '@/__tests__/test-utils';

import { LeavingButton } from '../leaving-button';

/** A key's row: once the key is accepted, the row leaves for the connected list below. */
function Keys({ accepted }: { accepted: boolean }) {
  return (
    <section aria-label="connectors">
      <input aria-label="Search connectors" />
      {!accepted && (
        <div>
          <input aria-label="Key" />
          <LeavingButton onClick={vi.fn()}>Save</LeavingButton>
        </div>
      )}
      <ul>
        <li>
          <button type="button">Connected service</button>
        </li>
      </ul>
    </section>
  );
}

describe('LeavingButton', () => {
  it('hands the keyboard to what follows its place once its row leaves, never to a field', async () => {
    const view = render(<Keys accepted={false} />);
    act(() => screen.getByRole('button', { name: 'Save' }).focus());

    view.rerender(<Keys accepted />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'Connected service' })).toHaveFocus();
  });

  it('moves nothing when the keyboard was elsewhere', async () => {
    const view = render(<Keys accepted={false} />);
    const search = screen.getByRole('textbox', { name: 'Search connectors' });
    act(() => search.focus());

    view.rerender(<Keys accepted />);
    await act(async () => {});

    expect(search).toHaveFocus();
  });
});

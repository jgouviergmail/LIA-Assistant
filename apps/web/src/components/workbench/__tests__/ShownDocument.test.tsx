/** Real DOM selection in panel and enlarged document views uses the shared target reader. */
import { describe, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen } from '@/__tests__/test-utils';
import type { ShownRead, ShownState } from '@/hooks/useShownDocument';
import { captureSelection } from '@/lib/selection-assist/targets';
import { ShownDocument, ShownReading } from '../ShownDocument';
vi.mock('next/dynamic', () => ({
  default: () =>
    function Viewer({ text }: { text: string }) {
      return <article>{text}</article>;
    },
}));

describe('document selection surfaces', () => {
  it.each([false, true])('reads the complete text in a document (enlarged=%s)', large => {
    renderWithProviders(
      <ShownDocument
        lng="en"
        name="notes.txt"
        large={large}
        shown={{ kind: 'text', text: 'Pay by Friday.', cut: false }}
      />
    );
    const passage = screen.getByText('Pay by Friday.');
    const range = document.createRange();
    range.selectNodeContents(passage);
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);
    expect(captureSelection(document)).toMatchObject({ mode: 'read', text: 'Pay by Friday.' });
    window.getSelection()?.removeAllRanges();
  });
});

describe('a read that failed, then worked', () => {
  const read = (state: ShownState, refreshing: boolean): ShownRead => ({
    state,
    refreshing,
    retry: vi.fn(),
  });

  function Detail({ shown }: { shown: ShownRead }) {
    return (
      <section aria-label="detail">
        <ShownReading lng="en" read={shown} name="Budget.txt" />
        <button type="button">Download</button>
      </section>
    );
  }

  it('keeps its Retry busy while it reads, then hands the keyboard to the document', async () => {
    const failed: ShownState = { kind: 'failed', refusal: null };
    const view = renderWithProviders(<Detail shown={read(failed, false)} />);
    const retry = screen.getByRole('button', { name: 'workbench.files.retry' });
    act(() => retry.focus());

    view.rerender(<Detail shown={read(failed, true)} />);
    expect(retry).toHaveFocus();
    expect(retry).toHaveAttribute('aria-busy', 'true');

    // The document lands in the Retry's place (owner rule 2026-11-26: never on <body>).
    view.rerender(<Detail shown={read({ kind: 'text', text: 'hello', cut: false }, false)} />);
    await act(async () => {});

    // Its scrollable text, the first thing that takes the keyboard where the Retry stood.
    expect(document.activeElement).toHaveTextContent('hello');
  });
});

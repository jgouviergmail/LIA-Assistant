/**
 * useHandOnLeave — a button, or a bar of them, that leaves the screen holding the keyboard hands
 * it to the first control of its region still on screen: never a field where typing begins,
 * which would take words nobody meant for it and raise a phone's keyboard (owner rule
 * 2026-11-26: a refresh never loses the focus).
 */
import { useRef } from 'react';
import { describe, expect, it } from 'vitest';

import { act, render, screen } from '@/__tests__/test-utils';

import { useHandOnLeave } from '../useHandOnLeave';

/** A selection's bar: it goes with the selection its act settled. */
function Bar() {
  const bar = useRef<HTMLDivElement>(null);
  useHandOnLeave(bar);
  return (
    <div ref={bar}>
      <button type="button">Archive</button>
    </div>
  );
}

function Pane({ selecting, rows = true }: { selecting: boolean; rows?: boolean }) {
  return (
    <section aria-label="files">
      <input type="search" aria-label="Find a file" />
      {rows && <button type="button">First file</button>}
      {selecting && <Bar />}
    </section>
  );
}

describe('useHandOnLeave', () => {
  it('hands the keyboard to the first control of its region, past a field', async () => {
    const view = render(<Pane selecting />);
    act(() => screen.getByRole('button', { name: 'Archive' }).focus());

    view.rerender(<Pane selecting={false} />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'First file' })).toHaveFocus();
  });

  it('leaves the focus on the page rather than in a field', async () => {
    const view = render(<Pane selecting rows={false} />);
    act(() => screen.getByRole('button', { name: 'Archive' }).focus());

    view.rerender(<Pane selecting={false} rows={false} />);
    await act(async () => {});

    expect(screen.getByRole('searchbox', { name: 'Find a file' })).not.toHaveFocus();
  });

  it('hands it to what replaced the control, never to a control above it', async () => {
    function Panel({ failed }: { failed: boolean }) {
      return (
        <section aria-label="messages">
          <button type="button">Folders</button>
          <p>Inbox</p>
          {failed ? <Retry /> : <button type="button">First message</button>}
        </section>
      );
    }
    function Retry() {
      const button = useRef<HTMLButtonElement>(null);
      useHandOnLeave(button);
      return (
        <button ref={button} type="button">
          Retry
        </button>
      );
    }
    const view = render(<Panel failed />);
    act(() => screen.getByRole('button', { name: 'Retry' }).focus());

    view.rerender(<Panel failed={false} />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'First message' })).toHaveFocus();
  });

  it('keeps it in its row: a chip that leaves never sends it to the next message', async () => {
    function Chip() {
      const chip = useRef<HTMLButtonElement>(null);
      useHandOnLeave(chip);
      return (
        <button ref={chip} type="button">
          Block
        </button>
      );
    }
    // Two answers as the chat draws them: words, then a row of chips; the composer below.
    function Thread({ blocked }: { blocked: boolean }) {
      return (
        <main>
          <div>
            <div>
              <p>relayed message</p>
              <div>
                <button type="button">Copy</button>
                <button type="button">Reply</button>
                {!blocked && <Chip />}
              </div>
            </div>
            <div>
              <p>a later answer</p>
              <div>
                <button type="button">Copy later answer</button>
              </div>
            </div>
          </div>
          <form aria-label="composer">
            <textarea aria-label="message" />
            <button type="submit">Send</button>
          </form>
        </main>
      );
    }
    const view = render(<Thread blocked={false} />);
    act(() => screen.getByRole('button', { name: 'Block' }).focus());

    view.rerender(<Thread blocked />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'Copy' })).toHaveFocus();
  });

  it('stops on the checked option of a choice, as Tab does, never on an unchecked one', async () => {
    function Retry() {
      const button = useRef<HTMLButtonElement>(null);
      useHandOnLeave(button);
      return (
        <button ref={button} type="button">
          Retry
        </button>
      );
    }
    function Theme({ failed }: { failed: boolean }) {
      return (
        <section aria-label="theme">
          {failed && <Retry />}
          <fieldset>
            <input type="radio" name="mode" value="light" aria-label="Light" readOnly />
            <input type="radio" name="mode" value="dark" aria-label="Dark" checked readOnly />
          </fieldset>
        </section>
      );
    }
    const view = render(<Theme failed />);
    act(() => screen.getByRole('button', { name: 'Retry' }).focus());

    view.rerender(<Theme failed={false} />);
    await act(async () => {});

    expect(screen.getByRole('radio', { name: 'Dark' })).toHaveFocus();
  });

  it('moves nothing when the keyboard was elsewhere', async () => {
    const view = render(<Pane selecting />);
    const find = screen.getByRole('searchbox', { name: 'Find a file' });
    act(() => find.focus());

    view.rerender(<Pane selecting={false} />);
    await act(async () => {});

    expect(find).toHaveFocus();
  });
});

/**
 * useFocusKeeper — a list that changes under the keyboard gives the focus back.
 *
 * Chrome blurs a focused node React removes or moves, inside the DOM call;
 * jsdom does not (measured 2026-11-26/27), so `emulateChromeBlur` does it where
 * the path matters. React gives the focus back to a node it only MOVED (it is
 * still on the page); what the keeper gives back is a control remounted under
 * another group, one removed, and one whose layer closed. The Playwright journey
 * `spaces-list-refresh.spec.ts` proves it in the browser.
 */
import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import {
  act,
  fireEvent,
  render,
  renderWithProviders,
  screen,
  waitFor,
} from '@/__tests__/test-utils';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { useConfirm } from '@/components/ui/use-confirm';
import {
  FOCUS_KEY_ATTRIBUTE,
  focusIsLost,
  focusKey,
  pickKeptFocus,
  useFocusKeeper,
} from '../useFocusKeeper';

describe('pickKeptFocus', () => {
  const mark = { key: 'toggle:b', kind: 'toggle', index: 1 };

  it('keeps the same control when it is still on screen, wherever it moved', () => {
    expect(pickKeptFocus(mark, ['toggle:b', 'card:a', 'toggle:a'])).toBe('toggle:b');
  });

  it('hands the focus to the control of the same kind now at its place', () => {
    expect(pickKeptFocus(mark, ['card:a', 'toggle:a', 'toggle:c'])).toBe('toggle:c');
  });

  it('takes the last one of its kind when it was past the end', () => {
    expect(pickKeptFocus({ ...mark, index: 4 }, ['toggle:a', 'card:a'])).toBe('toggle:a');
  });

  it('names nobody when no control of its kind remains', () => {
    expect(pickKeptFocus(mark, ['card:a', 'favorite:a'])).toBeNull();
  });
});

function Harness({ items, hidden = false }: { items: string[]; hidden?: boolean }) {
  const list = useRef<HTMLUListElement>(null);
  const folded = useRef<HTMLButtonElement>(null);
  const fallback = useRef<HTMLButtonElement>(null);
  useFocusKeeper(list, { fallbacks: () => [folded.current, fallback.current] });
  return (
    <>
      {/* A disabled control refuses the focus, as one folded away on a phone does. */}
      <button ref={folded} type="button" disabled={hidden}>
        folded
      </button>
      <button ref={fallback} type="button">
        fallback
      </button>
      <ul ref={list}>
        {items.map(item => (
          <li key={item}>
            <button type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('toggle', item) }}>
              {item}
            </button>
          </li>
        ))}
      </ul>
      <button type="button">outside</button>
    </>
  );
}

function Groups({ favorites, others }: { favorites: string[]; others: string[] }) {
  const root = useRef<HTMLDivElement>(null);
  useFocusKeeper(root);
  const group = (items: string[], name: string) => (
    <ul aria-label={name}>
      {items.map(item => (
        <li key={item}>
          <button type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('favorite', item) }}>
            {item}
          </button>
        </li>
      ))}
    </ul>
  );
  return (
    <div ref={root}>
      {group(favorites, 'favorites')}
      {group(others, 'others')}
    </div>
  );
}

/** A list whose row opened a dialog, rendered outside the list as a portal is. */
function WithDialog({ items, dialog }: { items: string[]; dialog: boolean }) {
  const list = useRef<HTMLUListElement>(null);
  useFocusKeeper(list);
  return (
    <>
      <ul ref={list}>
        {items.map(item => (
          <li key={item}>
            <button type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('row', item) }}>
              {item}
            </button>
          </li>
        ))}
      </ul>
      {dialog && (
        <div role="alertdialog" aria-label="delete">
          <button type="button">confirm</button>
        </div>
      )}
    </>
  );
}

/** Rows a person renames in place: each holds a field, the page a button after them. */
function Named({ items }: { items: string[] }) {
  const list = useRef<HTMLUListElement>(null);
  const after = useRef<HTMLButtonElement>(null);
  useFocusKeeper(list, { fallbacks: () => [list.current, after.current] });
  return (
    <>
      <ul ref={list}>
        {items.map(item => (
          <li key={item}>
            <input
              aria-label={`name of ${item}`}
              {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('name', item) }}
            />
          </li>
        ))}
      </ul>
      <button ref={after} type="button">
        after
      </button>
    </>
  );
}

/** A list whose rows save on their way out: the blur commits the list inside the move. */
function SavesOnBlur({ items }: { items: string[] }) {
  const list = useRef<HTMLUListElement>(null);
  const [, setSaved] = useState(0);
  useFocusKeeper(list);
  return (
    <ul ref={list}>
      {items.map(item => (
        <li key={item}>
          <button
            type="button"
            {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('row', item) }}
            onBlur={() => flushSync(() => setSaved(count => count + 1))}
          >
            {item}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Cards of two fields each, remounted as a re-read renews them (`version`). */
function Drafts({ items, version }: { items: string[]; version: number }) {
  const list = useRef<HTMLDivElement>(null);
  useFocusKeeper(list);
  return (
    <div ref={list}>
      {items.map(item => (
        <article
          key={`${item}-${version}`}
          aria-label={item}
          {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('draft', item) }}
        >
          <input aria-label={`title of ${item}`} />
          <input aria-label={`notes of ${item}`} />
        </article>
      ))}
    </div>
  );
}

/** A board drawn once loaded: the keeper's region is committed after its first render. */
function LoadedLater({ items }: { items: string[] | null }) {
  const board = useRef<HTMLDivElement>(null);
  useFocusKeeper(board);
  if (items === null) return <p>loading</p>;
  return (
    <div ref={board}>
      {items.map(item => (
        <button key={item} type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('row', item) }}>
          {item}
        </button>
      ))}
    </div>
  );
}

/** Cards a phone does not focus: the key sits on the card, the focus on its controls. */
function Cards({ items }: { items: string[] }) {
  const list = useRef<HTMLDivElement>(null);
  useFocusKeeper(list);
  return (
    <div ref={list}>
      {items.map(item => (
        <article
          key={item}
          aria-label={item}
          {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('card', item) }}
        >
          <button type="button">{`open ${item}`}</button>
          <button type="button">{`menu ${item}`}</button>
        </article>
      ))}
    </div>
  );
}

describe('useFocusKeeper', () => {
  it('follows a region drawn only once its list has loaded', () => {
    const view = render(<LoadedLater items={null} />);
    view.rerender(<LoadedLater items={['a', 'b', 'c']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    view.rerender(<LoadedLater items={['a', 'c']} />);
    expect(screen.getByRole('button', { name: 'c' })).toHaveFocus();
  });

  it('hands the focus to the first control of the card that takes its place', () => {
    const view = render(<Cards items={['a', 'b', 'c']} />);
    act(() => screen.getByRole('button', { name: 'menu b' }).focus());
    view.rerender(<Cards items={['a', 'c']} />);
    expect(screen.getByRole('button', { name: 'open c' })).toHaveFocus();
  });

  it('follows a control remounted in another group', () => {
    const view = render(<Groups favorites={[]} others={['a', 'b']} />);
    const b = screen.getByRole('button', { name: 'b' });
    act(() => b.focus());
    view.rerender(<Groups favorites={['b']} others={['a']} />);
    const moved = screen.getByRole('button', { name: 'b' });
    expect(moved).not.toBe(b);
    expect(moved).toHaveFocus();
  });

  it('leaves the focus on a control its list reordered', () => {
    const view = render(<Harness items={['a', 'b', 'c']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    view.rerender(<Harness items={['c', 'a', 'b']} />);
    expect(screen.getByRole('button', { name: 'b' })).toHaveFocus();
  });

  it('hands the focus to the next control when the focused one leaves the list', () => {
    const view = render(<Harness items={['a', 'b', 'c']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    view.rerender(<Harness items={['a', 'c']} />);
    expect(screen.getByRole('button', { name: 'c' })).toHaveFocus();
  });

  it('hands the focus to the previous control when the last one leaves the list', () => {
    const view = render(<Harness items={['a', 'b']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    view.rerender(<Harness items={['a']} />);
    expect(screen.getByRole('button', { name: 'a' })).toHaveFocus();
  });

  it('hands the focus to the first fallback when the list empties', () => {
    const view = render(<Harness items={['a']} />);
    act(() => screen.getByRole('button', { name: 'a' }).focus());
    view.rerender(<Harness items={[]} />);
    expect(screen.getByRole('button', { name: 'folded' })).toHaveFocus();
  });

  it('passes over a fallback that cannot take the focus', () => {
    const view = render(<Harness items={['a']} hidden />);
    act(() => screen.getByRole('button', { name: 'a' }).focus());
    view.rerender(<Harness items={[]} hidden />);
    expect(screen.getByRole('button', { name: 'fallback' })).toHaveFocus();
  });

  it('never takes back a focus the person moved out of the list', async () => {
    const view = render(<Harness items={['a', 'b']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    act(() => screen.getByRole('button', { name: 'outside' }).focus());
    await act(async () => {});
    view.rerender(<Harness items={['a']} />);
    expect(screen.getByRole('button', { name: 'outside' })).toHaveFocus();
  });

  it('gives the focus back to the list when a dialog closes on an opener that is gone', async () => {
    const view = render(<WithDialog items={['a', 'b', 'c']} dialog />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    act(() => screen.getByRole('button', { name: 'confirm' }).focus());
    await act(async () => {});
    view.rerender(<WithDialog items={['a', 'c']} dialog={false} />);
    expect(screen.getByRole('button', { name: 'c' })).toHaveFocus();
  });

  it('gives the focus back to the very opener when a dialog closes on it', async () => {
    const view = render(<WithDialog items={['a', 'b']} dialog />);
    const b = screen.getByRole('button', { name: 'b' });
    act(() => b.focus());
    act(() => screen.getByRole('button', { name: 'confirm' }).focus());
    await act(async () => {});
    view.rerender(<WithDialog items={['a', 'b']} dialog={false} />);
    expect(b).toHaveFocus();
  });

  it('never takes back a focus the person let go of', async () => {
    const view = render(<Harness items={['a', 'b']} />);
    const b = screen.getByRole('button', { name: 'b' });
    act(() => b.focus());
    act(() => b.blur());
    await act(async () => {});
    view.rerender(<Harness items={['b', 'a']} />);
    expect(document.body).toHaveFocus();
  });

  it('leaves a dialog opened from the list its own focus while it is open', async () => {
    const view = render(<WithDialog items={['a', 'b']} dialog />);
    const b = screen.getByRole('button', { name: 'b' });
    act(() => b.focus());
    const confirm = screen.getByRole('button', { name: 'confirm' });
    act(() => confirm.focus());
    // The dialog's control lets the focus go: the dialog moves it, never the list.
    act(() => confirm.blur());
    await act(async () => {});
    expect(document.body).toHaveFocus();
    view.rerender(<WithDialog items={['a', 'b']} dialog />);
    expect(document.body).toHaveFocus();

    // It closes with nothing focused in it: the person let the focus go there, and a modal
    // dialog gives it back to its opener itself.
    view.rerender(<WithDialog items={['a', 'b']} dialog={false} />);
    expect(document.body).toHaveFocus();
    view.rerender(<WithDialog items={['b', 'a']} dialog={false} />);
    expect(document.body).toHaveFocus();
  });

  it('gives a field back to the person typing in it, moved or remounted', () => {
    const view = render(<Named items={['a', 'b']} />);
    act(() => screen.getByRole('textbox', { name: 'name of b' }).focus());
    view.rerender(<Named items={['b', 'a']} />);
    expect(screen.getByRole('textbox', { name: 'name of b' })).toHaveFocus();
  });

  it('gives back the very field of a remounted card the person was typing in', () => {
    const view = render(<Drafts items={['a', 'b']} version={1} />);
    act(() => screen.getByRole('textbox', { name: 'notes of b' }).focus());

    view.rerender(<Drafts items={['a', 'b']} version={2} />);

    expect(screen.getByRole('textbox', { name: 'notes of b' })).toHaveFocus();
  });

  it('never chooses another field for them: a row gone, typing lands nowhere unasked', () => {
    const view = render(<Named items={['a', 'b', 'c']} />);
    act(() => screen.getByRole('textbox', { name: 'name of b' }).focus());
    view.rerender(<Named items={['a', 'c']} />);
    expect(screen.getByRole('textbox', { name: 'name of c' })).not.toHaveFocus();
    expect(screen.getByRole('button', { name: 'after' })).toHaveFocus();
  });

  it('lets go of the mark when the keyboard moves into a dialog that is not modal', async () => {
    function Docked({ items, composer }: { items: string[]; composer: boolean }) {
      const list = useRef<HTMLUListElement>(null);
      useFocusKeeper(list);
      return (
        <>
          <ul ref={list}>
            {items.map(item => (
              <li key={item}>
                <button type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('row', item) }}>
                  {item}
                </button>
              </li>
            ))}
          </ul>
          {composer && (
            <div role="dialog" aria-modal="false" aria-label="composer">
              <button type="button">send</button>
            </div>
          )}
        </>
      );
    }
    const view = render(<Docked items={['a', 'b']} composer />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());
    // The person went to the docked composer, then let the keyboard go there.
    const send = screen.getByRole('button', { name: 'send' });
    act(() => send.focus());
    act(() => send.blur());
    await act(async () => {});

    // Later the composer closes, and a re-read commits the list: nothing is taken back.
    view.rerender(<Docked items={['a', 'b']} composer={false} />);
    view.rerender(<Docked items={['a', 'b', 'c']} composer={false} />);

    expect(document.body).toHaveFocus();
  });

  it('lets a Tab go on its way while a blur commits the list', () => {
    render(<SavesOnBlur items={['a', 'b']} />);
    const a = screen.getByRole('button', { name: 'a' });
    const b = screen.getByRole('button', { name: 'b' });
    act(() => a.focus());
    const takenBack = vi.fn();
    a.addEventListener('focus', takenBack);
    act(() => b.focus());
    expect(takenBack).not.toHaveBeenCalled();
    expect(b).toHaveFocus();
  });
});

/** A list whose row opens a ticket, whose Delete asks a confirmation: a layer from a layer. */
function Board() {
  const page = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const { confirm, confirmDialog } = useConfirm();
  useFocusKeeper(page);
  return (
    <div ref={page}>
      <button
        type="button"
        {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('ticket', 't1') }}
        onClick={() => setOpen(true)}
      >
        ticket
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogTitle>Ticket</DialogTitle>
          <Button onClick={() => void confirm({ title: 'Delete?' })}>delete</Button>
        </DialogContent>
      </Dialog>
      {confirmDialog}
    </div>
  );
}

/**
 * A row's own menu, with its own state, beside the list as a portal is: its fade ends on a click
 * the test dispatches without moving the focus, so the keeper's owner does not commit.
 */
function RowMenu() {
  const [open, setOpen] = useState(true);
  if (!open) return null;
  return (
    <div role="menu" aria-label="row actions">
      <div role="menuitem" tabIndex={-1}>
        rename
      </div>
      <button type="button" tabIndex={-1} onClick={() => setOpen(false)}>
        fade out
      </button>
    </div>
  );
}

function RowsWithMenu({ poll }: { poll: number }) {
  const list = useRef<HTMLUListElement>(null);
  useFocusKeeper(list);
  return (
    <>
      <ul ref={list} data-poll={poll}>
        <li>
          <button type="button" {...{ [FOCUS_KEY_ATTRIBUTE]: focusKey('row', 'a') }}>
            row menu
          </button>
        </li>
      </ul>
      <RowMenu />
    </>
  );
}

/** A plain list, with no keeper: what React does by itself. */
function Plain({ items }: { items: string[] }) {
  return (
    <ul>
      {items.map(item => (
        <li key={item}>
          <button type="button">{item}</button>
        </li>
      ))}
    </ul>
  );
}

describe('useFocusKeeper, in the order Chrome runs the events', () => {
  let restore: () => void = () => {};
  afterEach(() => restore());

  it('needs no keeper for a control its list only moved: React gives the focus back', () => {
    restore = emulateChromeBlur();
    const view = render(<Plain items={['a', 'b', 'c']} />);
    const b = screen.getByRole('button', { name: 'b' });
    const blurs = vi.fn();
    b.addEventListener('blur', blurs);
    act(() => b.focus());

    view.rerender(<Plain items={['c', 'a', 'b']} />);

    expect(blurs).toHaveBeenCalledOnce();
    expect(b).toHaveFocus();
  });

  it('follows a control remounted in another group, blurred on its way out', async () => {
    restore = emulateChromeBlur();
    const view = render(<Groups favorites={[]} others={['a', 'b']} />);
    act(() => screen.getByRole('button', { name: 'b' }).focus());

    view.rerender(<Groups favorites={['b']} others={['a']} />);
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'b' })).toHaveFocus();
  });

  it('leaves a layer opened from a layer to the layer still open, never the list behind it', async () => {
    restore = emulateChromeBlur();
    const { user } = renderWithProviders(<Board />);
    act(() => screen.getByRole('button', { name: 'ticket' }).focus());
    await user.keyboard('{Enter}');
    const remove = await screen.findByRole('button', { name: 'delete' });
    await waitFor(() => expect(remove).toHaveFocus());
    await user.keyboard('{Enter}');
    const cancel = await screen.findByRole('button', { name: 'common.cancel' });
    await waitFor(() => expect(cancel).toHaveFocus());

    await user.keyboard('{Enter}');
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    // The confirmation's own focus return runs once it has gone.
    await act(async () => {
      await new Promise(resolve => setTimeout(resolve, 20));
    });

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'delete' })).toHaveFocus();
  });

  it('never takes back a focus let go of inside a layer opened from the list', async () => {
    const view = render(<RowsWithMenu poll={0} />);
    const row = screen.getByRole('button', { name: 'row menu' });
    act(() => row.focus());
    const item = screen.getByRole('menuitem', { name: 'rename' });
    act(() => item.focus());
    // A click on blank space: the item blurs while the menu fades out, still on the page.
    act(() => item.blur());
    await act(async () => {});
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'fade out' }));
    });
    await act(async () => {});
    expect(screen.queryByRole('menu')).toBeNull();

    // Much later, a poll commits the list.
    view.rerender(<RowsWithMenu poll={1} />);

    expect(row).not.toHaveFocus();
    expect(document.body).toHaveFocus();
  });
});

describe('focusIsLost', () => {
  function Two() {
    return (
      <>
        <button type="button">from</button>
        <button type="button">to</button>
      </>
    );
  }

  it('reads a focus between the control it left and the one it reaches as on its way', () => {
    render(<Two />);
    const from = screen.getByRole('button', { name: 'from' });
    const to = screen.getByRole('button', { name: 'to' });
    act(() => from.focus());
    act(() => from.blur());
    expect(focusIsLost()).toBe(true);
    // What a browser shows inside a Tab: <body> active, the move announced, its focusin to come.
    from.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: to }));
    expect(focusIsLost()).toBe(false);
    to.dispatchEvent(new FocusEvent('focusin', { bubbles: true }));
    expect(focusIsLost()).toBe(true);
  });

  it('reads a move toward a control taken off the page as lost', () => {
    render(<Two />);
    const from = screen.getByRole('button', { name: 'from' });
    // Not React's: the page takes it off while the move is on its way.
    const gone = document.createElement('button');
    document.body.append(gone);
    act(() => from.focus());
    act(() => from.blur());
    from.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: gone }));
    expect(focusIsLost()).toBe(false);
    gone.remove();
    expect(focusIsLost()).toBe(true);
  });

  it('reads a move toward a control its commit disabled as lost: the browser gave it up', () => {
    render(<Two />);
    const from = screen.getByRole('button', { name: 'from' });
    const to = screen.getByRole('button', { name: 'to' });
    act(() => from.focus());
    act(() => from.blur());
    from.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: to }));
    expect(focusIsLost()).toBe(false);

    // The blur's commit disables the target: Chrome aborts the move, no focusin comes.
    act(() => {
      if (to instanceof HTMLButtonElement) to.disabled = true;
    });

    expect(focusIsLost()).toBe(true);
  });

  it('reads a move toward a control its commit hid as lost', () => {
    render(<Two />);
    const from = screen.getByRole('button', { name: 'from' });
    const to = screen.getByRole('button', { name: 'to' });
    act(() => from.focus());
    act(() => from.blur());
    from.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: to }));
    expect(focusIsLost()).toBe(false);

    // jsdom draws nothing: the browser's own answer, once the commit hid the target.
    Object.defineProperty(to, 'checkVisibility', { configurable: true, value: () => false });

    expect(focusIsLost()).toBe(true);
  });

  it('never reads a focused control as lost', () => {
    render(<Two />);
    act(() => screen.getByRole('button', { name: 'to' }).focus());
    expect(focusIsLost()).toBe(false);
  });
});

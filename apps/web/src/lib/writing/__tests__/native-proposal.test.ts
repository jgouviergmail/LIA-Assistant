import { describe, expect, it, vi } from 'vitest';
import {
  NativeProposalSession,
  type ProposalChange,
  type ProposalEngine,
} from '../native-proposal';
import type { ProposalSessionState } from '../proposal-reader';

const STAMP = { author: 'LIA', date: '2026-11-26T09:30:00Z', ids: ['41', '42'] };

/** A proposal engine that records what the session asked of it. */
function engine(changes: ProposalChange[], active: string[] = [], pageSize = 50) {
  const listeners = {
    list: [] as ((slice: { listStatus: string; total: number }) => void)[],
    selection: [] as ((slice: { activeChangeIds?: readonly string[] }) => void)[],
    change: [] as (() => void)[],
  };
  const calls: string[] = [];
  const decided: string[][] = [];
  /** Where the person stands: under the caret, and the change the navigation reached. */
  const cursor = { caret: active, reached: null as string | null };
  let items = changes;
  const port: ProposalEngine = {
    ui: {
      trackChanges: {
        observe: listener => {
          listeners.list.push(listener);
          return () => undefined;
        },
        getSnapshot: () => ({ activeId: cursor.reached }),
        list: () => items,
        scrollTo: async id => {
          calls.push(`scroll:${id}`);
        },
        navigateNext: async () => {
          calls.push('next');
        },
        navigatePrevious: async () => {
          calls.push('previous');
        },
        rejectAsync: async id => {
          calls.push(`reject:${id}`);
          items = items.filter(item => item.id !== id);
          return { success: true };
        },
      },
      selection: {
        observe: listener => {
          listeners.selection.push(listener);
          return () => undefined;
        },
        getSnapshot: () => ({ activeChangeIds: cursor.caret }),
      },
      document: {
        onChange: listener => {
          listeners.change.push(listener);
          return () => undefined;
        },
      },
    },
    activeEditor: {
      doc: {
        trackChanges: {
          // The document's own addresses: never the interface's ids (measured on the engine).
          list: async ({ offset = 0 }) => ({
            total: items.length,
            items: items
              .slice(offset, offset + pageSize)
              .map(item => ({ ...item, id: `tc|${item.id}` })),
          }),
          decide: input => {
            decided.push(input.target.ids);
            return { success: true };
          },
        },
      },
    },
    setDocumentMode: mode => calls.push(`mode:${mode}`),
    setViewingOptions: options => calls.push(`view:${options.trackedChanges}`),
    setUser: async user => {
      calls.push(`user:${user.name}`);
    },
    export: async () => new Blob([`export:${decided.length}`]),
    setZoomMode: () => undefined,
    destroy: () => calls.push('destroy'),
  };
  return { port, listeners, calls, decided, cursor };
}

const LIA_BY_ID: ProposalChange = {
  id: 'a',
  imported: true,
  author: 'LIA',
  wordRevisionIds: { insert: '41' },
};
const LIA_MARK: ProposalChange = {
  id: 'b',
  imported: true,
  author: 'LIA',
  date: '2026-11-26T09:30:00.000Z',
};
const PERSON: ProposalChange = { id: 'c', imported: false, author: 'Ana' };
const FOREIGN: ProposalChange = {
  id: 'd',
  imported: true,
  author: 'Ana',
  date: '2026-11-20T10:00:00Z',
  wordRevisionIds: { delete: '7' },
};
const OLD_LIA: ProposalChange = {
  id: 'e',
  imported: true,
  author: 'LIA',
  date: '2026-11-01T08:00:00Z',
};

describe('a proposal reviewed in its own engine', () => {
  it('shows each view through the engine and keeps « Révision » while modifying', async () => {
    const { port, calls } = engine([]);
    const session = new NativeProposalSession(port, STAMP, () => undefined);

    session.show('initial');
    session.show('final');
    await session.modify('Jeanne');
    session.show('initial');

    expect(calls).toEqual([
      'mode:viewing',
      'view:original',
      'mode:viewing',
      'view:final',
      'user:Jeanne',
      'mode:suggesting',
    ]);
  });

  it('accepts only the proposal’s own and the person’s changes, never one it found', async () => {
    const { port, decided } = engine([LIA_BY_ID, LIA_MARK, PERSON, FOREIGN, OLD_LIA]);
    const session = new NativeProposalSession(port, STAMP, () => undefined);

    const packages = await session.acceptedPackages();

    expect(decided).toEqual([['tc|a', 'tc|b', 'tc|c']]);
    expect(await packages.tracked.text()).toBe('export:0');
    expect(await packages.final.text()).toBe('export:1');
  });

  it('accepts what the person wrote since « Modifier », however the engine lists it', async () => {
    // Measured on the engine: a change typed in the reader can come back `imported` and
    // `origin: 'word'`, like a revision the document held. Its author and date tell it apart.
    const typed: ProposalChange = {
      id: 'p',
      imported: true,
      author: 'Jeanne',
      date: new Date().toISOString(),
      wordRevisionIds: { insert: '7' },
    };
    const earlier: ProposalChange = {
      id: 'q',
      imported: true,
      author: 'Jeanne',
      date: '2026-11-20T10:00:00Z',
      wordRevisionIds: { insert: '3' },
    };
    const { port, decided } = engine([LIA_BY_ID, typed, earlier]);
    const session = new NativeProposalSession(port, STAMP, () => undefined);
    await session.modify('Jeanne');

    await session.acceptedPackages();

    // The person's earlier revision in the document, same name, stays as it was.
    expect(decided).toEqual([['tc|a', 'tc|p']]);
  });

  it('decides every change of a long list, page after page', async () => {
    const { port, decided } = engine([LIA_BY_ID, LIA_MARK, PERSON, FOREIGN, OLD_LIA], [], 2);
    const session = new NativeProposalSession(port, STAMP, () => undefined);

    await session.acceptedPackages();

    expect(decided).toEqual([['tc|a', 'tc|b', 'tc|c']]);
  });

  it('shows the accepted document, read-only, once its packages are taken', async () => {
    const { port, calls } = engine([LIA_BY_ID], ['a']);
    const session = new NativeProposalSession(port, STAMP, () => undefined);
    await session.modify('Jeanne');

    await session.acceptedPackages();

    // A retry resends these packages: nothing typed after them may be lost in silence.
    expect(calls.slice(-2)).toEqual(['mode:viewing', 'view:final']);
    expect(await session.withdraw()).toBe(false);
  });

  it('withdraws, while modifying, the change under the caret only when it is the review’s own', async () => {
    const own = engine([FOREIGN, PERSON], ['d', 'c']);
    const session = new NativeProposalSession(own.port, STAMP, () => undefined);
    // Read-only views withdraw nothing.
    expect(await session.withdraw()).toBe(false);
    await session.modify('Jeanne');
    expect(await session.withdraw()).toBe(true);
    expect(own.calls.at(-1)).toBe('reject:c');

    const foreign = engine([FOREIGN], ['d']);
    const other = new NativeProposalSession(foreign.port, STAMP, () => undefined);
    await other.modify('Jeanne');
    expect(await other.withdraw()).toBe(false);
    expect(foreign.calls.some(call => call.startsWith('reject:'))).toBe(false);
  });

  it('withdraws the change « Modification suivante » reached, the caret elsewhere', async () => {
    const { port, calls, cursor } = engine([LIA_BY_ID, FOREIGN]);
    const session = new NativeProposalSession(port, STAMP, () => undefined);
    await session.modify('Jeanne');
    cursor.reached = 'a';

    expect(await session.withdraw()).toBe(true);
    expect(calls.at(-1)).toBe('reject:a');
  });

  it('publishes the listed changes, what the caret may withdraw and an edit after « Modifier »', async () => {
    const states: ProposalSessionState[] = [];
    const { port, listeners, cursor } = engine([LIA_BY_ID, FOREIGN]);
    const session = new NativeProposalSession(port, STAMP, state => states.push(state));

    listeners.list.forEach(listener => listener({ listStatus: 'ready', total: 2 }));
    cursor.caret = ['a'];
    // Viewing only: nothing can be withdrawn, nothing counts as an edit.
    listeners.selection.forEach(listener => listener({ activeChangeIds: ['a'] }));
    listeners.change.forEach(listener => listener());
    await session.modify('Jeanne');
    cursor.caret = ['d'];
    listeners.selection.forEach(listener => listener({ activeChangeIds: ['d'] }));
    cursor.caret = ['a'];
    listeners.selection.forEach(listener => listener({ activeChangeIds: ['a'] }));
    listeners.change.forEach(listener => listener());

    expect(
      states.map(state => [state.listed, state.total, state.withdrawable, state.edited])
    ).toEqual([
      [true, 2, false, false],
      [true, 2, false, false],
      [true, 2, false, false],
      [true, 2, true, false],
      [true, 2, true, true],
    ]);
  });

  it('opens on the proposal’s first change, walks them and lets the engine go once', async () => {
    // A revision the document already held comes first in the list: the proposal does not.
    const { port, calls } = engine([FOREIGN, LIA_BY_ID, PERSON]);
    const session = new NativeProposalSession(port, STAMP, () => undefined);

    await session.first();
    await session.next();
    await session.previous();
    session.dispose();
    session.dispose();

    expect(calls).toEqual(['scroll:a', 'next', 'previous', 'destroy']);
  });

  it('refuses an acceptance the engine could not decide', async () => {
    const { port } = engine([LIA_BY_ID]);
    const failing = vi.fn(() => ({ success: false }));
    const editor = port.activeEditor?.doc;
    if (!editor) throw new Error('fixture');
    editor.trackChanges.decide = failing;
    const session = new NativeProposalSession(port, STAMP, () => undefined);

    await expect(session.acceptedPackages()).rejects.toThrow('writing_native_decision_failed');
  });
});

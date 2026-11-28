import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { VersionEngine, VersionSessionState } from '../native-version';

/** How a page is opened: its host, its file, and what the engine is told of a failure. */
type Open = (
  host: HTMLElement,
  file: File,
  signal: AbortSignal,
  error: () => void,
  options: { documentMode: string }
) => Promise<VersionEngine>;

const { openNativeWord } = vi.hoisted(() => ({ openNativeWord: vi.fn<Open>() }));
vi.mock('../native-open', () => ({
  openNativeWord,
  nativeFile: (base64: string) => new File([base64], 'document.docx'),
}));
import { markVersionChanges, mountNativeVersion, NativeVersionSession } from '../native-version';

const CHANGED = {
  summary: { hasChanges: true },
  applyEligibility: { tracked: { status: 'candidate' } },
};

/** An engine holding one document: what it lists, and what its comparison answers. */
function engine(
  options: {
    name?: string;
    changes?: { id: string; author?: string }[];
    diff?: unknown;
    doc?: boolean;
  } = {}
) {
  const { name = 'page', changes = [], diff = CHANGED, doc = true } = options;
  const listeners = new Set<(slice: { listStatus: string }) => void>();
  const calls: string[] = [];
  const compare = vi.fn(async (input: { targetSnapshot: unknown }) => {
    calls.push(`compare:${JSON.stringify(input.targetSnapshot)}`);
    return diff;
  });
  const instance: VersionEngine = {
    ui: {
      trackChanges: {
        observe(listener) {
          listeners.add(listener);
          return () => {
            listeners.delete(listener);
          };
        },
        list: () => changes,
        scrollTo: async id => {
          calls.push(`scroll:${id}`);
        },
      },
    },
    activeEditor: doc
      ? {
          doc: {
            diff: {
              capture: async () => ({ of: name }),
              compare,
              apply: async () => {
                calls.push('apply');
              },
            },
          },
        }
      : null,
    setDocumentMode: mode => calls.push(`mode:${mode}`),
    setViewingOptions: shown => calls.push(`shown:${shown.trackedChanges}`),
    setZoomMode: mode => calls.push(`zoom:${mode}`),
    destroy: () => calls.push('destroy'),
  };
  return {
    instance,
    calls,
    listening: () => listeners.size,
    list: (status: string) => listeners.forEach(listener => listener({ listStatus: status })),
  };
}

describe('marking what a version changed', () => {
  it('writes the differences on the page of the version before, then shows them', async () => {
    const [base, saved] = [engine({ name: 'before' }), engine({ name: 'saved' })];

    await expect(markVersionChanges(base.instance, saved.instance)).resolves.toBe(true);

    // The version before is told apart from the saved one, never the other way round.
    expect(base.calls).toEqual(['compare:{"of":"saved"}', 'apply', 'mode:viewing', 'shown:markup']);
    expect(saved.calls).toEqual([]);
  });

  it('marks nothing when the two pages are the same', async () => {
    const base = engine({ diff: { summary: { hasChanges: false } } });

    await expect(markVersionChanges(base.instance, engine().instance)).resolves.toBe(false);

    expect(base.calls).not.toContain('apply');
  });

  it('marks nothing when the engine cannot write the differences as revisions', async () => {
    const base = engine({
      diff: { summary: { hasChanges: true }, applyEligibility: { tracked: { status: 'blocked' } } },
    });

    await expect(markVersionChanges(base.instance, engine().instance)).resolves.toBe(false);

    expect(base.calls).not.toContain('apply');
  });

  it('marks nothing on an answer it cannot read, and refuses an engine without a document', async () => {
    const unread = engine({ diff: 'not a comparison' });
    await expect(markVersionChanges(unread.instance, engine().instance)).resolves.toBe(false);
    expect(unread.calls).not.toContain('apply');

    await expect(
      markVersionChanges(engine().instance, engine({ doc: false }).instance)
    ).rejects.toThrow('writing_native_unavailable');
  });
});

describe('a saved version on its page', () => {
  it('counts and walks the changes of this version, never a revision the document held', async () => {
    const page = engine({
      changes: [
        { id: 'held', author: 'Jeanne' },
        { id: 'first', author: 'Version 3' },
        { id: 'second', author: 'Version 3' },
      ],
    });
    const states: VersionSessionState[] = [];
    const session = new NativeVersionSession(page.instance, 'Version 3', state =>
      states.push(state)
    );

    page.list('loading');
    page.list('ready');
    expect(states).toEqual([
      { listed: false, total: 2 },
      { listed: true, total: 2 },
    ]);
    expect(session.compared).toBe(true);

    await session.reveal(1);
    await session.reveal(5);
    expect(page.calls).toEqual(['scroll:second']);
  });

  it('walks nothing on a page that shows the version alone', async () => {
    const page = engine({ changes: [{ id: 'held', author: 'Jeanne' }] });
    const states: VersionSessionState[] = [];
    const session = new NativeVersionSession(page.instance, null, state => states.push(state));

    page.list('ready');
    await session.reveal(0);

    expect(session.compared).toBe(false);
    expect(states).toEqual([{ listed: true, total: 0 }]);
    expect(page.calls).toEqual([]);
  });

  it('lets go of the engine once, and says nothing afterwards', () => {
    const page = engine();
    const published = vi.fn();
    const session = new NativeVersionSession(page.instance, 'Version 2', published);

    session.fit();
    session.dispose();
    session.dispose();
    page.list('ready');

    expect(page.calls).toEqual(['zoom:fit-width', 'destroy']);
    expect(page.listening()).toBe(0);
    expect(published).not.toHaveBeenCalled();
  });
});

describe('opening a version in the history', () => {
  const hosts = { compared: document.createElement('div'), saved: document.createElement('div') };
  const callbacks = { state: vi.fn(), error: vi.fn() };

  beforeEach(() => {
    openNativeWord.mockReset();
    callbacks.state.mockReset();
    callbacks.error.mockReset();
  });

  /** Each page opens the engine given for its host, or fails when none is. */
  function serve(pages: {
    compared?: ReturnType<typeof engine>;
    saved?: ReturnType<typeof engine>;
  }) {
    openNativeWord.mockImplementation(async host => {
      const page = host === hosts.compared ? pages.compared : pages.saved;
      if (!page) throw new Error('writing_native_unavailable');
      return page.instance;
    });
  }

  function opened() {
    return openNativeWord.mock.calls.map(([host, , , , options]) => [
      host === hosts.compared ? 'compared' : 'saved',
      options.documentMode,
    ]);
  }

  it('opens the first version alone, to be read', async () => {
    const saved = engine();
    serve({ saved });

    const session = await mountNativeVersion(
      hosts,
      { saved: 'one', before: null },
      'Version 1',
      new AbortController().signal,
      callbacks
    );

    expect(opened()).toEqual([['saved', 'viewing']]);
    expect(session.compared).toBe(false);
    expect(saved.calls).toEqual([]);
  });

  it('shows the page of the version before with the changes marked, and lets the other go', async () => {
    const [compared, saved] = [engine({ name: 'before' }), engine({ name: 'saved' })];
    serve({ compared, saved });

    const session = await mountNativeVersion(
      hosts,
      { saved: 'two', before: 'one' },
      'Version 2',
      new AbortController().signal,
      callbacks
    );

    expect(opened()).toEqual([
      ['compared', 'editing'],
      ['saved', 'viewing'],
    ]);
    expect(session.compared).toBe(true);
    expect(compared.calls).toContain('apply');
    expect(compared.calls).not.toContain('destroy');
    expect(saved.calls).toEqual(['destroy']);
  });

  it.each([
    ['the two pages are the same', engine({ diff: { summary: { hasChanges: false } } })],
    ['the engine cannot compare them', engine({ doc: false })],
  ])('shows the saved version as it is when %s', async (_, compared) => {
    const saved = engine();
    serve({ compared, saved });

    const session = await mountNativeVersion(
      hosts,
      { saved: 'two', before: 'one' },
      'Version 2',
      new AbortController().signal,
      callbacks
    );

    expect(session.compared).toBe(false);
    // Nothing was written on the page of the version before, which is let go.
    expect(compared.calls).not.toContain('apply');
    expect(compared.calls.at(-1)).toBe('destroy');
    expect(saved.calls).toEqual([]);
  });

  it('shows the saved version when the one before it does not open', async () => {
    const saved = engine();
    serve({ saved });

    const session = await mountNativeVersion(
      hosts,
      { saved: 'two', before: 'one' },
      'Version 2',
      new AbortController().signal,
      callbacks
    );

    expect(session.compared).toBe(false);
    expect(saved.calls).toEqual([]);
  });

  it('fails when the saved version does not open, leaving no engine behind', async () => {
    const compared = engine();
    serve({ compared });

    await expect(
      mountNativeVersion(
        hosts,
        { saved: 'two', before: 'one' },
        'Version 2',
        new AbortController().signal,
        callbacks
      )
    ).rejects.toThrow('writing_native_unavailable');

    expect(compared.calls).toEqual(['destroy']);
  });

  it('leaves no engine behind when the version is closed while it opens', async () => {
    const [compared, saved] = [engine(), engine()];
    const controller = new AbortController();
    openNativeWord.mockImplementation(async host => {
      // The row is closed while both pages are still opening.
      controller.abort(new Error('closed'));
      return (host === hosts.compared ? compared : saved).instance;
    });

    await expect(
      mountNativeVersion(
        hosts,
        { saved: 'two', before: 'one' },
        'Version 2',
        controller.signal,
        callbacks
      )
    ).rejects.toThrow('closed');

    expect(compared.calls).toContain('destroy');
    expect(saved.calls).toEqual(['destroy']);
  });

  it('tells only the failures of the page it shows', async () => {
    const [compared, saved] = [engine(), engine()];
    serve({ compared, saved });
    await mountNativeVersion(
      hosts,
      { saved: 'two', before: 'one' },
      'Version 2',
      new AbortController().signal,
      callbacks
    );
    const failureOf = (host: HTMLElement) => {
      const call = openNativeWord.mock.calls.find(([opened]) => opened === host);
      if (!call) throw new Error('The page must have been opened');
      return call[3];
    };

    // The saved version was let go: what it says is nobody's.
    failureOf(hosts.saved)();
    expect(callbacks.error).not.toHaveBeenCalled();
    failureOf(hosts.compared)();
    expect(callbacks.error).toHaveBeenCalledTimes(1);
  });
});

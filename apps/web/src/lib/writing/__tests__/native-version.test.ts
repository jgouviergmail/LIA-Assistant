import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { VersionEngine, VersionSessionState } from '../native-version';
import type { VersionOutline } from '../version-outline';

/** How a page is opened: its host, its file, and what the engine is told of a failure. */
type Open = (
  host: HTMLElement,
  file: File,
  signal: AbortSignal,
  error: () => void,
  options: { documentMode: string }
) => Promise<VersionEngine>;

const { openNativeWord, outlinePackages } = vi.hoisted(() => ({
  openNativeWord: vi.fn<Open>(),
  outlinePackages: vi.fn<(before: string, saved: string) => Promise<VersionOutline>>(),
}));
vi.mock('../native-open', () => ({
  openNativeWord,
  nativeFile: (base64: string) => new File([base64], 'document.docx'),
}));
vi.mock('../version-outline', async importOriginal => ({
  ...(await importOriginal<typeof import('../version-outline')>()),
  outlinePackages,
}));
import {
  EMPTY_VERSION_STATE,
  markVersionChanges,
  NativeVersionSession,
  openNativeVersion,
  OUTLINE_CLASSES,
  PROVISIONAL_OUTLINE_MS,
} from '../native-version';

const CHANGED = {
  summary: { hasChanges: true },
  applyEligibility: { tracked: { status: 'candidate' } },
};
const BLOCKED = {
  summary: { hasChanges: true },
  applyEligibility: { tracked: { status: 'blocked' } },
};

/** What the version changed, paragraph by paragraph, as the packages tell it. */
function outline(overrides: Partial<VersionOutline> = {}): VersionOutline {
  return { marked: [], removed: 0, layout: false, styles: false, ...overrides };
}

/** An engine holding one document: what it lists, and what its comparison answers. */
function engine(
  options: {
    name?: string;
    changes?: { id: string; author?: string }[];
    diff?: unknown;
    doc?: boolean;
    /** The state its list of revisions is in when first asked. */
    status?: string;
  } = {}
) {
  const { name = 'page', changes = [], diff = CHANGED, doc = true, status = 'ready' } = options;
  const listeners = new Set<(slice: { listStatus: string }) => void>();
  const calls: string[] = [];
  const instance: VersionEngine = {
    ui: {
      trackChanges: {
        observe(listener) {
          listeners.add(listener);
          // The engine tells the current state at once, as SuperDoc's controller does.
          listener({ listStatus: status });
          return () => {
            listeners.delete(listener);
          };
        },
        list: () => changes,
        scrollTo: async id => {
          calls.push(`scroll:${id}`);
        },
      },
      decorations: {
        highlight: (id, layer) => {
          calls.push(`layer:${id}:${layer.scope}`);
          return {
            replace: targets =>
              calls.push(
                `outline:${targets
                  .map(({ target, className }) => `${target.start.blockId}=${className}`)
                  .join(',')}`
              ),
            dispose: () => calls.push('layer:dispose'),
          };
        },
      },
      viewport: {
        scrollIntoView: async ({ target }) => {
          calls.push(`view:${target.blockId}`);
        },
      },
    },
    activeEditor: doc
      ? {
          doc: {
            diff: {
              capture: async () => ({ of: name }),
              compare: async input => {
                calls.push(`compare:${JSON.stringify(input.targetSnapshot)}`);
                return diff;
              },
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
    list: (state: string) => listeners.forEach(listener => listener({ listStatus: state })),
  };
}

/** Let every pending step of the marking run. */
async function settle() {
  for (let round = 0; round < 10; round++) await Promise.resolve();
  await new Promise(resolve => setTimeout(resolve, 0));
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
    const base = engine({ diff: BLOCKED });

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
  function session(page: ReturnType<typeof engine>) {
    const states: VersionSessionState[] = [];
    const swapped = vi.fn();
    const port = new NativeVersionSession(
      page.instance,
      EMPTY_VERSION_STATE,
      state => states.push(state),
      swapped
    );
    return { port, states, swapped };
  }

  it('gives way to the page carrying the revisions, and walks them', async () => {
    const saved = engine({ name: 'saved' });
    const base = engine({ name: 'before' });
    const { port, states, swapped } = session(saved);

    port.showRevisions(base.instance, ['first', 'second']);
    await port.reveal(1);
    await port.reveal(5);

    expect(port.compared).toBe(true);
    expect(swapped).toHaveBeenCalledTimes(1);
    expect(states.at(-1)).toMatchObject({ phase: 'tracked', total: 2 });
    // The saved page is let go; the one shown fits the window, and is walked.
    expect(saved.calls).toEqual(['destroy']);
    expect(base.calls).toEqual(['zoom:fit-width', 'scroll:second']);
  });

  it('outlines what the version changed on its own page, in the order it stands', async () => {
    const saved = engine();
    const { port, states } = session(saved);

    port.showOutline(
      outline({
        marked: [
          { id: 'P1', added: false },
          { id: 'P2', added: true },
        ],
        removed: 3,
        layout: true,
      })
    );
    await port.reveal(1);

    expect(port.compared).toBe(false);
    expect(states.at(-1)).toEqual({
      phase: 'outlined',
      total: 2,
      removed: 3,
      layout: true,
      styles: false,
      provisional: false,
    });
    expect(saved.calls).toEqual([
      'layer:lia-version-outline:block',
      `outline:P1=${OUTLINE_CLASSES.changed},P2=${OUTLINE_CLASSES.added}`,
      'view:P2',
    ]);
  });

  it('says a version whose paragraphs are the same is unchanged, and marks nothing', async () => {
    const saved = engine();
    const { port, states } = session(saved);

    port.showOutline(outline({ styles: true }));
    await port.reveal(0);

    expect(states.at(-1)).toEqual({ ...EMPTY_VERSION_STATE, phase: 'unchanged', styles: true });
    expect(saved.calls).toEqual([]);
  });

  it('says what it could not tell, rather than marking anything', () => {
    const saved = engine();
    const { port, states } = session(saved);

    port.showOutline(null);

    expect(states.at(-1)?.phase).toBe('unmarked');
    expect(saved.calls).toEqual([]);
  });

  it('lets go of its page and its marks once, and says nothing afterwards', () => {
    const saved = engine();
    const { port, states } = session(saved);
    port.showOutline(outline({ marked: [{ id: 'P1', added: false }] }));
    states.length = 0;

    port.fit();
    port.dispose();
    port.dispose();
    port.showOutline(outline());

    expect(port.signal.aborted).toBe(true);
    expect(saved.calls.slice(-3)).toEqual(['zoom:fit-width', 'layer:dispose', 'destroy']);
    expect(states).toEqual([]);
  });

  it('lets go of a page carrying revisions that arrives once it is closed', () => {
    const { port } = session(engine());
    const base = engine();

    port.dispose();
    port.showRevisions(base.instance, ['first']);

    expect(base.calls).toEqual(['destroy']);
  });
});

describe('opening a version in the history', () => {
  const hosts = { compared: document.createElement('div'), saved: document.createElement('div') };
  const callbacks = { state: vi.fn<(state: VersionSessionState) => void>(), error: vi.fn() };

  beforeEach(() => {
    openNativeWord.mockReset();
    outlinePackages
      .mockReset()
      .mockResolvedValue(outline({ marked: [{ id: 'P1', added: false }] }));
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

  const phases = () => callbacks.state.mock.calls.map(([state]) => state.phase);

  function open(before: string | null | undefined, signal = new AbortController().signal) {
    return openNativeVersion(hosts, { saved: 'two', before }, 'Version 2', signal, callbacks);
  }

  it('opens the first version alone, to be read', async () => {
    const saved = engine();
    serve({ saved });

    const session = await open(null);

    expect(opened()).toEqual([['saved', 'viewing']]);
    expect(outlinePackages).not.toHaveBeenCalled();
    expect(session.compared).toBe(false);
    expect(phases()).toEqual(['alone']);
    expect(saved.calls).toEqual([]);
  });

  it('shows the saved page first, then the page of the version before with the revisions', async () => {
    const compared = engine({ name: 'before', changes: [{ id: 'one', author: 'Version 2' }] });
    const saved = engine({ name: 'saved' });
    serve({ compared, saved });

    const session = await open('one');

    // Handed back as soon as the saved page is open: its changes are still being marked.
    expect(phases()).toEqual(['marking']);
    await settle();
    expect(outlinePackages).toHaveBeenCalledWith('one', 'two');
    expect(opened()).toEqual([
      ['compared', 'editing'],
      ['saved', 'viewing'],
    ]);
    expect(phases()).toEqual(['marking', 'tracked']);
    expect(session.compared).toBe(true);
    expect(compared.calls).toContain('apply');
    expect(compared.calls).not.toContain('destroy');
    expect(saved.calls).toEqual(['destroy']);
  });

  it('outlines the changed paragraphs while the engine still writes its revisions', async () => {
    vi.useFakeTimers();
    try {
      const compared = engine({ status: 'loading', changes: [{ id: 'one', author: 'Version 2' }] });
      const saved = engine();
      serve({ compared, saved });

      await open('one');
      await vi.advanceTimersByTimeAsync(PROVISIONAL_OUTLINE_MS - 1);
      // A version marked before the delay never shows the outline.
      expect(saved.calls).toEqual([]);
      await vi.advanceTimersByTimeAsync(1);
      expect(saved.calls).toEqual([
        'layer:lia-version-outline:block',
        `outline:P1=${OUTLINE_CLASSES.changed}`,
      ]);
      expect(callbacks.state.mock.lastCall?.[0]).toMatchObject({
        phase: 'marking',
        provisional: true,
      });

      compared.list('ready');
      await vi.advanceTimersByTimeAsync(0);

      // The revisions replace the outline, and the saved page goes with it.
      expect(callbacks.state.mock.lastCall?.[0]).toMatchObject({
        phase: 'tracked',
        provisional: false,
      });
      expect(saved.calls.slice(-2)).toEqual(['layer:dispose', 'destroy']);
    } finally {
      vi.useRealTimers();
    }
  });

  it('counts only the revisions this comparison signed, once the engine has listed them', async () => {
    const compared = engine({
      status: 'loading',
      changes: [
        { id: 'held', author: 'Jeanne' },
        { id: 'mine', author: 'Version 2' },
      ],
    });
    serve({ compared, saved: engine() });

    const session = await open('one');
    await settle();
    expect(phases()).toEqual(['marking']);

    compared.list('ready');
    await settle();

    expect(callbacks.state.mock.lastCall?.[0]).toMatchObject({ phase: 'tracked', total: 1 });
    expect(compared.listening()).toBe(0);
    await session.reveal(0);
    expect(compared.calls.at(-1)).toBe('scroll:mine');
  });

  it.each([
    ['cannot write the changes as revisions', engine({ diff: BLOCKED })],
    ['finds the two pages the same', engine({ diff: { summary: { hasChanges: false } } })],
    ['cannot compare them', engine({ doc: false })],
    ['writes revisions none of which are this version’s', engine({ changes: [] })],
  ])(
    'outlines the changed paragraphs on the saved page when the engine %s',
    async (_, compared) => {
      const saved = engine();
      serve({ compared, saved });

      const session = await open('one');
      await settle();

      expect(session.compared).toBe(false);
      expect(phases()).toEqual(['marking', 'outlined']);
      expect(saved.calls).toContain(`outline:P1=${OUTLINE_CLASSES.changed}`);
      // The page of the version before is let go: it is never shown.
      expect(compared.calls.at(-1)).toBe('destroy');
    }
  );

  it('outlines the changed paragraphs when the page of the version before does not open', async () => {
    const saved = engine();
    serve({ saved });

    const session = await open('one');
    await settle();

    expect(session.compared).toBe(false);
    expect(phases()).toEqual(['marking', 'outlined']);
  });

  it('never opens the version before when no paragraph changed', async () => {
    outlinePackages.mockResolvedValue(outline({ layout: true }));
    const saved = engine();
    serve({ compared: engine(), saved });

    await open('one');
    await settle();

    expect(opened()).toEqual([['saved', 'viewing']]);
    expect(callbacks.state.mock.calls.map(([state]) => state)).toEqual([
      { ...EMPTY_VERSION_STATE, phase: 'unchanged', layout: true },
    ]);
  });

  it('asks the engine when the packages cannot be read, and says so when it cannot tell', async () => {
    outlinePackages.mockRejectedValue(new Error('writing_version_unreadable'));
    const compared = engine({ diff: BLOCKED });
    serve({ compared, saved: engine() });

    await open('one');
    await settle();

    expect(opened()).toEqual([
      ['compared', 'editing'],
      ['saved', 'viewing'],
    ]);
    expect(phases()).toEqual(['marking', 'unmarked']);
  });

  it('shows the saved page as it is when the version before cannot be read', async () => {
    serve({ compared: engine(), saved: engine() });

    await open(undefined);
    await settle();

    expect(opened()).toEqual([['saved', 'viewing']]);
    expect(phases()).toEqual(['unmarked']);
  });

  it('fails when the saved version does not open, leaving no engine behind', async () => {
    const compared = engine();
    serve({ compared });

    await expect(open('one')).rejects.toThrow('writing_native_unavailable');
    await settle();

    expect(compared.calls).toEqual(['destroy']);
  });

  it('leaves no engine behind when the version is closed while it is marked', async () => {
    const compared = engine({ status: 'loading', changes: [{ id: 'one', author: 'Version 2' }] });
    const saved = engine();
    serve({ compared, saved });
    const controller = new AbortController();

    await open('one', controller.signal);
    await settle();
    controller.abort();
    await settle();

    expect(saved.calls.at(-1)).toBe('destroy');
    expect(compared.calls.at(-1)).toBe('destroy');
    expect(compared.listening()).toBe(0);
    expect(phases()).toEqual(['marking']);
  });

  it('tells only the failures of the page it shows', async () => {
    const compared = engine({ changes: [{ id: 'one', author: 'Version 2' }] });
    serve({ compared, saved: engine() });
    await open('one');
    const failureOf = (host: HTMLElement) => {
      const call = openNativeWord.mock.calls.find(([opened]) => opened === host);
      if (!call) throw new Error('The page must have been opened');
      return call[3];
    };

    // While the saved page is shown, the page being marked says nothing to the reader.
    failureOf(hosts.compared)();
    expect(callbacks.error).not.toHaveBeenCalled();
    await settle();
    // Once the revisions are shown, the saved page was let go: what it says is nobody's.
    failureOf(hosts.saved)();
    expect(callbacks.error).not.toHaveBeenCalled();
    failureOf(hosts.compared)();
    expect(callbacks.error).toHaveBeenCalledTimes(1);
  });
});

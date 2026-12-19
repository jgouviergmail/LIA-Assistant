import { nativeFile, openNativeWord } from './native-open';
import { REVIEW_COLOURS } from './native-proposal';
import { outlinePackages, paragraphsChanged, type VersionOutline } from './version-outline';

/**
 * How far the page of a saved version has come in showing what the version changed:
 * - `alone`: the first version, shown as it is, with nothing before it;
 * - `marking`: the saved version is shown while what it changed is being marked;
 * - `tracked`: the engine wrote the changes as revisions, on the page of the version before;
 * - `outlined`: the paragraphs the version changed or added are marked on its own page (what
 *   the engine cannot write as revisions: a picture, a table, a link, measured on 2.40);
 * - `unchanged`: no paragraph changed (the pages or the styles may have);
 * - `unmarked`: what changed could not be told; the version is shown as it was saved.
 */
export type VersionPhase = 'alone' | 'marking' | 'tracked' | 'outlined' | 'unchanged' | 'unmarked';

/** What the page of a saved version says of the changes it shows. */
export interface VersionSessionState {
  phase: VersionPhase;
  /** The changes the walk steps through. */
  total: number;
  /** Paragraphs of the version before that the saved version no longer holds. */
  removed: number;
  /** The pages are set out anew: orientation, size or margins. */
  layout: boolean;
  /** The document's styles changed. */
  styles: boolean;
  /**
   * While the engine still writes its revisions, the paragraphs that changed are already
   * outlined on the page (see {@link PROVISIONAL_OUTLINE_MS}).
   */
  provisional: boolean;
}

export const EMPTY_VERSION_STATE: VersionSessionState = {
  phase: 'marking',
  total: 0,
  removed: 0,
  layout: false,
  styles: false,
  provisional: false,
};

/**
 * How long the saved page waits for the engine's revisions before outlining the paragraphs that
 * changed. The engine writes about one revision every 70 to 90 ms (measured 2026-12-04 on a long
 * document: 131 revisions in 9.5 to 12.5 s), so a version that changed little is marked
 * precisely before this delay and never flickers; a large one shows where it changed at once,
 * then its exact changes when they are written.
 */
export const PROVISIONAL_OUTLINE_MS = 1200;

/** The render-only classes that outline a paragraph on the page (`native-word.css`). */
export const OUTLINE_CLASSES = {
  changed: 'writing-version-changed',
  added: 'writing-version-added',
} as const;

/** The differences the engine found between two documents, as far as this page reads them. */
interface VersionDiff {
  summary: { hasChanges: boolean };
  applyEligibility?: { tracked: { status: string } };
}

function isVersionDiff(value: unknown): value is VersionDiff {
  if (typeof value !== 'object' || value === null) return false;
  const summary: unknown = Reflect.get(value, 'summary');
  return (
    typeof summary === 'object' &&
    summary !== null &&
    typeof Reflect.get(summary, 'hasChanges') === 'boolean'
  );
}

/** One tracked change, as the engine lists it. */
interface VersionChange {
  id: string;
  author?: string;
}

/** A point at the start of a paragraph of the page. */
interface ParagraphStart {
  kind: 'selection';
  start: { kind: 'text'; blockId: string; offset: number };
  end: { kind: 'text'; blockId: string; offset: number };
}

/** A render-only layer of the page: never written in the document, never exported. */
interface VisualLayer {
  replace(targets: readonly { target: ParagraphStart; className: string }[]): void;
  dispose(): void;
}

/** What the history asks of a page it shows: SuperDoc satisfies it as it is. */
export interface VersionPage {
  ui: {
    trackChanges: {
      observe(listener: (slice: { listStatus: string }) => void): () => void;
      list(): readonly VersionChange[];
      scrollTo(id: string): Promise<unknown>;
    };
    decorations: {
      highlight(id: string, options: { className: string; scope: 'block' }): VisualLayer;
    };
    viewport: {
      scrollIntoView(input: {
        target: { kind: 'text'; blockId: string; range: { start: number; end: number } };
        block: 'center';
        behavior: 'instant';
      }): Promise<unknown>;
    };
  };
  setZoomMode(mode: 'fit-width'): void;
  destroy(): void;
}

/**
 * What the comparison asks of the engine: a document is captured, then told apart from
 * another. The snapshot and the differences are the engine's own, opaque to this page.
 */
export interface VersionEngine<Snapshot = unknown, Differences = unknown> extends VersionPage {
  activeEditor?: {
    doc?: {
      diff: {
        capture(): Snapshot | Promise<Snapshot>;
        compare(input: {
          targetSnapshot: Snapshot;
          styleChangeMode: 'direct';
        }): Differences | Promise<Differences>;
        apply(
          input: { diff: Differences; styleChangeMode: 'direct' },
          options: { changeMode: 'tracked' }
        ): unknown;
      };
    } | null;
  } | null;
  setDocumentMode(mode: 'viewing'): void;
  setViewingOptions(options: { trackedChanges: 'markup' }): void;
}

function comparison<Snapshot, Differences>(instance: VersionEngine<Snapshot, Differences>) {
  const diff = instance.activeEditor?.doc?.diff;
  if (!diff) throw new Error('writing_native_unavailable');
  return diff;
}

/**
 * Mark on the page of the version before what the saved version changed: the engine compares
 * the two documents and writes their differences as revisions under the name the page was
 * opened with, a name no revision the document already held carries.
 *
 * @returns Whether the page now shows the saved version with its changes marked. False when
 *   the two pages are the same, or when the engine cannot write their differences as
 *   revisions (measured on 2.40: a picture, a table, a link; a heading and an alignment are
 *   written as revisions).
 */
export async function markVersionChanges<Snapshot, Differences>(
  base: VersionEngine<Snapshot, Differences>,
  saved: VersionEngine<Snapshot, Differences>
) {
  // Awaited whatever they are: the engine answers some of these from its worker.
  const target = await comparison(saved).capture();
  const compare = comparison(base);
  const diff = await compare.compare({ targetSnapshot: target, styleChangeMode: 'direct' });
  if (!isVersionDiff(diff) || !diff.summary.hasChanges) return false;
  if (diff.applyEligibility?.tracked.status === 'blocked') return false;
  await compare.apply({ diff, styleChangeMode: 'direct' }, { changeMode: 'tracked' });
  base.setDocumentMode('viewing');
  base.setViewingOptions({ trackedChanges: 'markup' });
  return true;
}

/**
 * The revisions the comparison signed on a page, once the engine has listed them: never a
 * revision the document already held. Resolves with none if the page is let go first.
 */
function listedChanges(page: VersionPage, author: string, released: AbortSignal) {
  if (released.aborted) return Promise.resolve<string[]>([]);
  return new Promise<string[]>(resolve => {
    let stop: (() => void) | null = null;
    let settled = false;
    const settle = (ids: string[]) => {
      if (settled) return;
      settled = true;
      stop?.();
      released.removeEventListener('abort', abandon);
      resolve(ids);
    };
    const abandon = () => settle([]);
    released.addEventListener('abort', abandon, { once: true });
    // The engine tells the list's state at once, then each time it changes.
    stop = page.ui.trackChanges.observe(slice => {
      if (slice.listStatus !== 'ready') return;
      settle(
        page.ui.trackChanges
          .list()
          .filter(change => change.author === author)
          .map(change => change.id)
      );
    });
    if (settled) stop();
  });
}

function paragraphStart(blockId: string): ParagraphStart {
  const point = { kind: 'text', blockId, offset: 0 } as const;
  return { kind: 'selection', start: point, end: point };
}

/** What the walk steps through: the engine's revisions, or the paragraphs outlined. */
type Walk =
  { kind: 'revisions'; ids: readonly string[] } | { kind: 'paragraphs'; ids: readonly string[] };

/**
 * A saved version in the history, read and never edited: its own page is shown as soon as it
 * is open, formatted as the editor shows the document, and what the version changed since the
 * version before it is marked on it as soon as it is known. Where the engine can write the
 * changes as revisions, the page of the version before, carrying them, takes its place;
 * otherwise the paragraphs the version changed or added are outlined on its own page.
 */
export class NativeVersionSession {
  private disposed = false;
  private readonly released = new AbortController();
  private page: VersionPage;
  private layer: VisualLayer | null = null;
  private walk: Walk = { kind: 'revisions', ids: [] };
  private state: VersionSessionState;

  /**
   * @param saved The saved version's own page, the one shown first.
   * @param initial What the page says before anything is marked.
   * @param published Told each time what the page says changes.
   * @param swapped Told when the page of the version before takes the saved page's place.
   */
  constructor(
    saved: VersionPage,
    initial: VersionSessionState,
    private readonly published: (state: VersionSessionState) => void,
    private readonly swapped: () => void = () => {}
  ) {
    this.page = saved;
    this.state = initial;
  }

  /** The page shown is the version before's, carrying the revisions. */
  get compared(): boolean {
    return this.state.phase === 'tracked';
  }

  /** Aborted when the session lets go of its pages. */
  get signal(): AbortSignal {
    return this.released.signal;
  }

  private publish(patch: Partial<VersionSessionState>) {
    if (this.disposed) return;
    this.state = { ...this.state, ...patch };
    this.published(this.state);
  }

  /** The page of the version before, carrying the revisions, takes the saved page's place. */
  showRevisions(base: VersionPage, ids: readonly string[]) {
    if (this.disposed) {
      base.destroy();
      return;
    }
    const saved = this.page;
    this.page = base;
    this.walk = { kind: 'revisions', ids };
    this.swapped();
    base.setZoomMode('fit-width');
    this.publish({ phase: 'tracked', total: ids.length, provisional: false });
    this.layer?.dispose();
    this.layer = null;
    saved.destroy();
  }

  /** Mark on the saved page the paragraphs of the outline: replaces what it marked before. */
  private outlineParagraphs(outline: VersionOutline) {
    this.layer?.dispose();
    this.layer = null;
    if (outline.marked.length === 0) return;
    this.layer = this.page.ui.decorations.highlight('lia-version-outline', {
      className: OUTLINE_CLASSES.changed,
      scope: 'block',
    });
    this.layer.replace(
      outline.marked.map(({ id, added }) => ({
        target: paragraphStart(id),
        className: added ? OUTLINE_CLASSES.added : OUTLINE_CLASSES.changed,
      }))
    );
  }

  /**
   * While the engine still writes its revisions, outline the paragraphs that changed: where the
   * version changed shows at once, its exact changes replace the outline when they are written.
   */
  showProvisionalOutline(outline: VersionOutline | null) {
    if (this.disposed || this.state.phase !== 'marking' || !outline?.marked.length) return;
    this.outlineParagraphs(outline);
    this.publish({ provisional: true });
  }

  /**
   * Mark on the saved page the paragraphs the version changed or added, in the order they
   * stand; say how many it removed, and whether its pages or its styles changed. Without an
   * outline, what changed could not be told.
   */
  showOutline(outline: VersionOutline | null) {
    if (this.disposed) return;
    if (outline === null) {
      this.publish({ phase: 'unmarked', provisional: false });
      return;
    }
    // Outlined already while the engine tried its revisions: the same paragraphs stay marked,
    // never taken off and put back.
    if (!this.state.provisional) this.outlineParagraphs(outline);
    this.walk = { kind: 'paragraphs', ids: outline.marked.map(({ id }) => id) };
    this.publish({
      phase: paragraphsChanged(outline) ? 'outlined' : 'unchanged',
      total: outline.marked.length,
      removed: outline.removed,
      layout: outline.layout,
      styles: outline.styles,
      provisional: false,
    });
  }

  /** Bring one of the changes, counted from zero, to the middle of the window. */
  async reveal(index: number): Promise<void> {
    const id = this.walk.ids[index];
    if (id === undefined || this.disposed) return;
    if (this.walk.kind === 'revisions') await this.page.ui.trackChanges.scrollTo(id);
    else
      await this.page.ui.viewport.scrollIntoView({
        target: { kind: 'text', blockId: id, range: { start: 0, end: 0 } },
        block: 'center',
        behavior: 'instant',
      });
  }

  fit() {
    this.page.setZoomMode('fit-width');
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.released.abort();
    this.layer?.dispose();
    this.page.destroy();
  }
}

/**
 * Mark on the saved page what the version changed: the engine's revisions where it can write
 * them on the page of the version before, else the outline of the paragraphs. Whatever
 * happens to the page of the version before, it is let go unless it is shown.
 */
async function markVersion<Snapshot, Differences>(
  session: NativeVersionSession,
  saved: VersionEngine<Snapshot, Differences>,
  before: Promise<VersionEngine<Snapshot, Differences>>,
  outline: VersionOutline | null,
  author: string
) {
  let base: VersionEngine<Snapshot, Differences> | null = null;
  const provisional = window.setTimeout(
    () => session.showProvisionalOutline(outline),
    PROVISIONAL_OUTLINE_MS
  );
  session.signal.addEventListener('abort', () => window.clearTimeout(provisional), { once: true });
  try {
    base = await before;
    if (!session.signal.aborted && (await markVersionChanges(base, saved))) {
      const ids = await listedChanges(base, author, session.signal);
      if (ids.length > 0) {
        window.clearTimeout(provisional);
        session.showRevisions(base, ids);
        return;
      }
    }
  } catch {
    // The page of the version before did not open, or the engine could not compare: the
    // outline tells what it can.
  }
  window.clearTimeout(provisional);
  base?.destroy();
  session.showOutline(outline);
}

/** Let a page go once it has opened, whether or not anyone still waits for it. */
function release(page: Promise<VersionPage> | null) {
  void page?.then(
    opened => opened.destroy(),
    () => undefined
  );
}

/**
 * What the packages tell before any page opens: the outline of the changes (null when there is
 * no version before, or it cannot be read), and whether the engine is to be asked to mark
 * them as revisions — only where it can mark something: a paragraph changed.
 */
async function prepare(
  former: string | null | undefined,
  current: string
): Promise<{ outline: VersionOutline | null; asks: boolean }> {
  if (typeof former !== 'string') return { outline: null, asks: false };
  const outline = await outlinePackages(former, current).catch(() => null);
  return { outline, asks: outline === null || paragraphsChanged(outline) };
}

/** What the page says as it opens, before anything is marked. */
function openingState(
  former: string | null | undefined,
  asks: boolean,
  outline: VersionOutline | null
): VersionSessionState {
  const settled = outline ? 'unchanged' : 'unmarked';
  return {
    ...EMPTY_VERSION_STATE,
    phase: former === null ? 'alone' : asks ? 'marking' : settled,
    layout: outline?.layout ?? false,
    styles: outline?.styles ?? false,
  };
}

/**
 * Open a saved version in the history. Its own page is laid out first and handed back as soon
 * as it is open; with a version before it, what it changed is marked in the background (see
 * {@link NativeVersionSession}). The packages are compared paragraph by paragraph first (a few
 * milliseconds): the page of the version before is opened only when a paragraph changed.
 *
 * @param hosts Where each page is laid out: the saved version's, and the version before's.
 * @param packages The saved version's package, and the one before it: null for the first
 *   version, `undefined` when the version before exists but cannot be read.
 * @param author The name the engine signs the revisions with on the page.
 */
export async function openNativeVersion(
  hosts: { compared: HTMLElement; saved: HTMLElement },
  packages: { saved: string; before: string | null | undefined },
  author: string,
  signal: AbortSignal,
  callbacks: { state: (state: VersionSessionState) => void; error: () => void }
): Promise<NativeVersionSession> {
  const { saved: current, before: former } = packages;
  // The page whose failures are the reader's: the saved one until the revisions replace it.
  let shown = hosts.saved;
  const open = (host: HTMLElement, base64: string, edited: boolean) =>
    openNativeWord(
      host,
      nativeFile(base64),
      signal,
      () => {
        if (host === shown) callbacks.error();
      },
      {
        documentMode: edited ? 'editing' : 'viewing',
        user: { name: author },
        trackChanges: { semanticColors: { overrides: { ...REVIEW_COLOURS } } },
      }
    );
  const { outline, asks } = await prepare(former, current);
  signal.throwIfAborted();
  const asked = asks && typeof former === 'string' ? open(hosts.compared, former, true) : null;
  // Its failure is read when the marking awaits it, never as an unhandled rejection.
  asked?.catch(() => undefined);
  const page = await open(hosts.saved, current, false).catch((cause: unknown) => {
    release(asked);
    throw new Error('writing_native_unavailable', { cause });
  });
  const initial = openingState(former, asked !== null, outline);
  const session = new NativeVersionSession(page, initial, callbacks.state, () => {
    shown = hosts.compared;
  });
  if (signal.aborted) {
    session.dispose();
    release(asked);
    signal.throwIfAborted();
  }
  signal.addEventListener('abort', () => session.dispose(), { once: true });
  callbacks.state(initial);
  if (asked) void markVersion(session, page, asked, outline, author);
  return session;
}

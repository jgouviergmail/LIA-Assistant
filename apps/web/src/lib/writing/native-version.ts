import { nativeFile, openNativeWord } from './native-open';
import { REVIEW_COLOURS } from './native-proposal';

/** What the page of a saved version says of the changes it marks. */
export interface VersionSessionState {
  /** The engine listed the changes: the walk knows how many there are. */
  listed: boolean;
  total: number;
}

export const EMPTY_VERSION_STATE: VersionSessionState = { listed: false, total: 0 };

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

/** What the history asks of a page it shows: SuperDoc satisfies it as it is. */
export interface VersionPage {
  ui: {
    trackChanges: {
      observe(listener: (slice: { listStatus: string }) => void): () => void;
      list(): readonly VersionChange[];
      scrollTo(id: string): Promise<unknown>;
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
 *   revisions: the saved version is then shown as it is.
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
 * A saved version on a page of its own, read and never edited: formatted as the editor shows
 * the document, with what it changed since the version before it marked where it changed.
 */
export class NativeVersionSession {
  private disposed = false;
  private readonly unsubscribe: () => void;

  /**
   * @param author The name the comparison signed its revisions with, or null when the page
   *   shows the saved version alone (no version before it, or no comparison).
   */
  constructor(
    private readonly instance: VersionPage,
    private readonly author: string | null,
    published: (state: VersionSessionState) => void
  ) {
    this.unsubscribe = instance.ui.trackChanges.observe(slice => {
      if (this.disposed) return;
      published({ listed: slice.listStatus === 'ready', total: this.changes().length });
    });
  }

  /** The page marks what the version changed. */
  get compared(): boolean {
    return this.author !== null;
  }

  /** What this version changed: never a revision the document already held. */
  private changes(): readonly VersionChange[] {
    if (this.author === null) return [];
    return this.instance.ui.trackChanges.list().filter(item => item.author === this.author);
  }

  /** Bring one of the changes, counted from zero, to the middle of the window. */
  async reveal(index: number): Promise<void> {
    const change = this.changes()[index];
    if (change && !this.disposed) await this.instance.ui.trackChanges.scrollTo(change.id);
  }

  fit() {
    this.instance.setZoomMode('fit-width');
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.unsubscribe();
    this.instance.destroy();
  }
}

/**
 * Open a saved version in the history. With a version before it, both are opened side by
 * side, unseen: the one before takes the changes as revisions and is the page shown; the
 * saved one is the page shown when nothing can be marked on the other.
 *
 * @param hosts Where each page is laid out; the page returned stands in one of them.
 * @param packages The saved version's package, and the one before it (null for the first).
 * @param author The name the changes are signed with on the page.
 */
export async function mountNativeVersion(
  hosts: { compared: HTMLElement; saved: HTMLElement },
  packages: { saved: string; before: string | null },
  author: string,
  signal: AbortSignal,
  callbacks: { state: (state: VersionSessionState) => void; error: () => void }
): Promise<NativeVersionSession> {
  // The page shown, once chosen. Until then only the saved version's failure is the reader's:
  // without the version before it, the saved one is still shown.
  let shown: HTMLElement | null = null;
  const open = (host: HTMLElement, base64: string, edited: boolean) =>
    openNativeWord(
      host,
      nativeFile(base64),
      signal,
      () => {
        if (host === (shown ?? hosts.saved)) callbacks.error();
      },
      {
        documentMode: edited ? 'editing' : 'viewing',
        user: { name: author },
        trackChanges: { semanticColors: { overrides: { ...REVIEW_COLOURS } } },
      }
    );
  if (packages.before === null) {
    const alone = await open(hosts.saved, packages.saved, false);
    shown = hosts.saved;
    return new NativeVersionSession(alone, null, callbacks.state);
  }
  const [before, saved] = await Promise.allSettled([
    open(hosts.compared, packages.before, true),
    open(hosts.saved, packages.saved, false),
  ]);
  const base = before.status === 'fulfilled' ? before.value : null;
  if (saved.status === 'rejected') {
    base?.destroy();
    throw new Error('writing_native_unavailable', { cause: saved.reason });
  }
  // A comparison the engine cannot make leaves the saved version shown as it is.
  const marked = base !== null && (await markVersionChanges(base, saved.value).catch(() => false));
  if (signal.aborted) {
    base?.destroy();
    saved.value.destroy();
    signal.throwIfAborted();
  }
  if (base !== null && marked) {
    saved.value.destroy();
    shown = hosts.compared;
    return new NativeVersionSession(base, author, callbacks.state);
  }
  base?.destroy();
  shown = hosts.saved;
  return new NativeVersionSession(saved.value, null, callbacks.state);
}

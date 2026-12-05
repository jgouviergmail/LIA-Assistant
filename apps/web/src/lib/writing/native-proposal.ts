import { nativeFile, openNativeWord } from './native-open';
import {
  EMPTY_PROPOSAL_STATE,
  type ProposalReader,
  type ProposalSessionState,
  type ProposalView,
} from './proposal-reader';

const SHOWN = { initial: 'original', revision: 'markup', final: 'final' } as const;
// The page is paper in both themes: insertions green and deletions red, as a reviewer expects.
// Changed formatting is orange, set by `.writing-review-palette` (`native-word.css`): the
// engine takes no formatting colour here.
export const REVIEW_COLOURS = { insertion: '#15803d', deletion: '#dc2626' } as const;

/** Who wrote a proposal's own revisions, and when: what tells them from any other revision. */
export interface ProposalStamp {
  author: string;
  date: string;
  ids: readonly string[];
}

/** One tracked change, as the engine lists it. */
export interface ProposalChange {
  id: string;
  imported?: boolean;
  author?: string;
  date?: string;
  wordRevisionIds?: { insert?: string; delete?: string; format?: string };
}

type Outcome = boolean | { success: boolean };

/** One page of the document's changes, and how many there are in all. */
interface ChangePage {
  items: readonly ProposalChange[];
  total?: number;
}

/** What a proposal review asks of the engine: SuperDoc satisfies it as it is. */
export interface ProposalEngine {
  ui: {
    trackChanges: {
      observe(
        listener: (slice: { listStatus: string; total: number; activeId?: string | null }) => void
      ): () => void;
      /** The change the navigation reached, which the caret may not be on. */
      getSnapshot(): { activeId?: string | null };
      list(): readonly ProposalChange[];
      scrollTo(id: string): Promise<unknown>;
      navigateNext(): Promise<unknown>;
      navigatePrevious(): Promise<unknown>;
      rejectAsync(id: string): Promise<Outcome>;
    };
    selection: {
      observe(listener: (slice: { activeChangeIds?: readonly string[] }) => void): () => void;
      getSnapshot(): { activeChangeIds?: readonly string[] };
    };
    document: { onChange(listener: () => void): () => void };
  };
  activeEditor?: {
    doc?: {
      trackChanges: {
        /** The changes at the document's own addresses, the only ones `decide` resolves. */
        list(input: { in: 'all'; offset?: number }): Promise<ChangePage> | ChangePage;
        decide(input: { decision: 'accept'; target: { kind: 'ids'; ids: string[] } }): unknown;
      };
    } | null;
  } | null;
  setDocumentMode(mode: 'viewing' | 'suggesting'): void;
  setViewingOptions(options: { trackedChanges: 'original' | 'markup' | 'final' }): void;
  setUser(user: { name: string }): Promise<void>;
  export(options: { triggerDownload: false }): Promise<unknown>;
  setZoomMode(mode: 'fit-width'): void;
  destroy(): void;
}

function sameInstant(left: string | undefined, right: string) {
  return left !== undefined && Date.parse(left) === Date.parse(right);
}

/** A revision's date may be cut to the minute (Word's own precision): no closer than that. */
const REVISION_DATE_PRECISION_MS = 60_000;

/**
 * One proposal, opened in its own engine apart from the person's document: nothing here can
 * reach the document's autosave, Undo or selection. Only the proposal's own revisions and the
 * person's new ones are ever decided; a revision the document already held is left as it is.
 */
export class NativeProposalSession implements ProposalReader {
  private state = EMPTY_PROPOSAL_STATE;
  private modifying = false;
  private disposed = false;
  private readonly unsubscribe: (() => void)[];
  private readonly issued: ReadonlySet<string>;
  /** Who modifies the proposal, from when: their revisions are this review's too. */
  private modifier: { author: string; since: number } | null = null;
  /** The packages were taken: the reader shows what they hold, and takes no more edits. */
  private taken = false;

  constructor(
    private readonly instance: ProposalEngine,
    private readonly stamp: ProposalStamp,
    private readonly published: (state: ProposalSessionState) => void
  ) {
    this.issued = new Set(stamp.ids);
    this.unsubscribe = [
      instance.ui.trackChanges.observe(slice =>
        this.publish({
          listed: slice.listStatus === 'ready',
          total: slice.total,
          withdrawable: this.ownAt(this.active()) !== null,
        })
      ),
      instance.ui.selection.observe(() =>
        this.publish({ withdrawable: this.ownAt(this.active()) !== null })
      ),
      instance.ui.document.onChange(() => {
        if (this.modifying) this.publish({ edited: true });
      }),
    ];
  }

  private publish(patch: Partial<ProposalSessionState>) {
    if (this.disposed) return;
    this.state = { ...this.state, ...patch };
    this.published(this.state);
  }

  /**
   * A change this review may decide: LIA's revisions of this proposal, or what the person
   * wrote since « Modifier ». The engine may list a change typed here as `imported`, like a
   * revision the document held (measured): the author and the date tell them apart, so a
   * revision the person made in the document before keeps its place.
   */
  private ours(item: ProposalChange): boolean {
    if (!item.imported) return true;
    const ids = item.wordRevisionIds;
    if (ids && [ids.insert, ids.delete, ids.format].some(id => id && this.issued.has(id)))
      return true;
    if (item.author === this.stamp.author && sameInstant(item.date, this.stamp.date)) return true;
    const modifier = this.modifier;
    return (
      modifier !== null &&
      item.author === modifier.author &&
      item.date !== undefined &&
      Date.parse(item.date) >= modifier.since - REVISION_DATE_PRECISION_MS
    );
  }

  /**
   * The changes the person stands on: under the caret, or the one « Modification suivante »
   * reached, which the keyboard user withdraws without placing the caret there.
   */
  private active(): string[] {
    const caret = this.instance.ui.selection.getSnapshot().activeChangeIds ?? [];
    const reached = this.instance.ui.trackChanges.getSnapshot().activeId;
    return reached ? [...caret, reached] : [...caret];
  }

  private ownAt(ids: readonly string[]): string | null {
    if (this.taken || !this.modifying) return null;
    const items = this.instance.ui.trackChanges.list();
    return ids.find(id => items.some(item => item.id === id && this.ours(item))) ?? null;
  }

  show(view: ProposalView) {
    if (this.modifying) return;
    this.instance.setDocumentMode('viewing');
    this.instance.setViewingOptions({ trackedChanges: SHOWN[view] });
  }

  /** Bring the proposal's first change into view, the way « Révision » opens. */
  async first() {
    const items = this.instance.ui.trackChanges.list();
    // A revision the document already held is not where this proposal starts.
    const first = items.find(item => this.ours(item)) ?? items[0];
    if (first) await this.instance.ui.trackChanges.scrollTo(first.id);
  }

  async next() {
    await this.instance.ui.trackChanges.navigateNext();
  }

  async previous() {
    await this.instance.ui.trackChanges.navigatePrevious();
  }

  /** Edit the proposal: what the person types and removes becomes their own revisions. */
  async modify(author: string) {
    if (this.disposed) return;
    await this.instance.setUser({ name: author });
    if (this.disposed) return;
    this.modifier = { author, since: Date.now() };
    this.modifying = true;
    this.instance.setDocumentMode('suggesting');
  }

  /** Withdraw the change under the caret, LIA's or the person's own. */
  async withdraw(): Promise<boolean> {
    const id = this.ownAt(this.active());
    if (id === null) return false;
    const result = await this.instance.ui.trackChanges.rejectAsync(id);
    return typeof result === 'boolean' ? result : result.success;
  }

  /**
   * The two packages an acceptance after « Modifier » uploads: the changes as revisions, then
   * the document once this review's own changes are accepted (never a revision it found).
   */
  async acceptedPackages(): Promise<{ final: Blob; tracked: Blob }> {
    const tracked = await this.export();
    const doc = this.instance.activeEditor?.doc;
    if (!doc) throw new Error('writing_native_unavailable');
    // The document's addresses, not the interface's: a change the person made has another id
    // in the interface's list, which `decide` would pass over in silence (measured).
    const items: ProposalChange[] = [];
    for (;;) {
      const page = await doc.trackChanges.list({ in: 'all', offset: items.length });
      items.push(...page.items);
      if (page.items.length === 0 || items.length >= (page.total ?? items.length)) break;
    }
    const ids = items.filter(item => this.ours(item)).map(item => item.id);
    const receipt: unknown = await doc.trackChanges.decide({
      decision: 'accept',
      target: { kind: 'ids', ids },
    });
    if (
      typeof receipt === 'object' &&
      receipt !== null &&
      Reflect.get(receipt, 'success') === false
    )
      throw new Error('writing_native_decision_failed');
    const final = await this.export();
    // The decision changed this reader's own document: a retry sends these packages again, so
    // the reader shows what they hold and takes no edit that would be lost in silence.
    this.taken = true;
    this.instance.setDocumentMode('viewing');
    this.instance.setViewingOptions({ trackedChanges: 'final' });
    this.publish({ withdrawable: false });
    return { final, tracked };
  }

  private async export(): Promise<Blob> {
    const exported = await this.instance.export({ triggerDownload: false });
    if (!(exported instanceof Blob)) throw new Error('writing_native_export_failed');
    return exported;
  }

  fit() {
    this.instance.setZoomMode('fit-width');
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.unsubscribe.forEach(unsubscribe => unsubscribe());
    this.instance.destroy();
  }
}

/** Open a proposal's revision package in a host of its own, shown as `view`. */
export async function mountNativeProposal(
  host: HTMLElement,
  base64: string,
  stamp: ProposalStamp,
  view: ProposalView,
  signal: AbortSignal,
  callbacks: { state: (state: ProposalSessionState) => void; error: () => void }
): Promise<NativeProposalSession> {
  const instance = await openNativeWord(host, nativeFile(base64), signal, callbacks.error, {
    documentMode: 'viewing',
    viewing: { trackedChanges: SHOWN[view] },
    trackChanges: { semanticColors: { overrides: { ...REVIEW_COLOURS } } },
  });
  return new NativeProposalSession(instance, stamp, callbacks.state);
}

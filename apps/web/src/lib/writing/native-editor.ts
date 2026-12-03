import type { SuperDoc } from 'superdoc';
import type { SelectionTarget, SelectionSlice, CommandExecutionResult } from 'superdoc/ui';
import type {
  WordFormatting,
  WordParagraphFormatting,
  WritingSelection,
  WritingSnapshot,
} from '@/types/writing';
import type { WritingPlace } from './first-change';
import { nativeFormatting, nativeHighlight } from './native-formatting';
import {
  nativePointAt,
  nativeRangeSelected,
  nativeWordTarget,
  nativeWritingSelection,
} from './native-selection';
import { openNativeWord } from './native-open';

export type PageOrientation = 'portrait' | 'landscape';

export interface NativeEditorState {
  hasCursor: boolean;
  hasSelection: boolean;
  formatting: WordFormatting;
  paragraph: WordParagraphFormatting;
  zoom: number;
  canUndo: boolean;
  canRedo: boolean;
  /** The way every page stands; null before the first page is laid out, or when pages differ. */
  orientation: PageOrientation | null;
  /** The address of the link under the selection or the caret; null where there is none. */
  link: string | null;
}
export const EMPTY_NATIVE_STATE: NativeEditorState = {
  hasCursor: false,
  hasSelection: false,
  formatting: {},
  paragraph: {},
  zoom: 100,
  canUndo: false,
  canRedo: false,
  orientation: null,
  link: null,
};

/** How long the editor may take to read back what a lifted finger selected. */
const TOUCH_SETTLE_MS = 1500;

function succeeded(result: CommandExecutionResult) {
  return typeof result === 'boolean' ? result : result.success;
}

/** The orientation the laid-out pages share, read from their own sizes. */
export function pageOrientation(
  pages: readonly { base: { widthPx: number; heightPx: number } }[]
): PageOrientation | null {
  let shared: PageOrientation | null = null;
  for (const { base } of pages) {
    const orientation = base.widthPx > base.heightPx ? 'landscape' : 'portrait';
    if (shared !== null && shared !== orientation) return null;
    shared = orientation;
  }
  return shared;
}

/** One owner for the public native editor, subscriptions, retained selection and workers. */
export class NativeWordSession {
  private target: SelectionTarget | null = null;
  private quoted = '';
  /** The editor shows a selection that is no text range (whole cells, an object). */
  private detached = false;
  /** What a touch asked of the range the editor has not read back yet. */
  private touch: 'words' | 'caret' | null = null;
  private touchUntil = 0;
  private snapshot: WritingSnapshot;
  private unsubscribe: (() => void)[] = [];
  private disposed = false;
  private state = EMPTY_NATIVE_STATE;
  private readers = new Set<FileReader>();
  private formatRead = 0;
  private zoomCleanup: (() => void) | null = null;

  constructor(
    private readonly instance: SuperDoc,
    snapshot: WritingSnapshot,
    private readonly stateChanged: (state: NativeEditorState) => void,
    private readonly selected: (selection: WritingSelection | null, refused: boolean) => void,
    changed: () => void
  ) {
    this.snapshot = snapshot;
    const metrics = instance.activeEditor?.pageMetrics;
    this.unsubscribe = [
      instance.ui.document.onChange(() => {
        this.zoomCleanup?.();
        changed();
      }),
      instance.ui.selection.observe(value => this.selectionChanged(value)),
      instance.ui.toolbar.observe(value => this.publish(nativeFormatting(value.commands))),
      instance.ui.zoom.observe(value => this.publish({ zoom: value.value })),
      instance.ui.history.observe(value =>
        this.publish({ canUndo: value.canUndo, canRedo: value.canRedo })
      ),
      // The pages say how they stand, whoever turned them: a command here, or an Undo.
      ...(metrics ? [metrics.subscribe(value => this.pagesChanged(value.pages))] : []),
    ];
    if (metrics) this.pagesChanged(metrics.getSnapshot().pages);
  }

  private pagesChanged(pages: Parameters<typeof pageOrientation>[0]) {
    const orientation = pageOrientation(pages);
    if (orientation !== this.state.orientation) this.publish({ orientation });
  }

  private publish(patch: Partial<NativeEditorState>) {
    if (this.disposed) return;
    this.state = { ...this.state, ...patch };
    this.stateChanged(this.state);
  }

  private selectionChanged(value: SelectionSlice) {
    if (value.status !== 'ready') return;
    if (!value.selectionTarget) {
      // Nothing selected (focus elsewhere) keeps the retained range. Whole cells or an object
      // replace it: the range shown before is no longer what the person sees selected.
      if (value.empty) return;
      this.target = null;
      this.quoted = '';
      this.detached = true;
      this.publish({ hasCursor: false, hasSelection: false });
      this.updateSnapshot(this.snapshot);
      return;
    }
    this.detached = false;
    this.target = value.selectionTarget;
    this.quoted = value.quotedText;
    this.publish({
      hasCursor: value.selectionTarget.start.kind === 'text',
      hasSelection: !value.empty && value.quotedText.length > 0,
    });
    this.updateSnapshot(this.snapshot);
    void this.readFormatting(value.selectionTarget);
    this.settleTouch();
  }

  private async readFormatting(target: SelectionTarget) {
    const request = ++this.formatRead;
    try {
      const result = await this.instance.activeEditor?.doc?.format.readSelection({ target });
      if (!result || this.disposed || request !== this.formatRead) return;
      const vertical = result.properties.vertAlign;
      const highlight = result.properties.highlight;
      const patch: WordFormatting = {};
      if (vertical?.state === 'uniform') patch.vertical = vertical.value;
      if (highlight?.state === 'uniform') patch.highlight = nativeHighlight(highlight.value);
      this.publish({ formatting: { ...this.state.formatting, ...patch } });
    } catch {
      // A stale range can disappear while its asynchronous formatting read is pending.
      if (!this.disposed && request === this.formatRead) this.publish({ hasSelection: false });
    }
  }

  updateSnapshot(snapshot: WritingSnapshot) {
    this.snapshot = snapshot.native_editor
      ? snapshot
      : { ...snapshot, native_editor: this.snapshot.native_editor };
    const bound = nativeWritingSelection(
      this.target,
      this.quoted,
      this.snapshot.native_editor?.anchors ?? [],
      snapshot.word_blocks ?? []
    );
    // A shown range that cannot be bound is said, never read as « nothing selected ».
    const shown = this.detached || nativeRangeSelected(this.target, this.quoted);
    this.selected(bound, bound === null && shown);
  }

  /**
   * A pointer or a key takes over: nothing a previous touch asked stays pending. Returns the
   * selection found, kept while focus moves into application UI.
   */
  touchDown(): SelectionTarget | null {
    this.touch = null;
    return this.target;
  }

  /** Widen the selection to the words its ends cut: a finger cannot aim at a character. */
  selectWords(): boolean {
    const words = nativeWordTarget(
      this.target,
      this.quoted,
      this.snapshot.native_editor?.anchors ?? [],
      this.snapshot.word_blocks ?? []
    );
    return words !== null && this.instance.ui.selection.apply(words).ok;
  }

  /**
   * The finger that drew a range lifts. What the editor reads back within `TOUCH_SETTLE_MS`,
   * the range it kept or the bare caret it makes of a press that did not move, is widened to
   * words; never past that moment, nor past the next pointer, key or typed character.
   */
  touchUp() {
    this.touch = 'words';
    this.touchUntil = performance.now() + TOUCH_SETTLE_MS;
    this.settleTouch();
  }

  /**
   * Undo what the editor selected with a touch the browser then took for a pan or a zoom:
   * back to the selection that touch found, or to a bare caret when it found none.
   */
  restore(prior: SelectionTarget | null) {
    this.touch = prior ? null : 'caret';
    if (prior) this.instance.ui.selection.apply(prior);
    else this.settleTouch();
  }

  private settleTouch() {
    const pending = this.touch;
    if (!pending || this.instance.ui.selection.getSnapshot().status !== 'ready') return;
    if (pending === 'words') {
      // Past the read-back, a caret is the person's own again: it is never widened later.
      if (performance.now() > this.touchUntil) this.touch = null;
      else this.selectWords();
      return;
    }
    this.touch = null;
    if (this.target && nativeRangeSelected(this.target, this.quoted)) {
      const { start, story } = this.target;
      this.instance.ui.selection.apply({
        kind: 'selection',
        start,
        end: start,
        ...(story && { story }),
      });
    }
  }

  setReadOnly(value: boolean) {
    this.instance.setDocumentMode(value ? 'viewing' : 'editing');
  }
  export = () => this.instance.export({ triggerDownload: false });
  focus() {
    this.instance.activeEditor?.focus?.({ preventScroll: true, restoreSelection: true });
  }

  /**
   * Put the caret at a place of the saved text and bring it to the middle of the window. The
   * editor takes the focus only when asked: placing the caret alone opens no keyboard on a
   * touch screen (measured: the editor leaves the focus where it is).
   *
   * @returns Whether the place was reached: its paragraph must be bound to the page.
   */
  async reveal(place: WritingPlace, focus: boolean): Promise<boolean> {
    const point = nativePointAt(place, this.snapshot.native_editor?.anchors ?? []);
    let shown = false;
    if (
      point &&
      this.instance.ui.selection.apply({ kind: 'selection', start: point, end: point }).ok
    ) {
      const result = await this.instance.ui.viewport.scrollIntoView({
        target: {
          kind: 'text',
          blockId: point.blockId,
          range: { start: point.offset, end: point.offset },
        },
        block: 'center',
        behavior: 'instant',
      });
      shown = result.success;
    }
    if (focus && !this.disposed) this.focus();
    return shown;
  }
  zoom(value: number) {
    this.instance.setZoom(Math.min(300, Math.max(25, value)));
  }
  fit() {
    this.instance.setZoomMode('fit-width');
  }
  getZoom() {
    return this.instance.getZoom();
  }

  zoomAt(value: number, x: number, y: number, scroller: HTMLElement) {
    this.zoomCleanup?.();
    const original = this.getZoom();
    const expected = Math.min(300, Math.max(25, value));
    if (original === expected) return;
    // What stays under the pointer is its share of the pages: down their height, and across
    // what the paper scrolls (as wide as its window until the zoom passes it). The editor
    // resolves no document position at a point, so none can anchor it.
    const pages = this.instance.ui.viewport.getHost();
    const before = pages?.getBoundingClientRect();
    if (!pages || !before?.height || !scroller.scrollWidth) {
      this.zoom(value);
      return;
    }
    const inset = x - scroller.getBoundingClientRect().left;
    const shareX = (inset + scroller.scrollLeft) / scroller.scrollWidth;
    const shareY = (y - before.top) / before.height;
    let armed = false;
    const timeout = window.setTimeout(() => cleanup(), 2000);
    const cleanup = () => {
      window.clearTimeout(timeout);
      unsubscribe();
      if (this.zoomCleanup === cleanup) this.zoomCleanup = null;
    };
    this.zoomCleanup = cleanup;
    const unsubscribe = this.instance.ui.viewport.observe(() => {
      if (!armed) return;
      const metrics = this.instance.activeEditor?.pageMetrics?.getSnapshot();
      if (metrics && Math.abs(metrics.zoom.percent - expected) > 0.01) return;
      if (this.disposed) return;
      const after = pages.getBoundingClientRect();
      cleanup();
      scroller.scrollLeft = shareX * scroller.scrollWidth - inset;
      window.scrollBy({ top: after.top + shareY * after.height - y, behavior: 'instant' });
    });
    armed = true;
    this.zoom(expected);
  }

  async command(id: string, payload?: unknown) {
    if (
      id !== 'undo' &&
      id !== 'redo' &&
      (!this.target || !this.instance.ui.selection.apply(this.target).ok)
    )
      throw new Error('writing_native_selection');
    const result = await this.instance.ui.commands.executeAsync(id, payload);
    if (!succeeded(result)) throw new Error('writing_native_command');
    this.focus();
  }

  async format(patch: WordFormatting) {
    const doc = this.instance.activeEditor?.doc;
    if (!doc || !this.target) throw new Error('writing_native_selection');
    const result = await doc.format.apply({
      target: this.target,
      inline: {
        ...(patch.bold != null && { bold: patch.bold }),
        ...(patch.italic != null && { italic: patch.italic }),
        ...(patch.underline != null && { underline: patch.underline }),
        ...(patch.strike != null && { strike: patch.strike }),
        ...(patch.vertical != null && { vertAlign: patch.vertical }),
        ...(patch.font_size != null && { fontSize: patch.font_size }),
        ...(patch.color != null && { color: patch.color }),
        ...(patch.highlight != null && { highlight: patch.highlight }),
      },
    });
    if (!result.success) throw new Error('writing_native_command');
    this.publish({ formatting: { ...this.state.formatting, ...patch } });
    this.focus();
  }

  async paragraph(patch: WordParagraphFormatting) {
    if (patch.alignment != null) await this.command('text-align', patch.alignment);
    if (patch.heading != null)
      await this.command('linked-style', patch.heading ? `Heading${patch.heading}` : 'Normal');
    if (patch.line_spacing != null) await this.command('line-height', patch.line_spacing);
    if (patch.list_kind && patch.list_kind !== 'none')
      await this.command(patch.list_kind === 'bullet' ? 'bullet-list' : 'numbered-list');
    if (patch.list_kind === 'none') {
      const id = this.state.paragraph.list_kind === 'bullet' ? 'bullet-list' : 'numbered-list';
      await this.command(id);
    }
  }

  private cursor() {
    const point = this.target?.start;
    if (
      !point ||
      point.kind !== 'text' ||
      (point.story && point.story.storyType !== 'body') ||
      (this.target?.story && this.target.story.storyType !== 'body')
    )
      throw new Error('writing_native_selection');
    return {
      kind: 'inParagraph' as const,
      target: { kind: 'block' as const, nodeType: 'paragraph' as const, nodeId: point.blockId },
      offset: point.offset,
    };
  }

  /**
   * A link on the selection, or a linked text at the caret; `href` null removes the link the
   * selection is in (owner request 2026-12-03). The engine's own command: it wraps a selection,
   * inserts `text` (else the address) at a caret, patches a link already there.
   *
   * @param href - The address, already normalised (`linkAddress`); null to remove the link.
   * @param text - The words a caret receives as the link; the address when left out.
   */
  async link(href: string | null, text?: string) {
    await this.command('link', text ? { href, text } : { href });
  }

  async table(rows: number, columns: number) {
    const doc = this.instance.activeEditor?.doc;
    if (!doc) throw new Error('writing_native_not_ready');
    const result = await doc.create.table({ rows, columns, at: this.cursor() });
    if (!result.success) throw new Error('writing_native_command');
    this.focus();
  }

  async image(file: File) {
    const doc = this.instance.activeEditor?.doc;
    if (!doc) throw new Error('writing_native_not_ready');
    const at = this.cursor();
    const data = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      this.readers.add(reader);
      reader.onload = () => {
        this.readers.delete(reader);
        if (typeof reader.result === 'string') resolve(reader.result);
        else reject(new Error('writing_native_image'));
      };
      reader.onerror = reader.onabort = () => {
        this.readers.delete(reader);
        reject(new Error('writing_native_image'));
      };
      reader.readAsDataURL(file);
    });
    if (this.disposed) return;
    const result = await doc.create.image({ src: data, at });
    if (!result.success) throw new Error('writing_native_command');
    this.focus();
  }

  async orientation(value: 'portrait' | 'landscape') {
    const doc = this.instance.activeEditor?.doc;
    if (!doc) throw new Error('writing_native_not_ready');
    let offset = 0;
    while (!this.disposed) {
      const page = await doc.sections.list({ offset, limit: 100 });
      for (const section of page.items) {
        const width = section.pageSetup?.width,
          height = section.pageSetup?.height;
        if (!width || !height) throw new Error('writing_native_page_setup');
        const result = await doc.sections.setPageSetup({
          target: section.address,
          orientation: value,
          width: value === 'portrait' ? Math.min(width, height) : Math.max(width, height),
          height: value === 'portrait' ? Math.max(width, height) : Math.min(width, height),
        });
        if (!result.success) throw new Error('writing_native_page_setup');
      }
      offset += page.items.length;
      if (offset >= page.total || !page.items.length) return;
    }
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.zoomCleanup?.();
    this.unsubscribe.forEach(unsubscribe => unsubscribe());
    this.readers.forEach(reader => reader.abort());
    this.readers.clear();
    this.instance.destroy();
  }
}

export async function mountNativeWord(
  host: HTMLElement,
  file: File,
  snapshot: WritingSnapshot,
  signal: AbortSignal,
  callbacks: {
    state: (state: NativeEditorState) => void;
    select: (selection: WritingSelection | null, refused: boolean) => void;
    change: () => void;
    error: () => void;
  }
): Promise<NativeWordSession> {
  const instance = await openNativeWord(host, file, signal, callbacks.error);
  return new NativeWordSession(
    instance,
    snapshot,
    callbacks.state,
    callbacks.select,
    callbacks.change
  );
}

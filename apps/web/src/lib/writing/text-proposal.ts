import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import { getChunks, getOriginalDoc, unifiedMergeView } from '@codemirror/merge';
import { Compartment, EditorState, type Extension, type Text } from '@codemirror/state';
import { EditorView, keymap, type ViewUpdate } from '@codemirror/view';
import {
  EMPTY_PROPOSAL_STATE,
  type ProposalReader,
  type ProposalSessionState,
  type ProposalView,
} from './proposal-reader';

/** A text or Markdown proposal: the whole document before it, and once it is accepted. */
export interface TextProposal {
  initial: string;
  final: string;
}

/** Read, never typed in: no phone keyboard opens when the person taps the text. */
const READ_ONLY = [
  EditorState.readOnly.of(true),
  EditorView.contentAttributes.of({ inputmode: 'none' }),
];

/** One change, at its place in the text shown (`from`/`to`) and in the text before (`…A`). */
interface PlacedChange {
  from: number;
  to: number;
  fromA: number;
  toA: number;
}

/**
 * Every change against the text before, one by one. The diff groups the changes of
 * neighbouring lines into one chunk, and a paragraph of prose is one line: walking or
 * withdrawing chunks would take a whole paragraph's changes at once.
 */
function placedChanges(state: EditorState): PlacedChange[] | null {
  const chunks = getChunks(state)?.chunks;
  if (!chunks) return null;
  return chunks.flatMap(chunk =>
    chunk.changes.map(change => ({
      from: chunk.fromB + change.fromB,
      to: chunk.fromB + change.toB,
      fromA: chunk.fromA + change.fromA,
      toA: chunk.fromA + change.toA,
    }))
  );
}

function changeAt(changes: readonly PlacedChange[], head: number): PlacedChange | null {
  return changes.find(change => change.from <= head && head <= change.to) ?? null;
}

function sameState(left: ProposalSessionState, right: ProposalSessionState): boolean {
  return (Object.keys(left) as (keyof ProposalSessionState)[]).every(
    key => left[key] === right[key]
  );
}

/**
 * One text or Markdown proposal in the reader, in an editor of its own: the document before,
 * its changes against it (removed words struck in red, added ones in green) or after; then
 * edited by the person, whose own additions and removals read the same way. Nothing here
 * reaches the person's document before an acceptance.
 */
export class TextProposalSession implements ProposalReader {
  private readonly mode = new Compartment();
  private readonly view: EditorView;
  /** Built once: the same extension keeps its diff across views instead of computing anew. */
  private readonly comparison: Extension;
  private readonly proposed: Text;
  private state: ProposalSessionState;
  private modifying = false;
  private disposed = false;

  constructor(
    parent: HTMLElement,
    private readonly texts: TextProposal,
    label: string,
    private readonly published: (state: ProposalSessionState) => void
  ) {
    this.comparison = unifiedMergeView({
      original: texts.initial,
      mergeControls: false,
      gutter: false,
      allowInlineDiffs: true,
      syntaxHighlightDeletions: false,
    });
    // Split into lines as the editor splits its own document, so the two compare as trees.
    this.proposed = EditorState.create({ doc: texts.final }).doc;
    this.view = new EditorView({
      parent,
      state: EditorState.create({
        doc: texts.final,
        extensions: [
          EditorView.lineWrapping,
          EditorView.perLineTextDirection.of(true),
          EditorView.contentAttributes.of({ 'aria-label': label }),
          keymap.of(defaultKeymap),
          this.mode.of([READ_ONLY, this.comparison]),
          EditorView.updateListener.of(update => this.observe(update)),
        ],
      }),
    });
    this.state = { ...EMPTY_PROPOSAL_STATE, listed: true, total: this.changes().length };
    published(this.state);
  }

  private changes(): PlacedChange[] {
    return placedChanges(this.view.state) ?? [];
  }

  private observe(update: ViewUpdate) {
    if (this.disposed) return;
    const patch: Partial<ProposalSessionState> = {};
    const changes = placedChanges(update.state);
    if (changes) patch.total = changes.length;
    patch.withdrawable =
      this.modifying && changeAt(changes ?? [], update.state.selection.main.head) !== null;
    // Compared as a tree, never flattened per keystroke: the text is read once, to send it.
    if (update.docChanged && this.modifying) patch.edited = !update.state.doc.eq(this.proposed);
    const next = { ...this.state, ...patch };
    if (sameState(next, this.state)) return;
    this.state = next;
    this.published(next);
  }

  /** Put `text` in the reader under `mode`, keeping the scroll when the text is the same. */
  private present(text: string, mode: Extension) {
    if (this.disposed) return;
    const doc = this.view.state.doc;
    this.view.dispatch({
      changes: doc.toString() === text ? undefined : { from: 0, to: doc.length, insert: text },
      effects: this.mode.reconfigure(mode),
    });
  }

  show(view: ProposalView) {
    if (this.modifying) return;
    if (view === 'initial') this.present(this.texts.initial, READ_ONLY);
    else
      this.present(
        this.texts.final,
        view === 'revision' ? [READ_ONLY, this.comparison] : READ_ONLY
      );
  }

  /** Put the cursor at the start of `change` and bring it into view. */
  private reach(change: PlacedChange | undefined) {
    if (!change || this.disposed) return;
    this.view.dispatch({
      selection: { anchor: change.from },
      effects: EditorView.scrollIntoView(change.from, { y: 'center' }),
    });
  }

  async first() {
    this.reach(this.changes()[0]);
  }

  /** The next change after the cursor; past the last one, the first again. */
  async next() {
    const changes = this.changes();
    const head = this.view.state.selection.main.head;
    this.reach(changes.find(change => change.from > head) ?? changes[0]);
  }

  /** The change before the one under the cursor; before the first one, the last. */
  async previous() {
    const changes = this.changes();
    const head = this.view.state.selection.main.head;
    this.reach(changes.findLast(change => change.from < head) ?? changes.at(-1));
  }

  /** Edit the proposal, starting from LIA's text, compared with the document before. */
  async modify() {
    if (this.modifying) return;
    this.present(this.texts.final, [history(), keymap.of(historyKeymap), this.comparison]);
    this.modifying = true;
  }

  /** The whole text as the person modified it: what an acceptance sends. */
  text(): string {
    return this.view.state.doc.toString();
  }

  /** Withdraw the change under the cursor, LIA's or the person's: it reads as before again. */
  async withdraw() {
    const state = this.view.state;
    const change = changeAt(this.changes(), state.selection.main.head);
    if (!this.modifying || this.disposed || !change) return false;
    this.view.dispatch({
      changes: {
        from: change.from,
        to: change.to,
        insert: getOriginalDoc(state).sliceString(change.fromA, change.toA),
      },
      userEvent: 'delete.revert',
    });
    return true;
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.view.destroy();
  }
}

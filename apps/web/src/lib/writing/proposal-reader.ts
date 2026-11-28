/**
 * The contract of a proposal open in the document reader, whatever engine shows it: the native
 * Word engine for a Word document, an editor of plain text for a text or Markdown one.
 */

/** What the reader shows of a proposal: the document before, as revisions, or after. */
export type ProposalView = 'initial' | 'revision' | 'final';

export interface ProposalSessionState {
  /** The engine listed the changes: navigation and the first change are known. */
  listed: boolean;
  total: number;
  /** The caret stands on a change the person may withdraw (LIA's or their own). */
  withdrawable: boolean;
  /** The person changed something since « Modifier ». */
  edited: boolean;
}

export const EMPTY_PROPOSAL_STATE: ProposalSessionState = {
  listed: false,
  total: 0,
  withdrawable: false,
  edited: false,
};

/** One proposal open in the reader, apart from the person's document. */
export interface ProposalReader {
  /** Show the document before, as revisions, or after (ignored while it is modified). */
  show(view: ProposalView): void;
  /** Bring the first change into view, the way « Révision » opens. */
  first(): Promise<void>;
  next(): Promise<void>;
  previous(): Promise<void>;
  /** Edit the proposal: what `author` types and removes shows as their own changes. */
  modify(author: string): Promise<void>;
  /** Withdraw the change under the caret, LIA's or the person's own. */
  withdraw(): Promise<boolean>;
  /**
   * A Word reader's two packages for an acceptance after « Modifier »: the changes as
   * revisions, then the document once this review's own changes are accepted.
   */
  acceptedPackages?(): Promise<{ final: Blob; tracked: Blob }>;
  /** A text reader's whole text, as the person modified it. */
  text?(): string;
  dispose(): void;
}

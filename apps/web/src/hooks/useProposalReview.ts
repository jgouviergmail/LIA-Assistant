'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { getApiCommandErrorCode, getApiErrorStatus } from '@/lib/api-error';
import { generateUUID } from '@/lib/utils';
import {
  EMPTY_PROPOSAL_STATE,
  type ProposalReader,
  type ProposalSessionState,
  type ProposalView,
} from '@/lib/writing/proposal-reader';
import type { WritingProposal, WritingProposalReview, WritingSnapshot } from '@/types/writing';

export type ProposalDecision = 'accept' | 'reject';

interface DecisionBody {
  command_id: string;
  expected_revision: number;
  decision: ProposalDecision;
  text?: string;
}

interface Packages {
  final: Blob;
  tracked: Blob | null;
}

/** What one decision sends, kept until it is answered so that a retry is the same command. */
interface Retained {
  key: string;
  commandId: string;
  packages?: Packages;
}

/** A decision this page refused before sending anything: its message is the code. */
export class ReviewRefusal extends Error {}

/** Room left in an acceptance request for its command and the multipart framing. */
const MULTIPART_ROOM_BYTES = 64 * 1024;

/** Refusals after which the proposal's state is read again: it was decided, or went stale. */
const SETTLED_ELSEWHERE = new Set([
  'writing_proposal_decided',
  'writing_revision_conflict',
  'writing_selection_conflict',
]);

/** The decision a retry must repeat: the same proposal, decision and what the person wrote. */
export function decisionKey(
  proposal: string,
  decision: ProposalDecision,
  modified: { epoch: number; text: string | null } | null
): string {
  return JSON.stringify([proposal, decision, modified]);
}

/** Whether a proposal can be decided now: pending, on the head, with the workspace saved. */
export function decidable(
  proposal: WritingProposal | null,
  head: WritingSnapshot,
  ready: boolean
): boolean {
  return (
    proposal !== null &&
    proposal.state === 'pending' &&
    !proposal.stale &&
    proposal.revision === head.document.revision &&
    ready
  );
}

/** Whether the reader can open this material: a Word package, or both texts. */
function readable(review: WritingProposalReview | undefined): boolean {
  if (!review) return false;
  if (review.format === 'docx') return Boolean(review.native?.file_base64);
  return review.initial !== null && review.final !== null;
}

/**
 * The packages an acceptance sends within what the server admits: the tracked rendition is
 * left out when both would not fit (the download then says it has none); a document that does
 * not fit alone is refused here, before anything is sent.
 */
export function fittedPackages(packages: Packages, limit: number): Packages {
  const room = limit - MULTIPART_ROOM_BYTES;
  if (packages.final.size > room) throw new ReviewRefusal('writing_review_too_large');
  const tracked = packages.tracked;
  if (tracked && packages.final.size + tracked.size > room) return { ...packages, tracked: null };
  return packages;
}

/** A pending proposal that changes the document: the one the reader shows, or is about to. */
function changesDocument(proposal: WritingProposal | null): boolean {
  return proposal?.state === 'pending' && proposal.summary.has_changes;
}

/**
 * What the review of a proposal reads from its material: the format, whether the person has
 * modified it, and whether the reader shows it (a pending proposal that changes the document).
 * Material is only ever the proposal's own: while another one's answer is still held, there is
 * none.
 */
export function reviewFacts(
  proposal: WritingProposal | null,
  data: WritingProposalReview | undefined,
  edit: { modifying: boolean; edited: boolean }
) {
  const review = proposal && data?.proposal_id === proposal.id ? data : undefined;
  const word = review?.format === 'docx';
  const dirty = edit.modifying && edit.edited;
  const inReader = changesDocument(proposal) && readable(review);
  return { review, word, dirty, inReader };
}

/** The code a failed decision carries: the server's, or the one this page refused with. */
export function refusalCode(error: Error | null): string | null {
  if (error instanceof ReviewRefusal) return error.message;
  return error ? (getApiCommandErrorCode(error) ?? null) : null;
}

/**
 * What an acceptance carries of the person's modification: nothing, the Word packages the
 * reader exports when it is sent (`text: null`), or the whole text the text reader holds now.
 */
export function modificationOf(
  choice: ProposalDecision,
  dirty: boolean,
  word: boolean,
  reader: ProposalReader | null
): { text: string | null } | null {
  if (choice !== 'accept' || !dirty) return null;
  return { text: word ? null : (reader?.text?.() ?? null) };
}

/**
 * What a failed decision leaves: this page's own refusal to show (the server's stays on the
 * mutation), and whether the proposal was decided or overtaken elsewhere, to be read again.
 */
export function refusalOutcome(error: unknown): { local: ReviewRefusal | null; reread: boolean } {
  const local = error instanceof ReviewRefusal ? error : null;
  const code = refusalCode(error instanceof Error ? error : null);
  return { local, reread: SETTLED_ELSEWHERE.has(code ?? '') };
}

/**
 * One proposal under review, shared by the panel (its controls) and the reader (its document):
 * the view shown, « Modifier », the change navigation, and one decision with a replayable
 * command. The person's modified Word proposal is uploaded as the reader exported it, a
 * modified text proposal sent as the whole text the reader holds.
 */
export function useProposalReview({
  head,
  ready,
  author,
  onAccepted,
}: {
  head: WritingSnapshot;
  ready: boolean;
  author: string;
  onAccepted: (snapshot: WritingSnapshot) => void;
}) {
  const [proposal, setProposal] = useState<WritingProposal | null>(null);
  const [view, setViewState] = useState<ProposalView>('revision');
  const [modifying, setModifying] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const [engine, setEngine] = useState<ProposalSessionState>(EMPTY_PROPOSAL_STATE);
  const [attached, setAttached] = useState(false);
  const [readerFailed, setReaderFailed] = useState(false);
  const [packaging, setPackaging] = useState(false);
  const [localError, setLocalError] = useState<Error | null>(null);
  const port = useRef<ProposalReader | null>(null);
  const retained = useRef<Retained | null>(null);
  const submitting = useRef(false);
  const id = head.document.id;
  const list = useApiQuery<WritingProposal[]>(`${WRITING_API}/${id}/proposals`, {
    componentName: 'WritingReviewList',
    config: WRITING_PRIVATE,
    refreshOn: [head.document.revision],
  });
  const refresh = list.refetch;
  const base = `${WRITING_API}/${id}/proposals/${proposal?.id ?? ''}`;
  const material = useApiQuery<WritingProposalReview>(`${base}/review`, {
    componentName: 'WritingProposalReview',
    config: WRITING_PRIVATE,
    // Only a pending proposal is shown in the reader: a decided one needs no revision built.
    autoFetch: changesDocument(proposal),
    deps: [proposal?.id],
  });
  const decision = useApiMutation<DecisionBody | FormData, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingProposalDecision',
    config: WRITING_PRIVATE,
    retainResponse: false,
  });
  const { review, word, dirty, inReader } = reviewFacts(proposal, material.data, {
    modifying,
    edited: engine.edited,
  });
  const deciding = decision.loading || packaging;
  // A pending proposal that changes the document is the reader's: read there, or on its way.
  const awaited = changesDocument(proposal) && material.error === null;
  // A proposal that changes the document is accepted only once the person could see it.
  const seen = proposal?.summary.has_changes !== true || review !== undefined;
  const canDecide = decidable(proposal, head, ready && !deciding) && seen;
  const { reset: resetDecision } = decision;

  /** Forget what was modified and refused: the reader opens the proposal as LIA wrote it. */
  const restart = useCallback(() => {
    setModifying(false);
    setEngine(EMPTY_PROPOSAL_STATE);
    setReaderFailed(false);
    setEpoch(value => value + 1);
    setLocalError(null);
    resetDecision();
    retained.current = null;
  }, [resetDecision]);

  const shown = useRef<string | null>(null);
  /** Show another proposal (or none), or the same once decided: what was modified is dropped. */
  const open = useCallback(
    (next: WritingProposal | null) => {
      const identity = next ? `${next.id}:${next.state}:${next.stale}` : null;
      if (identity !== shown.current) {
        setViewState('revision');
        restart();
      }
      shown.current = identity;
      setProposal(next);
    },
    [restart]
  );

  useEffect(() => {
    if (!dirty) return;
    const hold = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', hold);
    return () => window.removeEventListener('beforeunload', hold);
  }, [dirty]);

  const attach = useCallback((session: ProposalReader | null) => {
    port.current = session;
    setAttached(session !== null);
    if (!session) setEngine(EMPTY_PROPOSAL_STATE);
  }, []);

  const setView = (next: ProposalView) => {
    if (modifying) return;
    setViewState(next);
  };

  const modify = async () => {
    const session = port.current;
    if (!review || modifying || !session) return;
    setViewState('revision');
    session.show('revision');
    try {
      await session.modify(author);
    } catch {
      // The reader closed meanwhile: there is nothing left to modify.
      return;
    }
    if (port.current === session) setModifying(true);
  };

  const command = (key: string): string => {
    const kept = retained.current;
    if (kept?.key === key) return kept.commandId;
    retained.current = { key, commandId: generateUUID() };
    return retained.current.commandId;
  };

  const upload = async (commandId: string, session: ProposalReader | null) => {
    const kept = retained.current;
    if (!kept || !session?.acceptedPackages || !review)
      throw new ReviewRefusal('writing_review_export');
    if (!kept.packages) {
      setPackaging(true);
      try {
        kept.packages = await session.acceptedPackages();
      } catch {
        throw new ReviewRefusal('writing_review_export');
      } finally {
        setPackaging(false);
      }
    }
    // « Annuler mes modifications » while the reader exported: nothing is sent.
    if (retained.current !== kept) throw new ReviewRefusal('writing_review_cancelled');
    const packages = fittedPackages(kept.packages, review.upload_max_bytes);
    kept.packages = packages;
    const send = (tracked: Blob | null) => {
      const form = new FormData();
      form.append(
        'command',
        JSON.stringify({ command_id: commandId, expected_revision: head.document.revision })
      );
      form.append('file', packages.final, 'document.docx');
      if (tracked) form.append('tracked', tracked, 'tracked.docx');
      return decision.mutate(`${base}/acceptance`, form);
    };
    try {
      return await send(packages.tracked);
    } catch (error) {
      // Too large with its tracked rendition: refused before any receipt, sent again without.
      if (getApiErrorStatus(error) !== 413 || !packages.tracked) throw error;
      kept.packages = { ...packages, tracked: null };
      return send(null);
    }
  };

  /** One decision on the wire: the person's Word packages, or a JSON decision. */
  const send = (
    choice: ProposalDecision,
    commandId: string,
    modified: { text: string | null } | null
  ) => {
    if (modified && word) return upload(commandId, port.current);
    const body: DecisionBody = {
      command_id: commandId,
      expected_revision: head.document.revision,
      decision: choice,
    };
    if (modified?.text != null) body.text = modified.text;
    return decision.mutate(`${base}/decision`, body);
  };

  /** Decide the proposal shown; whether the decision was recorded. */
  const decide = async (choice: ProposalDecision): Promise<boolean> => {
    if (!proposal || submitting.current || (choice === 'accept' && !canDecide)) return false;
    // What the person changed travels only with an acceptance, read from the reader now.
    const modified = modificationOf(choice, dirty, word, port.current);
    const commandId = command(
      decisionKey(proposal.id, choice, modified && { epoch, text: modified.text })
    );
    submitting.current = true;
    setLocalError(null);
    try {
      const result = await send(choice, commandId, modified);
      retained.current = null;
      if (choice === 'accept' && result) onAccepted(result);
      // The list read again moves the decided proposal out of the reader.
      await refresh();
      return true;
    } catch (error) {
      // This exact command can be retried.
      const outcome = refusalOutcome(error);
      setLocalError(outcome.local);
      if (outcome.reread) void refresh();
      return false;
    } finally {
      submitting.current = false;
    }
  };

  return {
    list,
    proposal,
    review,
    inReader,
    /** The document under a proposal the reader shows, or is opening, takes no edit. */
    awaited,
    /** The reader stands on screen: its own page is laid out, or it has a failure to tell. */
    onScreen: inReader && (attached || readerFailed),
    /** The reader could not open the proposal (said in the reader, with a retry). */
    readerFailed,
    setReaderFailed,
    reviewLoading: material.loading,
    /** A read of the review is on its way, whatever is shown meanwhile (a retry included). */
    reviewReading: material.loading || material.refreshing,
    reviewError: material.error !== null,
    retryReview: material.refetch,
    view,
    setView,
    modifying,
    modify,
    /** Leave « Modifier »: the reader opens the proposal again as LIA wrote it. */
    cancel: restart,
    epoch,
    /** Open the proposal again in a fresh engine (after the engine failed). */
    remount: restart,
    engine,
    setEngine,
    attach,
    attached,
    next: () => void port.current?.next(),
    previous: () => void port.current?.previous(),
    withdraw: () => void port.current?.withdraw(),
    dirty,
    open,
    decide,
    deciding,
    decisionError: localError ?? decision.error,
    canDecide,
  };
}

export type ProposalReviewModel = ReturnType<typeof useProposalReview>;

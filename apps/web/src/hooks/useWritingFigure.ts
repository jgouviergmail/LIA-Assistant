'use client';

import { useEffect, useRef, useState } from 'react';
import { useApiMutation } from './useApiMutation';
import { useApiQuery } from './useApiQuery';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import { WRITING_API, WRITING_PRIVATE } from './useWriting';
import { getApiCommandErrorCode, getApiErrorStatus } from '@/lib/api-error';
import { generateUUID } from '@/lib/utils';
import { fetchAttachmentBlob } from '@/lib/utils/attachment-blob';
import { noteFigureActivity } from '@/lib/writing/figure-activity';
import type { NativeImagePlace } from '@/lib/writing/native-editor';
import type {
  WritingFigureCommand,
  WritingFigureFile,
  WritingFigureKind,
  WritingFigureReceipt,
} from '@/types/writing';

const POLL_DELAY_MS = 2000;

/** The request could not reach the server, or its picture could not be read back. */
export const FIGURE_UNREACHABLE = 'writing_figure_unreachable';
/** Too many images were asked for in a short time (the image tools' own ceiling). */
export const FIGURE_RATE = 'writing_figure_rate';
/** The request was refused as malformed: more text or data than a figure takes. */
export const FIGURE_INVALID = 'writing_figure_invalid';
/** The figure finished, and its picture is no longer among the generated files. */
export const FIGURE_GONE = 'writing_figure_gone';
/** The request ended with no reason the server could name. */
export const FIGURE_FAILED = 'writing_assist_failed';
/** What the request produced cannot be known here (the server's own code for that). */
export const FIGURE_UNKNOWN = 'writing_assist_unknown';
/** The selection held nothing a chart could be drawn from (the server's own code for that). */
export const FIGURE_NO_DATA = 'writing_chart_no_data';

/** Where one figure stands, from the request to the picture in the document. */
export type FigureState =
  | { phase: 'idle' }
  | { phase: 'asking'; kind: WritingFigureKind }
  | { phase: 'waiting'; kind: WritingFigureKind; job: string }
  | { phase: 'placing'; kind: WritingFigureKind }
  | { phase: 'placed'; kind: WritingFigureKind }
  | { phase: 'kept'; kind: WritingFigureKind; file: File; alt: string }
  | { phase: 'failed'; kind: WritingFigureKind; code: string };

/** Insert a picture in the document, at a place or at the caret; says whether it stands there. */
export type PlaceFigure = (
  file: File,
  alt: string,
  place: NativeImagePlace | null
) => Promise<boolean>;

const EXTENSIONS: Readonly<Record<string, string | undefined>> = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/webp': 'webp',
};

/** What a finished receipt holds: its picture, or the code saying why there is none. */
export function settledFigure(receipt: WritingFigureReceipt): WritingFigureFile | string {
  if (receipt.state !== 'ready') return receipt.error_code ?? FIGURE_FAILED;
  return receipt.figure ?? FIGURE_GONE;
}

/** The code of a request the server refused, or that never reached it. */
export function refusalCode(error: unknown): string {
  const named = getApiCommandErrorCode(error);
  if (named) return named;
  const status = getApiErrorStatus(error);
  if (status === 429) return FIGURE_RATE;
  if (status === 422) return FIGURE_INVALID;
  return FIGURE_UNREACHABLE;
}

function isBusy(state: FigureState): boolean {
  return state.phase === 'asking' || state.phase === 'waiting' || state.phase === 'placing';
}

/**
 * One figure at a time for a Word document: ask, wait for its receipt, read its picture back
 * and hand it to the editor. A picture the editor could not take is kept on hand, never lost.
 */
export function useWritingFigure({
  owner,
  documentId,
  place,
}: {
  owner: string | undefined;
  documentId: string;
  place: PlaceFigure;
}) {
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const [state, setState] = useState<FigureState>({ phase: 'idle' });
  const at = useRef<NativeImagePlace | null>(null);
  const reading = useRef<AbortController | null>(null);
  // The command whose answer never came: asked again unchanged, it is the SAME command, so the
  // server answers with the receipt it already has and nothing is produced or billed twice.
  const unanswered = useRef<{ content: string; body: WritingFigureCommand } | null>(null);
  const endpoint = `${WRITING_API}/${documentId}/figures`;
  const request = useApiMutation<WritingFigureCommand, WritingFigureReceipt>({
    method: 'POST',
    componentName: 'WritingFigure',
    config: WRITING_PRIVATE,
    retainResponse: false,
  });
  const job = state.phase === 'waiting' ? state.job : null;
  // The job whose receipt was already acted on: a second answer for it settles nothing.
  const settledJob = useRef<string | null>(null);

  const hand = async (kind: WritingFigureKind, file: File, alt: string) => {
    const placed = await place(file, alt, at.current);
    if (isCurrent())
      setState(placed ? { phase: 'placed', kind } : { phase: 'kept', kind, file, alt });
  };

  const settle = async (done: WritingFigureReceipt) => {
    noteFigureActivity(documentId);
    const figure = settledFigure(done);
    if (typeof figure === 'string') {
      setState({ phase: 'failed', kind: done.kind, code: figure });
      return;
    }
    setState({ phase: 'placing', kind: done.kind });
    const controller = new AbortController();
    reading.current = controller;
    try {
      const blob = await fetchAttachmentBlob(figure.attachment_id, controller.signal);
      if (controller.signal.aborted || !isCurrent()) return;
      const extension = EXTENSIONS[figure.mime_type] ?? 'png';
      const file = new File([blob], `figure.${extension}`, { type: figure.mime_type });
      await hand(done.kind, file, figure.alt);
    } catch {
      if (!controller.signal.aborted && isCurrent())
        setState({ phase: 'failed', kind: done.kind, code: FIGURE_UNREACHABLE });
    } finally {
      if (reading.current === controller) reading.current = null;
    }
  };

  // The receipt of the awaited figure. What a read brings is acted on where it arrives, in
  // the read's own callbacks: a finished receipt settles the figure, once.
  const { refetch } = useApiQuery<WritingFigureReceipt>(`${endpoint}/${job ?? ''}`, {
    componentName: 'WritingFigureReceipt',
    config: WRITING_PRIVATE,
    enabled: job !== null,
    onSuccess: done => {
      if (done.id !== job || done.state === 'running' || settledJob.current === done.id) return;
      settledJob.current = done.id;
      void settle(done);
    },
    onError: error => {
      // A receipt that no longer exists (its document was deleted) ends the wait and claims
      // nothing. Any other failed read is a read to try again: the interval below does.
      if (state.phase === 'waiting' && getApiErrorStatus(error) === 404)
        setState({ phase: 'failed', kind: state.kind, code: FIGURE_UNKNOWN });
    },
  });

  // The receipt is read again while its figure is being produced.
  useEffect(() => {
    if (job === null) return;
    const interval = window.setInterval(() => void refetch(), POLL_DELAY_MS);
    return () => window.clearInterval(interval);
  }, [job, refetch]);

  useEffect(() => () => reading.current?.abort(), []);

  /**
   * Ask for a figure.
   *
   * @param command - What is asked: an image's description, or a chart's data.
   * @param target - Where the picture goes once produced, captured now.
   */
  const ask = async (
    command: Omit<WritingFigureCommand, 'command_id'>,
    target: NativeImagePlace
  ) => {
    if (isBusy(state) || !isCurrent()) return;
    at.current = target;
    setState({ phase: 'asking', kind: command.kind });
    const content = JSON.stringify(command);
    const body =
      unanswered.current?.content === content
        ? unanswered.current.body
        : { ...command, command_id: generateUUID() };
    unanswered.current = { content, body };
    try {
      const admitted = await request.mutate(endpoint, body);
      if (!isCurrent()) return;
      if (!admitted) throw new Error('Missing figure receipt');
      unanswered.current = null;
      noteFigureActivity(documentId);
      if (admitted.state === 'running')
        setState({ phase: 'waiting', kind: admitted.kind, job: admitted.id });
      else await settle(admitted);
    } catch (error) {
      if (isCurrent()) setState({ phase: 'failed', kind: command.kind, code: refusalCode(error) });
    }
  };

  /** Say that nothing was asked: the selection held nothing a chart could be drawn from. */
  const refuseEmpty = () => {
    if (!isBusy(state)) setState({ phase: 'failed', kind: 'chart', code: FIGURE_NO_DATA });
  };

  /** Hand the picture kept on hand to the editor again, at the caret it shows now. */
  const insertKept = async (target: NativeImagePlace | null) => {
    if (state.phase !== 'kept') return;
    const { kind, file, alt } = state;
    at.current = target;
    setState({ phase: 'placing', kind });
    await hand(kind, file, alt);
  };

  return {
    state,
    busy: isBusy(state),
    ask,
    refuseEmpty,
    insertKept,
    dismiss: () => {
      if (!isBusy(state)) setState({ phase: 'idle' });
    },
  };
}

export type WritingFigureControls = ReturnType<typeof useWritingFigure>;

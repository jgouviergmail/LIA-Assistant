'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { WRITING_API, useWritingSave } from '@/hooks/useWriting';
import { getApiErrorStatus } from '@/lib/api-error';
import { generateUUID } from '@/lib/utils';
import { sameParagraphSpans } from '@/lib/writing/word-paragraphs';
import {
  type WordBlock,
  type WordEdit,
  type WritingSave,
  type WritingSnapshot,
} from '@/types/writing';
import { sameWordFormatting, sameWordStyles, sameWordParagraph } from '@/lib/writing/word-styles';
import type { NativeWritingCapture, NativeWritingDraft } from '@/hooks/useWritingNativeDraft';

const SAVE_DELAY_MS = 5_000;
const SAVE_MAX_WAIT_MS = 30_000;
const EMPTY_BLOCKS: WordBlock[] = [];
const EMPTY_PHRASES: string[] = [];
type SaveState = 'saved' | 'saving' | 'conflict' | 'error' | 'invalid' | 'quota';
interface PendingSave {
  command: WritingSave;
  native?: NativeWritingCapture & { acknowledge: () => void };
}

async function captureSave(
  command: WritingSave,
  native: NativeWritingDraft | undefined
): Promise<PendingSave> {
  if (!native?.enabled || !native.dirty) return { command };
  const captured = await native.capture();
  return { command, native: { ...captured, acknowledge: () => native.acknowledge(captured) } };
}

function savePayload(pending: PendingSave): { suffix: string; body: WritingSave | FormData } {
  if (!pending.native) return { suffix: '', body: pending.command };
  const { command_id, expected_revision, title, protected_phrases } = pending.command;
  const data = new FormData();
  data.append(
    'command',
    JSON.stringify({ command_id, expected_revision, title, protected_phrases })
  );
  data.append('file', pending.native.blob, 'document.docx');
  return { suffix: '/native', body: data };
}

export type WritingDraft = ReturnType<typeof useWritingDraft>;

function savedBlocks(snapshot: WritingSnapshot): WordBlock[] {
  return snapshot.word_blocks ?? EMPTY_BLOCKS;
}

function savedPhrases(snapshot: WritingSnapshot): string[] {
  return snapshot.protected_phrases ?? EMPTY_PHRASES;
}

function refusal(error: unknown): SaveState {
  switch (getApiErrorStatus(error)) {
    case 409:
      return 'conflict';
    case 429:
      return 'quota';
    case 400:
    case 413:
    case 415:
    case 422:
      return 'invalid';
    default:
      return 'error';
  }
}

function hasWriteAuthority(controller: AbortController, isCurrent: () => boolean): boolean {
  return !controller.signal.aborted && isCurrent();
}

function blockChanged(block: WordBlock, base: WordBlock | undefined): boolean {
  return (
    block.text !== base?.text ||
    !sameWordFormatting(block.formatting, base?.formatting) ||
    !sameWordStyles(block.styles, base?.styles) ||
    !sameWordParagraph(block.paragraph_formatting, base?.paragraph_formatting) ||
    !sameParagraphSpans(block.paragraph_styles, base?.paragraph_styles)
  );
}

function wordEdit(block: WordBlock, original: WordBlock | undefined): WordEdit[] {
  const restyled = !sameWordFormatting(block.formatting, original?.formatting);
  if (!blockChanged(block, original)) return [];
  return [
    {
      id: block.id,
      text: block.text,
      styles: block.styles ?? [],
      paragraph_formatting: block.paragraph_formatting,
      ...(block.paragraph_styles && { paragraph_styles: block.paragraph_styles }),
      ...(restyled && { formatting: block.formatting ?? {} }),
    },
  ];
}

function saveCommand(
  base: WritingSnapshot,
  draft: {
    title: string;
    text: string;
    blocks: WordBlock[];
    protected_phrases?: string[];
  }
): WritingSave {
  const command = {
    command_id: generateUUID(),
    expected_revision: base.document.revision,
    title: draft.title.trim(),
    protected_phrases: draft.protected_phrases,
  };
  if (base.document.format !== 'docx') return { ...command, text: draft.text };
  const original = savedBlocks(base);
  const word_edits = draft.blocks.flatMap((block, index) => wordEdit(block, original[index]));
  return { ...command, word_edits };
}

export function useWritingDraft(
  owner: string,
  initial: WritingSnapshot,
  canEdit: boolean,
  native?: NativeWritingDraft
) {
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const [base, setBase] = useState(initial);
  const [text, setText] = useState(initial.text);
  const [blocks, setBlocks] = useState(() => savedBlocks(initial));
  const [phrases, setPhrases] = useState(() => savedPhrases(initial));
  const [title, setTitle] = useState(initial.document.title);
  const [status, setStatus] = useState<SaveState>('saved');
  const retry = useRef<PendingSave | null>(null);
  const inFlight = useRef<AbortController | null>(null);
  const dirtySince = useRef<number | null>(null);
  const write = useWritingSave();
  const { id, format } = base.document;
  const originalBlocks = savedBlocks(base);
  const originalPhrases = savedPhrases(base);
  const bodyDirty =
    format === 'docx'
      ? native?.enabled
        ? native.dirty
        : blocks.some((block, index) => blockChanged(block, originalBlocks[index]))
      : text !== base.text;
  const phrasesDirty =
    phrases.length !== originalPhrases.length ||
    phrases.some((value, i) => originalPhrases[i] !== value);
  const dirty = bodyDirty || phrasesDirty || title.trim() !== base.document.title;
  const validTitle = title.trim().length > 0;
  const protectedPhrases = phrasesDirty ? phrases : undefined;
  const failSave = useCallback(
    (error: unknown, controller: AbortController) => {
      if (!hasWriteAuthority(controller, isCurrent)) return;
      const nextStatus = refusal(error);
      if (nextStatus === 'invalid') retry.current = null;
      setStatus(nextStatus);
    },
    [isCurrent]
  );

  const save = useCallback(async () => {
    if (!canEdit || inFlight.current || !isCurrent() || !validTitle) return;
    if (!dirty && !retry.current) return base;
    const controller = new AbortController();
    inFlight.current = controller;
    dirtySince.current = null;
    setStatus('saving');
    try {
      const pending =
        retry.current ??
        (await captureSave(
          saveCommand(base, { title, text, blocks, protected_phrases: protectedPhrases }),
          native
        ));
      if (!hasWriteAuthority(controller, isCurrent)) return;
      retry.current = pending;
      const payload = savePayload(pending);
      const result = await write(`${WRITING_API}/${id}${payload.suffix}`, payload.body, {
        signal: controller.signal,
      });
      if (!hasWriteAuthority(controller, isCurrent)) return;
      if (!result) {
        setStatus('error');
        return;
      }
      retry.current = null;
      if (pending.native) {
        pending.native.acknowledge();
        setBlocks(savedBlocks(result));
        setText(result.text);
      }
      setBase(result);
      setStatus('saved');
      return result;
    } catch (error) {
      failSave(error, controller);
    } finally {
      if (inFlight.current === controller) inFlight.current = null;
    }
  }, [
    base,
    blocks,
    canEdit,
    dirty,
    id,
    isCurrent,
    protectedPhrases,
    text,
    title,
    validTitle,
    write,
    native,
    failSave,
  ]);

  const resetNative = native?.reset;
  const adopt = useCallback(
    (snapshot: WritingSnapshot) => {
      inFlight.current?.abort();
      inFlight.current = null;
      retry.current = null;
      dirtySince.current = null;
      setBase(snapshot);
      setText(snapshot.text);
      setBlocks(savedBlocks(snapshot));
      setPhrases(savedPhrases(snapshot));
      setTitle(snapshot.document.title);
      setStatus('saved');
      resetNative?.();
    },
    [resetNative]
  );

  useEffect(() => {
    if (!dirty) dirtySince.current = null;
    if (!canEdit || !dirty || !validTitle || status !== 'saved') return;
    dirtySince.current ??= Date.now();
    const remaining = SAVE_MAX_WAIT_MS - (Date.now() - dirtySince.current);
    const timer = window.setTimeout(
      () => void save(),
      Math.max(0, Math.min(SAVE_DELAY_MS, remaining))
    );
    return () => window.clearTimeout(timer);
  }, [canEdit, dirty, save, status, validTitle]);

  useEffect(() => {
    if (!dirty && status !== 'saving') return;
    const hold = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', hold);
    return () => window.removeEventListener('beforeunload', hold);
  }, [dirty, status]);

  useEffect(() => () => inFlight.current?.abort(), []);
  return {
    base,
    text,
    setText,
    blocks,
    setBlocks,
    phrases,
    setPhrases,
    title,
    setTitle,
    dirty,
    status,
    save,
    adopt,
  };
}

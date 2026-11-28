'use client';

import { useEffect, useRef, useState } from 'react';
import { useApiMutation } from './useApiMutation';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import type { WritingDraft } from './useWritingDraft';
import { WRITING_API, WRITING_PRIVATE } from './useWriting';
import { generateUUID } from '@/lib/utils';
import type { WritingSelection, WritingSnapshot } from '@/types/writing';
import { getApiErrorStatus } from '@/lib/api-error';

interface InsertionCommand {
  command_id: string;
  expected_revision: number;
  block_id: number;
  offset: number;
  kind: 'image' | 'table';
  rows: number;
  columns: number;
}
interface PendingInsertion {
  command: InsertionCommand;
  file?: File;
}

function insertionFocus(command: InsertionCommand, snapshot: WritingSnapshot) {
  return snapshot.word_insertion_focus ?? command.block_id + (command.kind === 'image' ? 2 : 1);
}

function mayRetryInsertion(error: unknown) {
  const status = getApiErrorStatus(error);
  return !status || status >= 500 || status === 429;
}

function activeRequest(controller: AbortController, isCurrent: () => boolean) {
  return !controller.signal.aborted && isCurrent();
}

function insertionAnchor(draft: WritingDraft, range: WritingSelection | null) {
  if (!range || range.blockId === undefined) return null;
  if (!draft.blocks.find(block => block.id === range.blockId)?.editable) return null;
  return { block_id: range.blockId, offset: range.start };
}

function uploadBody({ command, file }: PendingInsertion) {
  const body = new FormData();
  for (const key of ['command_id', 'expected_revision', 'block_id', 'offset'] as const)
    body.set(key, String(command[key]));
  if (file) body.set('file', file);
  return body;
}

export function useWritingInsertion({
  owner,
  draft,
  selection,
  canEdit,
  onApply,
  onBusy,
}: {
  owner: string;
  draft: WritingDraft;
  selection: WritingSelection | null;
  canEdit: boolean;
  onApply: (snapshot: WritingSnapshot) => void;
  onBusy: (value: boolean) => void;
}) {
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const request = useApiMutation<InsertionCommand | FormData, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingInsertion',
    config: WRITING_PRIVATE,
    retainResponse: false,
  });
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retryable, setRetryable] = useState(false);
  const starting = useRef(false);
  const pending = useRef<PendingInsertion | null>(null);
  const controller = useRef<AbortController | null>(null);
  const focus = useRef<number | null>(null);
  const send = async (operation: PendingInsertion) => {
    if (!canEdit || controller.current || !isCurrent()) return;
    const active = new AbortController();
    controller.current = active;
    pending.current = operation;
    setBusy(true);
    onBusy(true);
    // A failure stays said until this answer lands: the Retry pressed stays, busy.
    try {
      const result = await request.mutate(
        `${WRITING_API}/${draft.base.document.id}/${operation.command.kind}`,
        operation.file ? uploadBody(operation) : operation.command,
        { signal: active.signal }
      );
      if (!activeRequest(active, isCurrent)) return;
      if (!result) throw new Error('Missing native insertion acknowledgement');
      pending.current = null;
      setFailed(false);
      focus.current = insertionFocus(operation.command, result);
      onApply(result);
    } catch (error) {
      if (activeRequest(active, isCurrent)) {
        setFailed(true);
        const retryable = mayRetryInsertion(error);
        setRetryable(retryable);
        if (!retryable) pending.current = null;
      }
    } finally {
      if (controller.current === active) {
        controller.current = null;
        if (isCurrent()) {
          setBusy(false);
          onBusy(false);
        }
      }
    }
  };
  const begin = async (
    kind: InsertionCommand['kind'],
    range: WritingSelection | null,
    rows = 2,
    columns = 2,
    file?: File
  ) => {
    if (!canEdit || controller.current || starting.current || draft.status !== 'saved') return;
    const anchor = insertionAnchor(draft, range);
    if (!anchor) return;
    starting.current = true;
    // Flush first; the disabled editor cannot change while the exact cursor's source is saved.
    setBusy(true);
    onBusy(true);
    const saved = draft.dirty ? await draft.save() : draft.base;
    if (!saved || !isCurrent()) {
      starting.current = false;
      if (isCurrent()) {
        setBusy(false);
        onBusy(false);
      }
      return;
    }
    await send({
      command: {
        command_id: generateUUID(),
        expected_revision: saved.document.revision,
        ...anchor,
        kind,
        rows,
        columns,
      },
      file,
    });
    starting.current = false;
  };
  useEffect(() => () => controller.current?.abort(), []);
  return {
    disabled:
      !canEdit ||
      busy ||
      draft.status !== 'saved' ||
      !selection ||
      !draft.blocks.find(block => block.id === selection.blockId)?.editable,
    busy,
    failed,
    retryable,
    image: (file: File, range: WritingSelection) => {
      void begin('image', range, 2, 2, file);
    },
    table: (rows: number, columns: number) => {
      void begin('table', selection, rows, columns);
    },
    retry: () => {
      if (pending.current) void send(pending.current);
    },
    takeFocus: () => {
      const id = focus.current;
      focus.current = null;
      return id;
    },
  };
}

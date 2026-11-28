'use client';

import { useRef, useState } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import { writingSourceRefusal, type WritingSourceRefusal } from '@/lib/writing/source-refusal';
import type { WritingDocument, WritingSnapshot } from '@/types/writing';

export type WritingLifecycleAction = 'duplicate' | 'archive' | 'delete';

interface Archive {
  command_id: string;
  expected_revision: number;
  archived: boolean;
}

interface Duplicate {
  command_id: string;
  expected_revision: number;
  title: string;
}

interface LifecycleReport {
  completed: { id: string; copyId?: string }[];
  failed: string[];
  /** The first cause a failure named (a ceiling, too many requests), or `null` when none did. */
  refusal: WritingSourceRefusal | null;
}

/** Use the same revision-fenced command for one document or a selection on one page. */
export function useWritingLifecycle(
  lng: Language,
  owner: string,
  onBusy?: (busy: boolean) => void
) {
  const { t } = useTranslation(lng);
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const attempts = useRef(new Map<string, { fingerprint: string; id: string }>());
  const locked = useRef(false);
  const [busy, setBusy] = useState(false);
  const archive = useApiMutation<Archive, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingArchive',
    config: WRITING_PRIVATE,
    retainResponse: false,
  }).mutate;
  const erase = useApiMutation<never, void>({
    method: 'DELETE',
    componentName: 'WritingDelete',
    config: WRITING_PRIVATE,
    retainResponse: false,
  }).mutate;
  const duplicate = useApiMutation<Duplicate, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingDuplicate',
    config: WRITING_PRIVATE,
    retainResponse: false,
  }).mutate;

  async function apply(action: WritingLifecycleAction, doc: WritingDocument) {
    const endpoint = `${WRITING_API}/${doc.id}`;
    if (action === 'delete') {
      await erase(`${endpoint}?expected_revision=${doc.revision}`);
      return { id: doc.id };
    }
    const key = `${action}:${doc.id}`;
    const copyTitle = Array.from(t('writing.copyTitle', { title: doc.title }))
      .slice(0, 150)
      .join('');
    const fingerprint = JSON.stringify([
      doc.revision,
      action === 'duplicate' ? copyTitle : !doc.archived,
    ]);
    const previous = attempts.current.get(key);
    const command_id = previous?.fingerprint === fingerprint ? previous.id : generateUUID();
    attempts.current.set(key, { fingerprint, id: command_id });
    const base = { command_id, expected_revision: doc.revision };
    const result =
      action === 'archive'
        ? await archive(`${endpoint}/archive`, { ...base, archived: !doc.archived })
        : await duplicate(`${endpoint}/duplicate`, { ...base, title: copyTitle });
    if (!result?.document.id) throw new Error('Writing command returned no document');
    attempts.current.delete(key);
    return { id: doc.id, copyId: action === 'duplicate' ? result.document.id : undefined };
  }

  async function run(
    action: WritingLifecycleAction,
    documents: readonly WritingDocument[]
  ): Promise<LifecycleReport | undefined> {
    if (locked.current || !documents.length || !isCurrent()) return;
    locked.current = true;
    setBusy(true);
    onBusy?.(true);
    const report: LifecycleReport = { completed: [], failed: [], refusal: null };
    try {
      // The account's API writes already share a writer fence. Report each
      // result before moving on, including conflicts and uncertain responses.
      for (const doc of documents) {
        if (!isCurrent()) return;
        try {
          report.completed.push(await apply(action, doc));
        } catch (error) {
          report.failed.push(doc.id);
          report.refusal ??= writingSourceRefusal(error);
        }
      }
      return isCurrent() ? report : undefined;
    } finally {
      locked.current = false;
      if (isCurrent()) {
        setBusy(false);
        onBusy?.(false);
      }
    }
  }

  return { busy, run };
}

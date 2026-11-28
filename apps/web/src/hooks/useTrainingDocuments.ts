'use client';

import { useEffect, useRef, useState } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import type { TrainingDocument, TrainingWorkspace } from '@/types/training';

/** File previews stay in the editor until its explicit preparation save. */
export function useTrainingDocuments(
  initial: TrainingDocument[],
  bounds: TrainingWorkspace['bounds']
) {
  const [documents, setDocuments] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = useRef<AbortController | null>(null);
  const mutation = useApiMutation<FormData, TrainingDocument>({
    method: 'POST',
    componentName: 'TheatreDocuments',
    retainResponse: false,
  });
  useEffect(
    () => () => {
      active.current?.abort();
    },
    []
  );

  const add = async (files: File[]) => {
    if (active.current || !files.length) return;
    setError(null);
    if (documents.length + files.length > bounds.documents_count) {
      setError('too_many');
      return;
    }
    if (files.some(file => file.size > bounds.document_bytes)) {
      setError('too_large');
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    let characters = documents.reduce((sum, document) => sum + document.text.length, 0);
    try {
      for (const file of files) {
        const form = new FormData();
        form.append('file', file);
        const document = await mutation.mutate('/training/theatre/documents/preview', form, {
          signal: controller.signal,
        });
        if (controller.signal.aborted || !document) return;
        characters += document.text.length;
        if (characters > bounds.documents_chars) {
          setError('total_too_long');
          return;
        }
        setDocuments(current => [...current, document]);
      }
    } catch {
      if (!controller.signal.aborted) setError('unreadable');
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };
  return {
    documents,
    busy,
    error,
    add,
    remove: (index: number) => {
      if (!active.current)
        setDocuments(current => current.filter((_, position) => position !== index));
    },
  };
}

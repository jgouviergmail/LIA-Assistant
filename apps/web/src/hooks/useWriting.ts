'use client';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { apiEndpointUrl } from '@/lib/api-client';
import type { WritingCreate, WritingPage, WritingSave, WritingSnapshot } from '@/types/writing';

export const WRITING_API = '/writing';
export const WRITING_PRIVATE = { cache: 'no-store' } as const;

export function writingFileUrl(
  id: string,
  revision: number,
  original = false,
  tracked = false
): string {
  return apiEndpointUrl(
    `${WRITING_API}/${id}/file?revision=${revision}&original=${original}&tracked=${tracked}`
  );
}

export function useWritingLibrary(archived: boolean, offset: number) {
  const page = useApiQuery<WritingPage>(WRITING_API, {
    componentName: 'WritingLibrary',
    params: { archived, offset },
    config: WRITING_PRIVATE,
  });
  const create = useApiMutation<WritingCreate, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingCreate',
    retainResponse: false,
    config: WRITING_PRIVATE,
  });
  const upload = useApiMutation<FormData, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingImport',
    retainResponse: false,
    config: WRITING_PRIVATE,
  });
  // A copy of what the person holds (a space's document, a drive's file): its fields and command.
  const copy = useApiMutation<Readonly<Record<string, string>>, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingCopy',
    retainResponse: false,
    config: WRITING_PRIVATE,
  });
  return { page, create: create.mutate, upload: upload.mutate, copy: copy.mutate };
}

export function useWritingDocument(id: string, autoFetch = true, native = false) {
  return useApiQuery<WritingSnapshot>(`${WRITING_API}/${id}`, {
    componentName: 'WritingDocument',
    config: WRITING_PRIVATE,
    autoFetch,
    params: native ? { representation: 'native' } : undefined,
  });
}

export function useWritingSave() {
  return useApiMutation<WritingSave | FormData, WritingSnapshot>({
    method: 'PUT',
    componentName: 'WritingSave',
    config: WRITING_PRIVATE,
    retainResponse: false,
  }).mutate;
}

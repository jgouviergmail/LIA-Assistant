'use client';

/**
 * A copy of something the person holds, opened in Rédaction as their own draft: a file LIA
 * generated, a document of a knowledge space, a file of the drive (owner request 2026-12-03).
 *
 * The caller names its source's door (`path`, spelt where that source's switch is read) and the
 * fields that name the file; the hook keeps ONE command per file while its answer is unknown — a
 * retry after a lost answer replays it, and the server opens the same draft —, refuses a second
 * press while one is under way, says a refusal in the person's words (`writingSourceRefusal`),
 * and opens the draft. Which names Rédaction opens is `writingOpens`, the one reading of its
 * formats. Only the file being opened says it is busy (`pending`): a list of rows shares one hook.
 */
import { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useAuth } from '@/hooks/useAuth';
import { WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import { writingOpens } from '@/lib/writing/availability';
import { writingSourceRefusal } from '@/lib/writing/source-refusal';
import type { WritingSnapshot } from '@/types/writing';

/** The fields that name the file at its source's door (`attachment_id`, `file_id`…). */
export type WritingSourceFields = Readonly<Record<string, string>>;

type WritingImport = WritingSourceFields & { command_id: string };

export interface OpenInWriting {
  /** Whether Rédaction opens a file of this name on this instance. */
  canOpen: (filename: string) => boolean;
  /** Opens a copy of the file the fields name; resolves once it opened or was refused. */
  open: (fields: WritingSourceFields) => Promise<void>;
  /** The file being opened, by its fields' identity (`sourceKey`); null when none. */
  pending: string | null;
}

/** One file's identity at its door: the same fields, the same file. */
export function sourceKey(fields: WritingSourceFields): string {
  return JSON.stringify(Object.entries(fields).sort(([a], [b]) => a.localeCompare(b)));
}

/**
 * @param lng - The reader's language.
 * @param path - The door of the source (`${WRITING_API}/from-…`).
 * @returns Whether a name opens, and the act that opens one.
 */
export function useOpenInWriting(lng: Language, path: string): OpenInWriting {
  const { config } = useAppConfig();
  const { user } = useAuth();
  const { t } = useTranslation(lng);
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const router = useRouter();
  const { mutate } = useApiMutation<WritingImport, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingCopyImport',
    retainResponse: false,
    config: WRITING_PRIVATE,
  });
  const reserved = useRef<{ owner: string; key: string; request: WritingImport } | null>(null);
  const busy = useRef(false);
  const [pending, setPending] = useState<string | null>(null);

  async function open(fields: WritingSourceFields) {
    if (!user || !isCurrent() || busy.current) return;
    const key = sourceKey(fields);
    const existing = reserved.current;
    const request =
      existing?.owner === user.id && existing.key === key
        ? existing.request
        : { ...fields, command_id: generateUUID() };
    reserved.current = { owner: user.id, key, request };
    busy.current = true;
    setPending(key);
    try {
      const draft = await mutate(path, request);
      if (draft && isCurrent()) {
        reserved.current = null;
        router.push(`/${lng}/dashboard/writing/${draft.document.id}`);
      }
    } catch (error) {
      // A full library or a file too large is said as such, a lost answer as a failed import.
      if (isCurrent())
        toast.error(t(writingSourceRefusal(error)?.key ?? 'writing.sourceRefusal.importFailed'));
    } finally {
      busy.current = false;
      setPending(null);
    }
  }

  return { canOpen: filename => writingOpens(filename, config), open, pending };
}

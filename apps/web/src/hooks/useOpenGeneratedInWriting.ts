'use client';

import { useRef } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useAuth } from '@/hooks/useAuth';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import { writingAvailable } from '@/lib/writing/availability';
import { writingSourceRefusal } from '@/lib/writing/source-refusal';
import type { WritingSnapshot } from '@/types/writing';

interface GeneratedImport {
  command_id: string;
  attachment_id: string;
}

export function useOpenGeneratedInWriting(lng: Language) {
  const { config } = useAppConfig();
  const { user } = useAuth();
  const { t } = useTranslation(lng);
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const router = useRouter();
  const { mutate, loading } = useApiMutation<GeneratedImport, WritingSnapshot>({
    method: 'POST',
    componentName: 'GeneratedWritingImport',
    retainResponse: false,
    config: WRITING_PRIVATE,
  });
  const reserved = useRef<{ owner: string; request: GeneratedImport } | null>(null);
  const busy = useRef(false);

  function canOpen(filename: string): boolean {
    if (!writingAvailable(config)) return false;
    return (
      /\.(txt|md|markdown)$/i.test(filename) ||
      (config?.features.writing_docx_enabled === true && /\.docx$/i.test(filename))
    );
  }

  async function open(attachment: string) {
    if (!user || !isCurrent() || busy.current) return;
    const existing = reserved.current;
    const request =
      existing?.owner === user.id && existing.request.attachment_id === attachment
        ? existing.request
        : { command_id: generateUUID(), attachment_id: attachment };
    reserved.current = { owner: user.id, request };
    busy.current = true;
    try {
      const draft = await mutate(`${WRITING_API}/from-generated`, request);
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
    }
  }

  return { canOpen, open, loading };
}

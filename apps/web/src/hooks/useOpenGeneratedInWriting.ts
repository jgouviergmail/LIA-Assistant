'use client';

/**
 * A file LIA generated, opened in Rédaction as the person's own draft (ADR-398): the gallery's
 * door to `useOpenInWriting`, its source's route spelt here.
 */
import { useOpenInWriting } from '@/hooks/useOpenInWriting';
import { WRITING_API } from '@/hooks/useWriting';
import type { Language } from '@/i18n/settings';

export function useOpenGeneratedInWriting(lng: Language) {
  const writing = useOpenInWriting(lng, `${WRITING_API}/from-generated`);
  return {
    canOpen: writing.canOpen,
    open: (attachment: string) => writing.open({ attachment_id: attachment }),
    loading: writing.pending !== null,
  };
}

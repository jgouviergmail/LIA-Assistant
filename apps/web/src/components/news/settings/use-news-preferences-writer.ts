'use client';

/**
 * The ONE writer of a person's News choices: every change is saved at once, with the field
 * it changes (owner rule: nothing in the settings waits for a « Save » button).
 *
 * A change shows at once: the screen reads the server's choices with the changes not yet
 * saved laid over them. Saves leave ONE at a time, each under the version the server last
 * gave (a compare-and-set): changes made while one is on its way leave together after it,
 * merged, so the server ends on the person's last word. A refused save is not dropped when a
 * later change follows — its fields ride with it, under the version read again; when none
 * follows, the server's choices come back on screen and the refusal is said.
 */

import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { useLatest } from '@/hooks/useAssistCall';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import type { NewsPreferences, NewsPreferencesPatch } from '@/types/news';

interface PreferencesRead {
  data: NewsPreferences | undefined;
  acceptData: (value: NewsPreferences) => boolean;
  refetchVerified: () => Promise<boolean>;
}

export function useNewsPreferencesWriter(preferences: PreferencesRead, failedKey: string) {
  const { t } = useTranslation();
  const { run } = useNewsMutation<
    { expected_version: number; patch: NewsPreferencesPatch },
    NewsPreferences
  >('PATCH');
  // What is shown over the server's choices until every save has answered.
  const [pending, setPending] = useState<NewsPreferencesPatch | null>(null);
  const sending = useRef(false);
  // The fields not sent yet, merged.
  const queued = useRef<NewsPreferencesPatch | null>(null);
  // The server's choices as the last render knew them: a save reads their version when it leaves.
  const latest = useLatest(preferences);
  // What the last save answered, and the choices shown when it did: until a render brings the
  // server's new choices, a save leaving reads its version here rather than from that render.
  const answered = useRef<{ over: NewsPreferences | undefined; version: number } | null>(null);

  // Read through a function: a change queued during a save's `await` must be seen.
  const takeQueued = (): NewsPreferencesPatch | null => {
    const change = queued.current;
    queued.current = null;
    return change;
  };

  const flush = async () => {
    sending.current = true;
    const shown = latest.current.data;
    let version =
      answered.current !== null && answered.current.over === shown
        ? answered.current.version
        : (shown?.version ?? 0);
    for (let next = takeQueued(); next !== null; next = takeQueued()) {
      const saved = await run('/news/preferences', { expected_version: version, patch: next });
      if (saved?.value) {
        version = saved.value.version;
        answered.current = { over: latest.current.data, version };
        latest.current.acceptData(saved.value);
        continue;
      }
      // Refused (another tab wrote first, or a value out of bounds): read the truth again.
      await latest.current.refetchVerified();
      const later = takeQueued();
      if (later === null) {
        toast.error(t(failedKey));
      } else {
        // A later change follows: the refused fields ride with it, the later ones winning.
        queued.current = { ...next, ...later };
      }
      break;
    }
    sending.current = false;
    if (queued.current === null) {
      setPending(null);
      return;
    }
    // What rides again leaves on the next task, once the version read again is rendered.
    setTimeout(() => {
      if (!sending.current && queued.current !== null) void flush();
    }, 0);
  };

  const change = (patch: NewsPreferencesPatch) => {
    queued.current = { ...(queued.current ?? {}), ...patch };
    setPending(current => ({ ...(current ?? {}), ...patch }));
    if (!sending.current) void flush();
  };

  const saved = preferences.data;
  return {
    /** The choices as the person sees them: the server's, with their changes over them. */
    shown: saved && pending ? { ...saved, ...pending } : saved,
    /** Whether a change is still on its way. */
    saving: pending !== null,
    /** Whether THIS choice is on its way: only the control that changed says it is busy. */
    isSaving: (field: keyof NewsPreferencesPatch) => pending !== null && field in pending,
    change,
  };
}

export type NewsPreferencesWriter = ReturnType<typeof useNewsPreferencesWriter>;

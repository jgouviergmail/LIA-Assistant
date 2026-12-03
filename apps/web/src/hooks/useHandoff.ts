'use client';
/** One observable, account-owned handover into an existing native form. */
import {
  useCallback,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useSyncExternalStore,
} from 'react';
import { useRouter } from 'next/navigation';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import type { Language } from '@/i18n/settings';
import apiClient from '@/lib/api-client';
import { settingsSectionHref } from '@/lib/settings-sections';
import { remindersHref, type SectionConfig } from '@/lib/workbench/section-paths';
import { toolPath } from '@/lib/workbench/tools';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import {
  handoffStore,
  handOff,
  takeHandoff,
  setHandoffOwner,
  HANDOFF_TOOLS,
  type ApplicationHandoff,
  type ApplicationHandoffKind,
} from '@/lib/workbench/handoff';
import type { AppConfig } from './useAppConfig';
import { useAuth } from './useAuth';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';

/** Mounted once under authentication, independent of the current route. */
export function useHandoffOwner(owner: string | null): void {
  useLayoutEffect(() => {
    setHandoffOwner(owner);
    return () => setHandoffOwner(null);
  }, [owner]);
}

/**
 * Where a handover is received: the form that holds what it proposes. A reminder's is its
 * page of the Tools where the instance offers them, its section of the settings otherwise.
 */
export function handoffHref(
  handoff: ApplicationHandoff,
  lng: Language,
  config: SectionConfig
): string {
  if (handoff.kind === 'memory') return settingsSectionHref(lng, 'memories');
  if (handoff.kind === 'reminder') return remindersHref(lng, config);
  if (handoff.kind === 'ticket') return buildLocalizedPath('/dashboard/workboard', lng);
  return buildLocalizedPath(toolPath(HANDOFF_TOOLS[handoff.kind]), lng);
}

/**
 * What the instance offers, read when a handover needs it and never before: this hook is
 * mounted on every page, the public ones included, and none of them pays a request for a
 * handover nobody made. An unreadable configuration answers nothing, and the handover then
 * goes where every instance receives it.
 */
async function readConfig(): Promise<SectionConfig> {
  try {
    return await apiClient.get<AppConfig>('/config');
  } catch {
    return null;
  }
}

/** Writers carry the same account-lifetime fence as native application mutations. */
export function useHandoffNavigation(lng: Language, navigate?: (href: string) => void) {
  const { user } = useAuth();
  const owner = user?.id;
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const router = useRouter();
  const push = navigate ?? router.push;
  return useCallback(
    (handoff: ApplicationHandoff) => {
      if (!owner || !isCurrent() || !handOff(owner, handoff)) return;
      if (handoff.kind !== 'reminder') {
        push(handoffHref(handoff, lng, null));
        return;
      }
      // Where the reminders are held depends on what the instance offers.
      void readConfig().then(config => {
        if (isCurrent()) push(handoffHref(handoff, lng, config));
      });
    },
    [owner, isCurrent, push, lng]
  );
}

/** A busy form retains the pending proposal until it closes; it is never overwritten. */
export function useHandoff<K extends ApplicationHandoffKind>(
  kind: K,
  ready: boolean,
  receive: (handoff: Extract<ApplicationHandoff, { kind: K }>) => void,
  busy = false
): void {
  const { user } = useAuth();
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const pending = useSyncExternalStore(
    handoffStore.subscribe,
    handoffStore.getSnapshot,
    handoffStore.getServerSnapshot
  );
  const received = useEffectEvent(receive);
  const { t } = useTranslation();
  const notified = useRef<string | null>(null);
  useEffect(() => {
    if (
      !ready ||
      !user?.id ||
      !isCurrent() ||
      pending?.owner !== user.id ||
      pending.payload.kind !== kind
    )
      return;
    if (busy) {
      if (notified.current !== pending.id) {
        notified.current = pending.id;
        toast.info(t('selectionAssist.form_busy'));
      }
      return;
    }
    const handoff = takeHandoff(kind, user.id, pending.id);
    if (handoff) received(handoff);
  }, [kind, ready, busy, user?.id, isCurrent, pending, t]);
}

'use client';

/**
 * StarterChecklistCard — "getting started" progression card on the dashboard
 * (UXR Lot 6, A10). Exposes the instance's dormant capabilities: each item's
 * state is DETECTED live through the existing hooks (never stored); only the
 * dismissal/celebration is server-persisted (`users.onboarding_checklist`).
 *
 * Rules (program doc): items gated on instance flags (ADR-061 gate-keeper —
 * a disabled subsystem is never offered); once `dismissed_at` OR
 * `celebrated_at` is set the card NEVER renders again; a user already at
 * 100% on first sight gets `celebrated_at` stamped silently (no retroactive
 * fanfare); a live transition to 100% shows a single discreet line, then
 * persists. A failed probe counts as not-done — never a crash.
 */

import { useEffect, useRef, useState } from 'react';
import { DashboardLink as Link } from './DashboardNavigation';
import { CheckCircle2, Circle, ListChecks, PartyPopper, X } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { prefersReducedMotion } from '@/lib/utils/motion';
import { useAppConfig, type AppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';
import { useAuth } from '@/hooks/useAuth';
import { useChannelBindings } from '@/hooks/useChannelBindings';
import { useHeartbeatSettings } from '@/hooks/useHeartbeatSettings';
import { usePersonality } from '@/hooks/usePersonality';
import { useScheduledActions } from '@/hooks/useScheduledActions';
import { useSpaces } from '@/hooks/useSpaces';
import type { HomeLocation } from '@/hooks/useHomeLocationSettings';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { settingsSectionHref, type SettingsSectionToken } from '@/lib/settings-sections';
import type { TextTranslator } from '@/i18n/types';

export type ChecklistItemId =
  | 'home'
  | 'connector'
  | 'personality'
  | 'voice'
  | 'telegram'
  | 'heartbeat'
  | 'space'
  | 'automation';

export interface ChecklistFlags {
  homeAddress: boolean;
  channels: boolean;
  heartbeat: boolean;
  ragSpaces: boolean;
}

/**
 * The gates, read from the flags `/config` publishes: unknown is closed — an
 * optional item is offered once the instance said it can be done.
 */
export function checklistFlags(
  config: {
    features?: Partial<AppConfig['features']>;
    capabilities?: AppConfig['capabilities'];
  } | null
): ChecklistFlags {
  const features = config?.features;
  return {
    homeAddress: !!features?.home_address_enabled,
    // A first step must lead somewhere: neither is offered once the operator
    // switched its capability off.
    channels: capabilityAvailable(config, 'channels'),
    heartbeat: capabilityAvailable(config, 'heartbeat'),
    // Where the instance offers the spaces NOW: their routes refuse once the
    // operator switched them off, and a first step must not open on a refusal.
    ragSpaces: ragSpacesAvailable(config),
  };
}

/**
 * Items offered on THIS instance (gate-keeper: disabled subsystems absent).
 *
 * The home address leads: a new account's dashboard shows the weather card
 * alone (owner decision 2026-10-22), and the weather needs nothing but it —
 * where the deployment can save one at all (Google Places, ADR-307).
 */
export function visibleChecklistItems(flags: ChecklistFlags): ChecklistItemId[] {
  const items: ChecklistItemId[] = flags.homeAddress ? ['home'] : [];
  items.push('connector', 'personality', 'voice');
  if (flags.channels) items.push('telegram');
  if (flags.heartbeat) items.push('heartbeat');
  if (flags.ragSpaces) items.push('space');
  items.push('automation');
  return items;
}

export interface ChecklistState {
  dismissed_at?: string;
  celebrated_at?: string;
}

/** Once dismissed or celebrated, the card never renders again. */
export function shouldRenderChecklist(state: ChecklistState | null | undefined): boolean {
  return !state?.dismissed_at && !state?.celebrated_at;
}

/**
 * Horizontal spread of the celebration sparkle (UX P18) — six particles
 * fanning out around the party-popper icon, reusing the avatar's
 * `animate-particle-up` keyframe (invisible at rest, already covered by the
 * reduced-motion kill-switch in globals.css).
 */
const CELEBRATION_PARTICLE_OFFSETS_PX = [-21, -14, -7, 7, 14, 21] as const;

/**
 * The one-shot celebration line (UX P18), extracted from ChecklistBody (CC
 * discipline). Fires exactly once per lifetime by construction — `celebrating`
 * renders once, then `celebrated_at` keeps the card away forever. The motion
 * preference is captured once at mount: a one-shot cosmetic must never
 * re-render on a media-query flip.
 */
function CelebrationLine({ t }: { t: (key: string) => string }) {
  const [reducedMotion] = useState(prefersReducedMotion);
  return (
    <p className="mt-2 flex items-center gap-2 text-sm text-muted-foreground">
      <span className="relative inline-flex" aria-hidden="true">
        <PartyPopper className="h-4 w-4 text-primary" />
        {!reducedMotion && (
          <span className="pointer-events-none absolute inset-0 flex items-center justify-center">
            {CELEBRATION_PARTICLE_OFFSETS_PX.map((offset, i) => (
              <span
                key={offset}
                className="animate-particle-up absolute text-px-10 leading-none"
                style={{
                  ['--particle-x' as string]: `${offset}px`,
                  animationDelay: `${i * 90}ms`,
                  animationDuration: '0.8s',
                }}
              >
                ✨
              </span>
            ))}
          </span>
        )}
      </span>
      {t('dashboard.checklist.celebration')}
    </p>
  );
}

/** Where an item is done: its settings section, or the page that holds it. */
type ChecklistTarget = { section: SettingsSectionToken } | { page: string };

/**
 * Where each item sends the user.
 *
 * W2: every item now targets its OWN section. Six of the seven used to point at
 * the bare settings page — "choose a personality" landed the user at the top of
 * ~30 collapsed accordions, with nothing indicating where to look. The tokens
 * are keys of SETTINGS_SECTIONS, whose targets are checked against the
 * components that declare them. The knowledge spaces left the settings (owner
 * request 2026-12-18): their item goes to their page, the same screen.
 */
const ITEM_TARGETS: Record<ChecklistItemId, ChecklistTarget> = {
  home: { section: 'location' },
  connector: { section: 'connectors' },
  personality: { section: 'personality' },
  voice: { section: 'voice-mode' },
  telegram: { section: 'channels' },
  heartbeat: { section: 'heartbeat' },
  space: { page: '/dashboard/spaces' },
  automation: { section: 'scheduled-actions' },
};

/** An item's link, prefixed by the reader's language as a section's is. */
function targetHref(lng: string, target: ChecklistTarget): string {
  return 'section' in target ? settingsSectionHref(lng, target.section) : `/${lng}${target.page}`;
}

/** Live detection of each item — tolerant: a failed probe = not done. */
function useChecklistDetection(): Record<ChecklistItemId, boolean> {
  const { user } = useAuth();
  // `null` until an address is saved — the endpoint answers null, never a 404.
  const { data: home } = useApiQuery<HomeLocation | null>('/users/me/home-location', {
    componentName: 'StarterChecklistCard',
  });
  const { data: connectorsData } = useApiQuery<{ connectors?: unknown[] }>('/connectors', {
    componentName: 'StarterChecklistCard',
  });
  const { currentPersonalityId } = usePersonality();
  const { bindings } = useChannelBindings();
  const { settings: heartbeatSettings } = useHeartbeatSettings();
  const { spaces } = useSpaces();
  const { actions } = useScheduledActions();

  return {
    home: !!home,
    connector: (connectorsData?.connectors?.length ?? 0) > 0,
    personality: !!currentPersonalityId,
    voice: !!user?.voice_enabled || !!user?.voice_mode_enabled,
    telegram: (bindings?.length ?? 0) > 0,
    heartbeat: !!heartbeatSettings?.heartbeat_enabled,
    space: (spaces?.length ?? 0) > 0,
    automation: (actions?.length ?? 0) > 0,
  };
}

export function StarterChecklistCard() {
  const { t, i18n } = useTranslation();
  const lng = (i18n.language || 'fr').split('-')[0];
  const { user } = useAuth();
  const { config } = useAppConfig();
  const state = (user?.onboarding_checklist ?? null) as ChecklistState | null;

  if (!shouldRenderChecklist(state)) return null;
  return <ChecklistBody lng={lng} t={t} config={config} />;
}

/** Inner body — mounted (and probing) only while the card is a candidate. */
function ChecklistBody({
  lng,
  t,
  config,
}: {
  lng: string;
  t: TextTranslator;
  config: ReturnType<typeof useAppConfig>['config'];
}) {
  const items = visibleChecklistItems(checklistFlags(config));
  const detection = useChecklistDetection();
  const doneCount = items.filter(id => detection[id]).length;
  const allDone = items.length > 0 && doneCount === items.length;

  const { mutate } = useApiMutation<{ dismissed?: boolean; celebrated?: boolean }, unknown>({
    method: 'PATCH',
    componentName: 'StarterChecklistCard',
  });
  const [gone, setGone] = useState(false);

  // Render-adjustment (official React pattern — never a setState in an
  // effect): remember that an INCOMPLETE list was seen; a later 100% is then
  // a live transition (discreet celebration line), otherwise the user was
  // already complete → silent persist, no retroactive fanfare. Probes still
  // loading count as "incomplete seen" — a fast pre-completed profile may
  // get the discreet line once; celebrated_at makes it at most once ever.
  const [sawIncomplete, setSawIncomplete] = useState(false);
  if (!allDone && !sawIncomplete) setSawIncomplete(true);
  const celebrating = allDone && sawIncomplete;
  const preCompleted = allDone && !sawIncomplete;

  // Persist-only effect (no setState): stamp celebrated_at exactly once.
  const persistedRef = useRef(false);
  useEffect(() => {
    if (!allDone || persistedRef.current) return;
    persistedRef.current = true;
    void mutate('/auth/me/onboarding-checklist', { celebrated: true }).catch(() => {
      // Best-effort: the card simply reappears next session.
    });
  }, [allDone, mutate]);

  const dismiss = () => {
    setGone(true);
    void mutate('/auth/me/onboarding-checklist', { dismissed: true }).catch(() => {
      // Best-effort: the card simply reappears next session.
    });
  };

  if (gone || preCompleted) return null;

  return (
    <section
      aria-labelledby="starter-checklist-heading"
      className="rounded-surface border border-border bg-card px-4 py-3 shadow-sm"
    >
      <div className="flex items-center gap-2">
        <ListChecks className="h-4 w-4 shrink-0 text-primary" aria-hidden />
        <h3 id="starter-checklist-heading" className="flex-1 text-sm font-semibold">
          {t('dashboard.checklist.title')}
        </h3>
        <span
          role="progressbar"
          aria-valuenow={doneCount}
          aria-valuemin={0}
          aria-valuemax={items.length}
          aria-label={t('dashboard.checklist.progress_aria')}
          className="text-xs font-medium text-muted-foreground tabular-nums"
        >
          {t('dashboard.checklist.progress', { done: doneCount, total: items.length })}
        </span>
        <button
          type="button"
          onClick={dismiss}
          aria-label={t('dashboard.checklist.dismiss')}
          className="p-1 rounded-lg hover:bg-muted"
        >
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      </div>
      {celebrating ? (
        <CelebrationLine t={t} />
      ) : (
        <ul className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1" role="list">
          {items.map(id => (
            <li key={id} className="flex items-center gap-2 text-sm">
              {detection[id] ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-primary" aria-hidden />
              ) : (
                <Circle className="h-4 w-4 shrink-0 text-muted-foreground/50" aria-hidden />
              )}
              {detection[id] ? (
                <span className="text-muted-foreground line-through decoration-muted-foreground/40">
                  {t(`dashboard.checklist.items.${id}`)}
                </span>
              ) : (
                <Link
                  href={targetHref(lng, ITEM_TARGETS[id])}
                  className="text-foreground/90 hover:text-primary hover:underline"
                >
                  {t(`dashboard.checklist.items.${id}`)}
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

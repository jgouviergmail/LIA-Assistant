'use client';

import { useRef, useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useFocus, type FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import { holdsOpenClock } from '@/lib/focus/clock';
import type { Language } from '@/i18n/settings';
import type { FocusInterval, FocusPreparationSeed } from '@/types/focus';
import { stillReadable } from '@/lib/retention';
import { Timer, History, Play, Plus } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { SectionHeader } from '@/components/ui/section-header';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { FocusIntervalPanel } from './FocusIntervalPanel';
import { FocusSharedPanel } from './FocusSharedPanel';
import { FocusPreparation } from './FocusPreparation';
import { FocusHistory } from './FocusHistory';

/** Both entrances use the application's native controls and the same account lifetime. */
export function FocusWorkspace({ lng }: { lng: Language }) {
  const { user } = useAuth();
  return user?.is_active ? (
    <OwnedFocus
      key={user.id}
      ownerId={user.id}
      timezone={user.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone}
      lng={lng}
    />
  ) : null;
}

function OwnedFocus({
  ownerId,
  timezone,
  lng,
}: {
  ownerId: string;
  timezone: string;
  lng: Language;
}) {
  const focus = useFocus(ownerId);
  const { t } = useTranslation(lng);
  const [tab, setTab] = useState('session');
  const [selected, setSelected] = useState<string | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [seed, setSeed] = useState<FocusPreparationSeed | null>(null);
  // Each preparation opened is a fresh form: a seed chosen while another draft
  // is open must not file the old words under the new seed's lineage.
  const [draft, setDraft] = useState(0);
  const [observedCurrent, setObservedCurrent] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const data = focus.data;
  const rows = data?.current
    ? [data.current, ...data.intervals.filter(row => row.id !== data.current?.id)]
    : data?.intervals;
  const visible =
    rows?.filter(row => row.content && stillReadable(row.expires_at, focus.now)) ?? [];
  const current = visible.find(row => ['prepared', 'active', 'paused'].includes(row.phase));
  if (current && current.id !== observedCurrent) {
    setObservedCurrent(current.id);
    setSelected(current.id);
    setPreparing(false);
  }
  const interval = current ?? visible.find(row => row.id === selected);
  const view = sessionView(current, !!interval, { preparing, seeded: seed !== null });
  const cancelPreparation = () => {
    setSelected(null);
    setPreparing(false);
    setSeed(null);
    // Back to a blank preparation, never to the words just cancelled.
    setDraft(count => count + 1);
    heading.current?.focus();
  };
  const newSession = () => {
    focus.setHistoryOffset(0);
    setSelected(null);
    setSeed(null);
    setDraft(count => count + 1);
    setPreparing(true);
    setTab('session');
    heading.current?.focus();
  };
  const resume = (next: FocusPreparationSeed, existingId?: string) => {
    if (!existingId) focus.setHistoryOffset(0);
    setSeed(next);
    setDraft(count => count + 1);
    setSelected(existingId ?? null);
    setPreparing(!existingId);
    setTab('session');
    heading.current?.focus();
  };
  return (
    <section className="min-w-0 space-y-6 pb-8" aria-label={t('focus.title')}>
      <SectionHeader
        level={1}
        icon={Timer}
        title={t('focus.title')}
        description={t('focus.intro')}
        headingRef={heading}
        actions={
          data?.can_create && (
            <Button disabled={view.createLocked} onClick={newSession}>
              <Plus className="size-4" aria-hidden="true" />
              {t('focus.new_session')}
            </Button>
          )
        }
      />
      <FocusFeedback focus={focus} lng={lng} />
      {data && (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList
            className="mb-4 grid h-auto w-full grid-cols-2 gap-2 bg-transparent p-0 sm:inline-flex sm:w-auto"
            aria-label={t('focus.navigation')}
          >
            <TabsTrigger
              value="session"
              className="min-h-11 border bg-card data-[state=active]:border-primary/40 data-[state=active]:bg-card"
            >
              <Play className="size-4" aria-hidden="true" />
              {t('focus.session')}
            </TabsTrigger>
            <TabsTrigger
              value="history"
              className="min-h-11 border bg-card data-[state=active]:border-primary/40 data-[state=active]:bg-card"
            >
              <History className="size-4" aria-hidden="true" />
              {t('focus.history_tab')}
            </TabsTrigger>
          </TabsList>
          <TabsContent
            value="session"
            forceMount
            className="space-y-5 data-[state=inactive]:hidden"
          >
            <FocusSession
              focus={focus}
              lng={lng}
              ownerId={ownerId}
              timezone={timezone}
              interval={interval}
              showPreparation={view.showPreparation}
              onCancel={cancelPreparation}
              cancellable={view.cancellable}
              onResume={resume}
              seed={seed}
              draft={draft}
              onPrepared={() => {
                setPreparing(false);
                heading.current?.focus();
              }}
            />
          </TabsContent>
          <TabsContent value="history">
            <FocusHistory focus={focus} lng={lng} timezone={timezone} onResume={resume} />
          </TabsContent>
        </Tabs>
      )}
    </section>
  );
}

/**
 * What « My session » opens on. With no session under way and none opened from
 * the history, a new preparation (owner rule 2026-11-18). A paused session shows
 * first, yet never blocks a new one: only an open clock does (owner rule
 * 2026-11-19). A blank preparation has nothing to cancel, unless a seed filled it
 * or a session waits behind it to come back to.
 */
export function sessionView(
  current: FocusInterval | undefined,
  opened: boolean,
  state: { preparing: boolean; seeded: boolean }
): { showPreparation: boolean; createLocked: boolean; cancellable: boolean } {
  const clockHeld = holdsOpenClock(current);
  const showPreparation = !clockHeld && (state.preparing || !opened);
  return {
    showPreparation,
    createLocked: clockHeld || showPreparation,
    cancellable: state.seeded || !!current,
  };
}

/** Query and write feedback is independent of the selected session view. */
function FocusFeedback({ focus, lng }: { focus: FocusController; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <>
      {focus.status === 'busy' && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('focus.saving')}
        </p>
      )}
      {focus.status === 'refused' && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t('focus.refused')}
        </InfoBox>
      )}
      {focus.status === 'uncertain' && (
        <InfoBox variant="warning" role="alert" className="space-y-3 bg-card text-sm">
          <p>{t('focus.uncertain')}</p>
          <Button onClick={() => void focus.retry()}>{t('focus.retry')}</Button>
        </InfoBox>
      )}
      {focus.readError && (
        <InfoBox variant="error" role="alert" className="space-y-3 bg-card text-sm">
          <p>{t('focus.read_error')}</p>
          {/* The failure stays said while its read is on its way: the Retry says so. */}
          <RetryButton
            busy={focus.loading || focus.refreshing}
            onRetry={() => void focus.refresh()}
          >
            {t('focus.refresh')}
          </RetryButton>
        </InfoBox>
      )}
      {!focus.data && focus.loading && (
        <>
          <LoadingAnnouncement />
          <Skeleton className="h-72 w-full" />
        </>
      )}
    </>
  );
}

function FocusSession({
  focus,
  lng,
  ownerId,
  timezone,
  interval,
  showPreparation,
  onCancel,
  cancellable,
  onResume,
  seed,
  draft,
  onPrepared,
}: {
  focus: FocusController;
  lng: Language;
  ownerId: string;
  timezone: string;
  interval: FocusInterval | undefined;
  showPreparation: boolean;
  onCancel: () => void;
  /** Whether the preparation shown can be cancelled (a seeded one). */
  cancellable: boolean;
  onResume: (seed: FocusPreparationSeed) => void;
  seed: FocusPreparationSeed | null;
  /** Identity of the preparation form: a new seed opens a new form. */
  draft: number;
  onPrepared: () => void;
}) {
  const { t } = useTranslation(lng);
  const data = focus.data!;
  const busy = focus.status === 'busy' || focus.status === 'uncertain';
  return (
    <>
      {!data.can_create && (
        <InfoBox role="status" className="bg-card text-sm text-muted-foreground">
          {t('focus.disabled')}
        </InfoBox>
      )}
      {showPreparation && data.can_create && (
        <FocusPreparation
          key={draft}
          focus={focus}
          lng={lng}
          busy={busy}
          onPrepared={onPrepared}
          onCancel={cancellable ? onCancel : undefined}
          seed={seed}
        />
      )}
      {!showPreparation && interval && (
        <FocusIntervalPanel
          key={interval.id}
          interval={interval}
          focus={focus}
          ownerId={ownerId}
          lng={lng}
          onCancel={onCancel}
          onResume={onResume}
        />
      )}
      {!interval && !data.can_create && (
        <p className="text-sm text-muted-foreground">{t('focus.empty')}</p>
      )}
      <FocusSharedPanel
        interval={showPreparation ? undefined : interval}
        focus={focus}
        ownerId={ownerId}
        timezone={timezone}
        lng={lng}
      />
    </>
  );
}

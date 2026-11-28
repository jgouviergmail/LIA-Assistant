'use client';

import { useRef, useState } from 'react';
import { Drama, History, Play, Plus } from '@/lib/icons';
import { useAuth } from '@/hooks/useAuth';
import { trainingReads, useTheatre, type TheatreController } from '@/hooks/useTheatre';
import { SectionHeader } from '@/components/ui/section-header';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Skeleton } from '@/components/ui/skeleton';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { preparationFromAttempt } from '@/lib/training-preparation';
import { stillReadable } from '@/lib/retention';
import type { TheatrePreparationSeed, TrainingAttempt, TrainingWorkspace } from '@/types/training';
import { TheatrePreparation } from './TheatrePreparation';
import { TheatreAttemptPanel } from './TheatreAttemptPanel';
import { TheatreHistory } from './TheatreHistory';
import { TheatreStatus } from './TheatreStatus';
import { TheatreSavedView } from './TheatreSavedView';

/** The private workspace has the same native UI in the dashboard and the World entrance. */
export function TheatreWorkspace({ lng }: { lng: Language }) {
  const { user } = useAuth();
  return user?.is_active ? (
    <OwnedTheatre
      key={user.id}
      ownerId={user.id}
      lng={lng}
      timezone={user.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone}
    />
  ) : null;
}

function OwnedTheatre({
  ownerId,
  lng,
  timezone,
}: {
  ownerId: string;
  lng: Language;
  timezone: string;
}) {
  const theatre = useTheatre(ownerId);
  const { t } = useTranslation(lng);
  const heading = useRef<HTMLHeadingElement>(null);
  const [tab, setTab] = useState('practice');
  const [editing, setEditing] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [seed, setSeed] = useState<TheatrePreparationSeed | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [observedActive, setObservedActive] = useState<string | null>(null);
  // Each preparation opened is a fresh form: a seed never lands on another draft's fields.
  const [draft, setDraft] = useState(0);
  const data = theatre.workspace.data;
  const active = data?.active_attempt_id;
  if (active && active !== observedActive) {
    setObservedActive(active);
    theatre.select(active);
  }
  const attempt = readableAttempt(theatre);
  const setDuplicating = usePendingDuplicate(theatre, attempt, next => {
    setSeed(next);
    setDraft(count => count + 1);
    setPreparing(true);
    theatre.select(null);
  });
  const newPreparation = (next: TheatrePreparationSeed | null = null) => {
    setSavedId(null);
    setDuplicating(null);
    setSeed(next);
    setDraft(count => count + 1);
    setPreparing(true);
    setEditing(false);
    setTab('practice');
    theatre.select(null);
    heading.current?.focus();
  };
  const endEditor = () => {
    setPreparing(false);
    setEditing(false);
    setSeed(null);
    // Back to a blank preparation, never to the words just left.
    setDraft(count => count + 1);
    heading.current?.focus();
  };
  const view = practiceView(data, {
    savedId,
    selected: theatre.selected,
    preparing,
    editing,
  });
  return (
    <section className="min-w-0 space-y-6 pb-8" aria-label={t('theatre.title')}>
      <SectionHeader
        level={1}
        icon={Drama}
        title={t('theatre.title')}
        description={t('theatre.intro')}
        headingRef={heading}
        actions={
          data?.can_create && (
            <Button disabled={view.createLocked} onClick={() => newPreparation()}>
              <Plus className="size-4" aria-hidden="true" />
              {t('theatre.new_exercise')}
            </Button>
          )
        }
      />
      <WorkspaceReadStatus
        theatre={theatre}
        lng={lng}
        onRecovered={() => heading.current?.focus()}
      />
      <TheatreStatus theatre={theatre} lng={lng} />
      {data && (
        <>
          {!data.can_create && (
            <InfoBox role="status" className="bg-card text-sm text-muted-foreground">
              {t('theatre.disabled')}
            </InfoBox>
          )}
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList
              className="mb-4 grid h-auto w-full grid-cols-2 gap-2 bg-transparent p-0 sm:inline-flex sm:w-auto"
              aria-label={t('theatre.navigation')}
            >
              <TabsTrigger
                value="practice"
                className="min-h-11 border bg-card data-[state=active]:border-primary/40 data-[state=active]:bg-card"
              >
                <Play className="size-4" aria-hidden="true" />
                {t('theatre.practice')}
              </TabsTrigger>
              <TabsTrigger
                value="history"
                className="min-h-11 border bg-card data-[state=active]:border-primary/40 data-[state=active]:bg-card"
              >
                <History className="size-4" aria-hidden="true" />
                {t('theatre.history')}
              </TabsTrigger>
            </TabsList>
            <TabsContent
              value="practice"
              forceMount
              className="space-y-5 data-[state=inactive]:hidden"
            >
              {savedId ? (
                <TheatreSavedView
                  key={savedId}
                  identity={savedId}
                  theatre={theatre}
                  lng={lng}
                  onContinue={newPreparation}
                  onRemoved={() => {
                    setSavedId(null);
                    heading.current?.focus();
                  }}
                />
              ) : (
                <TheatreStage
                  theatre={theatre}
                  lng={lng}
                  timezone={timezone}
                  attempt={attempt}
                  preparing={preparing || view.blank}
                  editing={editing && !view.blank}
                  seed={view.blank && !preparing ? null : seed}
                  draft={draft}
                  onDone={endEditor}
                  onRemoved={() => heading.current?.focus()}
                  onEdit={current => {
                    setSeed({
                      preparation: current.preparation,
                      source: current.source,
                      checkpoint_id: null,
                    });
                    setEditing(true);
                  }}
                  onRetry={newPreparation}
                />
              )}
            </TabsContent>
            <TabsContent value="history">
              <TheatreHistory
                theatre={theatre}
                lng={lng}
                timezone={timezone}
                onOpen={id => {
                  setSavedId(null);
                  setDuplicating(null);
                  theatre.select(id);
                  setPreparing(false);
                  setEditing(false);
                  setTab('practice');
                  heading.current?.focus();
                }}
                onDuplicate={id => {
                  // The settings are the rehearsal's own: it is read, then copied.
                  setSavedId(null);
                  setDuplicating(id);
                  theatre.select(id);
                  setPreparing(false);
                  setEditing(false);
                  setTab('practice');
                  heading.current?.focus();
                }}
                onOpenSaved={id => {
                  setDuplicating(null);
                  theatre.select(null);
                  setSavedId(id);
                  setPreparing(false);
                  setEditing(false);
                  setTab('practice');
                  heading.current?.focus();
                }}
              />
            </TabsContent>
          </Tabs>
        </>
      )}
    </section>
  );
}

function WorkspaceReadStatus({
  theatre,
  lng,
  onRecovered,
}: {
  theatre: TheatreController;
  lng: Language;
  onRecovered: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <>
      <ReadFailure
        reads={trainingReads(theatre)}
        message={t('theatre.read_error')}
        retryLabel={t('theatre.refresh')}
        onRecovered={onRecovered}
      />
      {!theatre.workspace.data && !theatre.workspace.error && (
        <>
          <LoadingAnnouncement />
          <Skeleton className="h-72 w-full" />
        </>
      )}
    </>
  );
}

/**
 * What the practice tab opens on. With no rehearsal opened, it opens on a blank
 * exercise wherever one may be created (owner rule 2026-11-18); the header's
 * creation action is locked while a form is open or a Live rehearsal is unfinished.
 */
export function practiceView(
  data: Pick<TrainingWorkspace, 'can_create' | 'unfinished_live'> | undefined,
  state: { savedId: string | null; selected: string | null; preparing: boolean; editing: boolean }
): { blank: boolean; createLocked: boolean } {
  const unfinishedLive = !!data?.unfinished_live;
  const mayPrepare = !!data?.can_create && !unfinishedLive;
  const blank = mayPrepare && !state.savedId && !state.selected;
  return { blank, createLocked: state.preparing || state.editing || blank || unfinishedLive };
}

/**
 * A duplicate asked from the history waits for the rehearsal it copies: its
 * settings are that rehearsal's own, read like any other. Once it is readable
 * the new preparation opens with them; a read that fails opens nothing.
 *
 * @returns The setter naming the rehearsal to copy, or clearing the wait.
 */
function usePendingDuplicate(
  theatre: TheatreController,
  attempt: TrainingAttempt | undefined,
  open: (seed: TheatrePreparationSeed) => void
): (id: string | null) => void {
  const [pending, setPending] = useState<string | null>(null);
  const live = theatre.workspace.data?.live.available;
  if (pending && attempt?.id === pending && live !== undefined) {
    setPending(null);
    open(preparationFromAttempt(attempt, live));
  }
  return setPending;
}

/** A stale response never becomes readable again while its replacement is loading. */
function readableAttempt(theatre: TheatreController): TrainingAttempt | undefined {
  const current = theatre.attempt.data;
  if (!theatre.attemptTrusted || !current || current.id !== theatre.selected) return undefined;
  return stillReadable(current.expires_at, theatre.now) ? current : undefined;
}

/** The preparation editor and acknowledged attempt have separate lifetimes. */
function TheatreStage({
  theatre,
  lng,
  timezone,
  attempt,
  preparing,
  editing,
  seed,
  draft,
  onDone,
  onRemoved,
  onEdit,
  onRetry,
}: {
  theatre: TheatreController;
  lng: Language;
  timezone: string;
  attempt?: TrainingAttempt;
  preparing: boolean;
  editing: boolean;
  seed: TheatrePreparationSeed | null;
  /** Identity of a NEW preparation's form: a new seed opens a new form. */
  draft: number;
  onDone: () => void;
  onRemoved: () => void;
  onEdit: (current: TrainingAttempt) => void;
  onRetry: (seed: TheatrePreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  if (preparing || (editing && attempt))
    return (
      <TheatrePreparation
        key={attempt?.id ?? seed?.checkpoint_id ?? `new-${draft}`}
        theatre={theatre}
        lng={lng}
        seed={seed}
        current={editing ? attempt : undefined}
        onDone={onDone}
        // A blank exercise has nothing to cancel.
        onCancel={seed || editing ? onDone : undefined}
      />
    );
  if (attempt)
    return (
      <TheatreAttemptPanel
        key={attempt.id}
        theatre={theatre}
        attempt={attempt}
        lng={lng}
        timezone={timezone}
        onEdit={() => onEdit(attempt)}
        onRetry={onRetry}
        onRemoved={onRemoved}
      />
    );
  if (!theatre.selected)
    return (
      <Card className="px-4 sm:px-6">
        <EmptyState
          icon={Drama}
          title={t('theatre.prepare_title')}
          description={t('theatre.empty')}
        />
      </Card>
    );
  return (
    <InfoBox className="space-y-3 bg-card text-sm">
      <p role="status">{t(theatre.attempt.loading ? 'theatre.loading' : 'theatre.unavailable')}</p>
      {!theatre.attempt.error && (
        <Button variant="outline" onClick={() => void theatre.refresh()}>
          {t('theatre.refresh')}
        </Button>
      )}
    </InfoBox>
  );
}

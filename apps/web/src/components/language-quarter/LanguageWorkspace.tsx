'use client';

import { useRef, useState, type RefObject } from 'react';
import { BarChart3, BookMarked, History, Languages, Play, Plus } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { TheatreHistory } from '@/components/theatre/TheatreHistory';
import { TheatreStatus } from '@/components/theatre/TheatreStatus';
import { TrainingWords } from '@/components/theatre/TrainingWords';
import { useAuth } from '@/hooks/useAuth';
import {
  useLanguageCatalog,
  useLanguageLearners,
  useQuarter,
  useReviewQueue,
} from '@/hooks/useLanguageLearning';
import { trainingReads, useTrainingWorkspace, type TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { castName } from '@/lib/language-quarter/cast';
import { languageRefusalKey } from '@/lib/language-quarter/refusal';
import {
  currentLearner,
  editedLearner,
  workspaceView,
  type Setup,
} from '@/lib/language-quarter/workspace';
import { preparedForm, type PreparedForm } from '@/lib/language-quarter/preparation';
import { stillReadable } from '@/lib/retention';
import { preparationFromAttempt } from '@/lib/training-preparation';
import type {
  LanguageCatalog,
  LanguageLearner,
  LanguageLearners,
  QuarterView,
  ReviewQueue,
  VenueId,
} from '@/types/language';
import type { PracticeLanguage, TrainingAttempt, TrainingWorkspace } from '@/types/training';
import { LanguageCatalogue, type CatalogueChoice } from './LanguageCatalogue';
import { useDraftLanguage, useLanguageDraft } from './LanguageDraftProvider';
import { LanguageNotebook } from './LanguageNotebook';
import { LanguagePrepare } from './LanguagePrepare';
import { LanguageProgress } from './LanguageProgress';
import { LanguageReadFailure, type QuarterRead } from './LanguageReadFailure';
import { LanguageReview } from './LanguageReview';
import { LanguageSessionPanel } from './LanguageSessionPanel';
import { LanguageSwitcher } from './LanguageSwitcher';
import { LearnerSetup } from './LearnerSetup';
import { useEncounterEntry } from './encounterEntry';
import { LANGUAGE_WORDS } from './languageWords';

type LearnerStore = ReturnType<typeof useLanguageLearners>;
type ReviewRead = ReturnType<typeof useReviewQueue>;

/** The tabs of one language, in order. */
const TABS = [
  { value: 'practise', icon: Play },
  { value: 'notebook', icon: BookMarked },
  { value: 'progress', icon: BarChart3 },
  { value: 'history', icon: History },
] as const;

interface LanguageWorkspaceProps {
  lng: Language;
  /** The venue of the World the quarter was entered from. */
  venue?: VenueId;
  /** The character of the quarter the person came to talk with (its cast id). */
  npc?: string;
}

/** The private Language Quarter: the same screen in the dashboard and in a panel of the World. */
export function LanguageWorkspace({ lng, venue, npc }: LanguageWorkspaceProps) {
  const { user } = useAuth();
  // The Theatre's shared components speak of sessions and conversations here.
  return user?.is_active ? (
    <TrainingWords words={LANGUAGE_WORDS}>
      <OwnedLanguage
        key={user.id}
        owner={user.id}
        lng={lng}
        venue={venue}
        npc={npc}
        timezone={user.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone}
      />
    </TrainingWords>
  ) : null;
}

function readable(api: TheatreController): TrainingAttempt | undefined {
  const row = api.attempt.data;
  if (!api.attemptTrusted || row?.feature !== 'language' || row.id !== api.selected)
    return undefined;
  return stillReadable(row.expires_at, api.now) ? row : undefined;
}

/** The profile form the person opened; one opened on a profile removed meanwhile closes. */
function useSetup(learners: LanguageLearner[] | undefined) {
  const [setup, setSetup] = useState<Setup>(null);
  // Left open, it would reopen on the same language if it came back later.
  if (setup?.mode === 'edit' && learners && !editedLearner(learners, setup)) setSetup(null);
  return [setup, setSetup] as const;
}

/**
 * The form a session was opened in again. One that prepares a new session closes once the session
 * it created is shown, so nothing flashes between the form and the session it opens on.
 */
function useFormClosure(api: TheatreController) {
  const [form, setForm] = useState<PreparedForm | null>(null);
  if (form && !form.editing && readable(api)) setForm(null);
  return [form, setForm] as const;
}

/** The open session of the language shown is opened once, as the Theatre opens its own. */
function useOpenSession(api: TheatreController, language: PracticeLanguage | null) {
  const [observed, setObserved] = useState<string | null>(null);
  const active = language ? api.workspace.data?.active_attempts?.[language] : undefined;
  if (active && active !== observed) {
    setObserved(active);
    api.select(active);
  }
  return { active, forget: () => setObserved(null) };
}

/** The profile form: first use, a language added, or the current one changed. */
function SetupPanel({
  lng,
  catalog,
  people,
  setup,
  store,
  onChosen,
  onClosed,
  onRemoved,
}: {
  lng: Language;
  catalog: LanguageCatalog;
  people: LanguageLearners;
  setup: Setup;
  store: LearnerStore;
  onChosen: (language: PracticeLanguage) => void;
  onClosed: () => void;
  onRemoved: () => void;
}) {
  const { learners } = people;
  const editing = editedLearner(learners, setup);
  return (
    <LearnerSetup
      // A profile changed elsewhere comes back at its new revision: the form starts from it.
      key={editing ? `${editing.language}:${editing.revision}` : 'add'}
      lng={lng}
      catalog={catalog}
      learners={learners}
      editing={editing}
      goalsChars={people.goals_chars}
      busy={store.busy}
      refusal={store.refusal}
      onSave={async (code, request) => {
        const saved = await store.save(code, request);
        if (saved) onChosen(code);
        return saved !== null;
      }}
      onRemove={async learner => {
        if (await store.remove(learner)) onRemoved();
      }}
      onCancel={learners.length ? onClosed : undefined}
    />
  );
}

/** The preparation form open on the practise tab, keyed by what it was opened on. */
function PreparationForm({
  lng,
  api,
  workspace,
  learner,
  quarter,
  reviews,
  choice,
  form,
  editing,
  onCancel,
}: {
  lng: Language;
  api: TheatreController;
  workspace: TrainingWorkspace;
  learner: LanguageLearner;
  quarter: QuarterView | undefined;
  reviews: ReviewQueue | undefined;
  choice: CatalogueChoice;
  form: PreparedForm | null;
  /** The session edited before its start, read as it stands now (its revision included). */
  editing: TrainingAttempt | null;
  onCancel: () => void;
}) {
  return (
    <LanguagePrepare
      key={form ? `${form.from}:${form.editing ?? 'new'}` : JSON.stringify(choice)}
      lng={lng}
      learner={learner}
      quarter={quarter}
      choice={choice}
      reviewEntries={reviews?.items ?? []}
      bounds={workspace.bounds}
      live={workspace.live}
      canCreate={workspace.can_create && (!editing || api.canWrite)}
      busy={api.commands.status === 'busy'}
      from={form?.draft ?? null}
      editing={editing && form ? { prepared: form.prepared } : null}
      // A new session closes the form once it is shown (`useFormClosure`); an edit, at once.
      onPrepare={async seed => {
        if (!editing) return api.prepare(seed);
        const saved = await api.edit(editing, seed);
        if (saved) onCancel();
        return saved;
      }}
      onCancel={onCancel}
    />
  );
}

/** What the practise tab holds: a session's form, the open session, a preparation, the catalogue. */
function PractiseContent({
  lng,
  venue,
  timezone,
  api,
  workspace,
  catalog,
  learner,
  quarter,
  reviews,
  choice,
  form,
  onChoice,
  onForm,
  onRemoved,
}: {
  lng: Language;
  venue?: VenueId;
  timezone: string;
  api: TheatreController;
  workspace: TrainingWorkspace;
  catalog: LanguageCatalog;
  learner: LanguageLearner;
  quarter: QuarterView | undefined;
  reviews: ReviewQueue | undefined;
  choice: CatalogueChoice | null;
  form: PreparedForm | null;
  onChoice: (choice: CatalogueChoice | null) => void;
  onForm: (form: PreparedForm | null) => void;
  onRemoved: () => void;
}) {
  const attempt = readable(api);
  const shared = { lng, api, workspace, learner, quarter, reviews, onCancel: () => onForm(null) };
  // Back to the preparation of the session shown, while it has not started.
  if (form?.editing && attempt?.id === form.editing && attempt.phase === 'preparing')
    return <PreparationForm {...shared} choice={form.choice} form={form} editing={attempt} />;
  const edited = attempt && preparedForm(attempt, catalog, { edit: true, liveAvailable: true });
  if (attempt)
    return (
      <LanguageSessionPanel
        key={attempt.id}
        api={api}
        attempt={attempt}
        quarter={quarter}
        lng={lng}
        timezone={timezone}
        onRetry={seed => void api.prepare(seed)}
        // A session whose situation the catalogue lost is not edited: no button stands for it.
        onEdit={edited ? () => onForm(edited) : undefined}
        onDuplicate={original => {
          const live = workspace.live.available;
          const next = preparedForm(original, catalog, { edit: false, liveAvailable: live });
          if (!next) {
            // Copied as it was, the history's way for a situation the catalogue lost.
            void api.prepare(preparationFromAttempt(original, live));
            return;
          }
          onForm(next);
          api.select(null);
        }}
        onRemoved={onRemoved}
      />
    );
  if (form && !form.editing)
    return <PreparationForm {...shared} choice={form.choice} form={form} editing={null} />;
  if (choice)
    return (
      <PreparationForm
        {...shared}
        choice={choice}
        form={null}
        editing={null}
        onCancel={() => onChoice(null)}
      />
    );
  return (
    <LanguageCatalogue
      lng={lng}
      catalog={catalog}
      learner={learner}
      dueCount={reviews ? reviews.items.length : null}
      venue={venue}
      onChoose={onChoice}
    />
  );
}

/**
 * The notebook of one language, or a review of what is due in it. Once opened it stays mounted
 * behind the other tabs, so a review under way keeps its place when the person looks elsewhere.
 */
function NotebookContent({
  lng,
  timezone,
  api,
  learner,
  reviews,
  reviewing,
  onReviewing,
}: {
  lng: Language;
  timezone: string;
  api: TheatreController;
  learner: LanguageLearner;
  reviews: ReviewRead;
  reviewing: boolean;
  onReviewing: (reviewing: boolean) => void;
}) {
  if (reviewing)
    return (
      <LanguageReview
        lng={lng}
        learner={learner}
        onDone={() => {
          onReviewing(false);
          // What was reviewed is no longer due: the counts read again.
          void reviews.refetch();
        }}
      />
    );
  return (
    <LanguageNotebook
      lng={lng}
      learner={learner}
      timezone={timezone}
      now={api.now}
      dueTotal={reviews.data ? reviews.data.due_total : null}
      onReview={() => onReviewing(true)}
      onChanged={reviews.refetch}
    />
  );
}

/** The tabs the person opened once: they stay mounted, hidden, while another one is shown. */
function useOpenedTabs(tab: string) {
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => new Set([tab]));
  if (!opened.has(tab)) setOpened(new Set([...opened, tab]));
  return opened;
}

/** The space of one language: the switcher, then practising and the history. */
function LearnerSpace({
  lng,
  venue,
  timezone,
  heading,
  api,
  workspace,
  catalog,
  learners,
  learner,
  quarter,
  reviews,
  store,
  tab,
  choice,
  form,
  reviewing,
  onTab,
  onChoice,
  onForm,
  onChoose,
  onSetup,
  onReviewing,
}: {
  lng: Language;
  venue?: VenueId;
  timezone: string;
  heading: RefObject<HTMLHeadingElement | null>;
  api: TheatreController;
  workspace: TrainingWorkspace;
  catalog: LanguageCatalog;
  learners: LanguageLearner[];
  learner: LanguageLearner;
  quarter: QuarterView | undefined;
  reviews: ReviewRead;
  store: LearnerStore;
  tab: string;
  choice: CatalogueChoice | null;
  form: PreparedForm | null;
  reviewing: boolean;
  onTab: (tab: string) => void;
  onChoice: (choice: CatalogueChoice | null) => void;
  onForm: (form: PreparedForm | null) => void;
  onChoose: (language: PracticeLanguage) => void;
  onSetup: (setup: Setup) => void;
  onReviewing: (reviewing: boolean) => void;
}) {
  const { t, i18n } = useTranslation(lng);
  const opened = useOpenedTabs(tab);
  return (
    <>
      {/* A profile removed elsewhere closed its form: why is said here. */}
      {store.refusal != null && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t(languageRefusalKey(store.refusal, key => i18n.exists(key)))}
        </InfoBox>
      )}
      <LanguageSwitcher
        lng={lng}
        learners={learners}
        current={learner.language}
        canAdd={learners.length < catalog.languages.length && workspace.can_create}
        onSelect={onChoose}
        onAdd={() => onSetup({ mode: 'add' })}
        onSettings={() => onSetup({ mode: 'edit', language: learner.language })}
      />
      <Tabs value={tab} onValueChange={onTab}>
        <TabsList
          className="mb-4 grid h-auto w-full grid-cols-2 gap-2 bg-transparent p-0 sm:inline-flex sm:w-auto"
          aria-label={t('languageQuarter.navigation')}
        >
          {TABS.map(({ value, icon: Icon }) => (
            <TabsTrigger
              key={value}
              value={value}
              className="min-h-11 border bg-card data-[state=active]:border-primary/40 data-[state=active]:bg-card"
            >
              <Icon className="size-4" aria-hidden="true" />
              {t(`languageQuarter.tabs.${value}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {/* Kept mounted on the history tab: a preparation or a reply being written survives. */}
        <TabsContent value="practise" forceMount className="space-y-5 data-[state=inactive]:hidden">
          <PractiseContent
            lng={lng}
            venue={venue}
            timezone={timezone}
            api={api}
            workspace={workspace}
            catalog={catalog}
            learner={learner}
            quarter={quarter}
            reviews={reviews.data}
            choice={choice}
            form={form}
            onChoice={onChoice}
            onForm={onForm}
            onRemoved={() => heading.current?.focus()}
          />
        </TabsContent>
        <TabsContent
          value="notebook"
          forceMount={opened.has('notebook') || undefined}
          className="data-[state=inactive]:hidden"
        >
          <NotebookContent
            lng={lng}
            timezone={timezone}
            api={api}
            learner={learner}
            reviews={reviews}
            reviewing={reviewing}
            onReviewing={onReviewing}
          />
        </TabsContent>
        <TabsContent value="progress">
          <LanguageProgress
            lng={lng}
            learner={learner}
            onLevel={() => onSetup({ mode: 'edit', language: learner.language })}
          />
        </TabsContent>
        <TabsContent value="history">
          <TheatreHistory
            theatre={api}
            lng={lng}
            timezone={timezone}
            onOpen={id => {
              onChoice(null);
              onForm(null);
              api.select(id);
              onTab('practise');
              heading.current?.focus();
            }}
            onDuplicate={id => {
              // The session is read, then its settings open in a new preparation to change or keep.
              void api.copyPreparation(id, original => {
                const live = workspace.live.available;
                const next = preparedForm(original, catalog, { edit: false, liveAvailable: live });
                onChoice(null);
                if (next) {
                  onForm(next);
                  api.select(null);
                } else {
                  // A situation the catalogue no longer holds is copied as it was.
                  void api.prepare(preparationFromAttempt(original, live));
                }
                onTab('practise');
                heading.current?.focus();
              });
            }}
          />
        </TabsContent>
      </Tabs>
    </>
  );
}

function OwnedLanguage({
  owner,
  lng,
  venue,
  npc,
  timezone,
}: {
  owner: string;
  lng: Language;
  venue?: VenueId;
  npc?: string;
  timezone: string;
}) {
  const { t } = useTranslation(lng);
  const heading = useRef<HTMLHeadingElement>(null);
  const cache = useLanguageDraft();
  const catalog = useLanguageCatalog();
  const store = useLanguageLearners();
  const learners = store.learners.data?.learners;
  // The language chosen here or in the World's quarter: one value, followed by both.
  const chosen = useDraftLanguage(cache);
  const learner = currentLearner(learners, chosen);
  const language = learner ? learner.language : null;
  const api = useTrainingWorkspace(owner, 'language', language);
  const quarter = useQuarter(language);
  const data = api.workspace.data;
  const reviews = useReviewQueue(language, data ? data.bounds.review_targets : null);
  // Entered from the World, at a door or beside a character, the quarter opens on practising.
  const [tab, setTab] = useState(() => (venue || npc ? 'practise' : cache.read().tab));
  const [reviewing, setReviewing] = useState(false);
  const [form, setForm] = useFormClosure(api);
  const [setup, setSetup] = useSetup(learners);
  const session = useOpenSession(api, language);
  // Beside a character, a conversation with them; behind the language's one open session, the
  // next session instead.
  const encounter = useEncounterEntry(npc, data && language ? Boolean(session.active) : undefined);
  const waiting = castName(quarter.data, encounter.waitingFor);
  const reads: QuarterRead[] = [store.learners, catalog, ...trainingReads(api), quarter, reviews];
  const view = workspaceView({
    people: store.learners.data,
    catalog: catalog.data,
    workspace: data,
    learner,
    failed: reads.some(read => read.error !== null),
    setup,
  });
  const changeTab = (next: string) => {
    cache.update({ tab: next });
    setTab(next);
  };
  const openSetup = (next: Setup) => {
    store.forget();
    setSetup(next);
  };
  const choose = (next: PracticeLanguage | null) => {
    cache.update({ language: next });
    encounter.choose(null);
    setForm(null);
    setReviewing(false);
    openSetup(null);
    session.forget();
    api.select(null);
  };
  const newSession = () => {
    encounter.startNew();
    setForm(null);
    setSetup(null);
    api.select(null);
    changeTab('practise');
    heading.current?.focus();
  };
  return (
    <section className="min-w-0 space-y-6 pb-8" aria-label={t('languageQuarter.title')}>
      <SectionHeader
        level={1}
        icon={Languages}
        title={t('languageQuarter.title')}
        description={t('languageQuarter.intro')}
        headingRef={heading}
        actions={
          view.kind === 'space' &&
          view.workspace.can_create && (
            // One open session per language: a new one waits until this language's is stopped.
            <Button disabled={Boolean(session.active)} onClick={newSession}>
              <Plus className="size-4" aria-hidden="true" />
              {t('languageQuarter.newSession')}
            </Button>
          )
        }
      />
      <TheatreStatus theatre={api} lng={lng} />
      {waiting && language && (
        <InfoBox role="status" className="bg-card text-sm text-muted-foreground">
          {t('languageQuarter.encounterWaits', {
            name: waiting,
            language: t(`languageQuarter.names.${language}`),
          })}
        </InfoBox>
      )}
      {data && !data.can_create && (
        <InfoBox role="status" className="bg-card text-sm text-muted-foreground">
          {t('languageQuarter.disabled')}
        </InfoBox>
      )}
      <LanguageReadFailure reads={reads} lng={lng} onRecovered={() => heading.current?.focus()} />
      {view.kind === 'loading' && <WorkspaceSkeleton />}
      {view.kind === 'setup' && (
        <SetupPanel
          lng={lng}
          catalog={view.catalog}
          people={view.people}
          setup={setup}
          store={store}
          onChosen={choose}
          onClosed={() => openSetup(null)}
          onRemoved={() => choose(null)}
        />
      )}
      {view.kind === 'space' && (
        <LearnerSpace
          // Each language has its own space: a search, a filter or a review stays with its own.
          key={view.learner.language}
          lng={lng}
          venue={venue}
          timezone={timezone}
          heading={heading}
          api={api}
          workspace={view.workspace}
          catalog={view.catalog}
          learners={view.people.learners}
          learner={view.learner}
          quarter={quarter.data}
          reviews={reviews}
          store={store}
          tab={tab}
          choice={encounter.choice}
          form={form}
          reviewing={reviewing}
          onTab={changeTab}
          onChoice={next => {
            setForm(null);
            encounter.choose(next);
          }}
          onForm={setForm}
          onChoose={choose}
          onSetup={openSetup}
          onReviewing={setReviewing}
        />
      )}
    </section>
  );
}

function WorkspaceSkeleton() {
  return (
    <div className="space-y-4">
      <LoadingAnnouncement />
      <Skeleton className="h-11 w-full max-w-md" />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {[0, 1, 2].map(key => (
          <Skeleton key={key} className="h-32" />
        ))}
      </div>
    </div>
  );
}

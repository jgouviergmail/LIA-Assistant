'use client';

import { useId, useState } from 'react';
import {
  Dumbbell,
  Gauge,
  Info,
  MapPin,
  MessagesSquare,
  NotebookPen,
  PenLine,
  Repeat,
  ScrollText,
  SlidersHorizontal,
  SpellCheck,
  Target,
  UserRound,
  Users,
} from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { ChoiceCards, type Choice } from '@/components/ui/choice-cards';
import { DescribedField } from '@/components/ui/described-field';
import { FormSection } from '@/components/ui/form-section';
import { InfoBox } from '@/components/ui/info-box';
import { NativeSelect } from '@/components/ui/native-select';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import {
  immersionFor,
  languagePreparation,
  type ActivityChoice,
  type PreparationDraft,
} from '@/lib/language-quarter/preparation';
import { CEFR_LEVELS, levelFit } from '@/lib/language-quarter/session';
import { levelFitTone } from '@/lib/status-tone';
import { liveOfferRefusalKey } from '@/lib/theatre-live-offer';
import type {
  CefrLevel,
  CorrectionMode,
  CustomSituation,
  LanguageLearner,
  NotebookEntry,
  QuarterView,
  ReviewTarget,
} from '@/types/language';
import type {
  PracticeLanguage,
  TheatrePreparationSeed,
  TrainingPreparation,
  TrainingWorkspace,
} from '@/types/training';
import type { CatalogueChoice } from './LanguageCatalogue';
import { useLanguageDraft } from './LanguageDraftProvider';
import { THEME_ICONS } from './themeIcons';

type Opener = TrainingPreparation['opener'];
type Modality = 'written' | 'live';

/** The bounds a preparation is held to, as the workspace publishes them. */
type PrepareBounds = Pick<
  TrainingWorkspace['bounds'],
  'title_chars' | 'goal_chars' | 'context_chars' | 'review_targets' | 'language_focus_chars'
>;

/** What an exercise set works on, and whether the words due come back in it. */
interface DrillDraft {
  focus: string;
  withDue: boolean;
}

interface Character {
  id: string;
  label: string;
  group: 'keepers' | 'residents';
}

const NO_CUSTOM: CustomSituation = { setting: '', objective: '' };

/** Everyone the person can meet in the quarter, named by what they do there. */
function castOptions(quarter: QuarterView | undefined, t: TextTranslator): Character[] {
  if (!quarter) return [];
  const keepers = quarter.venues.map(venue => ({
    id: venue.keeper.id,
    label: `${venue.keeper.name} — ${t(`languageQuarter.venues.${venue.id}`)}`,
    group: 'keepers' as const,
  }));
  const residents = quarter.residents.map(resident => ({
    id: resident.id,
    label: `${resident.name} — ${t(`languageQuarter.residents.${resident.role}`)}`,
    group: 'residents' as const,
  }));
  return [...keepers, ...residents];
}

function asTargets(entries: NotebookEntry[]): ReviewTarget[] {
  return entries.map(entry => ({ entry_id: entry.id, term: entry.term, gloss: entry.gloss }));
}

/** What the person chose, once the form says enough of it; null while it does not. */
function pickedActivity(
  choice: CatalogueChoice,
  form: { custom: CustomSituation; npc: string; drill: DrillDraft },
  targets: ReviewTarget[]
): ActivityChoice | null {
  switch (choice.activity) {
    case 'situation':
      return { activity: 'situation', situation: choice.situation.id };
    case 'custom': {
      const setting = form.custom.setting.trim();
      const objective = form.custom.objective.trim();
      return setting && objective ? { activity: 'custom', custom: { setting, objective } } : null;
    }
    case 'encounter':
      return form.npc ? { activity: 'encounter', npc: form.npc } : null;
    case 'drill': {
      const focus = form.drill.focus.trim();
      const words = form.drill.withDue ? targets : [];
      return focus ? { activity: 'drill', focus, targets: words } : null;
    }
    case 'review':
      return targets.length ? { activity: 'review', targets } : null;
  }
}

/**
 * The words the history and the session's card show: its title, and the line under it. Neither is
 * read by a model; each says something the other does not (a situation of the person's own is
 * titled by its objective and set in its scene; a set says how it goes).
 */
function sessionTitles(
  picked: ActivityChoice,
  characters: Character[],
  t: TextTranslator
): { title: string; goal: string } {
  switch (picked.activity) {
    case 'situation':
      return {
        title: t(`languageQuarter.situations.${picked.situation}.title`),
        goal: t(`languageQuarter.situations.${picked.situation}.goal`),
      };
    case 'custom':
      return { title: picked.custom.objective, goal: picked.custom.setting };
    case 'encounter': {
      const name = characters.find(item => item.id === picked.npc)?.label ?? '';
      return {
        title: t('languageQuarter.prepare.encounterTitle', { name }),
        goal: t('languageQuarter.prepare.encounterGoal'),
      };
    }
    case 'drill':
      return {
        title: t('languageQuarter.prepare.drillTitle', { focus: picked.focus }),
        goal: t('languageQuarter.prepare.drillGoal'),
      };
    default:
      return {
        title: t('languageQuarter.catalogue.review.title'),
        goal: t('languageQuarter.prepare.reviewGoal', { count: picked.targets.length }),
      };
  }
}

/** What preparing promises next: a card, the exercises, or a character's greeting. */
function freeNotice(activity: CatalogueChoice['activity']) {
  if (activity === 'encounter') return 'languageQuarter.prepare.freeEncounter';
  return activity === 'drill'
    ? 'languageQuarter.prepare.freeDrill'
    : 'languageQuarter.prepare.free';
}

/** What the preparation shows of the choice, in the person's language. */
function chosenHeading(choice: CatalogueChoice, t: TextTranslator) {
  if (choice.activity === 'situation')
    return {
      title: t(`languageQuarter.situations.${choice.situation.id}.title`),
      description: t(`languageQuarter.situations.${choice.situation.id}.goal`),
    };
  return {
    title: t(`languageQuarter.catalogue.${choice.activity}.title`),
    description: t(`languageQuarter.catalogue.${choice.activity}.description`),
  };
}

/**
 * A situation of the person's own, typed once: it is kept, for its language, across a departure
 * from the form or the page, until the session exists or the person cancels it. A form opened on
 * a session starts from that session's words and keeps them to itself: they never become the
 * draft of the next new session.
 */
function useCustomDraft(language: PracticeLanguage, initial: CustomSituation | null) {
  const cache = useLanguageDraft();
  const [custom, setCustom] = useState<CustomSituation>(() => {
    if (initial) return initial;
    const kept = cache.read().custom;
    return kept?.language === language
      ? { setting: kept.setting, objective: kept.objective }
      : NO_CUSTOM;
  });
  const change = (next: Partial<CustomSituation>) => {
    const value = { ...custom, ...next };
    if (!initial) cache.update({ custom: { ...value, language } });
    setCustom(value);
  };
  const forget = () => {
    if (!initial) cache.update({ custom: null });
  };
  return { custom, change, forget };
}

/**
 * A catalogue situation before anything is spent: where it happens, its theme, how its entry
 * level fits the learner's, and what the coach's card will hold once asked for.
 */
function SituationPreview({
  lng,
  learner,
  choice,
}: {
  lng: Language;
  learner: LanguageLearner;
  choice: Extract<CatalogueChoice, { activity: 'situation' }>;
}) {
  const { t } = useTranslation(lng);
  const headingId = useId();
  const { situation, venue } = choice;
  const fit = levelFit(learner.level, situation.level);
  const Theme = THEME_ICONS[situation.theme];
  return (
    <section
      aria-labelledby={headingId}
      className="min-w-0 rounded-lg border bg-background p-4 sm:p-5"
    >
      <h3
        id={headingId}
        className="mb-4 flex w-full items-center gap-2 border-b pb-3 text-base font-semibold text-foreground"
      >
        <Info className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {t('languageQuarter.prepare.aboutTitle')}
      </h3>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-3 text-sm">
        <dt className="text-muted-foreground">{t('languageQuarter.prepare.place')}</dt>
        <dd className="flex min-w-0 items-center gap-2">
          <MapPin className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="break-words">{t(`languageQuarter.venues.${venue}`)}</span>
        </dd>
        <dt className="text-muted-foreground">{t('languageQuarter.prepare.theme')}</dt>
        <dd className="flex min-w-0 items-center gap-2">
          <Theme className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="break-words">{t(`languageQuarter.themes.${situation.theme}`)}</span>
        </dd>
        <dt className="text-muted-foreground">{t('languageQuarter.prepare.entryLevel')}</dt>
        <dd>
          <Badge variant={levelFitTone(fit)}>
            {situation.level} · {t(`languageQuarter.catalogue.fit.${fit}`)}
          </Badge>
        </dd>
      </dl>
      <p className="mt-4 border-t pt-4 text-sm text-muted-foreground">
        {t('languageQuarter.prepare.cardHint')}
      </p>
    </section>
  );
}

/** The scene and the objective of a situation the person describes. */
function CustomFields({
  lng,
  custom,
  bounds,
  onChange,
}: {
  lng: Language;
  custom: CustomSituation;
  bounds: PrepareBounds;
  onChange: (next: Partial<CustomSituation>) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <FormSection icon={PenLine} title={t('languageQuarter.prepare.customTitle')} surface="nested">
      <DescribedField
        icon={ScrollText}
        label={t('languageQuarter.prepare.setting')}
        description={t('languageQuarter.prepare.settingHint')}
      >
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            value={custom.setting}
            required
            rows={4}
            maxLength={bounds.context_chars}
            onChange={event => onChange({ setting: event.target.value })}
          />
        )}
      </DescribedField>
      <DescribedField
        icon={Target}
        label={t('languageQuarter.prepare.objective')}
        description={t('languageQuarter.prepare.objectiveHint')}
      >
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            value={custom.objective}
            required
            rows={2}
            maxLength={bounds.goal_chars}
            onChange={event => onChange({ objective: event.target.value })}
          />
        )}
      </DescribedField>
    </FormSection>
  );
}

/** Who the person meets: a keeper of a venue or a resident of the square. */
function EncounterField({
  lng,
  characters,
  value,
  onChange,
}: {
  lng: Language;
  characters: Character[];
  value: string;
  onChange: (npc: string) => void;
}) {
  const { t } = useTranslation(lng);
  const group = (name: Character['group']) =>
    characters
      .filter(item => item.group === name)
      .map(item => (
        <option key={item.id} value={item.id}>
          {item.label}
        </option>
      ));
  return (
    <FormSection icon={Users} title={t('languageQuarter.prepare.who')} surface="nested">
      <DescribedField
        icon={UserRound}
        label={t('languageQuarter.prepare.character')}
        description={t('languageQuarter.prepare.characterHint')}
      >
        {hint => (
          <NativeSelect
            id={`${hint}-control`}
            aria-describedby={hint}
            value={value}
            onChange={event => onChange(event.target.value)}
          >
            <optgroup label={t('languageQuarter.prepare.keepers')}>{group('keepers')}</optgroup>
            <optgroup label={t('languageQuarter.prepare.residents')}>{group('residents')}</optgroup>
          </NativeSelect>
        )}
      </DescribedField>
    </FormSection>
  );
}

/** What an exercise set works on, and whether the words due in the notebook come back in it. */
function DrillFields({
  lng,
  draft,
  due,
  bounds,
  onChange,
}: {
  lng: Language;
  draft: DrillDraft;
  due: number;
  bounds: PrepareBounds;
  onChange: (next: Partial<DrillDraft>) => void;
}) {
  const { t } = useTranslation(lng);
  const dueId = useId();
  return (
    <FormSection icon={Dumbbell} title={t('languageQuarter.prepare.drillSection')} surface="nested">
      <DescribedField
        icon={Target}
        label={t('languageQuarter.prepare.focus')}
        description={t('languageQuarter.prepare.focusHint')}
      >
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            value={draft.focus}
            required
            rows={2}
            maxLength={bounds.language_focus_chars}
            onChange={event => onChange({ focus: event.target.value })}
          />
        )}
      </DescribedField>
      {due > 0 && (
        <label htmlFor={dueId} className="flex cursor-pointer items-start gap-3 text-sm">
          <Checkbox
            id={dueId}
            className="mt-0.5"
            checked={draft.withDue}
            onChange={event => onChange({ withDue: event.target.checked })}
          />
          <span>{t('languageQuarter.prepare.withDue', { count: due })}</span>
        </label>
      )}
    </FormSection>
  );
}

/** The notebook words a review conversation brings back. */
function ReviewTargets({
  lng,
  language,
  targets,
}: {
  lng: Language;
  language: PracticeLanguage;
  targets: ReviewTarget[];
}) {
  const { t } = useTranslation(lng);
  return (
    <FormSection
      icon={Repeat}
      title={t('languageQuarter.prepare.reviewTitle', { count: targets.length })}
      surface="nested"
    >
      <p className="text-sm text-muted-foreground">{t('languageQuarter.prepare.reviewHint')}</p>
      <ul className="flex flex-wrap gap-2">
        {targets.map(entry => (
          <li
            key={entry.entry_id}
            lang={language}
            className="rounded-full border bg-background px-3 py-1 text-sm"
          >
            {entry.term}
          </li>
        ))}
      </ul>
    </FormSection>
  );
}

/** How the session is held: its level, in writing or aloud, and who opens. */
function SessionSettings({
  lng,
  learner,
  live,
  level,
  modality,
  opener,
  onLevel,
  onModality,
  onOpener,
}: {
  lng: Language;
  learner: LanguageLearner;
  live: TrainingWorkspace['live'];
  level: CefrLevel;
  /** Null for an exercise set: it is written, never spoken. */
  modality: Modality | null;
  /** Null when nobody opens a conversation: an encounter's partner greets, a set has none. */
  opener: Opener | null;
  onLevel: (level: CefrLevel) => void;
  onModality: (modality: Modality) => void;
  onOpener: (opener: Opener) => void;
}) {
  const { t } = useTranslation(lng);
  const liveRefusal = liveOfferRefusalKey(live);
  return (
    <FormSection
      icon={SlidersHorizontal}
      title={t('languageQuarter.prepare.settings')}
      surface="nested"
    >
      <DescribedField
        icon={Gauge}
        label={t('languageQuarter.prepare.level')}
        description={t('languageQuarter.prepare.levelHint', { level: learner.level })}
      >
        {hint => (
          <NativeSelect
            id={`${hint}-control`}
            aria-describedby={hint}
            value={level}
            onChange={event => {
              const value = CEFR_LEVELS.find(item => item === event.target.value);
              if (value) onLevel(value);
            }}
          >
            {CEFR_LEVELS.map(value => (
              <option key={value} value={value}>
                {value} · {t(`languageQuarter.levels.${value}.name`)}
              </option>
            ))}
          </NativeSelect>
        )}
      </DescribedField>
      {modality !== null && (
        <DescribedField
          icon={MessagesSquare}
          label={t('languageQuarter.prepare.modality')}
          description={t(liveRefusal ?? 'languageQuarter.prepare.modalityHint')}
        >
          {hint => (
            <NativeSelect
              id={`${hint}-control`}
              aria-describedby={hint}
              value={modality}
              onChange={event => {
                if (event.target.value === 'written' || event.target.value === 'live')
                  onModality(event.target.value);
              }}
            >
              <option value="written">{t('languageQuarter.prepare.written')}</option>
              <option value="live" disabled={!live.available}>
                {t('languageQuarter.prepare.live')}
              </option>
            </NativeSelect>
          )}
        </DescribedField>
      )}
      {opener !== null && (
        <DescribedField
          icon={UserRound}
          label={t('languageQuarter.prepare.opener')}
          description={t('languageQuarter.prepare.openerHint')}
        >
          {hint => (
            <NativeSelect
              id={`${hint}-control`}
              aria-describedby={hint}
              value={opener}
              onChange={event => {
                if (event.target.value === 'person' || event.target.value === 'actor')
                  onOpener(event.target.value);
              }}
            >
              <option value="person">{t('languageQuarter.prepare.openerPerson')}</option>
              <option value="actor">{t('languageQuarter.prepare.openerPartner')}</option>
            </NativeSelect>
          )}
        </DescribedField>
      )}
    </FormSection>
  );
}

/** Every setting a form starts with. */
interface InitialSettings {
  level: CefrLevel;
  corrections: CorrectionMode;
  modality: Modality;
  opener: Opener;
  npc: string;
  drill: DrillDraft;
  custom: CustomSituation | null;
}

/**
 * What a form starts from: the session it was opened on, else the learner's level and the
 * defaults. The character is the one the person came to meet (in the World or at a venue's door),
 * else the session's, else none yet (the first of the list, once read).
 */
function initialSettings(
  learner: LanguageLearner,
  choice: CatalogueChoice,
  from: PreparationDraft | null
): InitialSettings {
  const met = choice.activity === 'encounter' ? choice.npc : undefined;
  if (!from)
    return {
      level: learner.level,
      corrections: 'after',
      modality: 'written',
      opener: 'person',
      npc: met ?? '',
      drill: { focus: '', withDue: true },
      custom: null,
    };
  return {
    level: from.level,
    corrections: from.corrections,
    modality: from.modality,
    opener: from.opener,
    npc: met ?? from.npc ?? '',
    drill: { focus: from.focus, withDue: from.targets.length > 0 },
    custom: from.custom,
  };
}

/** A form opened on a session brings back that session's words; a new one, the words due now. */
function formTargets(
  from: PreparationDraft | null,
  reviewEntries: NotebookEntry[],
  limit: number
): ReviewTarget[] {
  return from ? from.targets : asTargets(reviewEntries.slice(0, limit));
}

/** What the form says it does: prepare a new session, from another one's settings, or edit one. */
function FormNotice({
  lng,
  from,
  editing,
}: {
  lng: Language;
  from: PreparationDraft | null;
  editing: { prepared: boolean } | null;
}) {
  const { t } = useTranslation(lng);
  if (!from) return null;
  const key = editing
    ? editing.prepared
      ? 'languageQuarter.prepare.editingPrepared'
      : 'languageQuarter.prepare.editing'
    : 'languageQuarter.prepare.copied';
  return (
    <InfoBox role="status" className="text-sm text-muted-foreground">
      {t(key)}
    </InfoBox>
  );
}

/**
 * Prepare a session before anything is spent: what it practises, at which level, how it is
 * corrected, in writing or aloud and who opens. Creating it is free; the situation card is
 * written afterwards, at the person's explicit request. Opened on a session (`from`), the form
 * starts from that session's settings: it edits the session before its start (`editing`), or
 * prepares a new one with them.
 */
export function LanguagePrepare({
  lng,
  learner,
  quarter,
  choice,
  reviewEntries,
  bounds,
  live,
  canCreate,
  busy,
  from,
  editing,
  onPrepare,
  onCancel,
}: {
  lng: Language;
  learner: LanguageLearner;
  quarter: QuarterView | undefined;
  choice: CatalogueChoice;
  /** The entries a review conversation brings back, due first. */
  reviewEntries: NotebookEntry[];
  bounds: PrepareBounds;
  live: TrainingWorkspace['live'];
  canCreate: boolean;
  /** A creation is already on its way. */
  busy: boolean;
  /** The settings of the session the form was opened on; null for a new form. */
  from: PreparationDraft | null;
  /** The form edits its session before the start (`prepared`: it holds a paid card or set). */
  editing: { prepared: boolean } | null;
  /** Creates or edits the session; answers whether it was acknowledged. */
  onPrepare: (seed: TheatrePreparationSeed) => Promise<boolean>;
  onCancel: () => void;
}) {
  const { t } = useTranslation(lng);
  const [initial] = useState(() => initialSettings(learner, choice, from));
  const [level, setLevel] = useState<CefrLevel>(initial.level);
  const [corrections, setCorrections] = useState<CorrectionMode>(initial.corrections);
  const [modality, setModality] = useState<Modality>(initial.modality);
  const [opener, setOpener] = useState<Opener>(initial.opener);
  const [npc, setNpc] = useState(initial.npc);
  const [drill, setDrill] = useState<DrillDraft>(initial.drill);
  const draft = useCustomDraft(learner.language, initial.custom);
  const characters = castOptions(quarter, t);
  // Only a character the list shows is sent: none before the cast is read, then the one asked for.
  const fallback = characters.length ? characters[0].id : '';
  const chosenNpc = characters.some(item => item.id === npc) ? npc : fallback;
  const targets = formTargets(from, reviewEntries, bounds.review_targets);
  const picked = pickedActivity(choice, { custom: draft.custom, npc: chosenNpc, drill }, targets);
  // An encounter always lets the person speak first: it asks nobody who opens.
  const encounter = choice.activity === 'encounter';
  // An exercise set is no conversation: written, corrected item by item, opened by nobody.
  const exercises = choice.activity === 'drill';
  const correctionChoices: Choice<CorrectionMode>[] = [
    {
      value: 'after',
      label: t('languageQuarter.prepare.after'),
      description: t('languageQuarter.prepare.afterHint'),
      icon: ScrollText,
    },
    {
      value: 'inline',
      label: t('languageQuarter.prepare.inline'),
      description: t('languageQuarter.prepare.inlineHint'),
      icon: PenLine,
    },
  ];
  const submit = async (activity: ActivityChoice) => {
    const immersion = immersionFor(learner, activity, { level, corrections });
    const preparation = languagePreparation(
      { ...sessionTitles(activity, characters, t), opener, immersion },
      bounds
    );
    const created = await onPrepare({
      preparation,
      source: null,
      checkpoint_id: null,
      modality: exercises ? 'written' : modality,
    });
    if (created) draft.forget();
  };
  const heading = chosenHeading(choice, t);
  return (
    <Card>
      <CardContent className="@container space-y-6 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={Target}
          title={heading.title}
          description={heading.description}
        />
        <FormNotice lng={lng} from={from} editing={editing} />
        <form
          className="space-y-6"
          onSubmit={event => {
            event.preventDefault();
            if (picked && !busy) void submit(picked);
          }}
        >
          <div className="grid items-start gap-5 @3xl:grid-cols-2">
            {choice.activity === 'custom' && (
              <CustomFields
                lng={lng}
                custom={draft.custom}
                bounds={bounds}
                onChange={draft.change}
              />
            )}
            {encounter && (
              <EncounterField
                lng={lng}
                characters={characters}
                value={chosenNpc}
                onChange={setNpc}
              />
            )}
            {choice.activity === 'review' && (
              <ReviewTargets lng={lng} language={learner.language} targets={targets} />
            )}
            {choice.activity === 'situation' && (
              <SituationPreview lng={lng} learner={learner} choice={choice} />
            )}
            {exercises && (
              <DrillFields
                lng={lng}
                draft={drill}
                due={targets.length}
                bounds={bounds}
                onChange={next => setDrill(current => ({ ...current, ...next }))}
              />
            )}
            <SessionSettings
              lng={lng}
              learner={learner}
              live={live}
              level={level}
              modality={exercises ? null : modality}
              opener={encounter || exercises ? null : opener}
              onLevel={setLevel}
              onModality={setModality}
              onOpener={setOpener}
            />
          </div>
          {/* An exercise set is corrected item by item: there is no conversation to note. */}
          {!exercises && (
            <ChoiceCards
              legend={t('languageQuarter.prepare.corrections')}
              legendIcon={SpellCheck}
              hint={t('languageQuarter.prepare.correctionsHint')}
              value={corrections}
              choices={correctionChoices}
              onChange={setCorrections}
              gridClassName="sm:grid-cols-2"
            />
          )}
          <div className="flex flex-wrap items-center gap-2 border-t pt-4">
            <Button type="submit" disabled={!picked || !canCreate} isLoading={busy}>
              <NotebookPen className="size-4" aria-hidden="true" />
              {t(editing ? 'languageQuarter.prepare.save' : 'languageQuarter.prepare.create')}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                draft.forget();
                onCancel();
              }}
            >
              {t('common.cancel')}
            </Button>
            <p className="w-full text-sm text-muted-foreground">
              {/* An encounter has no card: it opens on the character's greeting; a set is written. */}
              {t(freeNotice(choice.activity))}
            </p>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

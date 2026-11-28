'use client';

import { useState } from 'react';
import {
  ArrowRight,
  Drama,
  FileText,
  Flag,
  MessagesSquare,
  NotebookPen,
  ScrollText,
  Shield,
  SlidersHorizontal,
  Target,
  Type,
  UserRound,
} from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { DescribedField } from '@/components/ui/described-field';
import { Disclosure } from '@/components/ui/disclosure';
import { FormSection } from '@/components/ui/form-section';
import { NativeSelect } from '@/components/ui/native-select';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTrainingDocuments } from '@/hooks/useTrainingDocuments';
import type {
  TheatrePreparationSeed,
  TheatreScenario,
  TrainingAttempt,
  TrainingPreparation,
} from '@/types/training';
import { TheatreSourcePicker } from './TheatreSourcePicker';
import { TheatreDocuments } from './TheatreDocuments';
import { TheatreJourney } from './TheatreJourney';
import { TheatreResearchOptions } from './TheatreResearch';
import { TheatreExchangeLanguage } from './TheatreExchangeLanguage';
import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';
import { liveOfferRefusalKey } from '@/lib/theatre-live-offer';

const SCENARIOS: TheatreScenario[] = ['boundary', 'help', 'feedback', 'disagreement', 'custom'];
const RESISTANCE: TrainingPreparation['resistance'][] = [
  'benevolent',
  'gentle',
  'balanced',
  'firm',
  'hostile',
];

/** Opening defaults belong to this editor, never to a later polling response. */
function editorDefaults(seed: TheatrePreparationSeed | null, current?: TrainingAttempt) {
  return {
    preparation: seed?.preparation ?? EMPTY_TRAINING_PREPARATION,
    source: seed?.source ?? null,
    revision: current?.revision,
    modality: current?.modality ?? seed?.modality ?? 'written',
  };
}

/** Inputs belong to the form lifetime. A read-only refresh never replaces unsaved words. */
export function TheatrePreparation({
  theatre,
  lng,
  seed,
  current,
  onDone,
  onCancel,
}: {
  theatre: TheatreController;
  lng: Language;
  seed: TheatrePreparationSeed | null;
  current?: TrainingAttempt;
  onDone: () => void;
  /** Absent when there is nothing to cancel: the page's blank exercise. */
  onCancel?: () => void;
}) {
  const { t } = useTranslation(lng);
  const defaults = editorDefaults(seed, current);
  const [preparation, setPreparation] = useState(defaults.preparation);
  const [source, setSource] = useState(defaults.source);
  const [revision] = useState(defaults.revision);
  const [modality, setModality] = useState<'written' | 'live'>(defaults.modality);
  const bounds = theatre.workspace.data!.bounds;
  const liveRefusal = liveOfferRefusalKey(theatre.workspace.data?.live);
  const documents = useTrainingDocuments(defaults.preparation.documents, bounds);
  const busy = theatre.commands.status === 'busy' || documents.busy;
  const inherited = !!seed?.checkpoint_id || !!current?.parent_attempt_id;
  return (
    <div className="space-y-5">
      <TheatreJourney step={0} lng={lng} />
      <Card>
        <CardContent className="@container space-y-5 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={Target}
            title={t('theatre.prepare_title')}
            className="border-b pb-4"
            description={t('theatre.prepare_hint')}
          />
          <form
            className="space-y-5"
            onSubmit={event => {
              event.preventDefault();
              if (busy || !theatre.workspaceTrusted) return;
              const next = {
                preparation: { ...preparation, documents: documents.documents },
                source,
                checkpoint_id: seed?.checkpoint_id ?? null,
                saved_goal: seed?.saved_goal ?? null,
                modality,
              };
              const operation =
                current && revision
                  ? theatre.edit({ ...current, revision }, next)
                  : theatre.prepare(next);
              void operation.then(ok => {
                if (ok) onDone();
              });
            }}
          >
            {/* Two panels, a level below the card: the exercise, then the rehearsal. */}
            <div className="grid items-start gap-5 @3xl:grid-cols-2">
              <FormSection
                icon={Target}
                title={t('theatre.exercise_details')}
                className="min-w-0 space-y-5"
                surface="nested"
              >
                <DescribedField
                  icon={Type}
                  label={t('theatre.exercise_title')}
                  description={t('theatre.help.title')}
                >
                  {hint => (
                    <Input
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.title}
                      required
                      maxLength={bounds.title_chars}
                      onChange={event =>
                        setPreparation({ ...preparation, title: event.target.value })
                      }
                    />
                  )}
                </DescribedField>
                <DescribedField
                  icon={Drama}
                  label={t('theatre.scenario')}
                  description={t('theatre.help.scenario')}
                >
                  {hint => (
                    <NativeSelect
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.scenario}
                      disabled={inherited}
                      onChange={event => {
                        const value = SCENARIOS.find(item => item === event.target.value);
                        if (value) setPreparation({ ...preparation, scenario: value });
                      }}
                    >
                      {SCENARIOS.map(value => (
                        <option key={value} value={value}>
                          {t(`theatre.scenarios.${value}`)}
                        </option>
                      ))}
                    </NativeSelect>
                  )}
                </DescribedField>
                {preparation.scenario === 'custom' && (
                  <DescribedField
                    icon={ScrollText}
                    label={t('theatre.situation')}
                    description={t('theatre.help.situation')}
                  >
                    {hint => (
                      <LimitedTextarea
                        id={`${hint}-control`}
                        aria-describedby={hint}
                        value={preparation.situation}
                        required
                        disabled={inherited}
                        rows={3}
                        maxLength={bounds.context_chars}
                        onChange={event =>
                          setPreparation({ ...preparation, situation: event.target.value })
                        }
                      />
                    )}
                  </DescribedField>
                )}
                <DescribedField
                  icon={Flag}
                  label={t('theatre.goal')}
                  description={t('theatre.help.goal')}
                >
                  {hint => (
                    <LimitedTextarea
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.goal}
                      required
                      rows={2}
                      maxLength={bounds.goal_chars}
                      onChange={event =>
                        setPreparation({ ...preparation, goal: event.target.value })
                      }
                    />
                  )}
                </DescribedField>
              </FormSection>
              <FormSection
                icon={SlidersHorizontal}
                title={t('theatre.practice_settings')}
                className="min-w-0 space-y-5"
                surface="nested"
              >
                <DescribedField
                  icon={MessagesSquare}
                  label={t('theatre.modality')}
                  description={t('theatre.help.modality')}
                >
                  {hint => (
                    <NativeSelect
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={modality}
                      onChange={event => {
                        if (event.target.value === 'written' || event.target.value === 'live')
                          setModality(event.target.value);
                      }}
                    >
                      <option value="written">{t('theatre.written')}</option>
                      <option
                        value="live"
                        disabled={
                          !theatre.workspace.data?.live.available ||
                          (preparation.research_during &&
                            !theatre.workspace.data.research.during_live_available)
                        }
                      >
                        {t('theatre.live.title')}
                      </option>
                    </NativeSelect>
                  )}
                </DescribedField>
                {liveRefusal && <p className="text-sm text-muted-foreground">{t(liveRefusal)}</p>}
                <DescribedField
                  icon={Shield}
                  label={t('theatre.resistance')}
                  description={t('theatre.help.resistance')}
                >
                  {hint => (
                    <NativeSelect
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.resistance}
                      onChange={event => {
                        const value = RESISTANCE.find(item => item === event.target.value);
                        if (value) setPreparation({ ...preparation, resistance: value });
                      }}
                    >
                      {RESISTANCE.map(value => (
                        <option key={value} value={value}>
                          {t(`theatre.resistances.${value}`)}
                        </option>
                      ))}
                    </NativeSelect>
                  )}
                </DescribedField>
                <DescribedField
                  icon={UserRound}
                  label={t('theatre.opener')}
                  description={t('theatre.help.opener')}
                >
                  {hint => (
                    <NativeSelect
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.opener}
                      disabled={inherited}
                      onChange={event => {
                        const opener = event.target.value;
                        if (opener === 'person' || opener === 'actor')
                          setPreparation({ ...preparation, opener });
                      }}
                    >
                      <option value="person">{t('theatre.openers.person')}</option>
                      <option value="actor">{t('theatre.openers.actor')}</option>
                    </NativeSelect>
                  )}
                </DescribedField>
                <TheatreExchangeLanguage
                  value={preparation.exchange_language}
                  disabled={inherited}
                  lng={lng}
                  onChange={exchange_language =>
                    setPreparation({ ...preparation, exchange_language })
                  }
                />
              </FormSection>
            </div>
            <Disclosure
              icon={FileText}
              title={t('theatre.context_title')}
              description={t('theatre.optional_context_hint')}
              titleClassName="whitespace-normal"
              surface="nested"
              defaultOpen={!!preparation.context || !!source || documents.documents.length > 0}
            >
              <div className="space-y-5 border-t pt-4">
                <DescribedField
                  icon={NotebookPen}
                  label={t('theatre.context')}
                  description={t('theatre.help.context')}
                >
                  {hint => (
                    <LimitedTextarea
                      aria-describedby={hint}
                      id={`${hint}-control`}
                      value={preparation.context}
                      rows={3}
                      maxLength={bounds.context_chars}
                      onChange={event =>
                        setPreparation({ ...preparation, context: event.target.value })
                      }
                    />
                  )}
                </DescribedField>
                <TheatreDocuments
                  lng={lng}
                  documents={documents}
                  bounds={bounds}
                  inherited={inherited}
                />
                {inherited ? (
                  <p className="text-sm text-muted-foreground">{t('theatre.inherited_context')}</p>
                ) : (
                  <TheatreSourcePicker lng={lng} selected={source} onSelect={setSource} />
                )}
                {source && (
                  <div className="border-t pt-4 whitespace-pre-wrap break-words text-sm">
                    {source.text}
                  </div>
                )}
              </div>
            </Disclosure>
            <TheatreResearchOptions
              preparation={preparation}
              offer={theatre.workspace.data!.research}
              modality={modality}
              locked={inherited}
              busy={busy}
              lng={lng}
              onChange={setPreparation}
            />
            <p className="text-sm text-muted-foreground">{t('theatre.prepare_free')}</p>
            <div className="flex flex-wrap items-center gap-2 border-t pt-4">
              <Button
                type="submit"
                className="min-h-11 w-full sm:w-auto"
                isLoading={busy}
                disabled={!theatre.workspaceTrusted}
              >
                {t(current ? 'theatre.save_preparation' : 'theatre.prepare')}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Button>
              {onCancel && (
                <Button
                  type="button"
                  variant="ghost"
                  aria-disabled={busy}
                  onClick={() => {
                    if (!busy) onCancel();
                  }}
                >
                  {t('common.cancel')}
                </Button>
              )}
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

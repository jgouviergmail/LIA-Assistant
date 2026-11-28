'use client';

import { useState } from 'react';
import {
  Gauge,
  Globe,
  GraduationCap,
  Languages,
  Map,
  MessagesSquare,
  Target,
  Trash2,
} from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ChoiceCards, type Choice } from '@/components/ui/choice-cards';
import { DescribedField } from '@/components/ui/described-field';
import { FormSection } from '@/components/ui/form-section';
import { InfoBox } from '@/components/ui/info-box';
import { NativeSelect } from '@/components/ui/native-select';
import { SectionHeader } from '@/components/ui/section-header';
import { useConfirm } from '@/components/ui/use-confirm';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { languageRefusalKey } from '@/lib/language-quarter/refusal';
import { CEFR_LEVELS } from '@/lib/language-quarter/session';
import { EXCHANGE_LANGUAGES, exchangeLanguageName } from '@/lib/training-preparation';
import type {
  CefrLevel,
  LanguageCatalog,
  LanguageLearner,
  LearnerProfileRequest,
} from '@/types/language';
import type { PracticeLanguage, TrainingExchangeLanguage } from '@/types/training';

/** The API's code for the interface language: Chinese is `zh-CN` there. */
function apiLanguage(lng: Language): TrainingExchangeLanguage {
  return lng === 'zh' ? 'zh-CN' : lng;
}

interface LearnerSetupProps {
  lng: Language;
  catalog: LanguageCatalog;
  learners: LanguageLearner[];
  /** The profile being changed; absent when a language is added. */
  editing?: LanguageLearner;
  goalsChars: number;
  busy: boolean;
  /** Why the last change did not go through, until the next one. */
  refusal?: unknown;
  onSave: (language: PracticeLanguage, request: LearnerProfileRequest) => Promise<boolean>;
  onRemove?: (learner: LanguageLearner) => Promise<void>;
  onCancel?: () => void;
}

/** What the form starts from: the profile being changed, or a first language to add. */
interface Draft {
  language: PracticeLanguage;
  level: CefrLevel;
  explanation: TrainingExchangeLanguage;
  variant: string;
  goals: string;
}

function firstNewLanguage(lng: Language, catalog: LanguageCatalog, learners: LanguageLearner[]) {
  const learned = new Set(learners.map(learner => learner.language));
  const open = catalog.languages.filter(code => !learned.has(code));
  return open.find(code => code !== apiLanguage(lng)) ?? open[0] ?? catalog.languages[0];
}

/** The first variant a language offers, or the language itself when it has none. */
function firstVariant(catalog: LanguageCatalog, language: PracticeLanguage): string {
  return catalog.variants[language]?.[0] ?? language;
}

function initialDraft(
  lng: Language,
  catalog: LanguageCatalog,
  learners: LanguageLearner[],
  editing: LanguageLearner | undefined
): Draft {
  if (editing)
    return {
      language: editing.language,
      level: editing.level,
      explanation: editing.explanation_language,
      variant: editing.variant,
      goals: editing.goals,
    };
  const language = firstNewLanguage(lng, catalog, learners);
  return {
    language,
    level: 'A2',
    explanation: apiLanguage(lng),
    variant: firstVariant(catalog, language),
    goals: '',
  };
}

/** The language to practise (when one is added), its variant, and the explanations' language. */
function LanguageFields({
  lng,
  catalog,
  learners,
  adding,
  draft,
  onChange,
}: {
  lng: Language;
  catalog: LanguageCatalog;
  learners: LanguageLearner[];
  adding: boolean;
  draft: Draft;
  onChange: (next: Partial<Draft>) => void;
}) {
  const { t } = useTranslation(lng);
  const learned = new Set(learners.map(learner => learner.language));
  const variants = catalog.variants[draft.language] ?? [];
  return (
    <FormSection icon={Globe} title={t('languageQuarter.learner.language')} surface="nested">
      {adding && (
        <DescribedField
          icon={Languages}
          label={t('languageQuarter.learner.practise')}
          description={t('languageQuarter.learner.practiseHint')}
        >
          {hint => (
            <NativeSelect
              id={`${hint}-control`}
              aria-describedby={hint}
              value={draft.language}
              onChange={event => {
                const code = catalog.languages.find(item => item === event.target.value);
                // A variant belongs to its language: changing one resets the other.
                if (code) onChange({ language: code, variant: firstVariant(catalog, code) });
              }}
            >
              {catalog.languages.map(code => (
                <option key={code} value={code} disabled={learned.has(code)}>
                  {exchangeLanguageName(code)} — {t(`languageQuarter.names.${code}`)}
                </option>
              ))}
            </NativeSelect>
          )}
        </DescribedField>
      )}
      {variants.length > 1 && (
        <DescribedField
          icon={Map}
          label={t('languageQuarter.learner.variant')}
          description={t('languageQuarter.learner.variantHint')}
        >
          {hint => (
            <NativeSelect
              id={`${hint}-control`}
              aria-describedby={hint}
              value={draft.variant}
              onChange={event => onChange({ variant: event.target.value })}
            >
              {variants.map(code => (
                <option key={code} value={code}>
                  {t(`languageQuarter.variants.${code}`)}
                </option>
              ))}
            </NativeSelect>
          )}
        </DescribedField>
      )}
      <DescribedField
        icon={MessagesSquare}
        label={t('languageQuarter.learner.explanation')}
        description={t('languageQuarter.learner.explanationHint')}
      >
        {hint => (
          <NativeSelect
            id={`${hint}-control`}
            aria-describedby={hint}
            value={draft.explanation}
            onChange={event => {
              const code = EXCHANGE_LANGUAGES.find(item => item === event.target.value);
              if (code) onChange({ explanation: code });
            }}
          >
            {EXCHANGE_LANGUAGES.map(code => (
              <option key={code} value={code}>
                {exchangeLanguageName(code)}
              </option>
            ))}
          </NativeSelect>
        )}
      </DescribedField>
    </FormSection>
  );
}

/** Why the last change failed, then saving, cancelling and removing. */
function SetupFooter({
  lng,
  editing,
  busy,
  refusal,
  onCancel,
  onRemove,
}: {
  lng: Language;
  editing: boolean;
  busy: boolean;
  refusal: unknown;
  onCancel?: () => void;
  onRemove?: () => void;
}) {
  const { t, i18n } = useTranslation(lng);
  return (
    <>
      {refusal != null && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t(languageRefusalKey(refusal, key => i18n.exists(key)))}
        </InfoBox>
      )}
      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        <Button type="submit" isLoading={busy}>
          {t(editing ? 'languageQuarter.learner.save' : 'languageQuarter.learner.start')}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
        )}
        {onRemove && (
          <Button
            type="button"
            variant="ghost"
            className="ms-auto text-destructive"
            onClick={onRemove}
          >
            <Trash2 className="size-4" aria-hidden="true" />
            {t('languageQuarter.learner.remove')}
          </Button>
        )}
      </div>
    </>
  );
}

function setupTitle(editing: LanguageLearner | undefined, learned: number): string {
  if (editing) return 'languageQuarter.learner.editTitle';
  return learned ? 'languageQuarter.learner.addTitle' : 'languageQuarter.learner.firstTitle';
}

/**
 * A language's learner profile: the level every session follows, the language of explanations,
 * the regional variant and the person's goals. Shown at first use, to add a language, and from
 * the language switcher to change or remove one (the notebook and the sessions are kept).
 */
export function LearnerSetup({
  lng,
  catalog,
  learners,
  editing,
  goalsChars,
  busy,
  refusal,
  onSave,
  onRemove,
  onCancel,
}: LearnerSetupProps) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const [draft, setDraft] = useState(() => initialDraft(lng, catalog, learners, editing));
  const change = (next: Partial<Draft>) => setDraft(current => ({ ...current, ...next }));
  const choices: Choice<CefrLevel>[] = CEFR_LEVELS.map(value => ({
    value,
    label: `${value} · ${t(`languageQuarter.levels.${value}.name`)}`,
    description: t(`languageQuarter.levels.${value}.can`),
    icon: Gauge,
  }));
  const remove = async (
    learner: LanguageLearner,
    removeLearner: (item: LanguageLearner) => Promise<void>
  ) => {
    const ok = await confirm({
      title: t('languageQuarter.learner.removeTitle', {
        language: t(`languageQuarter.names.${learner.language}`),
      }),
      description: t('languageQuarter.learner.removeHint'),
      confirmLabel: t('languageQuarter.learner.remove'),
      destructive: true,
    });
    if (ok) await removeLearner(learner);
  };
  const language = t(`languageQuarter.names.${draft.language}`);
  return (
    <Card>
      <CardContent className="@container space-y-6 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={editing ? Languages : GraduationCap}
          title={t(setupTitle(editing, learners.length), { language })}
          description={t(
            editing ? 'languageQuarter.learner.editIntro' : 'languageQuarter.learner.firstIntro'
          )}
        />
        <form
          className="space-y-6"
          onSubmit={event => {
            event.preventDefault();
            if (busy) return;
            void onSave(draft.language, {
              level: draft.level,
              explanation_language: draft.explanation,
              variant: draft.variant,
              goals: draft.goals.trim(),
              revision: editing?.revision ?? null,
            });
          }}
        >
          <div className="grid items-start gap-5 @3xl:grid-cols-2">
            <LanguageFields
              lng={lng}
              catalog={catalog}
              learners={learners}
              adding={!editing}
              draft={draft}
              onChange={change}
            />
            <FormSection
              icon={Target}
              title={t('languageQuarter.learner.goalsTitle')}
              surface="nested"
            >
              <DescribedField
                icon={Target}
                label={t('languageQuarter.learner.goals')}
                description={t('languageQuarter.learner.goalsHint')}
              >
                {hint => (
                  <LimitedTextarea
                    id={`${hint}-control`}
                    aria-describedby={hint}
                    value={draft.goals}
                    rows={4}
                    maxLength={goalsChars}
                    onChange={event => change({ goals: event.target.value })}
                  />
                )}
              </DescribedField>
            </FormSection>
          </div>
          <ChoiceCards
            legend={t('languageQuarter.learner.level')}
            legendIcon={Gauge}
            hint={t('languageQuarter.learner.levelHint')}
            value={draft.level}
            choices={choices}
            onChange={level => change({ level })}
            gridClassName="sm:grid-cols-2 xl:grid-cols-3"
          />
          <SetupFooter
            lng={lng}
            editing={Boolean(editing)}
            busy={busy}
            refusal={refusal}
            onCancel={onCancel}
            onRemove={editing && onRemove ? () => void remove(editing, onRemove) : undefined}
          />
        </form>
      </CardContent>
      {confirmDialog}
    </Card>
  );
}

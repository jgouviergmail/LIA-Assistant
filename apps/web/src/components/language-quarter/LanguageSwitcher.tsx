'use client';

import { Plus, Settings2 } from '@/lib/icons';
import { LanguageFlag } from '@/components/icons/LanguageFlag';
import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { backendToFrontendLocale } from '@/utils/locale-mapping';
import type { LanguageLearner } from '@/types/language';
import type { PracticeLanguage } from '@/types/training';

/**
 * The languages the person learns, the current one pressed: each is its own world (sessions,
 * notebook, reviews, progress), never mixed with another. A chip shows the language's flag and
 * the level (owner request 2026-11-24); its name, read to the ear and on hover, says the
 * language in words. Adding a language and changing the current one's settings stand at the end
 * of the same line.
 */
export function LanguageSwitcher({
  lng,
  learners,
  current,
  canAdd,
  onSelect,
  onAdd,
  onSettings,
}: {
  lng: Language;
  learners: LanguageLearner[];
  current: PracticeLanguage;
  canAdd: boolean;
  onSelect: (language: PracticeLanguage) => void;
  onAdd: () => void;
  onSettings: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div
        role="group"
        aria-label={t('languageQuarter.languages.label')}
        className="flex flex-wrap items-center gap-2"
      >
        {learners.map(learner => (
          <FilterChip
            key={learner.language}
            active={learner.language === current}
            lead={<LanguageFlag language={backendToFrontendLocale(learner.language)} />}
            label={learner.level}
            name={`${t(`languageQuarter.names.${learner.language}`)} · ${learner.level}`}
            onToggle={() => onSelect(learner.language)}
          />
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {canAdd && (
          <Button variant="outline" className="min-h-11" onClick={onAdd}>
            <Plus className="size-4" aria-hidden="true" />
            {t('languageQuarter.languages.add')}
          </Button>
        )}
        <Button
          variant="ghost"
          size="icon"
          className="size-11"
          aria-label={t('languageQuarter.languages.settings', {
            language: t(`languageQuarter.names.${current}`),
          })}
          title={t('languageQuarter.languages.settings', {
            language: t(`languageQuarter.names.${current}`),
          })}
          onClick={onSettings}
        >
          <Settings2 className="size-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

'use client';

/**
 * The person's News choices, each saved as it is made (`useNewsPreferencesWriter`): no field
 * waits for a « Save » button.
 *
 * Four panels, as the Media settings draw theirs: when the sources are read; what the
 * articles are filed under and whether advertising is set aside; what LIA writes from the
 * feed, and how much a day may be spent on it; how long articles are kept.
 * Every bounded value is a short list within the bounds the server publishes (`news-choices`)
 * — a list always holds the value that applies now —, so no figure is typed and none can be
 * refused for its form.
 */

import Link from 'next/link';
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { Disclosure } from '@/components/ui/disclosure';
import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { Switch } from '@/components/ui/switch';
import { useAuth } from '@/hooks/useAuth';
import { languageOf } from '@/i18n/settings';
import { formatEuro, formatNumber } from '@/lib/format';
import { Archive, FolderTree, RefreshCw, Settings2, Sparkles } from '@/lib/icons';
import { NEWS_CATEGORIES, newsCategoryKey, type NewsCategory } from '@/lib/news/categories';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { NewsLimits, NewsPreferences, NewsPreferencesPatch } from '@/types/news';
import {
  DAILY_EUROS,
  REFRESH_MINUTES,
  RETENTION_DAYS,
  SWEEP_SECONDS,
  TOMBSTONE_DAYS,
  TOPICS_MAX,
  intervalOf,
  offered,
} from './news-choices';

/** The id of the section's first control: where the keyboard lands when the section recovers. */
export const NEWS_SETTINGS_FIRST_FIELD = 'news-collection';

interface FieldsProps {
  shown: NewsPreferences;
  limits: NewsLimits;
  /** Whether a choice is on its way to the server: only that control is busy. */
  isSaving: (field: keyof NewsPreferencesPatch) => boolean;
  onChange: (patch: NewsPreferencesPatch) => void;
}

/** A switch with its name and what it does, as every settings switch is drawn. */
function SwitchRow({
  id,
  checked,
  busy,
  refused = false,
  label,
  hint,
  onChange,
}: {
  id: string;
  checked: boolean;
  busy: boolean;
  /** Shown but not takeable (the operator closed it): it stays focusable and says so. */
  refused?: boolean;
  label: string;
  hint: string;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-start gap-3">
      <Switch
        id={id}
        aria-labelledby={`${id}-label`}
        aria-describedby={`${id}-hint`}
        checked={checked}
        busy={busy}
        aria-disabled={refused || undefined}
        onClick={event => {
          if (refused) event.preventDefault();
        }}
        onCheckedChange={value => {
          if (!refused) onChange(value);
        }}
        className="mt-0.5"
      />
      {/* A long word breaks rather than leave its panel (a phone at the largest text). */}
      <div className="min-w-0 space-y-1 [overflow-wrap:anywhere]">
        <Label id={`${id}-label`} htmlFor={id} className="leading-snug">
          {label}
        </Label>
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      </div>
    </div>
  );
}

/** When the sources are read: on or paused, and how often. */
export function NewsCollectionFields({ shown, limits, isSaving, onChange }: FieldsProps) {
  const { t } = useTranslation();
  const minutes = offered(
    REFRESH_MINUTES,
    shown.frequency_minutes ?? limits.frequency_default_minutes,
    limits.frequency_min_minutes,
    limits.frequency_max_minutes
  );
  const every = (value: number) => {
    const { unit, count } = intervalOf(value);
    return t(`news.settings.every.${unit}`, { count });
  };
  return (
    <FormSection icon={RefreshCw} title={t('news.settings.collection_title')} surface="nested">
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        <SwitchRow
          id={NEWS_SETTINGS_FIRST_FIELD}
          checked={shown.enabled}
          busy={isSaving('enabled')}
          label={t('news.settings.collection')}
          hint={t('news.settings.collection_help')}
          onChange={enabled => onChange({ enabled })}
        />
        <div className="min-w-0 sm:max-w-xs">
          <NativeSelect
            label={t('news.settings.frequency')}
            value={shown.frequency_minutes ?? 'manual'}
            onChange={event =>
              onChange({
                frequency_minutes:
                  event.target.value === 'manual' ? null : Number(event.target.value),
              })
            }
          >
            <option value="manual">{t('news.settings.every.manual')}</option>
            {minutes.map(value => (
              <option key={value} value={value}>
                {every(value)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <p className="text-xs leading-relaxed text-muted-foreground">
          {t('news.settings.translation_required')}
        </p>
      </div>
    </FormSection>
  );
}

/**
 * What the articles are filed under, the account's favourite categories, and whether
 * advertising is set aside. Offered where the instance judges articles; where it does not, a
 * choice already made stays shown and can be withdrawn, never taken.
 */
export function NewsLabelFields({ shown, limits, isSaving, onChange }: FieldsProps) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const lng = languageOf(i18n.language);
  const id = useId();
  const open = Boolean(limits.labelling);
  const favourites = shown.favourite_categories;
  const toggle = (category: NewsCategory) =>
    onChange({
      favourite_categories: NEWS_CATEGORIES.filter(
        known => favourites.includes(known) !== (known === category)
      ),
    });
  return (
    <FormSection icon={FolderTree} title={t('news.settings.labels_title')} surface="nested">
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        {!open ? (
          <div className="space-y-1 text-sm text-muted-foreground">
            <p>{t('news.settings.labels_unavailable')}</p>
            {/* Whoever can switch it on is told where: a closed door with no sign is a dead end. */}
            {user?.is_superuser ? (
              <p>
                {t('news.settings.labels_admin')}{' '}
                <Link
                  href={settingsSectionHref(lng, 'admin-jev')}
                  className="font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {t('news.settings.labels_admin_open')}
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}
        <SwitchRow
          id={`${id}-categories`}
          checked={shown.categories_enabled}
          busy={isSaving('categories_enabled')}
          refused={!open && !shown.categories_enabled}
          label={t('news.settings.categories')}
          hint={t('news.settings.categories_help')}
          onChange={enabled => onChange({ categories_enabled: enabled })}
        />
        {shown.categories_enabled ? (
          <fieldset className="min-w-0 space-y-2" aria-busy={isSaving('favourite_categories')}>
            <legend className="text-sm font-medium">{t('news.settings.favourites')}</legend>
            <p className="text-sm text-muted-foreground">{t('news.settings.favourites_help')}</p>
            <div className="flex flex-wrap gap-2">
              {NEWS_CATEGORIES.map(category => (
                <FilterChip
                  key={category}
                  size="compact"
                  active={favourites.includes(category)}
                  label={t(newsCategoryKey(category))}
                  onToggle={() => toggle(category)}
                />
              ))}
            </div>
          </fieldset>
        ) : null}
        <SwitchRow
          id={`${id}-curation`}
          checked={shown.curation_enabled}
          busy={isSaving('curation_enabled')}
          refused={!open && !shown.curation_enabled}
          label={t('news.settings.curation')}
          hint={t('news.settings.curation_help')}
          onChange={enabled => onChange({ curation_enabled: enabled })}
        />
        {limits.labelling_daily_articles !== undefined ? (
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t('news.settings.labels_bound', {
              count: limits.labelling_daily_articles,
              total: formatNumber(limits.labelling_daily_articles, lng),
            })}
          </p>
        ) : null}
      </div>
    </FormSection>
  );
}

const AI_CHOICES = ['digest', 'grouping', 'topics'] as const;

/** What LIA writes from the feed on its own, and the day's allowance for all of News. */
export function NewsAssistFields({
  shown,
  limits,
  isSaving,
  onChange,
  aiOpen,
}: FieldsProps & {
  /** Whether the instance offers the section's AI: closed, a choice already made stays shown. */
  aiOpen: boolean;
}) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const id = useId();
  const allowance = Number(shown.account_daily_eur);
  const euros = offered(DAILY_EUROS, allowance, 0, Number(limits.account_daily_max_eur));
  return (
    <FormSection icon={Sparkles} title={t('news.settings.ai')} surface="nested">
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        {!aiOpen ? (
          <p className="text-sm text-muted-foreground">{t('news.settings.ai_unavailable')}</p>
        ) : null}
        {AI_CHOICES.map(choice => (
          <SwitchRow
            key={choice}
            id={`${id}-${choice}`}
            checked={shown[`${choice}_enabled`]}
            busy={isSaving(`${choice}_enabled`)}
            // Closed by the operator, a choice can still be withdrawn, never taken.
            refused={!aiOpen && !shown[`${choice}_enabled`]}
            label={t(`news.settings.${choice}`)}
            hint={t(`news.settings.${choice}_help`)}
            onChange={enabled => onChange({ [`${choice}_enabled`]: enabled })}
          />
        ))}
        <p className="text-xs leading-relaxed text-muted-foreground">
          {t('news.settings.ai_on_demand')}
        </p>
        <div className="min-w-0 space-y-1.5 border-t pt-4 sm:max-w-xs">
          <NativeSelect
            label={t('news.settings.account_daily_eur')}
            value={allowance}
            aria-describedby={`${id}-budget`}
            onChange={event => onChange({ account_daily_eur: event.target.value })}
          >
            {euros.map(value => (
              <option key={value} value={value}>
                {value === 0 ? t('news.settings.no_spend') : formatEuro(value, 2, lng)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <p id={`${id}-budget`} className="text-xs leading-relaxed text-muted-foreground">
          {t('news.settings.account_daily_eur_help')}
        </p>
      </div>
    </FormSection>
  );
}

/** How long articles are kept, and the few technical bounds a person may tune. */
export function NewsRetentionFields({ shown, limits, onChange }: Omit<FieldsProps, 'isSaving'>) {
  const { t } = useTranslation();
  const days = (value: number) => t('news.settings.days', { count: value });
  const seconds = (value: number) =>
    value % 60 === 0
      ? t('news.settings.every.minutes', { count: value / 60 })
      : t('news.settings.every.seconds', { count: value });
  return (
    <FormSection icon={Archive} title={t('news.settings.retention_title')} surface="nested">
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="min-w-0 space-y-1.5">
            <NativeSelect
              label={t('news.settings.retention_days')}
              value={shown.retention_days}
              onChange={event => onChange({ retention_days: Number(event.target.value) })}
            >
              {offered(RETENTION_DAYS, shown.retention_days, 1, limits.retention_max_days).map(
                value => (
                  <option key={value} value={value}>
                    {days(value)}
                  </option>
                )
              )}
            </NativeSelect>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {t('news.settings.retention_days_help')}
            </p>
          </div>
          <div className="min-w-0 space-y-1.5">
            <NativeSelect
              label={t('news.settings.topics_max')}
              value={shown.topics_max}
              onChange={event => onChange({ topics_max: Number(event.target.value) })}
            >
              {offered(TOPICS_MAX, shown.topics_max, 1, limits.topics_max_bound).map(value => (
                <option key={value} value={value}>
                  {t('news.settings.topics_count', { count: value })}
                </option>
              ))}
            </NativeSelect>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {t('news.settings.topics_max_help')}
            </p>
          </div>
        </div>
        <Disclosure
          icon={Settings2}
          title={t('news.settings.advanced_title')}
          description={t('news.settings.advanced_help')}
          titleClassName="whitespace-normal [overflow-wrap:anywhere]"
        >
          <div className="grid grid-cols-1 gap-4 pt-1 sm:grid-cols-2">
            <div className="min-w-0 space-y-1.5">
              <NativeSelect
                label={t('news.settings.tombstone_days')}
                value={shown.tombstone_days}
                onChange={event => onChange({ tombstone_days: Number(event.target.value) })}
              >
                {offered(TOMBSTONE_DAYS, shown.tombstone_days, 1, limits.retention_max_days).map(
                  value => (
                    <option key={value} value={value}>
                      {days(value)}
                    </option>
                  )
                )}
              </NativeSelect>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {t('news.settings.tombstone_days_help')}
              </p>
            </div>
            <div className="min-w-0 space-y-1.5">
              <NativeSelect
                label={t('news.settings.sweep_seconds')}
                value={shown.sweep_seconds}
                onChange={event => onChange({ sweep_seconds: Number(event.target.value) })}
              >
                {offered(
                  SWEEP_SECONDS,
                  shown.sweep_seconds,
                  limits.sweep_min_seconds,
                  limits.sweep_max_seconds
                ).map(value => (
                  <option key={value} value={value}>
                    {seconds(value)}
                  </option>
                ))}
              </NativeSelect>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {t('news.settings.sweep_seconds_help')}
              </p>
            </div>
          </div>
        </Disclosure>
      </div>
    </FormSection>
  );
}
